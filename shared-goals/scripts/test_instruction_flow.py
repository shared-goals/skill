#!/usr/bin/env python3
"""Tests for Instructions in the compass routine (skill side of PLAN.md phase 5).

The contract under test: a published Instruction is a step line under the
member's goal in Compass.md; keeping it in the plan accepts it (a planning
Commit that refers to the Instruction); ticking it done completes it (the goal's
report Commit refers to the Instruction). The partner owner's drafts wait under
the owner's own goal and are published from the same routine, one question each.
"""

import json
import sys

import pytest

import shared_goals_platform as sgp

MEMBER_CONTRACT = {"contract_id": "c-member", "goal_id": "sg-writing"}
INSTRUCTION = {
    "instruction_id": "inst-1",
    "contract_id": "c-member",
    "partner_id": "agent-forge",
    "title": "Start with one short chapter",
    "body": "Write the chapter you know best, in one sitting.",
    "status": "proposed",
}


def _instruction(status: str = "proposed", **overrides) -> dict:
    return {**INSTRUCTION, "status": status, **overrides}


def _payload(goal: dict) -> dict:
    return {
        "generated_at": "2026-12-19T10:00:00+00:00",
        "dimension_order": ["faith", "will", "feeling", "mind"],
        "dimensions": [
            {
                "dimension": "faith",
                "last_fed_at": "2026-12-17T10:00:00+00:00",
                "goals": [goal],
            },
            {"dimension": "will", "last_fed_at": None, "goals": []},
            {"dimension": "feeling", "last_fed_at": None, "goals": []},
            {"dimension": "mind", "last_fed_at": None, "goals": []},
        ],
    }


def _goal(**extra) -> dict:
    return {
        "contract_id": "c-member",
        "goal_id": "sg-writing",
        "goal_tag": "#sg-writing",
        "goal_title": "Writing",
        "next_step_text": "Rewrite the opening.",
        **extra,
    }


INSTRUCTION_LINE = sgp.instruction_step_text(INSTRUCTION)
DRAFT_LINE = sgp.draft_step_text(_instruction())
GOAL_HEAD = "- Writing #sg-writing hunger:2d"


def _write_compass(path, *lines: str) -> None:
    path.write_text(
        "\n".join(["## Shared Goals", "", "### Faith", GOAL_HEAD, *lines, "", "## Quick Tasks", ""]),
        encoding="utf-8",
    )


class FakeUI:
    def __init__(self, answer: bool = True) -> None:
        self.answer = answer
        self.questions: list[str] = []

    def yes_no(self, prompt: str, default: bool = True) -> bool:
        self.questions.append(prompt)
        return self.answer

    def optional_minutes(self, goal_title, *, default=None):
        return None

    def happy_moment(self, goal_title):
        return None

    def commit_field_preview(self, goal_title, *, done, next_step):
        return done, next_step

    def note(self, message):
        pass

    def show_completed(self, goal_title, goal_tag, completed, incomplete):
        pass


@pytest.fixture()
def platform(monkeypatch):
    """Record every write the routine makes, with no network."""
    calls: list[tuple[str, object]] = []

    def fake_urlopen(request, timeout=0):
        calls.append((request.method, json.loads(request.data or b"null")))
        return _FakeResponse(200, {"ok": True})

    monkeypatch.setattr(sgp, "urlopen", fake_urlopen)
    monkeypatch.setattr(sgp, "load_env_file", lambda: None)
    monkeypatch.setenv("SHARED_GOALS_API_BASE_URL", "https://sg.example")
    monkeypatch.setenv("SHARED_GOALS_AGENT_KEY_ID", "test-key")
    monkeypatch.setattr(sgp, "fetch_active_contracts", lambda: {"sg-writing": MEMBER_CONTRACT})
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True, raising=False)
    return calls


class _FakeResponse:
    def __init__(self, status, payload):
        self.status = status
        self._payload = payload

    def read(self):
        return json.dumps(self._payload).encode()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


# --- rendering -----------------------------------------------------------------


def test_compass_md_section_shows_instructions_and_drafts_as_steps():
    """Compass.md is the surface where a member reads an Instruction and an
    owner reads a draft; the section writer must render them, not only the
    digest lines."""
    goal = _goal(instructions=[_instruction()], drafts=[{**_instruction(), "instruction_id": "d-1"}])
    payload = _payload(goal)
    payload["dimension_order"] = ["faith"]

    section = sgp.render_shared_goals_section(payload)

    steps = [line for line in section.splitlines() if line.startswith("  - [ ] ")]
    assert f"  - [ ] {INSTRUCTION_LINE}" in section
    draft_lines = [line for line in steps if line.startswith("  - [ ] Draft Instruction —")]
    assert draft_lines == [
        "  - [ ] Draft Instruction — Start with one short chapter: Write the chapter you know best, in one sitting."
    ]


def test_instructions_and_drafts_are_rendered_as_step_lines():
    goal = _goal(instructions=[_instruction()], drafts=[{**_instruction(), "instruction_id": "d-1"}])
    lines = sgp.build_platform_lines(_payload(goal))
    goal_lines = [line["title"] for line in lines if line["title"].startswith("Writing")]
    assert len(goal_lines) == 1
    # Hunger is counted from `last_fed_at` to today, so only its shape is fixed.
    assert " #faith hunger:" in goal_lines[0]
    body = lines[0]["body"].splitlines()
    assert body[0] == "Rewrite the opening."
    assert body[1] == INSTRUCTION_LINE
    assert body[2] == DRAFT_LINE


