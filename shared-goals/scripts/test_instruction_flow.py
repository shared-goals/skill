#!/usr/bin/env python3
"""Tests for Instructions in the compass routine (skill side of PLAN.md phase 5).

The contract under test: a published Instruction is a step line under the
member's goal in Compass.md; keeping it in the plan accepts it (a planning
Commit that refers to the Instruction); ticking it done completes it (the goal's
report Commit refers to the Instruction). The partner owner's drafts arrive in
the feed as ONE top-level `drafts` list; they are rendered in their own
`## Requested instructions` section and published from the same routine, one
question each, after the goals are processed.
"""

import importlib
import io
import json
import sys
from unittest import mock
from urllib.error import HTTPError

import pytest

import shared_goals_platform as sgp

# Loaded for its module-level Rich gates (`Prompt`), which the --join tests steer.
compass_update = importlib.import_module("compass-update")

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
GOAL_HEAD = "- Writing #sg-writing hunger:2d"

# A representative Compass.md carrying a stale `## Requested instructions`
# section from an earlier run (plus a heading that merely resembles it, which
# is user content and must stay).
EXISTING_FILE = "\n".join(
    [
        "# My Compass",
        "",
        "Preamble line.",
        "",
        "## Shared Goals",
        "",
        "### Mind (9d)",
        "",
        "- **Old Goal #sg-oldgoal hunger:9d**",
        "  - [ ] Old stale line #sg-oldgoal",
        "",
        "## Requested instructions",
        "",
        "- Draft Instruction — Stale draft: Forget me.",
        "",
        "## Requested instructions archive",
        "",
        "An archived request, kept by the user.",
        "",
        "## Day Notes",
        "",
        "- [ ] A user note",
        "",
    ]
)


def _draft_item(instruction_id: str, *, goal_id: str = "sg-writing", goal_title: str = "Writing") -> dict:
    """One item of the feed's top-level `drafts` list (the owner's draft)."""
    return {
        "instruction_id": instruction_id,
        "title": "Start with one short chapter",
        "body": "Write the chapter you know best, in one sitting.",
        "status": "draft",
        "goal_id": goal_id,
        "goal_title": goal_title,
        "member": {"username": "member-one", "display_name": "Member One"},
    }


def _draft_section(*items: dict) -> list[str]:
    """The expected `## Requested instructions` block, as the writer renders it."""
    return ["## Requested instructions", "", *[sgp.requested_instruction_line(item) for item in items]]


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
        calls.append((request.method, json.loads(request.data or b"null"), request.full_url))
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


# --- reading the feed -----------------------------------------------------------


def test_owner_drafts_reads_the_top_level_list():
    items = [_draft_item("d-1"), _draft_item("d-2")]
    payload = {"dimensions": [], "drafts": items}
    assert sgp.owner_drafts(payload) == items


def test_owner_drafts_is_empty_without_the_key():
    assert sgp.owner_drafts(_payload(_goal())) == []


def test_owner_drafts_keeps_only_dict_items():
    item = _draft_item("d-1")
    assert sgp.owner_drafts({"dimensions": [], "drafts": [item, "junk", None]}) == [item]


# --- rendering -----------------------------------------------------------------


def test_compass_md_section_shows_instructions_as_step_lines():
    """Compass.md is the surface where a member reads an Instruction; the
    section writer must render it, not only the digest lines. A draft that the
    feed still carries at the goal level (a stale shape) renders no draft line:
    drafts left `## Shared Goals` for their own section."""
    goal = _goal(
        instructions=[_instruction()],
        drafts=[{**_instruction(), "instruction_id": "d-1"}],  # stale goal-level key
    )
    payload = _payload(goal)
    payload["dimension_order"] = ["faith"]

    section = sgp.render_shared_goals_section(payload)

    assert f"  - [ ] {INSTRUCTION_LINE}" in section
    assert "Draft Instruction" not in section


