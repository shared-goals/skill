"""Tests for the Shared Goals MCP server (scripts/sg_mcp.py).

The contract under test: the server speaks MCP over stdio with the standard
library only, finds its settings in the environment or in the Hermes `.env`,
sends the agent key as a header on every call, and turns a refusal of the
instance into an error result the agent can read.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

import sg_mcp

SCRIPT = Path(sg_mcp.__file__).with_name("sg_mcp.py")


class FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def read(self):
        return json.dumps(self._payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@pytest.fixture()
def platform(monkeypatch):
    """Capture every request; answer with an echo of what was asked."""
    requests = []

    def fake_urlopen(request, timeout=0):
        requests.append(request)
        return FakeResponse(
            {"method": getattr(request, "method", "GET"), "path": request.full_url}
        )

    monkeypatch.setattr(sg_mcp, "urlopen", fake_urlopen)
    monkeypatch.setenv("SHARED_GOALS_API_BASE_URL", "https://sg.example/")
    monkeypatch.setenv("SHARED_GOALS_AGENT_KEY_ID", "test-key")
    return requests


def test_lists_every_tool_once_with_a_schema():
    listed = sg_mcp.handle("tools/list", {})["tools"]
    names = [tool["name"] for tool in listed]
    assert len(names) == len(set(names)) == 12
    assert all(
        "inputSchema" in tool and tool["name"].startswith("sg_") for tool in listed
    )


def test_every_request_carries_the_agent_key(platform):
    result = sg_mcp.handle("tools/call", {"name": "sg_get_me", "arguments": {}})

    assert result["isError"] is False
    assert json.loads(result["content"][0]["text"]) == {
        "method": "GET",
        "path": "https://sg.example/api/v1/me",
    }
    request = platform[0]
    assert request.get_header("X-agent-key-id") == "test-key"


def test_search_goals_sends_the_query(platform):
    sg_mcp.handle(
        "tools/call", {"name": "sg_search_goals", "arguments": {"query": "adopt goals"}}
    )

    assert platform[0].full_url == "https://sg.example/api/v1/goals?query=adopt%20goals"


@pytest.mark.parametrize(
    ("tool", "arguments", "method", "path", "body"),
    [
        (
            "sg_create_contract",
            {"goal_id": "sg-adoption", "dimension": "will", "time_minutes": 30},
            "POST",
            "/api/v1/goals/sg-adoption/contracts",
            {
                "cadence": "weekly",
                "time_minutes": 30,
                "dimension": "will",
                "user_approved": True,
            },
        ),
        (
            "sg_create_commit",
            {
                "contract_id": "c1",
                "done": "Wrote.",
                "instruction_id": "i1",
                "kind": "planning",
            },
            "POST",
            "/api/v1/contracts/c1/commits",
            None,
        ),
        (
            "sg_subscribe",
            {"contract_id": "c1", "partner_id": "agent-forge"},
            "POST",
            "/api/v1/contracts/c1/subscription",
            {"partner_id": "agent-forge", "user_approved": True},
        ),
        (
            "sg_create_instruction",
            {"contract_id": "c1", "title": "Title", "body": "Body"},
            "POST",
            "/api/v1/contracts/c1/instructions",
            {"title": "Title", "body": "Body", "user_approved": True},
        ),
        (
            "sg_publish_instruction",
            {"instruction_id": "i1"},
            "PATCH",
            "/api/v1/instructions/i1",
            {"status": "published", "user_approved": True},
        ),
        (
            "sg_list_subscriptions",
            {"partner_id": "agent-forge", "commits_since": "2026-12-19T10:00:00+00:00"},
            "GET",
            "/api/v1/partners/agent-forge/subscriptions?commits_since=2026-12-19T10:00:00%2B00:00",
            None,
        ),
    ],
)
def test_write_tools_send_the_documented_request(
    platform, tool, arguments, method, path, body
):
    result = sg_mcp.handle("tools/call", {"name": tool, "arguments": arguments})
    assert result["isError"] is False
    request = platform[0]
    assert getattr(request, "method", "GET") == method
    assert request.full_url == "https://sg.example" + path
    if body is not None:
        assert json.loads(request.data) == body


def test_commit_with_instruction_refers_to_it(platform):
    sg_mcp.handle(
        "tools/call",
        {
            "name": "sg_create_commit",
            "arguments": {"contract_id": "c1", "instruction_id": "i1"},
        },
    )
    sent = json.loads(platform[0].data)
    assert sent["source_ref"] == "instruction:i1"
    assert sent["user_approved"] is True
    assert sent["is_public"] is False


def test_unknown_tool_and_missing_argument_are_reported():
    with pytest.raises(ValueError):
        sg_mcp.handle("tools/call", {"name": "sg_nothing", "arguments": {}})

    result = sg_mcp.handle(
        "tools/call", {"name": "sg_get_instructions", "arguments": {}}
    )
    assert result["isError"] is True
    assert "missing argument" in result["content"][0]["text"]


def test_refusal_of_the_instance_becomes_an_error_result(monkeypatch):
    from urllib.error import HTTPError

    def refused(request, timeout=0):
        raise HTTPError(
            request.full_url,
            422,
            "Unprocessable",
            None,
            __import__("io").BytesIO(b'{"detail":"dimension"}'),
        )

    monkeypatch.setattr(sg_mcp, "urlopen", refused)
    monkeypatch.setenv("SHARED_GOALS_API_BASE_URL", "https://sg.example")
    monkeypatch.setenv("SHARED_GOALS_AGENT_KEY_ID", "test-key")
    result = sg_mcp.handle("tools/call", {"name": "sg_get_me", "arguments": {}})
    assert result["isError"] is True
    assert "422" in result["content"][0]["text"]


def test_settings_come_from_the_hermes_env_file(monkeypatch, tmp_path):
    monkeypatch.delenv("SHARED_GOALS_API_BASE_URL", raising=False)
    monkeypatch.delenv("SHARED_GOALS_AGENT_KEY_ID", raising=False)
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    (tmp_path / ".env").write_text(
        "OTHER=1\nSHARED_GOALS_API_BASE_URL=https://from-file.example\n"
        'SHARED_GOALS_AGENT_KEY_ID="file-key"\n',
        encoding="utf-8",
    )

    assert sg_mcp.settings() == {
        "SHARED_GOALS_API_BASE_URL": "https://from-file.example",
        "SHARED_GOALS_AGENT_KEY_ID": "file-key",
    }


def test_unconfigured_server_names_the_missing_keys(monkeypatch, tmp_path):
    monkeypatch.delenv("SHARED_GOALS_API_BASE_URL", raising=False)
    monkeypatch.delenv("SHARED_GOALS_AGENT_KEY_ID", raising=False)
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))

    result = sg_mcp.handle("tools/call", {"name": "sg_get_me", "arguments": {}})

    assert result["isError"] is True
    assert "SHARED_GOALS_API_BASE_URL" in result["content"][0]["text"]


def test_server_answers_over_stdio():
    messages = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
    ]
    completed = subprocess.run(
        [sys.executable, str(SCRIPT)],
        input="".join(json.dumps(m) + "\n" for m in messages),
        capture_output=True,
        text=True,
        timeout=20,
        check=True,
    )
    answers = [json.loads(line) for line in completed.stdout.splitlines()]
    assert [answer["id"] for answer in answers] == [1, 2]
    assert answers[0]["result"]["serverInfo"]["name"] == "shared-goals"
    assert answers[0]["result"]["protocolVersion"] == "2025-06-18"
    assert len(answers[1]["result"]["tools"]) == 12
