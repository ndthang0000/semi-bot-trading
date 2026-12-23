"""Generate local comparison cards from frozen reports. No credentials or network."""

import json
import re
from html import escape

from scripts.analyst_compare import OUT


def body(md):
    text = []
    table = False
    for line in md.splitlines():
        if not line or line.startswith(
            ("# XAUUSD", "Lập lúc", "**LIVE", "**DEV", "**Replay")
        ):
            continue
        line = escape(line)
        line = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", line)
        if line.startswith("|"):
            if not table:
                text.append('<div class="scroll"><table>')
                table = True
            if not line.startswith("|---"):
                text.append(
                    "<tr>"
                    + "".join("<td>" + x + "</td>" for x in line.strip("|").split("|"))
                    + "</tr>"
                )
            continue
        if table:
            text.append("</table></div>")
            table = False
        if line.startswith("### "):
            text.append("<h4>" + line[4:] + "</h4>")
        elif line.startswith("## "):
            text.append("<h3>" + line[3:] + "</h3>")
        else:
            text.append("<p>" + line + "</p>")
    return "".join(text)


def generate():
    cases = json.loads((OUT / "cases.json").read_text("utf8"))
    cards = []
    for i, c in enumerate(cases, 1):
        folder = OUT / f"case-{i}"
        if not (folder / "metrics.json").exists():
            continue
        header = escape(
            c["baseline"].splitlines()[2].split(" · ", 1)[1].replace("**", "")
        )
        new = (folder / "report.md").read_text("utf8")
        cards.append(
            f"<details {'open' if i == 1 else ''}><summary>{header}</summary><main><article><h2>V1 · Báo cáo gốc</h2>{body(c['baseline'])}</article><article><h2>V2 · Phân tích lại</h2>{body(new)}</article></main></details>"
        )
    html = """<!doctype html><html lang="vi"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Đối chiếu AI Analyst</title>
<style>
*{box-sizing:border-box}body{max-width:1460px;margin:auto;padding:3vw;background:#0a1424;color:#cfdbea;font:15px/1.65 system-ui}h1,h2,h3,h4{line-height:1.3;color:white}h2{position:sticky;top:0;margin:0;padding:14px 0;background:#101f33;font-size:18px}h3{border-top:1px solid #314965;padding-top:20px}h4,strong{color:#a9dbff}p{margin:9px 0}summary{cursor:pointer;padding:14px;color:#9de6d8;background:#132c3b;border-radius:10px;font-weight:600}main{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}article{padding:0 22px 18px;background:#101f33;min-width:0;max-height:76vh;overflow:auto;scrollbar-color:#3c5772 transparent;border-radius:10px}article+article h2{color:#75e3be}details,main{margin-top:16px}.scroll{overflow:auto}td{vertical-align:top;font-size:13px;padding:7px;border-top:1px solid #314965}tr:first-child{color:white;font-weight:bold}@media(max-width:780px){main{grid-template-columns:minmax(0,1fr)}article{padding:0 12px 14px}h1{font-size:23px}}
</style><h1>XAUUSD · So sánh hai phiên bản</h1>
<p>Phân tích lịch sử trên cùng dữ liệu nến và bản đồ vùng. Chọn phiên để mở. Cuộn riêng từng cột để đối chiếu.</p>
<p>Chú ý đến lý do chọn vùng, bằng chứng ngược chiều và dấu hiệu phân biệt. Dữ liệu thời gian có hậu tố +00:00 là UTC. Đây là bản xem lại, không dùng làm báo cáo hiện tại.</p>"""
    path = OUT / "comparison.html"
    path.write_text(html + "".join(cards) + "</html>", "utf8")
    print(path, len(cards))


if __name__ == "__main__":
    generate()