def test_instructions_are_rendered_as_step_lines():
    goal = _goal(instructions=[_instruction()], drafts=[{**_instruction(), "instruction_id": "d-1"}])
    lines = sgp.build_platform_lines(_payload(goal))
    goal_lines = [line["title"] for line in lines if line["title"].startswith("Writing")]
    assert len(goal_lines) == 1
    # Hunger is counted from `last_fed_at` to today, so only its shape is fixed.
    assert " #faith hunger:" in goal_lines[0]
    body = lines[0]["body"].splitlines()
    assert body == ["Rewrite the opening.", INSTRUCTION_LINE]


def test_completed_instructions_are_not_rendered():
    goal = _goal(instructions=[_instruction("completed")])
    body = sgp.build_platform_lines(_payload(goal))[0]["body"].splitlines()
    assert body == ["Rewrite the opening."]


def test_instruction_lines_are_not_user_added_steps():
    goal = _goal(instructions=[_instruction()])
    parsed = sgp.parse_completed_goals_from_compass_text(
        "\n".join(["## Shared Goals", GOAL_HEAD, f"- [ ] {INSTRUCTION_LINE}"])
    )
    assert sgp.detect_user_added_steps(parsed, _payload(goal)) == {}


# --- the member's routine ------------------------------------------------------


def test_kept_instruction_is_accepted_with_a_planning_commit(platform, tmp_path):
    path = tmp_path / "Compass.md"
    _write_compass(path, "- [x] Wrote a draft.", f"- [ ] {INSTRUCTION_LINE}")
    payload = _payload(_goal(instructions=[_instruction()]))

    created = sgp.sync_compass_tasks(path, payload, FakeUI())

    assert created == 2
    methods = [(call[0], call[1]) for call in platform]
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
    method, body = platform[0][0], platform[0][1]
    assert method == "POST"
    assert body["kind"] == "report"
    assert body["source_ref"] == "instruction:inst-1"


def test_removed_instruction_leaves_no_trace(platform, tmp_path):
    path = tmp_path / "Compass.md"
    _write_compass(path, "- [x] Wrote a draft.")
    payload = _payload(_goal(instructions=[_instruction()]))

    created = sgp.sync_compass_tasks(path, payload, FakeUI())

    assert created == 1
    assert all(call[1].get("source_ref") != "instruction:inst-1" for call in platform)


def test_planning_only_goal_offers_to_accept_a_kept_instruction(platform, tmp_path):
    path = tmp_path / "Compass.md"
    _write_compass(path, f"- [ ] {INSTRUCTION_LINE}")
    payload = _payload(_goal(instructions=[_instruction()]))

    created = sgp.sync_compass_tasks(path, payload, FakeUI(answer=True))

    assert created == 1
    body = platform[0][1]
    assert body["kind"] == "planning"
    assert body["source_ref"] == "instruction:inst-1"

    path = tmp_path / "Other.md"
    _write_compass(path, f"- [ ] {INSTRUCTION_LINE}")
    platform.clear()
    declined = sgp.sync_compass_tasks(path, payload, FakeUI(answer=False))
    assert declined == 0
    assert platform == []


# --- the owner's routine --------------------------------------------------------


