"""Synchronous bridge from the agent graph to the internal MCP server."""
import asyncio
import json
from typing import Any

from mcp import ClientSession, types
from mcp.client.streamable_http import streamablehttp_client

from app.core.config import get_settings


class MCPToolError(RuntimeError):
    """Raised when an MCP tool returns an error or unsupported response."""


async def _call_tools(calls: list[tuple[str, dict[str, Any]]]) -> list[Any]:
    async with (
        streamablehttp_client(get_settings().mcp_server_url) as (read_stream, write_stream, _),
        ClientSession(read_stream, write_stream) as session,
    ):
        await session.initialize()
        results = []
        for name, arguments in calls:
            result = await session.call_tool(name, arguments)
            if result.isError:
                raise MCPToolError(f"MCP tool call failed: {name}")
            results.append(_decode_result(result))
        return results


def _decode_result(result: types.CallToolResult) -> Any:
    structured = result.structuredContent
    if structured is not None:
        value = structured.get("result") if set(structured) == {"result"} else structured
    else:
        text = next((item.text for item in result.content if isinstance(item, types.TextContent)), None)
        if text is None:
            raise MCPToolError("MCP tool returned no supported content")
        value = text

    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value
    return value


def call_tools(calls: list[tuple[str, dict[str, Any]]]) -> list[Any]:
    """Call a batch of MCP tools over one initialized Streamable HTTP session."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(_call_tools(calls))
    raise RuntimeError("The synchronous MCP client cannot run inside an active event loop")


def call_tool(name: str, arguments: dict[str, Any]) -> Any:
    return call_tools([(name, arguments)])[0]
