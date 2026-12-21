"""Draft Instructions for the members of one partner connector.

A partner owner runs this job on a schedule (hourly is enough). For one
partner it reads the Commits that subscribed members made since the previous
run, asks the model for ONE draft Instruction per Contract with new Commits, and
saves each draft in the instance. Nothing reaches a member by itself: the owner
approves drafts in the compass routine, which publishes them. With nothing new
the job exits without calling the model.

The partner's prompt and model settings live in a local file that is never
committed: `references/partners/<partner_id>.md` in the skill directory. It
may start with YAML front matter (`provider`, `model`); without it the Hermes
auxiliary model is used. The text after the front matter is the prompt that
tells the model what this partner is and what a good Instruction looks like.

Usage:
    uv run --project scripts python scripts/partner_drafts.py --partner agent-forge [--dry-run]
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

import shared_goals_platform as sgp
from compass.llm import complete, open_client, resolve_endpoint
from compass.memory import open_memory_reader
from daily_compass_shared import load_env_file, load_hermes_config

SKILL_DIR = Path(__file__).resolve().parent.parent
PARTNER_DIR = SKILL_DIR / "references" / "partners"
STATE_DIR = SKILL_DIR / "runtime"

INSTRUCTION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"title": {"type": "string"}, "body": {"type": "string"}},
    "required": ["title", "body"],
    "additionalProperties": False,
}

TASK = """\
Write ONE Instruction for this member's next step on this goal.
Return JSON: {"title": "<a short name of the step>", "body": "<what to do and why it helps this member, in 2-4 sentences, as advice and never as an order>"}.
Base it on the member's latest Commit and expectations. Use our public experience where it helps: give an idea in your own words, and never invent a reference.
Answer in the language of the member's Commits."""


def load_partner(partner_id: str) -> dict[str, Any]:
    """The partner's prompt and model settings from its local file."""
    path = PARTNER_DIR / f"{partner_id}.md"
    if not path.is_file():
        raise FileNotFoundError(
            f"No partner file for '{partner_id}': expected {path.relative_to(SKILL_DIR)}"
            " (see SKILL.md, 'Partner owner: the drafting job')"
        )
    text = path.read_text(encoding="utf-8").strip()
    parsed: dict[str, Any] = {}
    settings: dict[str, str] = {}
    if text.startswith("---"):
        _, front, body = text.split("---", 2)
        parsed = yaml.safe_load(front) or {}
        settings = {key: str(value) for key, value in parsed.items()}
        text = body.strip()
    if not text:
        raise ValueError(
            f"Partner file {path.name} has no prompt after the front matter"
        )
    auxiliary = load_hermes_config().get("auxiliary") or {}
    return {
        "prompt": text,
        "provider": settings.get("provider") or str(auxiliary.get("provider") or ""),
        "model": settings.get("model") or str(auxiliary.get("model") or ""),
        # The public experience of the Text: published sections, tagged `wtd`.
        "tags": [str(tag) for tag in (parsed.get("tags") or ["wtd", "published"])],
    }


def _state_path(partner_id: str) -> Path:
    return STATE_DIR / f"partner-{partner_id}.json"


def _last_run_at(partner_id: str) -> str | None:
    path = _state_path(partner_id)
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("last_run_at") or None
    except (OSError, ValueError):
        return None


def _commit_line(commit: dict[str, Any]) -> str:
    parts = [f"[{commit.get('kind') or 'report'}]"]
    if commit.get("time_minutes") is not None:
        parts.append(f"{commit['time_minutes']} min.")
    if commit.get("done"):
        parts.append(f"Done: {commit['done']}")
    if commit.get("next_step"):
        parts.append(f"Next: {commit['next_step']}")
    if commit.get("happy_moment"):
        parts.append(f"Happy moment: {commit['happy_moment']}")
    return " ".join(parts)


def experience_query(item: dict[str, Any]) -> str:
    """What to look for in the Text: the goal and the member's latest Commit."""
    goal = item.get("goal") or {}
    commits = item.get("commits") or []
    latest = commits[-1] if commits else {}
    return " ".join(
        part
        for part in (
            str(goal.get("title") or ""),
            str(goal.get("description") or ""),
            str(latest.get("next_step") or ""),
            str(latest.get("done") or ""),
        )
        if part
    )


def bank_recall(query: str, tags: tuple[str, ...]) -> list[str]:
    """Read-only recall from the Hindsight bank, restricted to the given tags."""
    config = Path.home() / ".hermes" / "hindsight" / "config.json"
    with open_memory_reader(config, timeout=60.0) as reader:
        recall = reader.recall(
            query, max_tokens=1500, tags=tags, tags_match="all_strict"
        )
    return [memory.text for memory in recall.memories]