def test_draft_questions_come_last_and_show_the_full_line_first(platform, tmp_path):
    """The draft questions are asked after every goal question, and each full
    draft line is shown before its question — content first, question second.

    `platform` provides the terminal and the faked network; the goal has a
    completed line, so the commit flow asks its question too."""

    class OrderUI(FakeUI):
        def __init__(self, answer):
            super().__init__(answer=answer)
            self.events: list[tuple[str, str]] = []

        def note(self, message):
            self.events.append(("note", message))

        def yes_no(self, prompt, default=True):
            self.events.append(("ask", prompt))
            return self.answer

    path = tmp_path / "Compass.md"
    _write_compass(path, "- [x] Wrote a draft.", "- [ ] Rewrite the opening.")
    payload = _payload(_goal())
    payload["drafts"] = [_draft_item("d-1"), _draft_item("d-2")]

    ui = OrderUI(answer=True)
    assert sgp.sync_compass_tasks(path, payload, ui) == 1

    kinds = [kind for kind, _ in ui.events]
    goal_ask_at = ui.events.index(("ask", "Create commit for this goal?"))
    draft_asks = [i for i, (kind, text) in enumerate(ui.events)
                  if kind == "ask" and text.startswith("Publish draft Instruction")]
    # One question per draft, all of them after every goal question.
    assert len(draft_asks) == 2
    assert all(goal_ask_at < i for i in draft_asks)
    assert draft_asks[-1] == max(i for i, kind in enumerate(kinds) if kind == "ask")
    # Each draft line is shown right before its own question.
    for i in draft_asks:
        assert ui.events[i - 1] == ("note", sgp.requested_instruction_line(payload["drafts"][draft_asks.index(i)]))


def test_draft_questions_do_not_depend_on_a_goal_in_the_file(platform, tmp_path):
    """An owner whose goal has no Contract still gets the draft question for
    their own draft (the goal is skipped, the draft question is not)."""
    path = tmp_path / "Compass.md"
    _write_compass(path, "- [x] Wrote a draft.")
    payload = _payload(_goal())
    payload["drafts"] = [_draft_item("d-1")]

    ui = FakeUI(answer=True)
    with mock.patch.object(sgp, "fetch_active_contracts", lambda: {}):
        assert sgp.sync_compass_tasks(path, payload, ui) == 0
    assert ui.questions == [
        "Publish draft Instruction 'Start with one short chapter' to the member?"
    ]
    # The yes answer published the draft: one PATCH, nothing else.
    assert [(call[0], call[1]) for call in platform] == [
        ("PATCH", {"status": "published", "user_approved": True})
    ]


def test_no_drafts_asks_nothing(platform, tmp_path):
    """With no draft in the feed the goals run as before — and no publish
    question is asked."""
    path = tmp_path / "Compass.md"
    _write_compass(path, "- [x] Wrote a draft.", "- [ ] Rewrite the opening.")

    ui = FakeUI(answer=True)
    assert sgp.sync_compass_tasks(path, _payload(_goal()), ui) == 1
    assert ui.questions == ["Create commit for this goal?"]
    assert all(call[0] != "PATCH" for call in platform)


def test_draft_is_published_only_after_the_owner_says_yes(platform, tmp_path):
    """A draft from the top-level list is published on yes, not on no. The file
    holds only the goal's own next step: the draft line lives in its own
    section, so no goal line depends on it."""
    path = tmp_path / "Compass.md"
    _write_compass(path, "- [x] Wrote a draft.", "- [ ] Rewrite the opening.")
    payload = _payload(_goal())
    payload["drafts"] = [_draft_item("d-1")]

    ui = FakeUI(answer=True)
    assert sgp.sync_compass_tasks(path, payload, ui) == 1
    # The goal's report first, then the draft publish — and nothing else.
    assert [(call[0], call[1].get("kind") or call[1].get("status")) for call in platform] == [
        ("POST", "report"),
        ("PATCH", "published"),
    ]
    method, body = platform[1][0], platform[1][1]
    assert method == "PATCH"
    assert body == {"status": "published", "user_approved": True}

    path = tmp_path / "Other.md"
    _write_compass(path, "- [x] Wrote a draft.", "- [ ] Rewrite the opening.")
    platform.clear()
    declined = FakeUI(answer=False)
    assert sgp.sync_compass_tasks(path, payload, declined) == 0
    assert platform == []


