import json

import pytest

from app import mcp_server
from app.core.config import get_settings
from app.mcp_client import MCPToolError, call_tool
from app.services import ranking


def test_parsed_resume_tool_selects_only_required_fields(monkeypatch):
    calls = []

    def fake_one(query, params):
        calls.append((query, params))
        return {
            "structured_json": {"skills": ["Python"]},
            "total_years": 4,
            "parse_confidence": 0.9,
            "private_field": "not returned",
        }

    monkeypatch.setattr(mcp_server.pg, "one", fake_one)

    result = json.loads(mcp_server.get_parsed_resume("app-1"))

    assert result == {
        "structured_json": {"skills": ["Python"]},
        "total_years": 4.0,
        "parse_confidence": 0.9,
    }
    assert calls[0][1] == ("app-1",)
    assert "where application_id=%s" in calls[0][0]


def test_resume_evidence_tool_scopes_and_batches_queries(monkeypatch):
    calls = []

    def fake_query(collection, query, where, limit):
        calls.append((collection, query, where, limit))
        return [{"id": query}]

    monkeypatch.setattr(mcp_server.chroma_repo, "query", fake_query)

    result = json.loads(mcp_server.search_resume_evidence_batch(
        "app-1",
        {"Python": 3, "experience": 5},
    ))

    assert result == {"Python": [{"id": "Python"}], "experience": [{"id": "experience"}]}
    assert calls == [
        ("resumes", "Python", {"application_id": "app-1"}, 3),
        ("resumes", "experience", {"application_id": "app-1"}, 5),
    ]


@pytest.mark.parametrize(
    "queries",
    [
        {},
        {" ": 1},
        {"valid": 0},
        {"valid": 11},
        {"x" * 301: 1},
    ],
)
def test_resume_evidence_tool_rejects_invalid_query_limits(monkeypatch, queries):
    monkeypatch.setattr(
        mcp_server.chroma_repo,
        "query",
        lambda *args: pytest.fail("invalid inputs must not reach ChromaDB"),
    )

    with pytest.raises(ValueError):
        mcp_server.search_resume_evidence_batch("app-1", queries)


def test_related_skill_tool_delegates_to_neo4j(monkeypatch):
    monkeypatch.setattr(
        mcp_server.neo4j_repo,
        "related_weights",
        lambda skills_a, skills_b: {skills_a[0]: 0.75},
    )

    assert json.loads(mcp_server.related_skill_weights(["Python"], ["FastAPI"])) == {"Python": 0.75}


def test_assistant_history_tools_use_redis_ttl_and_bound_history(monkeypatch):
    class FakeRedis:
        def __init__(self):
            self.value = None
            self.set_call = None
            self.deleted = None

        def get(self, key):
            return self.value

        def setex(self, key, ttl, value):
            self.set_call = (key, ttl, json.loads(value))
            self.value = value

        def delete(self, key):
            self.deleted = key

    redis = FakeRedis()
    monkeypatch.setattr(mcp_server.redis_repo, "get_redis", lambda: redis)
    messages = [{"role": "user", "content": str(index)} for index in range(25)]

    assert json.loads(mcp_server.assistant_chat_history_get("session-1")) == []
    assert json.loads(mcp_server.assistant_chat_history_save("session-1", messages)) is True
    assert redis.set_call == ("bot:session:session-1:messages", 86400, messages[-20:])
    redis.value = json.dumps(messages[-20:]).encode("utf-8")
    assert json.loads(mcp_server.assistant_chat_history_get("session-1")) == messages[-20:]
    assert json.loads(mcp_server.assistant_chat_history_clear("session-1")) is True
    assert redis.deleted == "bot:session:session-1:messages"


def test_assistant_history_tool_rejects_control_characters():
    with pytest.raises(ValueError):
        mcp_server.assistant_chat_history_get("session\nid")


def test_ranking_dependencies_call_mcp_tools(monkeypatch):
    calls = []

    def fake_call_tool(name, arguments):
        calls.append((name, arguments))
        if name == "search_resume_evidence_batch":
            return {query: [{"id": query}] for query in arguments["queries"]}
        return {"Python": 0.75}

    monkeypatch.setattr(ranking, "call_tool", fake_call_tool)
    deps = ranking._deps("app-1", {})

    evidence = deps.retrieve_many({"Python": 3})
    related = deps.related(["Python"], ["FastAPI"])

    assert evidence == {"Python": [{"id": "Python"}]}
    assert related == {"Python": 0.75}
    assert [name for name, _ in calls] == ["search_resume_evidence_batch", "related_skill_weights"]


def test_mcp_client_normalizes_connection_failures(monkeypatch):
    monkeypatch.setattr(get_settings(), "mcp_server_url", "http://127.0.0.1:1/mcp")

    with pytest.raises(MCPToolError, match="MCP server request failed"):
        call_tool("related_skill_weights", {"skills_a": [], "skills_b": []})
