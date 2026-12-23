"""Market research only. No broker, account or execution integration."""
import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import logging
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

from .snapshot import ROOT, build_snapshot, parse
from .schemas import Briefing
from .validation import Analysis, check_prose, packet, validate
from .zones import build_map

OUT = ROOT / "var/market-analyst-briefings"
SKILL = ROOT / ".agents/skills/market-analyst"
MAX_BYTES, TIMEOUT, DAILY = 56000, 180, 6


def prior(folder, zones, replay=True):
    from . import journal as j
    if folder == OUT and j.DB.is_file():
        with closing(sqlite3.connect(j.DB.as_uri()+"?mode=ro",uri=True)) as db:
            row = db.execute("""SELECT r.artifact,b.data FROM briefings b JOIN runs r USING(id)
                WHERE r.source=? AND r.mode=? AND r.as_of<? AND (r.mode='replay' OR b.published<=?) ORDER BY r.as_of DESC LIMIT 1""",
                (zones["source"],"replay" if replay else "current",zones["as_of_utc"],zones["as_of_utc"])).fetchone()
            if not row:
                return None
            b = Briefing.model_validate_json(row[1])
            if b.symbol != zones["symbol"] or b.data_status=="blocked":
                return None
            check_prose(b.summary)
            return context(row[0],b)
    candidates = []
    for path in folder.glob("*/approved.json"):
        try:
            item = json.loads(path.read_text(encoding="utf8"))
            if item["source"] != zones["source"]:
                continue
            b = Briefing.model_validate(item["briefing"])
            if (b.replay != replay or b.symbol != zones["symbol"] or b.data_status == "blocked"
                    or b.as_of_utc >= parse(zones["as_of_utc"])):
                continue
            check_prose(b.summary)
            candidates.append((b.as_of_utc, b.generated_at_utc, path, b))
        except (ValueError, KeyError, TypeError, OSError) as exc:
            logging.warning("Skipped invalid briefing %s (%s)", path, type(exc).__name__)
    if candidates:
        _, _, path, b = max(candidates)
        return context(path.parent.name,b)


def context(run,b):
    return dict(run=run, as_of=b.as_of_utc.isoformat(), summary=b.summary,
                zones=[dict(id=z.id, low=z.low, high=z.high) for z in b.zones if z.id in b.priority_zone_ids],
                scenarios=[dict(id=s.id, version=s.scenario_version, zone=s.zone_id, op=s.confirm.op,
                                expires=s.expires_at_utc.isoformat()) for s in b.scenarios
                           if b.schema_version == 2])


def prepare(snapshot, folder, replay=True, variant="v1"):
    from .controls import environment
    expected = "DEV" if replay else environment(ROOT)
    if not expected or snapshot.get("environment") != expected:
        raise ValueError("Unexpected snapshot environment")
    zones = build_map(snapshot) if replay else build_map(snapshot, intraday=True)
    data = packet(snapshot, zones, prior(folder, zones, replay))
    if variant=="v2":
        from .skill_v2 import enrich,compile_prompt
        return compile_prompt(enrich(data,snapshot,zones),SKILL,MAX_BYTES)
    if variant!="v1": raise ValueError("Unknown skill version")
    skill = "\n".join((SKILL / name).read_text(encoding="utf8") for name in
                      ("references/v1.md", "references/method.md"))
    payload = (skill + "\nRESEARCH PACKET\n" + json.dumps(data, ensure_ascii=False)).encode()
    if len(payload) > MAX_BYTES:
        raise ValueError("packet too large")
    return data, payload, hashlib.sha256(skill.encode()).hexdigest()


def reserve(folder, now):
    day = now.astimezone(ZoneInfo("Asia/Ho_Chi_Minh")).date()
    for i in range(DAILY):
        run = folder / f"{day}-{i+1:02}"
        try:
            run.mkdir(parents=True)
            return run
        except FileExistsError:
            continue
    raise RuntimeError("daily analyst budget exhausted")


