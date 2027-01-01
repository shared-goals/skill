"""Shared Shared-Goals platform helpers for status/update scripts."""

from __future__ import annotations

import hashlib
import itertools
import json
import os
import re
import shutil
import sys
import textwrap
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urljoin, urlsplit
from urllib.request import Request, urlopen

OUTPUT_WIDTH = 78


def _width() -> int:
    """The width to wrap text to: the terminal's, within 40 to 78 columns."""
    width = shutil.get_terminal_size().columns if sys.stdout.isatty() else 0
    return max(40, min(width or OUTPUT_WIDTH, OUTPUT_WIDTH))


def indented_block(text: str | None, indent: str = "    ") -> str:
    """`text` in a block: every line starts with `indent`, long lines wrap;
    a missing or blank description reads `(no description)`."""
    lines = [line for line in str(text or "").splitlines() if line.strip()]
    if not lines:
        return indent + "(no description)"
    return "\n".join(
        textwrap.fill(
            line, width=_width(), initial_indent=indent, subsequent_indent=indent
        )
        for line in lines
    )


def bullet(text: str, indent: str = "  ") -> str:
    """One bullet; a long bullet wraps under its first word."""
    return textwrap.fill(
        f"• {text}",
        width=_width(),
        initial_indent=indent,
        subsequent_indent=indent + "  ",
    )


def bullets(items: list[str], indent: str = "  ") -> str:
    """A bullet list as one text; empty for no items."""
    return "\n".join(bullet(item, indent) for item in items)


def goal_bullet(goal: dict, joined: set[str]) -> str:
    """One goal as a bullet: id — title, marked `(joined)` and/or `(private)`."""
    goal_id = str(goal.get("goal_id", ""))
    marks = []
    if goal_id in joined:
        marks.append("joined")
    if goal.get("visibility") == "personal":
        marks.append("private")
    mark = f" ({', '.join(marks)})" if marks else ""
    return bullet(f"{goal_id} — {goal.get('title') or ''}{mark}")


def _count_label(count: int, one: str, many: str) -> str:
    return f"{count} {one if count == 1 else many}"


def goal_metric_lines(goal: dict) -> list[str]:
    """Metric lines of one goal in the landing's wording; empty when the
    instance does not send metric fields yet (older instance)."""
    if goal.get("happy_moments") is None and goal.get("joined_members") is None:
        return []
    happy = int(goal.get("happy_moments") or 0)
    members = int(goal.get("joined_members") or 0)
    lines = [
        _count_label(happy, "happy moment", "happy moments")
        + " · "
        + _count_label(members, "joined member", "joined members")
    ]
    partners = goal.get("partners") or []
    if partners:
        items = ", ".join(
            f"{p.get('partner_id') or ''} · "
            + _count_label(
                int(p.get("subscribers") or 0), "subscriber", "subscribers"
            )
            for p in partners
        )
        lines.append(f"Partners: {items}")
    return lines


def goal_entry(goal: dict, joined: set[str]) -> str:
    """One goal block: bullet headline, description and metric lines together."""
    blocks = [
        goal_bullet(goal, joined),
        indented_block(goal.get("description")),
    ]
    metrics = goal_metric_lines(goal)
    if metrics:
        blocks.append(indented_block("\n".join(metrics)))
    return "\n".join(blocks)


def entry_blocks(
    items: list[tuple[str, str | None]], indent: str = "    "
) -> str:
    """Headline + description items separated by one blank line, with no
    leading or trailing blank line."""
    return "\n\n".join(
        f"{headline}\n{indented_block(description, indent)}"
        for headline, description in items
    )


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
    return Request(
        urljoin(base_url.rstrip("/") + "/", path),
        data=data,
        headers=headers,
        method=method,
    ), timeout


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
    built = _agent_request(
        "api/v1/me", method="PATCH", body={"public_repo": public_repo}
    )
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


