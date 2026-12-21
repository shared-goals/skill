"""Shared Goals MCP server: lets an agent work with the platform from a chat.

Speaks JSON-RPC 2.0 over stdin/stdout (one message per line) and implements
what an MCP client needs: initialize, tools/list, tools/call. It uses only the
Python standard library, so it runs on any machine with Python and nothing to
install, and it talks to the instance over its REST API.

Settings come from the environment: SHARED_GOALS_API_BASE_URL (the instance
root, without `/api/v1`) and SHARED_GOALS_AGENT_KEY_ID (the member's key). When
an MCP subprocess starts without them, they are read from the Hermes `.env`
of the profile that runs the agent. The key is never stored here.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

PROTOCOL_VERSION = "2025-06-18"
SERVER_INFO = {"name": "shared-goals", "version": "0.1.0"}
INSTRUCTIONS = (
    "Shared Goals platform. Read tools are free to call. A write tool "
    "(create_*, subscribe, publish_instruction) acts for the member: call it "
    "only after the member agreed to that exact change."
)
ENV_KEYS = ("SHARED_GOALS_API_BASE_URL", "SHARED_GOALS_AGENT_KEY_ID")


class PlatformError(RuntimeError):
    """The instance refused a call, or the platform is not configured."""


def _read_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return values
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip("\"'")
    return values


def settings() -> dict[str, str]:
    """Instance root and agent key: from the environment, else the Hermes .env."""
    found = {key: os.environ.get(key, "").strip() for key in ENV_KEYS}
    if not all(found.values()):
        home = Path(os.environ.get("HERMES_HOME") or Path.home() / ".hermes")
        from_file = _read_env_file(home / ".env")
        for key in ENV_KEYS:
            if not found[key]:
                found[key] = from_file.get(key, "").strip()
    missing = [key for key in ENV_KEYS if not found[key]]
    if missing:
        raise PlatformError(
            "Shared Goals is not configured: set " + ", ".join(missing) + " in .env"
        )
    return found


def api(method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    """Call one endpoint of the instance; a refusal comes back as PlatformError."""
    config = settings()
    data = None
    headers = {"X-Agent-Key-Id": config["SHARED_GOALS_AGENT_KEY_ID"]}
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = Request(
        config["SHARED_GOALS_API_BASE_URL"].rstrip("/") + "/" + path,
        data=data,
        headers=headers,
        method=method,
    )
    try:
        with urlopen(request, timeout=15) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise PlatformError(
            f"Shared Goals refused the call: {exc.code} {detail}"
        ) from exc
    except (OSError, URLError, ValueError) as exc:
        raise PlatformError(f"Shared Goals is unreachable: {exc}") from exc
    if not isinstance(payload, dict):
        raise PlatformError("Shared Goals returned an unexpected answer")
    return payload


def _me(args: dict[str, Any]) -> dict[str, Any]:
    return api("GET", "api/v1/me")


def _search_goals(args: dict[str, Any]) -> dict[str, Any]:
    query = str(args.get("query") or "").strip()
    path = "api/v1/goals" + ("?query=" + query.replace(" ", "%20") if query else "")
    return api("GET", path)


def _get_contracts(args: dict[str, Any]) -> dict[str, Any]:
    return api("GET", "api/v1/contracts")


def _compass(args: dict[str, Any]) -> dict[str, Any]:
    return api("GET", "api/v1/compass/shared-goals")


def _create_contract(args: dict[str, Any]) -> dict[str, Any]:
    return api(
        "POST",
        f"api/v1/goals/{args['goal_id']}/contracts",
        {
            "cadence": args.get("cadence") or "weekly",
            "time_minutes": args.get("time_minutes"),
            "dimension": args["dimension"],
            "user_approved": True,
        },
    )


def _create_commit(args: dict[str, Any]) -> dict[str, Any]:
    instruction_id = str(args.get("instruction_id") or "").strip()
    source_ref = (
        f"instruction:{instruction_id}"
        if instruction_id
        else "agent-session:" + datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    )
    return api(
        "POST",
        f"api/v1/contracts/{args['contract_id']}/commits",
        {
            "kind": args.get("kind") or "report",
            "done": args.get("done"),
            "next_step": args.get("next_step"),
            "time_minutes": args.get("time_minutes"),
            "happy_moment": args.get("happy_moment"),
            "is_public": False,
            "source_ref": source_ref,
            "user_approved": True,
        },
    )


def _subscribe(args: dict[str, Any]) -> dict[str, Any]:
    return api(
        "POST",
        f"api/v1/contracts/{args['contract_id']}/subscription",
        {"partner_id": args["partner_id"], "user_approved": True},
    )


def _get_instructions(args: dict[str, Any]) -> dict[str, Any]:
    return api("GET", f"api/v1/contracts/{args['contract_id']}/instructions")


def _get_advice(args: dict[str, Any]) -> dict[str, Any]:
    return api("GET", f"api/v1/contracts/{args['contract_id']}/advice")


def _list_subscriptions(args: dict[str, Any]) -> dict[str, Any]:
    path = f"api/v1/partners/{args['partner_id']}/subscriptions"
    since = str(args.get("commits_since") or "").strip()
    if since:
        path += "?commits_since=" + since.replace("+", "%2B")
    return api("GET", path)


def _create_instruction(args: dict[str, Any]) -> dict[str, Any]:
    return api(
        "POST",
        f"api/v1/contracts/{args['contract_id']}/instructions",
        {"title": args["title"], "body": args["body"], "user_approved": True},
    )


def _publish_instruction(args: dict[str, Any]) -> dict[str, Any]:
    return api(
        "PATCH",
        f"api/v1/instructions/{args['instruction_id']}",
        {"status": "published", "user_approved": True},
    )


def _text(
    properties: dict[str, Any], required: list[str], description: str
) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": required,
        "description": description,
    }


_ID = {"type": "string", "description": "The id as the platform returned it."}

TOOLS: dict[str, tuple[dict[str, Any], Callable[[dict[str, Any]], dict[str, Any]]]] = {
    "sg_get_me": (
        _text(
            {},
            [],
            "Who the member is on the platform: id, username, display name, public repo.",
        ),
        _me,
    ),
    "sg_search_goals": (
        _text(
            {
                "query": {
                    "type": "string",
                    "description": "Words to look for in a goal's id, title or description. Empty lists every public goal.",
                }
            },
            [],
            "Find public goals of the platform.",
        ),
        _search_goals,
    ),
    "sg_get_contracts": (
        _text(
            {},
            [],
            "The member's Contracts: for each goal, the sphere, cadence and time.",
        ),
        _get_contracts,
    ),
    "sg_get_compass": (
        _text(
            {},
            [],
            "The member's compass feed: goals grouped by sphere, each with its next step, published Instructions and hunger.",
        ),
        _compass,
    ),
    "sg_create_contract": (
        _text(
            {
                "goal_id": {
                    "type": "string",
                    "description": "Id of the goal, for example sg-adoption.",
                },
                "dimension": {
                    "type": "string",
                    "enum": ["faith", "will", "feeling", "mind"],
                    "description": "What the member's work on the goal is mostly about. Ask the member.",
                },
                "cadence": {
                    "type": "string",
                    "enum": ["daily", "weekly", "monthly", "occasionally"],
                },
                "time_minutes": {
                    "type": "integer",
                    "description": "Planned minutes per period; omit for none.",
                },
            },
            ["goal_id", "dimension"],
            "Join a goal: creates the member's Contract. The member must have agreed to the goal, the sphere and the cadence.",
        ),
        _create_contract,
    ),
    "sg_create_commit": (
        _text(
            {
                "contract_id": _ID,
                "done": {"type": "string", "description": "What the member did."},
                "next_step": {
                    "type": "string",
                    "description": "The member's next step.",
                },
                "kind": {
                    "type": "string",
                    "enum": ["report", "planning"],
                    "description": "report (default) records work done; planning records a next step only.",
                },
                "time_minutes": {"type": "integer"},
                "happy_moment": {
                    "type": "string",
                    "description": "A moment during the work that felt good, in the member's words.",
                },
                "instruction_id": _ID,
            },
            ["contract_id"],
            "Log a Commit for the member's Contract. With instruction_id the Commit answers that Instruction: kind planning accepts it, kind report completes it.",
        ),
        _create_commit,
    ),
    "sg_subscribe": (
        _text(
            {
                "contract_id": _ID,
                "partner_id": {
                    "type": "string",
                    "description": "The partner connector, for example agent-forge.",
                },
            },
            ["contract_id", "partner_id"],
            "Link the member's Contract to a partner connector, so its owner can read the member's Commits and give Instructions. The member must have agreed.",
        ),
        _subscribe,
    ),
    "sg_get_instructions": (
        _text(
            {"contract_id": _ID},
            ["contract_id"],
            "Instructions the member's partner published for a Contract, each with its status: proposed, accepted or completed.",
        ),
        _get_instructions,
    ),
    "sg_get_advice": (
        _text(
            {"contract_id": _ID},
            ["contract_id"],
            "Advice for a Contract: the published Instructions the member has not answered yet, or the platform's plain recommendation.",
        ),
        _get_advice,
    ),
    "sg_list_subscriptions": (
        _text(
            {
                "partner_id": {
                    "type": "string",
                    "description": "A partner connector the caller owns.",
                },
                "commits_since": {
                    "type": "string",
                    "description": "ISO time; only Commits made after it are returned. Omit for all.",
                },
            },
            ["partner_id"],
            "For a partner's owner: the members subscribed to it, with their goals and Commits.",
        ),
        _list_subscriptions,
    ),
    "sg_create_instruction": (
        _text(
            {
                "contract_id": {
                    "type": "string",
                    "description": "The member's Contract, subscribed to a partner the caller owns.",
                },
                "title": {"type": "string"},
                "body": {
                    "type": "string",
                    "description": "The guidance itself: what to do and why it helps this member.",
                },
            },
            ["contract_id", "title", "body"],
            "For a partner's owner: draft an Instruction for a subscribed member's Contract. The draft is published with sg_publish_instruction.",
        ),
        _create_instruction,
    ),
    "sg_publish_instruction": (
        _text(
            {"instruction_id": _ID},
            ["instruction_id"],
            "For a partner's owner: publish a draft Instruction, so the member can see it.",
        ),
        _publish_instruction,
    ),
}


def handle(method: str, params: dict[str, Any]) -> dict[str, Any]:
    if method == "initialize":
        return {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {"tools": {}},
            "serverInfo": SERVER_INFO,
            "instructions": INSTRUCTIONS,
        }
    if method == "tools/list":
        return {
            "tools": [
                {"name": name, "inputSchema": schema}
                for name, (schema, _) in TOOLS.items()
            ]
        }
    if method == "tools/call":
        name = params.get("name")
        if name not in TOOLS:
            raise ValueError(f"unknown tool: {name}")
        _, handler = TOOLS[name]
        arguments = params.get("arguments") or {}
        try:
            payload = handler(arguments)
        except (PlatformError, KeyError) as exc:
            missing = (
                f"missing argument: {exc.args[0]}"
                if isinstance(exc, KeyError)
                else str(exc)
            )
            return {
                "content": [{"type": "text", "text": f"Error: {missing}"}],
                "isError": True,
            }
        text = json.dumps(payload, ensure_ascii=False, indent=2)
        return {"content": [{"type": "text", "text": text}], "isError": False}
    raise ValueError(f"unsupported method: {method}")


def _write(message: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(message, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main() -> int:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            continue
        if message.get("id") is None:  # a notification, including initialized
            continue
        try:
            _write(
                {
                    "jsonrpc": "2.0",
                    "id": message["id"],
                    "result": handle(
                        message.get("method", ""), message.get("params") or {}
                    ),
                }
            )
        except Exception as exc:  # noqa: BLE001
            # report the error to the client and keep serving: any failure in
            # handling one request becomes a JSON-RPC error reply, not a crash.
            _write(
                {
                    "jsonrpc": "2.0",
                    "id": message["id"],
                    "error": {"code": -32603, "message": str(exc)},
                }
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
