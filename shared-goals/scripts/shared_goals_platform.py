#!/usr/bin/env python3
"""Shared Shared-Goals platform helpers for status/update scripts."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urljoin
from urllib.request import Request, urlopen

from daily_compass_shared import (
    hunger_days,
    load_env_file,
    make_line_context,
    split_steps,
)
from daily_compass_shared import (
    render_shared_goals_section as shared_render_shared_goals_section,
)

DEFAULT_DIMENSIONS = ["faith", "will", "feeling", "mind"]
DIMENSION_HASHTAGS = {
    "faith": "#faith",
    "mind": "#mind",
    "will": "#will",
    "feeling": "#feel",
}


def _goal_dim_tags(goal: dict[str, Any], fallback_dimension: str) -> list[str]:
    raw = goal.get("dimensions")
    if not isinstance(raw, list):
        raw = goal.get("related_dimensions")
    if not isinstance(raw, list):
        raw = [fallback_dimension]

    tags: list[str] = []
    seen: set[str] = set()
    for item in raw:
        dim = str(item).strip().lower()
        tag = DIMENSION_HASHTAGS.get(dim)
        if not tag or tag in seen:
            continue
        seen.add(tag)
        tags.append(tag)
    if not tags:
        fb = DIMENSION_HASHTAGS.get(str(fallback_dimension).strip().lower())
        if fb:
            tags.append(fb)
    return tags


def fetch_platform_shared_goals() -> dict[str, Any] | None:
    """Return the Compass payload, or None when the platform is unconfigured or unreachable."""
    load_env_file()
    base_url = os.environ.get("SHARED_GOALS_API_BASE_URL", "").strip()
    agent_key_id = os.environ.get("SHARED_GOALS_AGENT_KEY_ID", "").strip()
    if not base_url or not agent_key_id:
        return None

    url = urljoin(base_url.rstrip("/") + "/", "api/v1/compass/shared-goals")
    request = Request(url, headers={"X-Agent-Key-Id": agent_key_id})
    try:
        with urlopen(request, timeout=10) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (OSError, URLError, ValueError):
        return None

    if not isinstance(payload, dict) or not isinstance(payload.get("dimensions"), list):
        return None
    return payload


def fetch_active_contracts() -> dict[str, dict[str, Any]]:
    load_env_file()
    base_url = os.environ.get("SHARED_GOALS_API_BASE_URL", "").strip()
    agent_key_id = os.environ.get("SHARED_GOALS_AGENT_KEY_ID", "").strip()
    if not base_url or not agent_key_id:
        return {}

    url = urljoin(base_url.rstrip("/") + "/", "api/v1/contracts")
    request = Request(url, headers={"X-Agent-Key-Id": agent_key_id})
    try:
        with urlopen(request, timeout=10) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (OSError, URLError, ValueError):
        return {}

    contracts = payload.get("contracts") if isinstance(payload, dict) else None
    if not isinstance(contracts, list):
        return {}
    out: dict[str, dict[str, Any]] = {}
    for item in contracts:
        if not isinstance(item, dict):
            continue
        goal_id = str(item.get("goal_id", "")).strip()
        if goal_id:
            out[goal_id] = item
    return out


def create_commit(
    contract_id: str,
    *,
    done: str | None,
    next_step: str | None,
    time_minutes: int | None,
    happy_moment: str | None,
    source_ref: str,
    kind: str = "report",
) -> dict[str, Any]:
    load_env_file()
    base_url = os.environ.get("SHARED_GOALS_API_BASE_URL", "").strip()
    agent_key_id = os.environ.get("SHARED_GOALS_AGENT_KEY_ID", "").strip()
    if not base_url or not agent_key_id:
        raise RuntimeError("Shared Goals API env vars are missing.")

    url = urljoin(base_url.rstrip("/") + "/", f"api/v1/contracts/{contract_id}/commits")
    body = json.dumps(
        {
            "time_minutes": time_minutes,
            "done": done,
            "next_step": next_step,
            "happy_moment": happy_moment,
            "is_public": False,
            "source_ref": source_ref,
            "kind": kind,
            "user_approved": True,
        }
    ).encode("utf-8")
    request = Request(
        url,
        data=body,
        headers={
            "X-Agent-Key-Id": agent_key_id,
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=15) as response:
            return json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Commit API failed: {exc.code} {detail}") from exc
    except (OSError, URLError, ValueError) as exc:
        raise RuntimeError(f"Commit API failed: {exc}") from exc


# Public texts (manifests) — the member profile's `public_repo` field.
#
# Same conventions as the readers above: env + Hermes `.env` fallback, the
# `X-Agent-Key-Id` header on every call, None when unconfigured. Writes differ
# from reads: a write that silently fails would leave the user believing their
# text is published (or removed), so a rejected request raises instead.


def _agent_request(
    path: str,
    *,
    method: str = "GET",
    body: dict[str, Any] | None = None,
    timeout: int = 10,
) -> tuple[Request, int] | None:
    """Build an authenticated request, or None when the platform is unconfigured."""
    load_env_file()
    base_url = os.environ.get("SHARED_GOALS_API_BASE_URL", "").strip()
    agent_key_id = os.environ.get("SHARED_GOALS_AGENT_KEY_ID", "").strip()
    if not base_url or not agent_key_id:
        return None

    headers = {"X-Agent-Key-Id": agent_key_id}
    data = None
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    return Request(urljoin(base_url.rstrip("/") + "/", path), data=data, headers=headers, method=method), timeout


def _request_json(request: Request, timeout: int) -> dict[str, Any] | None:
    """GET a read-only endpoint.

    Auth/permission failures (`HTTPError`) are re-raised as `RuntimeError`
    carrying the status and the instance detail: a 401 means "your key is dead",
    which the caller must be able to say — swallowing it would report "no data"
    on a machine whose credential is broken. Transport failures (unreachable
    host, unparseable body) stay fail-soft and read as None.
    """
    try:
        with urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Platform API failed: {exc.code} {detail}") from exc
    except (OSError, URLError, ValueError):
        return None
    return payload if isinstance(payload, dict) else None


def _request_json_write(request: Request, timeout: int) -> dict[str, Any] | None:
    """PATCH the member profile: a rejected request raises, it is not swallowed.

    An `HTTPError` is re-raised as `RuntimeError` carrying the status code and
    the instance's error detail — the detail text is the instance's own message
    about the submitted value, which is what the caller must show the user.
    """
    try:
        with urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Profile API failed: {exc.code} {detail}") from exc
    except (OSError, URLError, ValueError) as exc:
        raise RuntimeError(f"Profile API failed: {exc}") from exc


def get_profile() -> dict[str, Any] | None:
    """Return the calling member's profile, or None when unconfigured/unreachable."""
    built = _agent_request("api/v1/me")
    if built is None:
        return None
    request, timeout = built
    return _request_json(request, timeout)