def test_compass_update_renders_the_file_before_the_commit_flow(tmp_path, monkeypatch):
    """The owner reads Compass.md while the routine asks its questions: the file
    is rendered from the live feed first, so the requested-instruction lines are
    visible before the question to publish one."""
    path = tmp_path / "Compass.md"
    path.write_text("# Compass\n\n## Day Notes\n", encoding="utf-8")
    payload = _payload(_goal())
    payload["drafts"] = [_draft_item("d-1")]
    seen: dict[str, str] = {}

    def fake_sync(p, payload, ui):
        seen["text"] = p.read_text(encoding="utf-8")
        return 0

    monkeypatch.setattr(compass_update, "fetch_platform_shared_goals", lambda: payload)
    monkeypatch.setattr(compass_update, "sync_compass_tasks", fake_sync)
    monkeypatch.setattr(
        sys, "argv", ["compass-update.py", "--compass-path", str(path), "--env-file", str(tmp_path / ".env")]
    )

    assert compass_update.main() == 0

    assert "Draft Instruction — Writing (#sg-writing, member-one): Start with one short chapter" in seen["text"]


# --- the ## Requested instructions section ---------------------------------------


def test_requested_section_lists_drafts_after_shared_goals(tmp_path):
    """Two drafts render as one line each, in the new section, right after
    `## Shared Goals`."""
    path = tmp_path / "Compass.md"
    path.write_text("# Compass\n\n## Day Notes\n\nA note.\n", encoding="utf-8")
    payload = _payload(_goal())
    payload["drafts"] = [_draft_item("d-1"), _draft_item("d-2", goal_id="sg-x", goal_title="X Goal")]

    sgp.update_compass_markdown(payload, path)
    text = path.read_text(encoding="utf-8")

    assert "\n".join(_draft_section(_draft_item("d-1"), _draft_item("d-2", goal_id="sg-x", goal_title="X Goal"))) in text
    assert text.index("## Shared Goals") < text.index("## Requested instructions")
    # The requested section sits with the other generated sections, above the
    # first user section.
    assert text.index("### Mind (never)") < text.index("## Day Notes")


def test_requested_line_collapses_every_part_to_one_line():
    item = {
        "instruction_id": "d-9",
        "title": "Multi\n line   title",
        "body": "Body\nwith\nnewlines and  spaces",
        "status": "draft",
        "goal_id": "sg-goal",
        "goal_title": "Some\n Goal",
        "member": {"username": "partner\north"},
    }
    assert sgp.requested_instruction_line(item) == (
        "- Draft Instruction — Some Goal (#sg-goal, partner orth): Multi line title: Body with newlines and spaces"
    )


def test_no_drafts_removes_a_stale_section_and_keeps_the_rest_byte_identical(tmp_path):
    """A `## Requested instructions` heading left from an earlier run must not
    go stale: with no draft in the feed the whole section is removed, and every
    other byte of the file stays."""
    path = tmp_path / "Compass.md"
    path.write_text(EXISTING_FILE, encoding="utf-8")

    sgp.update_compass_markdown(_payload(_goal()), path)
    text = path.read_text(encoding="utf-8")

    # The exact generated heading is gone as a line; the user heading that
    # merely starts with it stays (the prefix is checked with a following "a"
    # so the archive heading is the only witness for its own presence).
    assert "## Requested instructions\n" not in text
    assert "## Requested instructionsa" not in text
    assert "## Requested instructions archive\n" in text
    stale_block = "## Requested instructions\n\n- Draft Instruction — Stale draft: Forget me.\n"
    assert stale_block in EXISTING_FILE
    expected = EXISTING_FILE.replace(stale_block, "")
    # Only the two generated sections (`## Shared Goals` replaces its block in
    # place; `## Requested instructions` is dropped) change. Everything
    # user-owned keeps its exact bytes, in place: the preamble above the first
    # generated heading, and every user section below it.
    gen_first = expected.index("## Shared Goals")
    assert expected[:gen_first] == text[: text.index("## Shared Goals")]
    user_tail_marker = "## Requested instructions archive"
    assert expected[expected.index(user_tail_marker):] == text[text.index(user_tail_marker):]
    # The removed section left nothing behind: no draft line, no stray heading.
    assert "Stale draft" not in text
    assert "Forget me" not in text