def _parse_compass_goal_blocks(text: str) -> list[dict[str, Any]]:
    """Every goal block of the `# Shared Goals` section, in document order,
    including goals with no tasks under them. Each item holds `goal_tag`,
    `goal_id`, `goal_title`, `completed` and `incomplete` (task texts in the
    order the person arranged them)."""
    section = _extract_markdown_section(text, SHARED_GOALS_HEADING)
    if not section:
        return []

    goal_pattern = re.compile(
        r"^-\s+(?P<title>.+?)\s+(?P<tag>#[A-Za-z0-9_.-]+)\s+hunger:(?P<hunger>\S+)\s*$"
    )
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
            # "No goals in this dimension.") must not attach to the goal above.
            if current is not None:
                out.append(current)
            current = None
            continue
        goal_match = goal_pattern.match(line)
        if goal_match:
            if current is not None:
                out.append(current)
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

    if current is not None:
        out.append(current)
    return out


def parse_completed_goals_from_compass_text(text: str) -> list[dict[str, Any]]:
    """Goal blocks that own at least one task — the input of the commit flow."""
    return [
        goal
        for goal in _parse_compass_goal_blocks(text)
        if goal["completed"] or goal["incomplete"]
    ]


def detect_user_added_steps(
    goals: list[dict[str, Any]], payload: dict[str, Any]
) -> dict[str, list[str]]:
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
        (i for i, (_, title, _) in enumerate(headings) if title == QUICK_TASKS_HEADING),
        None,
    )
    if quick_index is not None:
        start, _, level = headings[quick_index]
        # The section ends at the next heading of its own level or higher.
        end = next(
            (
                offset
                for offset, _, other in headings[quick_index + 1 :]
                if other <= level
            ),
            len(text),
        )
        section = text[start:end]
        additions = "\n".join(
            f"- [ ] {str(line).strip()}" for line in lines if str(line).strip()
        )
        stripped = section.rstrip("\n")
        if stripped.strip():
            rebuilt = f"{stripped}\n{additions}\n"
        else:
            rebuilt = f"{stripped}\n\n{additions}\n"
        if end < len(text):
            rebuilt += "\n"
        return text[:start] + rebuilt + text[end:]

    additions = "\n".join(
        f"- [ ] {str(line).strip()}" for line in lines if str(line).strip()
    )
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
            if (
                isinstance(goal, dict)
                and str(goal.get("goal_id", "")).strip() == goal_id
            ):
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


def fetch_public_goals() -> list[dict[str, Any]] | None:
    """The goals the member can see — public goals and the member's own
    private goals (`GET /api/v1/goals`), or None when the instance is not
    configured or cannot be reached."""
    built = _agent_request("api/v1/goals")
    if built is None:
        return None
    payload = _request_json(*built)
    goals = payload.get("goals") if isinstance(payload, dict) else None
    return goals if isinstance(goals, list) else []


def fetch_goal_partners(goal_id: str) -> list[dict[str, Any]]:
    """The partners of one goal: what a member is offered at a join. An
    instance without the partners of the goal reads as an empty list."""
    built = _agent_request(
        f"api/v1/goals/{quote(str(goal_id).strip(), safe='')}/partners"
    )
    if built is None:
        return []
    payload = _request_json(*built)
    partners = payload.get("partners") if isinstance(payload, dict) else None
    return partners if isinstance(partners, list) else []


def subscribe_contract(contract_id: str, partner_id: str) -> dict[str, Any] | None:
    """Link the member's Contract to a partner, on the person's yes."""
    built = _agent_request(
        f"api/v1/contracts/{quote(str(contract_id), safe='')}/subscription",
        method="POST",
        body={"partner_id": partner_id, "user_approved": True},
    )
    if built is None:
        return None
    return _request_json_write(*built)