def set_public_repo(public_repo: str | None) -> dict[str, Any] | None:
    """Set (or clear, with None) the member's public text repo; return the profile.

    Returns None when the platform is unconfigured. Raises RuntimeError when the
    instance rejects the write, because the caller cannot tell "cleared" from
    "nothing happened" otherwise.
    """
    built = _agent_request("api/v1/me", method="PATCH", body={"public_repo": public_repo})
    if built is None:
        return None
    request, timeout = built
    return _request_json_write(request, timeout)


def list_public_texts() -> dict[str, Any] | None:
    """Return the public texts payload (`{"texts": [...]}`) or None."""
    built = _agent_request("api/v1/texts")
    if built is None:
        return None
    request, timeout = built
    return _request_json(request, timeout)


def _extract_markdown_section(text: str, heading: str) -> str:
    """The body of the section named `heading`, as a level-1 or a level-2
    heading (the level-2 form is what an earlier writer left in a note). The
    body ends at the next heading of the same level: one level below it the
    section's own sub-sections sit."""
    pattern = re.compile(rf"^(#{{1,2}})\s+{re.escape(heading)}\s*$", re.MULTILINE)
    match = pattern.search(text)
    if not match:
        return ""
    tail = text[match.end() :]
    same_level = re.compile(rf"^{match.group(1)}(?!#)\s+", re.MULTILINE)
    next_heading = same_level.search(tail)
    return tail[: next_heading.start()] if next_heading else tail


def _strip_goal_tag_suffix(task: str, goal_tag: str) -> str:
    text = str(task or "").strip()
    suffix = f" {goal_tag}"
    if goal_tag and text.endswith(suffix):
        return text[: -len(suffix)].rstrip()
    return text


def _flush_goal(current: dict[str, Any] | None, out: list[dict[str, Any]]) -> None:
    """Append a goal block iff it owns at least one task line.

    Keeps completed goals and planning-only goals (incomplete only); drops empty
    goals, which carry no user-visible content.
    """
    if current and (current["completed"] or current["incomplete"]):
        out.append(current)


def parse_completed_goals_from_compass_text(text: str) -> list[dict[str, Any]]:
    section = _extract_markdown_section(text, "Shared Goals")
    if not section:
        return []

    goal_pattern = re.compile(r"^-\s+(?P<title>.+?)\s+(?P<tag>#[A-Za-z0-9_.-]+)\s+hunger:(?P<hunger>\S+)\s*$")
    # A task is ANY non-empty content line under a goal headline — dash bullet,
    # checkbox, tab indent or bare text. Nothing a user types under a goal may
    # be invisible to the parser (an invisible line would be silently wiped by
    # regeneration). The bullet/checkbox decoration is stripped; the checkbox
    # only marks completion. A `*` bullet is not a recognized marker: it is
    # still seen, just as bare text (`* line`), because the parser accepts
    # unprefixed lines too.
    bullet_pattern = re.compile(r"^-\s+(?:\[(?P<mark>[ xX])\]\s+)?(?P<task>.+?)\s*$")

    out: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for raw in section.splitlines():
        line = raw.rstrip()
        if line.startswith("#"):
            # Any heading (dimension headings inside the section) ends the
            # current goal block: stray dash lines after it (e.g. the rendered
            # "- No goals in this dimension.") must not attach to the goal above.
            _flush_goal(current, out)
            current = None
            continue
        goal_match = goal_pattern.match(line)
        if goal_match:
            # Keep any goal that owns at least one task line, including
            # planning-only goals (no completed items).
            _flush_goal(current, out)
            goal_tag = goal_match.group("tag")
            current = {
                "goal_tag": goal_tag,
                "goal_id": goal_tag.removeprefix("#"),
                # Goal headlines are rendered bold (`- **Title #tag hunger:2d**`);
                # strip the markdown asterisks so prompts show a clean title.
                "goal_title": goal_match.group("title").strip().strip("*").strip(),
                "completed": [],
                "incomplete": [],
            }
            continue

        stripped = line.strip()
        if current is not None and stripped:
            bullet_match = bullet_pattern.match(stripped)
            if bullet_match:
                task_text = bullet_match.group("task")
                mark = bullet_match.group("mark")
            else:
                task_text = stripped
                mark = None
            task = _strip_goal_tag_suffix(task_text, current["goal_tag"])
            if not task:
                continue
            if (mark or "").lower() == "x":
                current["completed"].append(task)
            else:
                current["incomplete"].append(task)

    _flush_goal(current, out)
    return out