def test_resembling_requested_heading_is_user_content(tmp_path):
    """A heading that merely resembles the generated one stays, with its body."""
    path = tmp_path / "Compass.md"
    path.write_text(EXISTING_FILE, encoding="utf-8")

    sgp.update_compass_markdown(_payload(_goal()), path)
    text = path.read_text(encoding="utf-8")

    assert "## Requested instructions archive" in text
    assert "An archived request, kept by the user." in text


# --- the daily digest -----------------------------------------------------------


def test_digest_shares_one_requested_line_per_draft():
    payload = _payload(_goal())
    payload["drafts"] = [
        _draft_item("d-1", goal_id="sg-a", goal_title="A Goal"),
        _draft_item("d-2", goal_id="sg-b", goal_title="B Goal"),
    ]

    lines = sgp.build_platform_lines(payload)
    requested = [line for line in lines if line["title"].startswith("Requested instruction")]

    assert len(requested) == 2
    assert requested[0]["title"] == "Requested instruction — A Goal (member-one)"
    assert requested[0]["body"] == "Start with one short chapter: Write the chapter you know best, in one sitting."
    assert requested[1]["title"] == "Requested instruction — B Goal (member-one)"


def test_digest_has_no_requested_line_without_drafts():
    lines = sgp.build_platform_lines(_payload(_goal()))
    assert all(not line["title"].startswith("Requested instruction") for line in lines)


# --- joining with --join ---------------------------------------------------------


def test_create_contract_posts_the_join_request(platform):
    response = sgp.create_contract("sg-x", dimension="mind", cadence="weekly", time_minutes=30)
    assert response == {"ok": True}
    method, url = platform[-1][0], platform[-1][2]
    body = platform[-1][1]
    assert method == "POST"
    assert url == "https://sg.example/api/v1/goals/sg-x/contracts"
    assert body == {"cadence": "weekly", "time_minutes": 30, "dimension": "mind", "user_approved": True}


def test_main_join_sends_one_contract_and_continues_the_routine(tmp_path, monkeypatch):
    """A join is one Contract and nothing else: no Commit is created for it.
    Then the routine continues as usual — Compass.md is written from a refetched
    feed that shows the new goal, and the questions follow."""
    import sys

    path = tmp_path / "Compass.md"
    path.write_text("# Compass\n\n## Day Notes\n\nA note.\n", encoding="utf-8")

    joined_goal = {
        "contract_id": "c-new",
        "goal_id": "sg-new",
        "goal_tag": "#sg-new",
        "goal_title": "New Goal",
        "next_step_text": "First step after joining",
    }
    calls: list[tuple] = []

    def fake_urlopen(request, timeout=0):
        calls.append((request.method, json.loads(request.data or b"null"), request.full_url))
        return _FakeResponse(200, {"ok": True})

    monkeypatch.setattr(sgp, "urlopen", fake_urlopen)
    monkeypatch.setattr(sgp, "load_env_file", lambda: None)
    # The harness shell may already carry real platform values and .env loading
    # is stubbed, so the test's own env must be set explicitly.
    monkeypatch.setenv("SHARED_GOALS_API_BASE_URL", "https://sg.example")
    monkeypatch.setenv("SHARED_GOALS_AGENT_KEY_ID", "test-key")

    fetches: list[int] = []

    def fake_fetch():
        fetches.append(1)
        # A terminal cannot answer the commit questions in this test, so the
        # join must not make the run refetch: the pre-questions render uses the
        # same feed the join was made against.
        assert len(fetches) == 1, "one fetch per run when the sync creates no commits"
        return _payload(joined_goal)

    seen: dict[str, object] = {}

    def fake_sync(p, payload, ui):
        # Guard: the file must already show the joined goal by the time the
        # questions run (the file is written before the flow asks anything).
        assert "First step after joining" in p.read_text(encoding="utf-8")
        return 0

    monkeypatch.setattr(compass_update, "fetch_platform_shared_goals", fake_fetch)
    monkeypatch.setattr(compass_update, "sync_compass_tasks", fake_sync)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "compass-update.py",
            "--compass-path",
            str(path),
            "join",
            "sg-new",
            "--dimension",
            "mind",
            "--cadence",
            "weekly",
            "--time",
            "30",
        ],
    )

    assert compass_update.main() == 0

    posts = [c for c in calls if c[0] == "POST"]
    assert len(posts) == 1
    assert posts[0][2] == "https://sg.example/api/v1/goals/sg-new/contracts"
    assert posts[0][1] == {"cadence": "weekly", "time_minutes": 30, "dimension": "mind", "user_approved": True}
    # A successful join goes through the REAL writer (only `update_compass_markdown`
    # fakes are accepted — a stubbed writer would hide the new goal), so the
    # file written before the questions shows the goal the join created.
    text = path.read_text(encoding="utf-8")
    assert "First step after joining" in text
    assert "#sg-new" in text