def create_contract(
    goal_id: str,
    *,
    dimension: str,
    cadence: str,
    time_minutes: int | None,
) -> dict[str, Any]:
    """Join a goal with one Contract; a rejected request raises, as every write.

    Returns the instance's response; `RuntimeError` carries the status code and
    the instance's own error detail, which is what the caller must show. A
    goal is named by its id, with or without the `#` of its tag.
    """
    goal_id = str(goal_id).strip().removeprefix("#")
    built = _agent_request(
        f"api/v1/goals/{quote(goal_id, safe='')}/contracts",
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
        raise RuntimeError(_join_error(goal_id, exc.code, detail)) from exc
    except (OSError, URLError, ValueError) as exc:
        raise RuntimeError(f"Join API failed: {exc}") from exc


def _join_error(goal_id: str, code: int, detail: str) -> str:
    """The message a person can act on. The instance names a missing goal with
    its own code; that case says which goal is missing and where to check."""
    try:
        payload = json.loads(detail)
    except ValueError:
        payload = None
    error_code = (
        payload.get("detail", {}).get("code") if isinstance(payload, dict) else None
    )
    if error_code == "goal_not_found":
        host = urlsplit(os.environ.get("SHARED_GOALS_API_BASE_URL", "")).netloc
        return (
            f"Goal '{goal_id}' is not on {host}. Check the id in Compass.md: "
            "it is the word after #, without the #."
        )
    return f"Join API failed: {code} {detail}"


def build_platform_lines(
    payload: dict[str, Any], *, append_goal_tag: bool = False
) -> list[dict[str, str]]:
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
            title = " ".join(
                part
                for part in [goal_title, goal_tag, dim_tags, f"hunger:{hunger}d"]
                if part
            ).strip()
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
    live in their own `# Shared Goals requests` section."""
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
        ui.note(f"# {QUICK_TASKS_HEADING} already holds: " + "; ".join(move_list))
        return
    try:
        path.write_text(updated, encoding="utf-8")
    except OSError:
        ui.note(f"Could not write moved lines to {path}.")
        return
    ui.note(f"Moved to # {QUICK_TASKS_HEADING}: " + "; ".join(move_list))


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
    ui.block(f"New candidate line(s) for '{title}'", user_lines)
    prompt = f"Add {len(user_lines)} line(s) to '{title}' next steps?"
    if not ui.yes_no(prompt, default=True):
        # Lines are already in move_list (pre-seeded): declined means they move
        # to # Quick Tasks — do NOT extend again (would duplicate them).
        ui.note(
            f"Declined: moved {len(user_lines)} line(s) from '{title}' to # {QUICK_TASKS_HEADING}."
        )
        return 0

    incomplete = list(goal["incomplete"]) + [
        line for line in user_lines if line not in goal["incomplete"]
    ]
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
    # from the pending move list so they do not also land in # Quick Tasks.
    for line in user_lines:
        if line in move_list:
            move_list.remove(line)
    ui.note(f"Planning commit for '{title}' with {len(incomplete)} next step(s).")
    return 1


class FlowStopped(Exception):
    """The person answered no to a Commit. The flow ends here: nothing later
    is asked or sent, and Compass.md stays as the person left it, to be
    changed and run again."""


def _untick(path: Path, tasks: list[str]) -> None:
    """Clear the tick of the lines in Compass.md whose task is in `tasks`:
    their Commits exist, so the next run must not offer them again."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return
    lines = []
    for line in text.splitlines(keepends=True):
        if "[x]" in line and any(task in line for task in tasks):
            line = line.replace("[x]", "[ ]", 1)
        lines.append(line)
    updated = "".join(lines)
    if updated != text:
        path.write_text(updated, encoding="utf-8")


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
    except FileNotFoundError:
        return 0
    except OSError as error:
        ui.note(f"Could not read {path}: {error}. Nothing was offered as a Commit.")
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
        line
        for goal in goals
        if not goal["completed"]
        for line in user_added.get(str(goal["goal_id"]), [])
    ]

    # Mirror the existing non-interactive guard: no prompts at all; lines that
    # could only be planned move to # Quick Tasks instead.
    if not sys.stdin.isatty():
        _apply_move_list(ui, path, text, move_list)
        return 0

    contracts = fetch_active_contracts()
    created = 0
    committed_lines: list[str] = []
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

        # One table opens the flow: what is ticked and the next steps. The
        # person who wants other values changes the note and runs `sg` again.
        ui.show_commit(
            str(goal["goal_title"]),
            str(goal["goal_tag"]),
            list(goal["completed"]),
            list(goal["incomplete"]),
        )

        minutes = ui.optional_minutes(goal["goal_title"], default=None)
        happy_moment = ui.happy_moment(goal["goal_title"])
        done = "\n".join(goal["completed"]).strip()
        next_step = "\n".join(goal["incomplete"]).strip() or None

        # The tick said that the person wants a Commit; the question comes
        # when the whole Commit can be read. A no ends the flow.
        if not ui.yes_no("Create this Commit?"):
            _untick(path, committed_lines)
            raise FlowStopped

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
        committed_lines.extend(goal["completed"])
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
        ui.block(draft_heading(draft), requested_instruction_lines(draft))
        title = _one_line(draft.get("title"))
        if ui.yes_no(f"Publish draft Instruction '{title}' to the member?"):
            publish_instruction(str(draft.get("instruction_id", "")).strip())