def detect_user_added_steps(goals: list[dict[str, Any]], payload: dict[str, Any]) -> dict[str, list[str]]:
    """Map goal_id -> task lines in the file that are not platform next steps.

    Both sides are normalized the same way (strip + goal-tag-suffix strip), so
    an appended `#sg-...` tag or line order does not create false positives.
    """
    platform_steps: dict[str, set[str]] = {}
    dims = payload.get("dimensions") if isinstance(payload, dict) else None
    if isinstance(dims, list):
        for block in dims:
            if not isinstance(block, dict):
                continue
            block_goals = block.get("goals")
            if not isinstance(block_goals, list):
                continue
            for goal in block_goals:
                if not isinstance(goal, dict):
                    continue
                goal_tag = str(goal.get("goal_tag", "")).strip()
                if not goal_tag:
                    gid = str(goal.get("goal_id", "")).strip().removeprefix("#")
                    if gid:
                        goal_tag = f"#{gid}"
                goal_id = goal_tag.removeprefix("#")
                if not goal_id:
                    continue
                steps = platform_steps.setdefault(goal_id, set())
                for step in split_steps(str(goal.get("next_step_text", ""))):
                    steps.add(_strip_goal_tag_suffix(step, goal_tag))
                # Instruction and draft lines come from the platform as well;
                # they are not steps the user added by hand.
                for item in _shown_instructions(goal):
                    line = instruction_step_text(item)
                    steps.add(_strip_goal_tag_suffix(line, goal_tag))

    out: dict[str, list[str]] = {}
    for goal in goals:
        if not isinstance(goal, dict):
            continue
        goal_id = str(goal.get("goal_id", "")).strip()
        if not goal_id:
            continue
        goal_tag = str(goal.get("goal_tag", "")).strip()
        known = platform_steps.get(goal_id, set())
        lines: list[str] = []
        for item in list(goal.get("completed", [])) + list(goal.get("incomplete", [])):
            text = _strip_goal_tag_suffix(str(item), goal_tag)
            if not text:
                continue
            # A goal absent from the payload cannot be classified against
            # platform steps, so it yields no user-added lines.
            if goal_id not in platform_steps or text in known or text in lines:
                continue
            lines.append(text)
        if lines:
            out[goal_id] = lines
    return out


def move_lines_to_quick_tasks(text: str, lines: list[str]) -> str:
    """Append `lines` as `- [ ] ` items under `# Quick Tasks` (created if absent).

    Returns `text` unchanged when `lines` is empty.
    """
    if not lines:
        return text

    headings = _iter_heading_positions(text)
    quick_index = next(
        (i for i, (_, title, _) in enumerate(headings) if title == QUICK_TASKS_HEADING), None
    )
    if quick_index is not None:
        start, _, level = headings[quick_index]
        # The section ends at the next heading of its own level or higher.
        end = next(
            (offset for offset, _, other in headings[quick_index + 1 :] if other <= level),
            len(text),
        )
        section = text[start:end]
        additions = "\n".join(f"- [ ] {str(line).strip()}" for line in lines if str(line).strip())
        stripped = section.rstrip("\n")
        if stripped.strip():
            rebuilt = f"{stripped}\n{additions}\n"
        else:
            rebuilt = f"{stripped}\n\n{additions}\n"
        if end < len(text):
            rebuilt += "\n"
        return text[:start] + rebuilt + text[end:]

    additions = "\n".join(f"- [ ] {str(line).strip()}" for line in lines if str(line).strip())
    block = f"\n# {QUICK_TASKS_HEADING}\n\n{additions}\n"
    return (text.rstrip("\n") + "\n" if text.strip() else "") + block