def test_completed_instructions_are_not_rendered():
    goal = _goal(instructions=[_instruction("completed")])
    body = sgp.build_platform_lines(_payload(goal))[0]["body"].splitlines()
    assert body == ["Rewrite the opening."]


def test_instruction_lines_are_not_user_added_steps():
    goal = _goal(instructions=[_instruction()], drafts=[_instruction()])
    parsed = sgp.parse_completed_goals_from_compass_text(
        "\n".join(["## Shared Goals", GOAL_HEAD, f"- [ ] {INSTRUCTION_LINE}", f"- [ ] {DRAFT_LINE}"])
    )
    assert sgp.detect_user_added_steps(parsed, _payload(goal)) == {}


# --- the member's routine ------------------------------------------------------


def test_kept_instruction_is_accepted_with_a_planning_commit(platform, tmp_path):
    path = tmp_path / "Compass.md"
    _write_compass(path, "- [x] Wrote a draft.", f"- [ ] {INSTRUCTION_LINE}")
    payload = _payload(_goal(instructions=[_instruction()]))

    created = sgp.sync_compass_tasks(path, payload, FakeUI())

    assert created == 2
    methods = [(m, b) for m, b in platform]
    planning = [b for m, b in methods if m == "POST" and b.get("kind") == "planning"]
    assert len(planning) == 1
    assert planning[0]["source_ref"] == "instruction:inst-1"
    assert planning[0]["next_step"] == INSTRUCTION["body"]
    report = [b for m, b in methods if m == "POST" and b.get("kind") == "report"][0]
    assert report["done"] == "Wrote a draft."
    assert report["source_ref"].startswith("compass-update:sg-writing:")


def test_ticked_instruction_is_completed_by_the_report_commit(platform, tmp_path):
    path = tmp_path / "Compass.md"
    _write_compass(path, f"- [x] {INSTRUCTION_LINE}", "- [ ] Rewrite the opening.")
    payload = _payload(_goal(instructions=[_instruction("accepted")]))

    created = sgp.sync_compass_tasks(path, payload, FakeUI())

    assert created == 1
    method, body = platform[0]
    assert method == "POST"
    assert body["kind"] == "report"
    assert body["source_ref"] == "instruction:inst-1"


def test_removed_instruction_leaves_no_trace(platform, tmp_path):
    path = tmp_path / "Compass.md"
    _write_compass(path, "- [x] Wrote a draft.")
    payload = _payload(_goal(instructions=[_instruction()]))

    created = sgp.sync_compass_tasks(path, payload, FakeUI())

    assert created == 1
    assert all(b.get("source_ref") != "instruction:inst-1" for _, b in platform)


def test_planning_only_goal_offers_to_accept_a_kept_instruction(platform, tmp_path):
    path = tmp_path / "Compass.md"
    _write_compass(path, f"- [ ] {INSTRUCTION_LINE}")
    payload = _payload(_goal(instructions=[_instruction()]))

    created = sgp.sync_compass_tasks(path, payload, FakeUI(answer=True))

    assert created == 1
    _, body = platform[0]
    assert body["kind"] == "planning"
    assert body["source_ref"] == "instruction:inst-1"

    path = tmp_path / "Other.md"
    _write_compass(path, f"- [ ] {INSTRUCTION_LINE}")
    platform.clear()
    declined = sgp.sync_compass_tasks(path, payload, FakeUI(answer=False))
    assert declined == 0
    assert platform == []


# --- the owner's routine --------------------------------------------------------


def test_draft_is_published_only_after_the_owner_says_yes(platform, tmp_path):
    path = tmp_path / "Compass.md"
    _write_compass(path, f"- [ ] {DRAFT_LINE}")
    payload = _payload(_goal(next_step_text="", drafts=[{**_instruction(), "instruction_id": "d-1"}]))

    assert sgp.sync_compass_tasks(path, payload, FakeUI(answer=True)) == 0
    method, body = platform[0]
    assert method == "PATCH"
    assert body == {"status": "published", "user_approved": True}

    path = tmp_path / "Other.md"
    _write_compass(path, f"- [ ] {DRAFT_LINE}")
    platform.clear()
    assert sgp.sync_compass_tasks(path, payload, FakeUI(answer=False)) == 0
    assert platform == []


def test_compass_update_renders_the_file_before_the_commit_flow(tmp_path, monkeypatch):
    """The owner reads Compass.md while the routine asks its questions: the file
    is rendered from the live feed first, so a draft is visible before the
    question to publish it."""
    import importlib
    import sys

    compass_update = importlib.import_module("compass-update")

    path = tmp_path / "Compass.md"
    path.write_text("# Compass\n\n## Day Notes\n", encoding="utf-8")
    goal = _goal(drafts=[{**_instruction(), "instruction_id": "d-1"}])
    seen: dict[str, str] = {}

    def fake_sync(p, payload, ui):
        seen["text"] = p.read_text(encoding="utf-8")
        return 0

    monkeypatch.setattr(compass_update, "fetch_platform_shared_goals", lambda: _payload(goal))
    monkeypatch.setattr(compass_update, "sync_compass_tasks", fake_sync)
    monkeypatch.setattr(
        sys, "argv", ["compass-update.py", "--compass-path", str(path), "--env-file", str(tmp_path / ".env")]
    )

    assert compass_update.main() == 0

    assert "Draft Instruction — Start with one short chapter" in seen["text"]