def test_main_join_rejected_prints_error_and_exits_1(tmp_path, monkeypatch, capsys):
    import sys

    path = tmp_path / "Compass.md"
    path.write_text("# Compass\n\n## Day Notes\n", encoding="utf-8")
    # Plain branch (see the note in the join test above): the CLI must print the
    # join failure even without Rich.
    monkeypatch.setattr(compass_update, "Console", None)

    def fake_urlopen(request, timeout=0):
        raise HTTPError(request.full_url, 403, "Forbidden", {}, io.BytesIO(b"goal is not joinable"))

    monkeypatch.setattr(sgp, "urlopen", fake_urlopen)
    monkeypatch.setattr(sgp, "load_env_file", lambda: None)

    def fail_fetch():
        raise AssertionError("the routine must stop after a rejected join")

    monkeypatch.setattr(compass_update, "fetch_platform_shared_goals", fail_fetch)
    monkeypatch.setattr(
        sys,
        "argv",
        ["compass-update.py", "--compass-path", str(path), "join", "sg-x", "--dimension", "mind", "--cadence", "weekly"],
    )

    assert compass_update.main() == 1
    err = capsys.readouterr().err
    assert "Join failed" in err
    assert "goal is not joinable" in err


def test_main_join_without_terminal_requires_dimension_and_cadence(monkeypatch, capsys):
    import sys

    monkeypatch.setattr(compass_update, "Console", None)

    class NotATty:
        @staticmethod
        def isatty():
            return False

    def fail_urlopen(request, timeout=0):
        raise AssertionError("nothing must be sent when the terminal cannot answer")

    monkeypatch.setattr(sgp, "urlopen", fail_urlopen)
    monkeypatch.setattr(sgp, "load_env_file", lambda: None)
    monkeypatch.setenv("SHARED_GOALS_API_BASE_URL", "https://sg.example")
    monkeypatch.setenv("SHARED_GOALS_AGENT_KEY_ID", "test-key")
    # Simulate a pipe by patching isatty on the module's stdin object (see the
    # tty test for why replacing `sys.stdin` wholesale is fragile here).
    monkeypatch.setattr(sgp.sys.stdin, "isatty", NotATty.isatty)
    monkeypatch.setattr(compass_update.sys.stdin, "isatty", NotATty.isatty, raising=False)
    monkeypatch.setattr(
        sys, "argv", ["compass-update.py", "--compass-path", "/tmp/Compass.md", "join", "sg-x", "--cadence", "weekly"]
    )

    assert compass_update.main() == 1
    err = capsys.readouterr().err
    assert "dimension" in err
    assert "faith | will | feeling | mind" in err

    monkeypatch.setattr(
        sys,
        "argv",
        ["compass-update.py", "--compass-path", "/tmp/Compass.md", "join", "sg-x", "--dimension", "mind"],
    )
    assert compass_update.main() == 1
    err = capsys.readouterr().err
    assert "cadence" in err
    assert "daily | weekly | monthly | occasionally" in err


