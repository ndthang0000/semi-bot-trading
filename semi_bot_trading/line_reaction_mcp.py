"""Local MCP adapter for the Line Reaction HTTP API."""

from argparse import ArgumentParser
import os
from typing import Annotated, Literal
from urllib.parse import quote, urlsplit

import httpx
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field

from .line_reaction import LineConfig
from .line_reaction_agent_models import ClosedCandleResponse, LineDetails, LineDraftRequest, LineReactionContext


def create_server(api_url: str, token: str, *, allow_draft_writes: bool = False) -> FastMCP:
    server = FastMCP("semi-bot-line-reaction")
    read_only = ToolAnnotations(readOnlyHint=True, openWorldHint=False)

    def request(method: str, path: str, **kwargs) -> dict:
        try:
            with httpx.Client(
                base_url=api_url.rstrip("/") + "/api/line-reaction-agent/",
                headers={"Authorization": f"Bearer {token}"},
                timeout=5.0, trust_env=False,
            ) as client:
                response = client.request(method, path, **kwargs)
        except httpx.RequestError as exc:
            raise ValueError("Cannot reach the Line Reaction API") from exc
        try:
            payload = response.json()
        except ValueError as exc:
            raise ValueError(f"Line Reaction API returned non-JSON data (HTTP {response.status_code})") from exc
        if not response.is_success:
            detail = payload.get("detail") if isinstance(payload, dict) else None
            suffix = f": {detail}" if isinstance(detail, str) else ""
            raise ValueError(f"Line Reaction API HTTP {response.status_code}{suffix}")
        return payload

    @server.tool(annotations=read_only)
    def get_line_reaction_context() -> LineReactionContext:
        """Read Line Reaction context and freshness. Skip scheduled analysis when analysis_ready is false."""
        return LineReactionContext.model_validate(request("GET", "context"))

    @server.tool(annotations=read_only)
    def get_closed_candles(
        timeframe: Literal["M15", "H1"],
        limit: Annotated[int, Field(ge=1, le=100)] = 20,
        as_of_utc: str | None = None,
    ) -> ClosedCandleResponse:
        """Read up to 100 closed bars, optionally pinned to a timezone-aware timestamp."""
        params = {"timeframe": timeframe, "limit": limit}
        if as_of_utc is not None:
            params["as_of_utc"] = as_of_utc
        return ClosedCandleResponse.model_validate(request("GET", "candles", params=params))

    @server.tool(annotations=read_only)
    def get_line_details(line_id: Annotated[str, Field(min_length=1, max_length=100)]) -> LineDetails:
        """Read one Line by ID or group ID within the API's account scope."""
        return LineDetails.model_validate(request("GET", f"lines/{quote(line_id, safe='')}"))

    @server.tool(annotations=read_only)
    def get_trade_details(trade_id: Annotated[str, Field(min_length=1, max_length=100)]) -> dict:
        """Read persisted trade and management state by internal ID or MT5 ticket in the scoped account."""
        return request("GET", f"trades/{quote(trade_id, safe='')}")

    if allow_draft_writes:
        @server.tool(annotations=ToolAnnotations(
            readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False,
        ))
        def create_line_draft(
            direction: Literal["long", "short"],
            price: Annotated[float, Field(gt=0, allow_inf_nan=False)],
            expires_in_minutes: Annotated[int, Field(ge=15, le=10080)],
            request_id: Annotated[str, Field(min_length=8, max_length=96, pattern=r"^[A-Za-z0-9_.:-]+$")],
            config: LineConfig | None = None,
        ) -> LineDetails:
            """Create an inert Draft. Reuse the same request ID when retrying the same proposal."""
            draft = LineDraftRequest(
                direction=direction, price=price, expires_in_minutes=expires_in_minutes,
                request_id=request_id, config=config,
            )
            return LineDetails.model_validate(request("POST", "lines/drafts", json=draft.model_dump(mode="json")))

    return server


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--api-url", required=True, help="Local bot API origin, such as http://127.0.0.1:8001")
    parser.add_argument("--allow-draft-writes", action="store_true", help="Expose the Draft creation tool")
    args = parser.parse_args()
    url = urlsplit(args.api_url)
    if (
        url.scheme not in {"http", "https"} or url.hostname not in {"127.0.0.1", "::1", "localhost"}
        or url.username is not None or url.password is not None or url.path not in {"", "/"}
        or url.query or url.fragment
    ):
        parser.error("--api-url must be a loopback HTTP(S) origin")
    token = os.environ.get("LINE_REACTION_AGENT_TOKEN", "").strip()
    if len(token) < 32:
        parser.error("Set LINE_REACTION_AGENT_TOKEN to the agent token configured on the backend")
    create_server(args.api_url, token, allow_draft_writes=args.allow_draft_writes).run(transport="stdio")


if __name__ == "__main__":
    main()