# In this order, and always next to each other.
GENERATED_COMPASS_HEADINGS = ("Shared Goals", "Shared Goals requests")
SHARED_GOALS_HEADING, REQUESTS_HEADING = GENERATED_COMPASS_HEADINGS
# Titles the earlier writer owned as level-2 headings: replaced or dropped where
# they sit (see `LEGACY_GENERATED_TITLES` in `_owned_positions`).
LEGACY_GENERATED_TITLES = ("Shared Goals", "Requested instructions")
QUICK_TASKS_HEADING = "Quick Tasks"

_HEADING_RE = re.compile(r"^(#{1,2})(?!#)\s+(.*?)\s*$", re.MULTILINE)
# A dimension heading of the generated `# Shared Goals` section: `## Faith (2d)`.
_DIMENSION_HEADING_RE = re.compile(r"^[A-Za-z]+ \((?:\d+d|never)\)$")
# The first line of a request group: `- **<goal title> #<goal id>**`.
_REQUEST_ITEM_RE = re.compile(r"- \*\*.+ #\S+\*\*$")


def _iter_heading_positions(text: str) -> list[tuple[int, str, int]]:
    """Return (offset, title, level) for every level-1 and level-2 heading, in
    document order."""
    out: list[tuple[int, str, int]] = []
    for match in _HEADING_RE.finditer(text):
        out.append((match.start(), match.group(2), len(match.group(1))))
    return out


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
    if not any(
        level == 1 or title in LEGACY_GENERATED_TITLES for _, title, level in headings
    ):
        return headings
    # The generated or legacy section a level-2 heading sits below, if any.
    below: str | None = None
    out: list[tuple[int, str, int]] = []
    for index, (offset, title, level) in enumerate(headings):
        if level == 1:
            below = title if title in GENERATED_COMPASS_HEADINGS else None
            out.append((offset, title, level))
            continue
        if title in LEGACY_GENERATED_TITLES:
            below = "legacy"
            boundary = True
        elif below == "legacy":
            boundary = True
        elif below == SHARED_GOALS_HEADING:
            boundary = not _DIMENSION_HEADING_RE.match(title)
        elif below == REQUESTS_HEADING:
            boundary = not _starts_request_group(headings, index, text)
        else:
            boundary = False
        if boundary:
            out.append((offset, title, level))
    return out


def _starts_request_group(
    headings: list[tuple[int, str, int]], index: int, text: str
) -> bool:
    """Whether the level-2 heading at `index` opens a group of the generated
    requests section: the first line under a member's `## <username>` heading
    is a request item. Any other first line ends the generated section, and
    the heading belongs to a section of the user's own."""
    line_end = text.find("\n", headings[index][0])
    body_start = line_end + 1 if line_end != -1 else len(text)
    end = headings[index + 1][0] if index + 1 < len(headings) else len(text)
    first = next(
        (line for line in text[body_start:end].splitlines() if line.strip()), ""
    )
    return bool(_REQUEST_ITEM_RE.match(first))


def _request_parts(draft: dict[str, Any]) -> tuple[str, str, str, str]:
    """(member username, goal line, draft title, draft text) of a requested
    draft, each as one line."""
    goal_id = str(draft.get("goal_id", "")).strip().removeprefix("#")
    goal_ref = f" #{goal_id}" if goal_id else ""
    member = draft.get("member") if isinstance(draft.get("member"), dict) else {}
    who = _one_line(member.get("username")) or "unknown"
    return (
        who,
        f"{_one_line(draft.get('goal_title'))}{goal_ref}",
        _one_line(draft.get("title")),
        _one_line(draft.get("body")),
    )


def request_member_heading(draft: dict[str, Any]) -> str:
    """`## <username>`: the member's group inside the requests section."""
    return f"## {_request_parts(draft)[0]}"


def draft_heading(draft: dict[str, Any]) -> str:
    """The title of the block that shows a draft: who asks, and for which goal."""
    who, goal, _, _ = _request_parts(draft)
    return f"Draft Instruction from {who} — {goal}"