def test_main_join_asks_missing_values_before_sending(tmp_path, monkeypatch):
    """On a terminal, missing values are asked (with the allowed values listed)
    before anything is sent."""
    import sys

    path = tmp_path / "Compass.md"
    path.write_text("# Compass\n\n## Day Notes\n", encoding="utf-8")

    events: list[str] = []
    answers = iter(["mind", "daily"])

    class RecordingPrompt:
        @classmethod
        def ask(cls, prompt, default=None, console=None, **kwargs):
            events.append(f"ask:{prompt}")
            return next(answers)

    monkeypatch.setattr(compass_update, "Prompt", RecordingPrompt)

    def fake_urlopen(request, timeout=0):
        events.append(f"send:{request.method}:{request.full_url}")
        return _FakeResponse(200, {"ok": True})

    monkeypatch.setattr(sgp, "urlopen", fake_urlopen)
    monkeypatch.setattr(sgp, "load_env_file", lambda: None)
    monkeypatch.setenv("SHARED_GOALS_API_BASE_URL", "https://sg.example")
    monkeypatch.setenv("SHARED_GOALS_AGENT_KEY_ID", "test-key")
    # Patch the attribute, not the `sys.stdin` object: the `platform` fixture
    # (from earlier tests) patched isatty on the original stdin object, and
    # replacing stdin would leave that restoration dangling.
    monkeypatch.setattr(sgp.sys.stdin, "isatty", lambda: True, raising=False)

    payload = _payload(joined := {"goal_id": "sg-new", "goal_title": "New Goal", "next_step_text": "First step"})
    monkeypatch.setattr(compass_update, "fetch_platform_shared_goals", lambda: payload)
    monkeypatch.setattr(compass_update, "sync_compass_tasks", lambda *a: 0)
    monkeypatch.setattr(
        sys, "argv", ["compass-update.py", "--compass-path", str(path), "join", "sg-new"]
    )

    assert compass_update.main() == 0
    assert any("dimension" in e and "faith | will | feeling | mind" in e for e in events if e.startswith("ask:"))
    assert any("cadence" in e and "daily | weekly | monthly | occasionally" in e for e in events if e.startswith("ask:"))
    first_send = min(i for i, e in enumerate(events) if e.startswith("send:"))
    assert all(e.startswith("ask:") for e in events[:first_send])
    assert "https://sg.example/api/v1/goals/sg-new/contracts" in events[first_send]


# --- the vault path comes from the workplace .env; `sg help` ----------------------


def test_compass_path_defaults_to_the_vault_of_the_env_file(tmp_path, monkeypatch):
    """`sg` passes no path: Compass.md lives in the vault named by the env file."""
    vault = tmp_path / "vault"
    vault.mkdir()
    env = tmp_path / ".env"
    env.write_text(
        f"SHARED_GOALS_API_BASE_URL=https://sg.example\nSHARED_GOALS_AGENT_KEY_ID=k\n"
        f"OBSIDIAN_VAULT_PATH={vault}\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("OBSIDIAN_VAULT_PATH", raising=False)
    monkeypatch.setattr(compass_update, "fetch_platform_shared_goals", lambda: {"dimensions": [], "drafts": []})
    monkeypatch.setattr(sys, "argv", ["compass-update.py", "--env-file", str(env), "--no-sync-completed"])

    assert compass_update.main() == 0
    assert (vault / "Compass.md").exists()


def test_help_lists_the_commands_and_calls_nothing(monkeypatch, capsys):
    monkeypatch.setattr(
        compass_update,
        "fetch_platform_shared_goals",
        lambda: pytest.fail("help must not call the platform"),
    )
    monkeypatch.setattr(sys, "argv", ["compass-update.py", "help"])

    assert compass_update.main() == 0
    out = capsys.readouterr().out
    for command in ("sg compass", "sg join <goal_id>", "sg help"):
        assert command in out
