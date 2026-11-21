"""MCP host: connect to MCP servers and hand their tools to the synchronous loop.

The loop is plain synchronous code; the MCP client is async. The loop runs in a worker
thread and each tool call is scheduled back onto the client's event loop, so one
episode holds one client session from start to finish.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable, Sequence
from typing import Any

from mcp import Client, StdioServerParameters

from agent_harness.tools import ToolSpec

CALL_TIMEOUT_S = 300.0


def result_dict(res: Any) -> dict[str, Any]:
    """Turn an MCP CallToolResult into a plain dict for the loop."""
    if res.structured_content is not None:
        out = dict(res.structured_content)
    else:
        texts = [getattr(c, "text", "") for c in res.content or []]
        joined = "\n".join(t for t in texts if t)
        try:
            parsed = json.loads(joined)
            out = parsed if isinstance(parsed, dict) else {"result": parsed}
        except ValueError:
            out = {"result": joined}
    if res.is_error:
        out = {"result": {"error": out.get("result", out)}}
    return out


def tool_specs(listed: Sequence[Any]) -> list[ToolSpec]:
    return [
        ToolSpec(t.name, t.description or "", dict(t.input_schema or {"type": "object"}))
        for t in listed
    ]


def stdio(
    command: str, args: list[str], env: dict[str, str] | None = None
) -> StdioServerParameters:
    return StdioServerParameters(command=command, args=args, env=env)


CallTool = Callable[[str, dict[str, Any]], dict[str, Any]]


def run_with_server[T](server: Any, fn: Callable[[list[ToolSpec], CallTool, str], T]) -> T:
    """Open one MCP session to ``server`` and run ``fn(tools, call_tool, instructions)``."""

    async def main() -> T:
        async with Client(server) as client:
            specs = tool_specs((await client.list_tools()).tools)
            loop = asyncio.get_running_loop()

            def call_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
                fut = asyncio.run_coroutine_threadsafe(client.call_tool(name, args), loop)
                return result_dict(fut.result(timeout=CALL_TIMEOUT_S))

            return await asyncio.to_thread(fn, specs, call_tool, client.instructions or "")

    return asyncio.run(main())