def requested_instruction_lines(draft: dict[str, Any]) -> list[str]:
    """The draft for the terminal: its title, then its text — the Compass.md
    item without markdown marks."""
    _, _, title, body = _request_parts(draft)
    return [title, body]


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
    _, goal, title, body = _request_parts(draft)
    return f"- **{goal}**\n  - **{title}**\n    {body}"


def _render_requests_section(payload: dict[str, Any]) -> str:
    """`# Shared Goals requests` — one `## <username>` group per member, in
    alphabetical order — or an empty string (nothing to write: the section is
    then left out of the note)."""
    groups: dict[str, list[str]] = {}
    for draft in owner_drafts(payload):
        groups.setdefault(request_member_heading(draft), []).append(
            requested_instruction_block(draft) + "\n"
        )
    if not groups:
        return ""
    groups_text = [
        f"{heading}\n\n" + "\n".join(groups[heading]) for heading in sorted(groups)
    ]
    return f"# {REQUESTS_HEADING}\n\n" + "\n".join(groups_text).rstrip("\n") + "\n"


_RENDERED_GOAL_HEADLINE_RE = re.compile(
    r"^-\s+\*\*.*?(?P<tag>#[A-Za-z0-9_.-]+)\s+hunger:\S+\*\*\s*$"
)
_RENDERED_TASK_RE = re.compile(r"^\s*-\s+\[ \]\s+(?P<task>.+?)\s*$")


def _order_compass_section(section_md: str, existing: str) -> str:
    """Order goals inside each sphere and next steps inside each goal by the
    arrangement already in `existing` (the person's Compass.md).

    Spheres keep the platform's order (hunger first). Within a sphere, goals
    follow the order of their `#goal_id` in `existing`; goals new to the note
    follow, in platform order. Within a goal, next steps follow the order of
    their text (without the `#goal_tag` suffix) in `existing`; new next steps
    follow, in platform order.
    """
    goal_rank: dict[str, int] = {}
    task_rank: dict[str, dict[str, int]] = {}
    for goal in _parse_compass_goal_blocks(existing):
        gid = str(goal["goal_id"])
        goal_rank.setdefault(gid, len(goal_rank))
        per_goal = task_rank.setdefault(gid, {})
        for task in goal["incomplete"]:
            per_goal.setdefault(task, len(per_goal))

    lines = section_md.split("\n")
    dim_starts = [
        i for i, line in enumerate(lines) if line.startswith("## ")
    ]
    if not dim_starts:
        return section_md

    out: list[str] = list(lines[: dim_starts[0]])
    bounds = [*dim_starts, len(lines)]
    last_rank = len(goal_rank)
    for a, b in itertools.pairwise(bounds):
        chunk = lines[a:b]
        tail_blanks = 0
        while chunk and chunk[-1] == "":
            chunk.pop()
            tail_blanks += 1
        heads = [
            i for i, line in enumerate(chunk)
            if _RENDERED_GOAL_HEADLINE_RE.match(line)
        ]
        if not heads:
            out.extend(chunk)
            out.extend([""] * tail_blanks)
            continue

        prefix = chunk[: heads[0]]
        bounds_in_chunk = [*heads, len(chunk)]
        goals_in_chunk: list[tuple[str, list[str]]] = []
        for x, y in itertools.pairwise(bounds_in_chunk):
            block = list(chunk[x:y])
            match = _RENDERED_GOAL_HEADLINE_RE.match(block[0])
            goal_tag = match.group("tag") if match else ""
            gid = goal_tag.removeprefix("#")
            task_positions = [
                i for i, item in enumerate(block)
                if _RENDERED_TASK_RE.match(item)
            ]
            if task_positions:
                ranks = task_rank.get(gid, {})
                keyed: list[tuple[int, int, str]] = []
                for idx, p in enumerate(task_positions):
                    task_match = _RENDERED_TASK_RE.match(block[p])
                    raw_task = task_match.group("task") if task_match else block[p]
                    task = _strip_goal_tag_suffix(raw_task, goal_tag)
                    keyed.append((ranks.get(task, len(ranks)), idx, block[p]))
                keyed.sort(key=lambda item: (item[0], item[1]))
                for p, (_, _, text) in zip(task_positions, keyed):
                    block[p] = text
            goals_in_chunk.append((gid, block))

        goals_in_chunk.sort(
            key=lambda pair: goal_rank.get(pair[0], last_rank)
        )
        out.extend(prefix)
        for _, block in goals_in_chunk:
            out.extend(block)
        out.extend([""] * tail_blanks)
    return "\n".join(out)