def build_prompt(
    partner_prompt: str, item: dict[str, Any], experience: list[str] | None = None
) -> str:
    """What the model sees for one member's Contract."""
    member = item.get("member") or {}
    goal = item.get("goal") or {}
    commits = item.get("commits") or []
    lines = [
        partner_prompt,
        "",
        "## Member",
        f"{member.get('display_name') or ''} (@{member.get('username') or ''})".strip(),
        "",
        "## Goal",
        f"{goal.get('title') or ''} (#{str(goal.get('goal_id') or '').removeprefix('#')})",
        str(goal.get("description") or ""),
        "",
        "## The member's Commits, oldest first",
        *(
            [f"- {_commit_line(commit)}" for commit in commits]
            or ["- (no Commits in this period)"]
        ),
        "",
        "## Our public experience (the Text)",
        *([f"- {text}" for text in experience or []] or ["- (nothing found)"]),
        "",
        TASK,
    ]
    return "\n".join(lines)


def _hermes_llm(partner: dict[str, Any]) -> Callable[[str], dict[str, Any]]:
    """Ask the configured model; the answer must match the Instruction schema."""
    if not partner["provider"] or not partner["model"]:
        raise RuntimeError(
            "No model for the drafting job: set provider and model in the partner file,"
            " or auxiliary.provider and auxiliary.model in the Hermes config"
        )
    endpoint = resolve_endpoint(
        load_hermes_config(), partner["provider"], partner["model"]
    )
    if endpoint is None:
        raise RuntimeError(f"Provider '{partner['provider']}' is not a custom provider")
    client = open_client(endpoint, timeout=120.0)

    def ask(prompt: str) -> dict[str, Any]:
        answer = complete(
            client, endpoint.model, prompt, log=_log, schema=INSTRUCTION_SCHEMA
        )
        instruction = json.loads(answer)
        if not isinstance(instruction, dict):
            # ValueError is the contract here: a wrong-shaped model answer stays a
            # ValueError, as the job's error handling and callers expect.
            raise ValueError("The model did not return a JSON object")  # noqa: TRY004
        return instruction

    return ask


def _log(message: str) -> None:
    print(message, file=sys.stderr)


def run(
    partner_id: str,
    *,
    dry_run: bool = False,
    llm: Callable[[str], dict[str, Any]] | None = None,
    recall: Callable[[str, tuple[str, ...]], list[str]] | None = None,
    now: str | None = None,
) -> int:
    """One run of the job; returns the number of drafts written."""
    load_env_file()
    partner = load_partner(partner_id)
    # The moment is fixed before reading, so a Commit made during the run is
    # picked up by the next one instead of being skipped.
    started_at = now or datetime.now(UTC).isoformat()
    since = _last_run_at(partner_id)

    payload = sgp.list_partner_subscriptions(partner_id, commits_since=since)
    if payload is None:
        raise RuntimeError("Shared Goals is unreachable or not configured")

    items = [item for item in payload.get("result") or [] if item.get("commits")]
    if not items:
        _save_last_run(partner_id, started_at)
        print(f"{partner_id}: nothing new since {since or 'the beginning'}")
        return 0

    ask = llm or _hermes_llm(partner)
    find_experience = recall or bank_recall
    tags = tuple(partner["tags"])
    written = 0
    for item in items:
        # A dead memory bank only costs the draft its reference Text: the
        # drafting loop keeps going without it.
        try:
            experience = find_experience(experience_query(item), tags)
        except Exception as exc:  # noqa: BLE001
            _log(
                f"{partner_id}: memory bank unavailable ({exc}); drafting without the Text"
            )
            experience = []
        instruction = ask(build_prompt(partner["prompt"], item, experience))
        title = str(instruction.get("title") or "").strip()
        body = str(instruction.get("body") or "").strip()
        if not title or not body:
            raise RuntimeError(
                f"The model returned no Instruction for Contract {item.get('contract_id')}"
            )
        if dry_run:
            print(
                f"{partner_id}: would draft for {item.get('contract_id')}: {title}\n{body}"
            )
        else:
            sgp.create_draft_instruction(str(item["contract_id"]), title, body)
            print(f"{partner_id}: draft created for {item.get('contract_id')}: {title}")
        written += 1

    if not dry_run:
        _save_last_run(partner_id, started_at)
    return written


def _save_last_run(partner_id: str, started_at: str) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    _state_path(partner_id).write_text(
        json.dumps({"last_run_at": started_at}), encoding="utf-8"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--partner", required=True, help="Partner id, for example agent-forge"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Ask the model and print the drafts, but save nothing",
    )
    args = parser.parse_args(argv)
    try:
        written = run(args.partner, dry_run=args.dry_run)
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"{args.partner}: {exc}", file=sys.stderr)
        return 1
    print(f"{args.partner}: {written} draft(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
