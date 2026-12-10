"""Synchronous bridge from the agent graph to the internal MCP server."""
import asyncio
import json
from typing import Any

import httpx
from mcp import ClientSession, types
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.exceptions import McpError

from app.core.config import get_settings


class MCPToolError(RuntimeError):
    """Raised when an MCP tool or transport fails."""


def _is_transport_failure(error: BaseException) -> bool:
    if isinstance(error, BaseExceptionGroup):
        return all(_is_transport_failure(item) for item in error.exceptions)
    return isinstance(error, (httpx.HTTPError, McpError, TimeoutError))


def _nested_tool_error(error: BaseException) -> MCPToolError | None:
    if isinstance(error, MCPToolError):
        return error
    if isinstance(error, BaseExceptionGroup):
        return next((found for item in error.exceptions if (found := _nested_tool_error(item))), None)
    return None


async def _call_tools(calls: list[tuple[str, dict[str, Any]]]) -> list[Any]:
    try:
        async with (
            streamable_http_client(get_settings().mcp_server_url) as (read_stream, write_stream, _),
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
    except ExceptionGroup as exc:
        tool_error = _nested_tool_error(exc)
        if tool_error:
            raise tool_error
        if _is_transport_failure(exc):
            raise MCPToolError("MCP server request failed") from exc
        raise
    except (httpx.HTTPError, McpError, TimeoutError) as exc:
        raise MCPToolError("MCP server request failed") from exc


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