def _render_generated_sections(payload: dict[str, Any]) -> dict[str, str]:
    sections = {SHARED_GOALS_HEADING: render_shared_goals_section(payload)}
    requested = _render_requests_section(payload)
    if requested:
        sections[REQUESTS_HEADING] = requested
    return sections


def _block_text(text: str, start: int, end: int | None) -> str:
    block = text[start:] if end is None else text[start:end]
    if not block.endswith("\n"):
        block += "\n"
    return block


def update_compass_markdown(payload: dict[str, Any], path: Path) -> None:
    """Write generated Compass sections while preserving user-owned content.

    The generated sections (`GENERATED_COMPASS_HEADINGS`: `# Shared Goals`, and
    `# Shared Goals requests` after it while drafts exist) are one block,
    written in that order where the first generated heading of the file
    stands; a note without any goes at the top, before the user's sections.
    The sections the earlier writer owned (`LEGACY_GENERATED_TITLES`) are
    dropped with their blocks: replaced by the block, or gone when they have no
    counterpart any more. A generated heading whose content is empty (drafts
    all gone) leaves the note the same way.
    Everything else (preamble before the first section, the user's sections
    with their bodies) is user-owned content — kept verbatim, in place.
    A file that does not exist yet is bootstrapped with an extra, empty
    `# Quick Tasks` section after the generated ones. A file that exists but
    cannot be read is left as it is (the read error is raised). Within
    `# Shared Goals` spheres keep the platform's order (hunger first), while
    goals inside a sphere and next steps inside a goal keep the order of the
    existing note; new goals and new next steps go last.
    """
    try:
        existing = path.read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        markdown = (
            _generated_block(_render_generated_sections(payload))
            + f"# {QUICK_TASKS_HEADING}\n"
        )
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(markdown, encoding="utf-8")
        return

    generated = _render_generated_sections(payload)
    if generated:
        generated[SHARED_GOALS_HEADING] = _order_compass_section(
            generated[SHARED_GOALS_HEADING], existing
        )
    headings = _owned_positions(existing)
    owned = set(GENERATED_COMPASS_HEADINGS) | set(LEGACY_GENERATED_TITLES)
    # One text per section boundary of the note; None where a generated,
    # stale or duplicated section is dropped.
    placed: list[str | None] = []
    written = False
    for index, (start, title, _level) in enumerate(headings):
        end = headings[index + 1][0] if index + 1 < len(headings) else len(existing)
        if title in owned:
            # A heading that merely resembles a generated one (`# Shared Goals
            # archive`) is not in `owned`: it is kept as the user's, below.
            if title in generated and not written:
                placed.append(_generated_block(generated))
                written = True
            else:
                placed.append(None)
        else:
            placed.append(_block_text(existing, start, end))
    if generated and not written:
        placed.insert(0, _generated_block(generated))

    preamble = existing[: headings[0][0]] if headings else existing
    if preamble and not preamble.endswith("\n"):
        preamble += "\n"
    pieces: list[str] = []
    previous = preamble
    last_is_generated = False
    block = _generated_block(generated) if generated else None
    for placed_block in placed:
        if placed_block is None:
            continue
        # A blank line separates two sections; the block's own bytes stay.
        if previous and not previous.endswith("\n\n"):
            pieces.append("\n")
        pieces.append(placed_block)
        previous = placed_block
        last_is_generated = placed_block == block
    markdown = preamble + "".join(pieces)
    # The generated block ends with a blank line; not at the very end.
    if last_is_generated and markdown.endswith("\n\n"):
        markdown = markdown[:-1]
    if not markdown.endswith("\n"):
        markdown += "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(markdown, encoding="utf-8")


def _generated_block(generated: dict[str, str]) -> str:
    """The generated sections in `GENERATED_COMPASS_HEADINGS` order, each
    followed by a blank line."""
    return "".join(
        generated[name] + "\n"
        for name in GENERATED_COMPASS_HEADINGS
        if name in generated
    )