def commit_source_ref(goal_id: str, completed: list[str], incomplete: list[str]) -> str:
    digest = hashlib.sha256(
        json.dumps(
            {"goal_id": goal_id, "completed": completed, "incomplete": incomplete},
            ensure_ascii=False,
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()[:16]
    return f"compass-update:{goal_id}:{digest}"


# Instructions — the partner connector's guidance for one Contract.
#
# The instance keeps an Instruction as draft or published and reads what the
# member did with it from Commits that carry `source_ref = instruction:<id>`:
# a planning Commit accepts it, a report Commit completes it. In Compass.md a
# published Instruction is an ordinary step line under the member's goal, so
# the standard routine handles it: kept in the plan means accepted, ticked
# done means completed. The partner owner's drafts are lines under the owner's
# own goal for the same shared goal and are published from the same routine.


def _one_line(text: object) -> str:
    return " ".join(str(text or "").split())


def instruction_step_text(instruction: dict[str, Any]) -> str:
    return (
        f"Instruction from {_one_line(instruction.get('partner_id'))} "
        f"— {_one_line(instruction.get('title'))}: {_one_line(instruction.get('body'))}"
    )


def requested_instruction_line(draft: dict[str, Any]) -> str:
    """One Compass.md line for one requested draft, every part on a single line.

    Shape: `- Draft Instruction — <goal_title> (#<goal_id>, <member username>):
    <title>: <body>`. The `#` is added here, so the line stays a plain bullet
    (never a heading) even when a goal id happens to start with `#`.
    """
    goal_id = str(draft.get("goal_id", "")).strip().removeprefix("#")
    goal_ref = f"#{goal_id}" if goal_id else ""
    member = draft.get("member") if isinstance(draft.get("member"), dict) else {}
    username = _one_line(member.get("username"))
    paren = ", ".join(part for part in [goal_ref, username] if part)
    goal_part = f"{_one_line(draft.get('goal_title'))}" + (f" ({paren})" if paren else "")
    return (
        f"- Draft Instruction — {goal_part}: "
        f"{_one_line(draft.get('title'))}: {_one_line(draft.get('body'))}"
    )


def instruction_source_ref(instruction: dict[str, Any]) -> str:
    return f"instruction:{instruction.get('instruction_id')}"


def _shown_instructions(goal: dict[str, Any]) -> list[dict[str, Any]]:
    """The member's published Instructions that are still open (not completed)."""
    return [
        item
        for item in (goal.get("instructions") if isinstance(goal, dict) else None) or []
        if isinstance(item, dict) and item.get("status") in ("proposed", "accepted")
    ]


def owner_drafts(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """The partner owner's drafts from the compass feed: the top-level `drafts`
    list, one item per draft, or an empty list when the feed carries none."""
    items = payload.get("drafts") if isinstance(payload, dict) else None
    if not isinstance(items, list):
        return []
    return [item for item in items if isinstance(item, dict)]


def _payload_goal(payload: dict[str, Any], goal_id: str) -> dict[str, Any] | None:
    """The compass payload item of one goal, or None when the feed lacks it."""
    dims = payload.get("dimensions") if isinstance(payload, dict) else None
    if not isinstance(dims, list):
        return None
    for block in dims:
        for goal in (block.get("goals") if isinstance(block, dict) else None) or []:
            if isinstance(goal, dict) and str(goal.get("goal_id", "")).strip() == goal_id:
                return goal
    return None


def accept_instruction(contract_id: str, instruction: dict[str, Any]) -> dict[str, Any]:
    """Accept a published Instruction: a planning Commit that refers to it."""
    return create_commit(
        contract_id,
        done=None,
        next_step=_one_line(instruction.get("body")),
        time_minutes=None,
        happy_moment=None,
        source_ref=instruction_source_ref(instruction),
        kind="planning",
    )


def publish_instruction(instruction_id: str) -> dict[str, Any] | None:
    """Publish a draft Instruction; a rejected request raises, as every write."""
    built = _agent_request(
        f"api/v1/instructions/{instruction_id}",
        method="PATCH",
        body={"status": "published", "user_approved": True},
    )
    if built is None:
        return None
    request, timeout = built
    return _request_json_write(request, timeout)


def list_partner_subscriptions(
    partner_id: str, commits_since: str | None = None
) -> dict[str, Any] | None:
    """For a partner's owner: subscribed Contracts with member, goal and Commits.

    `commits_since` (an ISO time) keeps only Commits made after that moment.
    """
    path = f"api/v1/partners/{partner_id}/subscriptions"
    if commits_since:
        path += "?commits_since=" + quote(commits_since, safe="")
    built = _agent_request(path)
    if built is None:
        return None
    request, timeout = built
    return _request_json(request, timeout)


def create_draft_instruction(
    contract_id: str, title: str, body: str
) -> dict[str, Any] | None:
    """Draft an Instruction for a Contract subscribed to a partner the caller owns."""
    built = _agent_request(
        f"api/v1/contracts/{contract_id}/instructions",
        method="POST",
        body={"title": title, "body": body, "user_approved": True},
    )
    if built is None:
        return None
    request, timeout = built
    return _request_json_write(request, timeout)


def create_contract(
    goal_id: str,
    *,
    dimension: str,
    cadence: str,
    time_minutes: int | None,
) -> dict[str, Any]:
    """Join a goal with one Contract; a rejected request raises, as every write.

    Returns the instance's response; `RuntimeError` carries the status code and
    the instance's own error detail, which is what the caller must show.
    """
    built = _agent_request(
        f"api/v1/goals/{quote(str(goal_id).strip(), safe='')}/contracts",
        method="POST",
        body={
            "cadence": cadence,
            "time_minutes": time_minutes,
            "dimension": dimension,
            "user_approved": True,
        },
    )
    if built is None:
        raise RuntimeError("Shared Goals API env vars are missing.")
    request, timeout = built
    try:
        with urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Join API failed: {exc.code} {detail}") from exc
    except (OSError, URLError, ValueError) as exc:
        raise RuntimeError(f"Join API failed: {exc}") from exc


def build_platform_lines(payload: dict[str, Any], *, append_goal_tag: bool = False) -> list[dict[str, str]]:
    dims = payload.get("dimensions") if isinstance(payload, dict) else None
    if not isinstance(dims, list):
        return []

    by_name: dict[str, dict[str, Any]] = {}
    for block in dims:
        if not isinstance(block, dict):
            continue
        name = str(block.get("dimension", "")).strip().lower()
        if name:
            by_name[name] = block

    order_raw = payload.get("dimension_order") if isinstance(payload, dict) else None
    order: list[str] = []
    if isinstance(order_raw, list):
        for item in order_raw:
            name = str(item).strip().lower()
            if name and name not in order:
                order.append(name)
    for item in DEFAULT_DIMENSIONS:
        if item in by_name and item not in order:
            order.append(item)
    for item in by_name:
        if item not in order:
            order.append(item)

    out: list[dict[str, str]] = []
    for dim in order:
        block = by_name.get(dim)
        if not isinstance(block, dict):
            continue
        goals = block.get("goals")
        if not isinstance(goals, list):
            continue
        hunger = hunger_days(block.get("last_fed_at"))

        for goal in goals:
            if not isinstance(goal, dict):
                continue
            goal_title = str(goal.get("goal_title", "")).strip()
            goal_tag = str(goal.get("goal_tag", "")).strip()
            if not goal_tag:
                gid = str(goal.get("goal_id", "")).strip().removeprefix("#")
                if gid:
                    goal_tag = f"#{gid}"
            dim_tags = " ".join(_goal_dim_tags(goal, dim))
            title = " ".join(part for part in [goal_title, goal_tag, dim_tags, f"hunger:{hunger}d"] if part).strip()
            if not title:
                continue

            steps = []
            for step in split_steps(str(goal.get("next_step_text", ""))):
                if append_goal_tag and goal_tag and goal_tag not in step:
                    step = f"{step} {goal_tag}".strip()
                steps.append(step)
            body = "\n".join([*steps, *_instruction_step_lines(goal)])
            out.append(make_line_context(title=title, body=body, signal=""))

    # After the goal lines: one line per draft the partner owner is being asked
    # to publish.
    for draft in owner_drafts(payload):
        out.append(
            make_line_context(
                title=f"Requested instruction — {_one_line(draft.get('goal_title'))} ({_member_username(draft)})",
                body=f"{_one_line(draft.get('title'))}: {_one_line(draft.get('body'))}",
                signal="",
            )
        )
    return out


def _member_username(draft: dict[str, Any]) -> str:
    member = draft.get("member") if isinstance(draft.get("member"), dict) else {}
    return _one_line(member.get("username"))


def _instruction_step_lines(goal: dict[str, Any]) -> list[str]:
    """Steps of a goal that are not part of its next step: the member's open
    Instructions. The partner owner's drafts are not steps of this goal — they
    live in their own `## Requested instructions` section."""
    return [instruction_step_text(item) for item in _shown_instructions(goal)]


def render_shared_goals_section(payload: dict[str, Any]) -> str:
    return shared_render_shared_goals_section(
        payload, DEFAULT_DIMENSIONS, extra_steps=_instruction_step_lines, base_level=1
    )


def _apply_move_list(ui: Any, path: Path, text: str, move_list: list[str]) -> None:
    """Persist declined/leftover lines under # Quick Tasks (no data loss)."""
    if not move_list:
        return
    updated = move_lines_to_quick_tasks(text, move_list)
    if updated == text:
        ui.note(f"'# {QUICK_TASKS_HEADING}' already holds: " + "; ".join(move_list))
        return
    try:
        path.write_text(updated, encoding="utf-8")
    except OSError:
        ui.note(f"Could not write moved lines to {path}.")
        return
    ui.note(f"Moved to '# {QUICK_TASKS_HEADING}': " + "; ".join(move_list))


def _sync_planning_only_goal(
    ui: Any,
    *,
    goal: dict[str, Any],
    contract: dict[str, Any],
    user_lines: list[str],
    move_list: list[str],
) -> int:
    """Offer user-added lines of a planning-only goal as a planning commit.

    Returns the number of created commits; declined lines go to `move_list`.
    """
    goal_id = str(goal["goal_id"])
    title = str(goal["goal_title"])
    # Show what is being offered before asking: a question about invisible
    # lines cannot be answered responsibly.
    ui.note(f"New candidate line(s) for '{title}':")
    for line in user_lines:
        ui.note(f"  - {line}")
    prompt = f"Add {len(user_lines)} line(s) to '{title}' next steps?"
    if not ui.yes_no(prompt, default=True):
        # Lines are already in move_list (pre-seeded): declined means they move
        # to # Quick Tasks — do NOT extend again (would duplicate them).
        ui.note(f"Declined: moved {len(user_lines)} line(s) from '{title}' to '# {QUICK_TASKS_HEADING}'.")
        return 0

    incomplete = list(goal["incomplete"]) + [line for line in user_lines if line not in goal["incomplete"]]
    # Planning costs about a minute of real attention, so the blank answer is 1
    # (not "skip"): the act is recorded even when the user just hits Enter.
    minutes = ui.optional_minutes(title, default=1)
    create_commit(
        str(contract.get("contract_id", "")).strip(),
        done=None,
        kind="planning",
        next_step="\n".join(incomplete) or None,
        time_minutes=minutes,
        happy_moment=None,
        source_ref=commit_source_ref(goal_id, [], incomplete),
    )
    # Accepted: the lines now live on the platform as next steps — remove them
    # from the pending move list so they do not also land in ## Quick Tasks.
    for line in user_lines:
        if line in move_list:
            move_list.remove(line)
    ui.note(f"Planning commit for '{title}' with {len(incomplete)} next step(s).")
    return 1


def sync_compass_tasks(path: Path, payload: dict[str, Any], ui: Any) -> int:
    """Drive the completed-task / planning commit flow over a Compass file.

    Single implementation shared by the callers of the sync core: all prompting
    and display goes through `ui`, so each caller keeps its own look while this
    core keeps one behavior. Goals without completed items are offered as
    planning commits from their user-added lines; lines that are declined (or
    cannot be asked, outside a terminal) move to `# Quick Tasks`. After the
    goals, each draft the partner owner received is offered for publication.

    Returns the number of created commits (draft publications are not Commits).
    """
    if not path.exists():
        return 0

    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return 0

    goals = parse_completed_goals_from_compass_text(text)
    drafts = owner_drafts(payload)

    # The owner's draft questions are independent of the file: even with no
    # goal to drive the commit flow from, they are asked on a terminal.
    if not goals:
        if drafts and sys.stdin.isatty():
            _offer_drafts(ui, payload)
        return 0

    user_added = detect_user_added_steps(goals, payload)
    # Lines of planning-only goals are pending moves: they go to # Quick Tasks
    # unless the planning offer accepts them (then they are removed below).
    move_list = [
        line for goal in goals if not goal["completed"] for line in user_added.get(str(goal["goal_id"]), [])
    ]

    # Mirror the existing non-interactive guard: no prompts at all; lines that
    # could only be planned move to # Quick Tasks instead.
    if not sys.stdin.isatty():
        _apply_move_list(ui, path, text, move_list)
        return 0

    contracts = fetch_active_contracts()
    created = 0
    for goal in goals:
        goal_id = str(goal["goal_id"])
        contract = contracts.get(goal_id)
        if not contract:
            message = f"Skipping {goal['goal_title']}: no active contract for {goal['goal_tag']}"
            ui.note(message)
            continue

        if not goal["completed"]:
            # Planning-only goal: nothing was completed, so the only things
            # to offer are kept Instructions and a next_step-only planning
            # commit for user-added lines.
            lines = user_added.get(goal_id, [])
            created += _accept_kept_instructions(ui, payload, goal, contract)
            if lines:
                created += _sync_planning_only_goal(
                    ui,
                    goal=goal,
                    contract=contract,
                    user_lines=lines,
                    move_list=move_list,
                )
            continue

        ui.show_completed(str(goal["goal_title"]), str(goal["goal_tag"]), list(goal["completed"]), list(goal["incomplete"]))

        if not ui.yes_no("Create commit for this goal?"):
            # A declined completed-commit offer still leaves the goal's
            # user-added lines on the table: move them out of the goal block.
            move_list.extend(user_added.get(goal_id, []))
            continue

        minutes = ui.optional_minutes(goal["goal_title"], default=None)
        happy_moment = ui.happy_moment(goal["goal_title"])
        done = "\n".join(goal["completed"]).strip()
        next_step = "\n".join(goal["incomplete"]).strip() or None
        done, next_step = ui.commit_field_preview(goal["goal_title"], done=done, next_step=next_step)

        # A ticked Instruction is completed by this report Commit: the Commit
        # refers to the first such Instruction instead of the compass digest.
        source_ref = commit_source_ref(goal_id, goal["completed"], goal["incomplete"])
        for line, instruction in _open_instruction_lines(payload, goal).items():
            if line in goal["completed"]:
                source_ref = instruction_source_ref(instruction)
                break

        create_commit(
            str(contract.get("contract_id", "")).strip(),
            done=done,
            kind="report",
            next_step=next_step,
            time_minutes=minutes,
            happy_moment=happy_moment,
            source_ref=source_ref,
        )
        created += 1
        created += _accept_kept_instructions(ui, payload, goal, contract)

    # After every goal has been processed: one publish question per draft the
    # partner owner received.
    _offer_drafts(ui, payload)

    _apply_move_list(ui, path, text, move_list)

    return created


def _open_instruction_lines(
    payload: dict[str, Any], goal: dict[str, Any]
) -> dict[str, dict[str, Any]]:
    """Step text (as the parser sees it, goal tag stripped) -> Instruction, for
    the goal's open Instructions."""
    item = _payload_goal(payload, str(goal["goal_id"]))
    if not item:
        return {}
    goal_tag = str(item.get("goal_tag", "")).strip()
    out: dict[str, dict[str, Any]] = {}
    for instruction in _shown_instructions(item):
        line = _strip_goal_tag_suffix(instruction_step_text(instruction), goal_tag)
        out[line] = instruction
    return out


def _accept_kept_instructions(
    ui: Any,
    payload: dict[str, Any],
    goal: dict[str, Any],
    contract: dict[str, Any],
) -> int:
    """Offer to accept the goal's Instructions the member kept in the plan.

    An Instruction is accepted by a planning Commit that refers to it. Only
    Instructions still `proposed` are offered; one question covers all of them.
    """
    kept = [
        instruction
        for line, instruction in _open_instruction_lines(payload, goal).items()
        if line in goal["incomplete"] and instruction.get("status") == "proposed"
    ]
    if not kept:
        return 0
    partners = ", ".join(sorted({str(i.get("partner_id")) for i in kept}))
    if not ui.yes_no(f"Accept {len(kept)} Instruction(s) from {partners}?"):
        return 0
    created = 0
    for instruction in kept:
        accept_instruction(str(contract.get("contract_id", "")).strip(), instruction)
        created += 1
    return created


def _offer_drafts(ui: Any, payload: dict[str, Any]) -> None:
    """The partner owner's drafts from the feed: publish each only on yes.

    Asked once per draft, after every goal has been processed; the questions do
    not depend on a goal being present in the file or on a Contract, because a
    draft is a request to the partner owner, not a step of the owner's goal.
    Each full draft line is shown before its question — content first.
    """
    for draft in owner_drafts(payload):
        ui.note("\n".join(requested_instruction_lines(draft)))
        title = _one_line(draft.get("title"))
        if ui.yes_no(f"Publish draft Instruction '{title}' to the member?"):
            publish_instruction(str(draft.get("instruction_id", "")).strip())


# In this order, and always next to each other.
GENERATED_COMPASS_HEADINGS = ("Shared Goals", "Shared Goals requests")
SHARED_GOALS_HEADING = "Shared Goals"
REQUESTS_HEADING = "Shared Goals requests"
# Titles the earlier writer owned as level-2 headings. `Shared Goals` is
# replaced where it sits (as the level-1 section now); `Requested
# instructions` has no section of its own any more and is dropped.
LEGACY_GENERATED_TITLES = ("Shared Goals", "Requested instructions")
QUICK_TASKS_HEADING = "Quick Tasks"

_HEADING_RE = re.compile(r"^(#{1,2})(?!#)\s+(.*?)\s*$", re.MULTILINE)
_TOP_LEVEL_RE = re.compile(r"^#(?!#)\s+", re.MULTILINE)


def _iter_heading_positions(text: str) -> list[tuple[int, str, int]]:
    """Return (offset, title, level) for every level-1 and level-2 heading, in
    document order."""
    out: list[tuple[int, str, int]] = []
    for match in _HEADING_RE.finditer(text):
        out.append((match.start(), match.group(2), len(match.group(1))))
    return out


# A dimension heading of the generated `# Shared Goals` section: `## Faith (2d)`.
_DIMENSION_HEADING_RE = re.compile(r"^[A-Za-z]+ \((?:\d+d|never)\)$")


def _owned_positions(text: str) -> list[tuple[int, str, int]]:
    """The boundaries of the note, in document order: where a section starts.

    Every level-1 heading is one (a whole section of the note, as the
    generated sections are). A level-2 heading is one when the earlier writer
    owned it (`## Shared Goals`, `## Requested instructions`), or when it is
    the user's own section written below a section of the earlier or the
    generated layout — before the next level-1 heading. A note with no
    level-1 heading at all keeps the old rule: every level-2 heading is a
    boundary, so the text above the first one stays above the generated
    sections.
    """
    headings = _iter_heading_positions(text)
    if not any(level == 1 or title in LEGACY_GENERATED_TITLES for _, title, level in headings):
        return headings
    # What a level-2 heading below: the earlier writer's section, the
    # generated one, or nothing (it belongs to a user section).
    below: str | None = None
    out: list[tuple[int, str, int]] = []
    below: str | None = None
    for index, (offset, title, level) in enumerate(headings):
        if level == 1:
            below = title if title in GENERATED_COMPASS_HEADINGS else None
            out.append((offset, title, level))
            continue
        if title in LEGACY_GENERATED_TITLES:
            below = "legacy"
            out.append((offset, title, level))
            continue
        if below == "legacy":
            out.append((offset, title, level))
        elif below == SHARED_GOALS_HEADING and not _DIMENSION_HEADING_RE.match(title):
            out.append((offset, title, level))
        elif below == REQUESTS_HEADING and not _starts_request_group(headings, index, text):
            out.append((offset, title, level))
    return out


def _starts_request_group(headings: list[tuple[int, str, int]], index: int, text: str) -> bool:
    """Whether the level-2 heading at `index` opens a group of the generated
    requests section: a member's `## <username>` heading is followed by a
    request item. A `##` heading of the user's own has other lines under it,
    and there the generated section ends."""
    start = headings[index][0]
    end = headings[index + 1][0] if index + 1 < len(headings) else len(text)
    body = text[start:end]
    body = body.split("\n", 1)[1] if "\n" in body else ""
    first = next((line for line in body.splitlines() if line.strip()), "")
    return first.startswith("- **")


def request_member_heading(draft: dict[str, Any]) -> str:
    """`## <username>`: the member's group inside the requests section."""
    member = draft.get("member") if isinstance(draft.get("member"), dict) else {}
    return f"## {_one_line(member.get("username")) or "unknown"}"


def requested_instruction_lines(draft: dict[str, Any]) -> list[str]:
    """The request as three plain lines, for the terminal: who asks and for
    which goal, the draft's title, its text — the Compass.md item without
    markdown marks."""
    goal_id = str(draft.get("goal_id", "")).strip().removeprefix("#")
    goal_ref = f" #{goal_id}" if goal_id else ""
    member = draft.get("member") if isinstance(draft.get("member"), dict) else {}
    who = _one_line(member.get("username")) or "unknown"
    return [
        f"{who} — {_one_line(draft.get("goal_title"))}{goal_ref}",
        f"  {_one_line(draft.get("title"))}",
        f"    {_one_line(draft.get("body"))}",
    ]


def requested_instruction_block(draft: dict[str, Any]) -> str:
    """One Compass.md item for one requested draft, shaped like a goal of the
    owner: the goal line in bold, the draft indented under it.

    Shape (three lines)::

        - **<goal_title> #<goal_id>**
          - **<title>**
            <body>

    No checkbox: the draft is the member's task, and it waits for the
    owner's decision.
    """
    goal_id = str(draft.get("goal_id", "")).strip().removeprefix("#")
    goal_ref = f" #{goal_id}" if goal_id else ""
    return (
        f"- **{_one_line(draft.get("goal_title"))}{goal_ref}**\n"
        f"  - **{_one_line(draft.get("title"))}**\n"
        f"    {_one_line(draft.get("body"))}"
    )


def _render_requests_section(payload: dict[str, Any]) -> str:
    """`# Shared Goals requests` — one `## <username>` group per member, in
    alphabetical order — or an empty string.

    Empty means "nothing to write": `update_compass_markdown` drops the whole
    section then (a heading with no drafts would only go stale).
    """
    groups: dict[str, list[str]] = {}
    for draft in owner_drafts(payload):
        groups.setdefault(request_member_heading(draft), []).append(requested_instruction_block(draft) + "\n")
    if not groups:
        return ""
    groups_text = [f"{heading}\n\n" + "\n".join(groups[heading]) for heading in sorted(groups)]
    return f"# {REQUESTS_HEADING}\n\n" + "\n".join(groups_text).rstrip("\n") + "\n"


def _render_generated_sections(payload: dict[str, Any]) -> dict[str, str]:
    sections = {"Shared Goals": render_shared_goals_section(payload)}
    requested = _render_requests_section(payload)
    if requested:
        sections["Shared Goals requests"] = requested
    return sections


def _block_text(text: str, start: int, end: int | None) -> str:
    block = text[start:] if end is None else text[start:end]
    if not block.endswith("\n"):
        block += "\n"
    return block


def update_compass_markdown(payload: dict[str, Any], path: Path) -> None:
    """Write generated Compass sections while preserving user-owned content.

    The generated headings are level-1 sections listed in
    `GENERATED_COMPASS_HEADINGS` (`# Shared Goals`, and `# Shared Goals
    requests` before it while drafts exist), so each part of the note is a
    top-level section next to the user's own ones (`# TODO`, say). Everything
    else (preamble before the first section, the user's sections with their
    bodies) is user-owned content — kept verbatim, in place.
    A generated heading missing from the file is written next to the generated
    section that is in the file; when there is none, at the top of the note —
    right after the preamble, before the first user section, never below user
    content.
    A generated heading whose content is empty (drafts all gone) is removed from
    the file — a generated section is never left stale.
    A file that does not exist yet is bootstrapped with an extra, empty
    `# Quick Tasks` section after the generated ones.
    """
    existing = ""
    existed = False
    if path.exists():
        try:
            existing = path.read_text(encoding="utf-8", errors="replace")
            existed = True
        except OSError:
            existing = ""

    generated = _render_generated_sections(payload)
    # Titles the writer owns (task list, exact strings). A heading is treated
    # as generated only when it equals one of these titles EXACTLY: a user
    # heading that merely starts with a generated one (`# Shared Goals
    # requests archive`) is never replaced or dropped.
    owned_titles = set(GENERATED_COMPASS_HEADINGS)
    # A generated heading whose new content is empty (drafts all gone) must
    # not stay in the file: its whole block is dropped as stale. The same
    # goes for the section the earlier writer owned under its old name.
    stale_titles = owned_titles - set(generated) | {"Requested instructions"}

    if not existed:
        markdown = "".join(generated[name] + "\n" for name in GENERATED_COMPASS_HEADINGS if name in generated)
        markdown += "\n# Quick Tasks\n"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(markdown, encoding="utf-8")
        return

    headings = _owned_positions(existing)
    preamble = existing[: headings[0][0]] if headings else existing

    remaining = dict(generated)
    # One slot per section boundary of the note: the text that stands there
    # after the write, or None when a stale generated section is dropped.
    placed: list[str | None] = []
    is_generated: list[bool] = []
    first_user_index = next(
        (i for i, (_, title, _) in enumerate(headings) if title not in owned_titles),
        len(headings),
    )
    generated_indices: list[int] = []
    headings_titles = {title for _, title, _ in headings}
    for index, (start, title, _level) in enumerate(headings):
        end = headings[index + 1][0] if index + 1 < len(headings) else len(existing)
        if title in remaining:
            # The generated block replaces the existing one, in place. A
            # heading that merely resembles a generated one (e.g. `# Shared
            # Goals Archive`) falls through to the user branch below.
            if generated_indices:
                # A second generated section in the file: the whole group is
                # written at the first one (below), in canonical order.
                placed.append(None)
                is_generated.append(False)
                generated_indices.append(index)
                continue
            placed.append(remaining.pop(title))
            is_generated.append(True)
            generated_indices.append(index)
            continue
        is_generated.append(False)
        if title in stale_titles:
            # A generated heading with nothing to write (no drafts left): drop
            # the whole block, so the section never goes stale. The same goes
            # for a section of the earlier writer under its old name.
            placed.append(None)
            if title in generated:
                generated_indices.append(index)
            continue
        placed.append(_block_text(existing, start, end))

    if remaining:
        # A generated heading is absent from the file: the missing sections
        # go next to the generated section that is there, on its side in
        # GENERATED_COMPASS_HEADINGS order; without any, at the top of the
        # note, right before the first user section.
        block = "".join(
            generated[name] + "\n" for name in GENERATED_COMPASS_HEADINGS if name in remaining
        ).rstrip("\n") + "\n"
        if generated_indices:
            first, last = generated_indices[0], generated_indices[-1]
            # Names of the sections written in place (a dropped duplicate
            # is not among them: it is written again with the missing ones).
            present_names = [title for title in generated if title not in remaining and title in headings_titles]
            after = all(
                GENERATED_COMPASS_HEADINGS.index(name)
                > max(GENERATED_COMPASS_HEADINGS.index(present) for present in present_names)
                for name in remaining
            )
            insert_at = last + 1 if after else first
        else:
            insert_at = min(first_user_index, len(placed))
        placed.insert(insert_at, block)
        is_generated.insert(insert_at, True)

    last_kept = max((i for i, block in enumerate(placed) if block is not None), default=-1)
    pieces: list[str] = []
    for index, block in enumerate(placed):
        if block is None:
            continue
        pieces.append(block)
        # A generated block ends with one newline; a blank line separates it
        # from the next section. A user block keeps its own bytes.
        if is_generated[index] and index < last_kept and not block.endswith("\n\n"):
            pieces.append("\n")

    if preamble and not preamble.endswith("\n"):
        preamble += "\n"
    if pieces and pieces[0].startswith("# ") and preamble and not preamble.endswith("\n\n"):
        preamble += "\n"
    markdown = preamble + "".join(pieces)
    if not markdown.endswith("\n"):
        markdown += "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(markdown, encoding="utf-8")