def login():
    exe = shutil.which("codex.exe") or shutil.which("codex")
    if not exe and os.name == "nt":
        # Task Scheduler does not inherit the Desktop application's PATH.
        shell = Path(os.environ["SYSTEMROOT"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        package = subprocess.run([str(shell), "-NoProfile", "-NonInteractive", "-Command",
            "(Get-AppxPackage -Name OpenAI.Codex).InstallLocation"], capture_output=True,
            timeout=15, text=True)
        root = Path(package.stdout.strip())
        cli = root / "app/resources/codex.exe"
        if root.is_absolute() and cli.is_file():
            exe = str(cli)
    if not exe:
        raise RuntimeError("missing Codex CLI")
    allowed = {"PATH", "PATHEXT", "USERPROFILE", "HOME", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP",
               "SYSTEMROOT", "WINDIR", "COMSPEC", "CODEX_HOME", "USERNAME", "PROGRAMDATA",
               "HOMEDRIVE", "HOMEPATH", "PROGRAMFILES", "PROGRAMFILES(X86)"}
    env = {k: v for k, v in os.environ.items() if k.upper() in allowed}
    status = subprocess.run([exe, "login", "status"], env=env, capture_output=True, timeout=20)
    if status.returncode or b"logged in using chatgpt" not in (status.stdout + status.stderr).lower():
        raise RuntimeError("ChatGPT login required")
    return exe, env


def invoke(exe, env, payload, schema_type=Analysis):
    with TemporaryDirectory(prefix="market-review-") as temp:
        schema, output = Path(temp)/"schema.json", Path(temp)/"answer.json"
        schema.write_text(json.dumps(schema_type.model_json_schema()), encoding="utf8")
        cmd = [exe, "--no-daemon", "exec", "--ignore-user-config", "--skip-git-repo-check",
               "--sandbox", "read-only", "--ephemeral", "--json", "-c", 'web_search="disabled"']
        for feature in ("shell_tool", "unified_exec", "apps", "plugins", "multi_agent"):
            cmd.extend(["--disable", feature])
        cmd += ["--output-schema", str(schema), "--output-last-message", str(output), "-"]
        result = subprocess.run(cmd, cwd=temp, env=env, input=payload, capture_output=True, timeout=TIMEOUT)
        events = [json.loads(line) for line in result.stdout.splitlines() if line.strip().startswith(b"{")]
        if result.returncode or not output.exists():
            diagnostic = (result.stdout + result.stderr).lower()
            cause = next((s for s in ("quota", "usage limit", "rate limit", "network", "connect",
                                       "schema", "unknown feature", "auth") if s.encode() in diagnostic), "exec")
            raise RuntimeError("Codex failed: " + cause)
        if any(e.get("item", {}).get("type") in {"command_execution", "mcp_tool_call", "web_search",
                                                "file_change", "collab_tool_call"} for e in events):
            raise RuntimeError("unexpected tool call")
        usage = next((e.get("usage") for e in events if e.get("type") == "turn.completed"), None)
        model = next((e["model"] for e in events if isinstance(e.get("model"), str)), None)
        return output.read_bytes(), usage, model


def write(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8")
    tmp.replace(path)


def export(run, approved):
    from .render import markdown
    text = markdown(approved)
    tmp = run / "briefing.md.tmp"
    tmp.write_text(text,encoding="utf8")
    tmp.replace(run / "briefing.md")
    write(run / "approved.json",approved)
    return run / "briefing.md"


def execute(snapshot, folder=OUT, preview=False, *, replay=True, on_start=None, on_publish=None,variant="v1"):
    data, payload, skill_hash = prepare(snapshot, folder, replay, variant)
    if preview:
        return dict(bytes=len(payload), choices=len(data["choices"]), zones=len(data["zones"]))
    from .skill_v2 import AnalysisV2,verify
    exe, env = login()
    run = reserve(folder, datetime.now(UTC))
    metadata = dict(variant=variant, packet_hash=hashlib.sha256(json.dumps(data,sort_keys=True,ensure_ascii=False).encode()).hexdigest(),
                    modules=data.get("modules",[]), size_warning=len(payload)>48000, environment=snapshot.get("environment", "DEV"), source=snapshot["source"], snapshot_hash=snapshot["data_hash"],
                    skill_hash=skill_hash, as_of=data["as_of"], size=len(payload))
    try:
        metadata["input_hash"]=hashlib.sha256(payload).hexdigest()
        metadata["cli_version"]=None
        if os.path.isfile(exe):
            try:
                info=subprocess.run([exe,"--version"],capture_output=True,env=env,timeout=5)
                if info.returncode==0:
                    metadata["cli_version"]=info.stdout.decode("utf8",errors="replace").strip()[:80]
            except (OSError,subprocess.TimeoutExpired):
                pass
        if on_start:
            on_start(run, metadata)
        (run / "prompt.txt").write_bytes(payload)
        raw, usage, *models = invoke(exe, env, payload, AnalysisV2) if variant=="v2" else invoke(exe, env, payload)
        metadata["model"] = (models and models[0]) or "codex-cli/default"
        metadata["model_reported"]=bool(models and models[0])
        metadata["usage"] = usage
        try:
            briefing, answer = (verify if variant=="v2" else validate)(raw, data, datetime.now(UTC))
            if not replay:
                briefing = Briefing.model_validate(briefing.model_dump() | {"replay": False})
        except ValueError as exc:
            # Rejected text is inert diagnostic data and never enters prior().
            (run / "rejected.txt").write_bytes(raw.encode() if isinstance(raw, str) else raw)
            metadata["validation_reason"] = str(exc).splitlines()[0][:160]
            raise
        approved = dict(**metadata, briefing=briefing.model_dump(mode="json"),
                        analysis=answer.model_dump(), packet=data)
        from .render import markdown
        markdown(approved)
        if on_publish:
            on_publish(approved)
    except Exception as exc:
        write(run / "failed.json", dict(**metadata, failure=type(exc).__name__,
                                         cause=str(exc) if isinstance(exc, RuntimeError) else "validation or I/O"))
        raise
    # A failed export cannot turn an already committed publication into a failed run.
    return export(run, approved)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--as-of", required=True, type=parse)
    parser.add_argument("--source", required=True, choices=["mt5:XAUUSDm", "mt5:XAUUSDc"])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--preview", action="store_true")
    mode.add_argument("--run", action="store_true")
    args = parser.parse_args()
    if args.run:
        from .worker import manual
        print(manual(args.source, args.as_of))
        return
    with closing(sqlite3.connect((ROOT/"var/trading.sqlite3").as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        snapshot = build_snapshot(db, args.as_of, source=args.source)
    print(execute(snapshot, preview=args.preview))


if __name__ == "__main__":
    main()
