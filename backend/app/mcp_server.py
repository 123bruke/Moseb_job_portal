"""Internal MCP tools for agent access to the application's data stores."""
import json
from typing import Any

from mcp.server.fastmcp import FastMCP

from app.repositories import chroma_repo, neo4j_repo, pg, redis_repo

mcp = FastMCP("Moseb Agent Data", stateless_http=True, json_response=True)
_MAX_QUERY_BATCH = 32
_MAX_RESULTS = 10
_MAX_SKILLS = 100
_CHAT_TTL_SECONDS = 86400
_CHAT_KEY_PREFIX = "bot:session:"
_MAX_CHAT_BYTES = 100_000


def _json(value: Any) -> str:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


@mcp.tool()
def get_parsed_resume(application_id: str) -> str:
    """Read the parsed resume fields required by the ranking workflow."""
    if not application_id or len(application_id) > 128:
        raise ValueError("application_id must be between 1 and 128 characters")
    row = pg.one(
        "select structured_json, total_years, parse_confidence from parsed_resumes where application_id=%s",
        (application_id,),
    )
    if row is None:
        return _json(None)
    return _json({
        "structured_json": row["structured_json"],
        "total_years": float(row["total_years"]),
        "parse_confidence": float(row["parse_confidence"]),
    })


@mcp.tool()
def search_resume_evidence_batch(application_id: str, queries: dict[str, int]) -> str:
    """Search resume passages for one application, with bounded query and result counts."""
    if not application_id or len(application_id) > 128:
        raise ValueError("application_id must be between 1 and 128 characters")
    if not queries or len(queries) > _MAX_QUERY_BATCH:
        raise ValueError(f"queries must contain between 1 and {_MAX_QUERY_BATCH} entries")

    results: dict[str, list[dict]] = {}
    for query, limit in queries.items():
        if not query.strip() or len(query) > 300:
            raise ValueError("each query must contain 1 to 300 non-whitespace characters")
        if not 1 <= limit <= _MAX_RESULTS:
            raise ValueError(f"each result limit must be between 1 and {_MAX_RESULTS}")
        results[query] = chroma_repo.query(
            chroma_repo.RESUMES,
            query,
            {"application_id": application_id},
            limit,
        )
    return _json(results)


@mcp.tool()
def related_skill_weights(skills_a: list[str], skills_b: list[str]) -> str:
    """Return Neo4j relationship weights between two bounded skill lists."""
    if len(skills_a) > _MAX_SKILLS or len(skills_b) > _MAX_SKILLS:
        raise ValueError(f"skill lists cannot exceed {_MAX_SKILLS} items")
    return _json(neo4j_repo.related_weights(skills_a, skills_b))


def _chat_key(session_id: str) -> str:
    if not session_id or len(session_id) > 64 or any(ord(char) < 32 for char in session_id):
        raise ValueError("session_id must contain 1 to 64 printable characters")
    return f"{_CHAT_KEY_PREFIX}{session_id}:messages"


@mcp.tool()
def assistant_chat_history_get(session_id: str) -> str:
    """Read the temporary assistant conversation history from Redis."""
    raw = redis_repo.get_redis().get(_chat_key(session_id))
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8")
    return raw or "[]"


@mcp.tool()
def assistant_chat_history_save(session_id: str, messages: list[dict[str, Any]]) -> str:
    """Save the latest 20 assistant messages in Redis with a 24-hour TTL."""
    payload = _json(messages[-20:])
    if len(payload) > _MAX_CHAT_BYTES:
        raise ValueError(f"serialized assistant history cannot exceed {_MAX_CHAT_BYTES} characters")
    redis_repo.get_redis().setex(
        _chat_key(session_id),
        _CHAT_TTL_SECONDS,
        payload,
    )
    return "true"


@mcp.tool()
def assistant_chat_history_clear(session_id: str) -> str:
    """Delete an assistant conversation history from Redis."""
    redis_repo.get_redis().delete(_chat_key(session_id))
    return "true"


def main() -> None:
    mcp.settings.host = "0.0.0.0"
    mcp.settings.port = 8765
    mcp.run(transport="streamable-http")


if __name__ == "__main__":
    main()
