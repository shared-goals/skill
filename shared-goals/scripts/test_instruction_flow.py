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

# Loaded for its `TerminalUI` prompts, which the --join tests steer through `input`.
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

# A representative Compass.md carrying a stale `# Shared Goals requests`
# section from an earlier run (plus a heading that merely resembles it, which
# is user content and must stay). The generated parts are top-level sections.
EXISTING_FILE = "\n".join(  # noqa: FLY002
    [
        "# My Compass",
        "",
        "Preamble line.",
        "",
        "# Shared Goals",
        "",
        "## Mind (9d)",
        "",
        "- **Old Goal #sg-oldgoal hunger:9d**",
        "  - [ ] Old stale line #sg-oldgoal",
        "",
        "# Shared Goals requests",
        "",
        "## member-one",
        "",
        "- **Old Goal #sg-oldgoal**",
        "  - **Stale draft**",
        "    Forget me.",
        "",
        "# Shared Goals requests archive",
        "",
        "An archived request, kept by the user.",
        "",
        "## Day Notes",
        "",
        "- [ ] A user note",
        "",
    ]
)


def _draft_item(
    instruction_id: str, *, goal_id: str = "sg-writing", goal_title: str = "Writing"
) -> dict:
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


def _draft_section(*items: dict) -> str:
    """The expected `# Shared Goals requests` section, as the writer renders it."""
    lines = ["# Shared Goals requests", "", "## member-one", ""]
    for item in items:
        lines += [
            f"- **{item['goal_title']} #{item['goal_id']}**",
            f"  - **{item['title']}**",
            f"    {item['body']}",
            "",
        ]
    return "\n".join(lines)


def _write_compass(path, *lines: str) -> None:
    path.write_text(
        "\n".join(
            [
                "# Shared Goals",
                "",
                "## Faith (2d)",
                GOAL_HEAD,
                *lines,
                "",
                "## Quick Tasks",
                "",
            ]
        ),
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

    def show_commit(self, goal_title, goal_tag, done, next_steps):
        pass

    def block(self, title, lines):
        pass

    def note(self, message):
        pass


@pytest.fixture()
def platform(monkeypatch):
    """Record every write the routine makes, with no network."""
    calls: list[tuple[str, object]] = []

    def fake_urlopen(request, timeout=0):
        calls.append(
            (
                getattr(request, "method", "GET"),
                json.loads(request.data or b"null"),
                request.full_url,
            )
        )
        return _FakeResponse(200, {"ok": True})

    monkeypatch.setattr(sgp, "urlopen", fake_urlopen)
    monkeypatch.setattr(sgp, "load_env_file", lambda: None)
    monkeypatch.setenv("SHARED_GOALS_API_BASE_URL", "https://sg.example")
    monkeypatch.setenv("SHARED_GOALS_AGENT_KEY_ID", "test-key")
    monkeypatch.setattr(
        sgp, "fetch_active_contracts", lambda: {"sg-writing": MEMBER_CONTRACT}
    )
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
    assert sgp.owner_drafts({"dimensions": [], "drafts": [item, "junk", None]}) == [
        item
    ]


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
    goal = _goal(
        instructions=[_instruction()],
        drafts=[{**_instruction(), "instruction_id": "d-1"}],
    )
    lines = sgp.build_platform_lines(_payload(goal))
    goal_lines = [
        line["title"] for line in lines if line["title"].startswith("Writing")
    ]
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
    report = next(b for m, b in methods if m == "POST" and b.get("kind") == "report")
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
    draft is shown before its question — content first, question second.

    `platform` provides the terminal and the faked network; the goal has a
    completed line, so the commit flow asks its question too."""

    class OrderUI(FakeUI):
        def __init__(self, answer):
            super().__init__(answer=answer)
            self.events: list[tuple[str, str]] = []

        def block(self, title, lines):
            self.events.append(("block", (title, list(lines))))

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
    goal_ask_at = ui.events.index(("ask", "Create this Commit?"))
    draft_asks = [
        i
        for i, (kind, text) in enumerate(ui.events)
        if kind == "ask" and text.startswith("Publish draft Instruction")
    ]
    # One question per draft, all of them after every goal question.
    assert len(draft_asks) == 2
    assert all(goal_ask_at < i for i in draft_asks)
    assert draft_asks[-1] == max(i for i, kind in enumerate(kinds) if kind == "ask")
    # Each draft is shown right before its own question in a block: who asks
    # and for which goal, then the draft's title and text, without markdown.
    expected_block = (
        "Draft Instruction from member-one — Writing #sg-writing",
        [
            "Start with one short chapter",
            "Write the chapter you know best, in one sitting.",
        ],
    )
    for i in draft_asks:
        assert ui.events[i - 1] == ("block", expected_block)


def test_a_ticked_goal_shows_the_commit_first_and_asks_once(platform, tmp_path):
    """One table opens the flow (what is ticked and the next steps); then come
    the minutes and the happy moment, and one question decides the Commit.
    No question asks whether to edit: the person edits the note and runs
    `sg` again."""
    path = tmp_path / "Compass.md"
    _write_compass(path, "- [x] Wrote a draft.", "- [ ] Rewrite the opening.")
    payload = _payload(_goal())
    payload["drafts"] = [_draft_item("d-1")]

    class OrderUI(FakeUI):
        def __init__(self, answer):
            super().__init__(answer)
            self.events: list[tuple[str, object]] = []

        def show_commit(self, goal_title, goal_tag, done, next_steps):
            self.events.append(
                ("show", (goal_title, goal_tag, list(done), list(next_steps)))
            )

        def optional_minutes(self, goal_title, *, default=None):
            self.events.append(("minutes", goal_title))
            return 10

        def happy_moment(self, goal_title):
            self.events.append(("happy", goal_title))

        def yes_no(self, prompt, default=True):
            self.events.append(("ask", prompt))
            return self.answer

    ui = OrderUI(answer=True)
    assert sgp.sync_compass_tasks(path, payload, ui) == 1

    assert ui.events == [
        (
            "show",
            ("Writing", "#sg-writing", ["Wrote a draft."], ["Rewrite the opening."]),
        ),
        ("minutes", "Writing"),
        ("happy", "Writing"),
        ("ask", "Create this Commit?"),
        (
            "ask",
            "Publish draft Instruction 'Start with one short chapter' to the member?",
        ),
    ]
    body = next(call[1] for call in platform if "commits" in call[2])
    assert (body["done"], body["next_step"], body["time_minutes"]) == (
        "Wrote a draft.",
        "Rewrite the opening.",
        10,
    )


def test_a_no_at_the_decision_stops_the_flow(platform, tmp_path):
    """A no stops the whole flow: no later goal and no draft is asked, nothing
    is sent, and Compass.md stays as the person left it. The person changes
    the lines and runs `sg` again."""
    path = tmp_path / "Compass.md"
    _write_compass(path, "- [x] Wrote a draft.", "- [ ] Rewrite the opening.")
    payload = _payload(_goal())
    payload["drafts"] = [_draft_item("d-1")]
    before = path.read_text(encoding="utf-8")

    ui = FakeUI(answer=False)
    with pytest.raises(sgp.FlowStopped):
        sgp.sync_compass_tasks(path, payload, ui)

    assert ui.questions == ["Create this Commit?"]
    assert all("commits" not in call[2] for call in platform)
    assert path.read_text(encoding="utf-8") == before


def test_a_stop_after_a_commit_clears_only_the_ticks_that_were_committed(
    platform, tmp_path
):
    """Two ticked goals, a yes for the first and a no for the second: the
    first Commit exists, so its lines are unticked in the note; the second
    goal keeps its ticks for the next run."""
    path = tmp_path / "Compass.md"
    second = _goal(
        goal_id="sg-second",
        goal_tag="#sg-second",
        goal_title="Second",
        next_step_text="Second step.",
    )
    payload = _payload(_goal())
    payload["dimensions"][0]["goals"].append(second)
    sgp.update_compass_markdown(payload, path)
    text = path.read_text(encoding="utf-8").replace("- [ ] ", "- [x] ")
    path.write_text(text, encoding="utf-8")

    class AnswersUI(FakeUI):
        def __init__(self, answers):
            super().__init__()
            self.answers = list(answers)

        def yes_no(self, prompt, default=True):
            self.questions.append(prompt)
            return self.answers.pop(0)

    ui = AnswersUI([True, False])
    with (
        mock.patch.object(
            sgp,
            "fetch_active_contracts",
            lambda: {
                "sg-writing": MEMBER_CONTRACT,
                "sg-second": {"contract_id": "c-second"},
            },
        ),
        pytest.raises(sgp.FlowStopped),
    ):
        sgp.sync_compass_tasks(path, payload, ui)

    assert ui.questions == ["Create this Commit?", "Create this Commit?"]
    assert sum("commits" in call[2] for call in platform) == 1
    after = path.read_text(encoding="utf-8")
    assert "- [ ] Rewrite the opening. #sg-writing" in after
    assert "- [x] Rewrite the opening." not in after
    assert "- [x] Second step. #sg-second" in after


def test_draft_questions_do_not_depend_on_a_goal_in_the_file(platform, tmp_path):
    """An owner whose goal has no Contract still gets the draft question for
    their own draft (the goal is skipped, the draft question is not)."""
    path = tmp_path / "Compass.md"
    _write_compass(path, "- [x] Wrote a draft.")
    payload = _payload(_goal())
    payload["drafts"] = [_draft_item("d-1")]

    ui = FakeUI(answer=True)
    with mock.patch.object(sgp, "fetch_active_contracts", dict):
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
    assert ui.questions == ["Create this Commit?"]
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
    assert [
        (call[0], call[1].get("kind") or call[1].get("status")) for call in platform
    ] == [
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
    # A no to the Commit stops the flow: the draft is not asked either.
    with pytest.raises(sgp.FlowStopped):
        sgp.sync_compass_tasks(path, payload, declined)
    assert platform == []


def test_the_commit_flow_reads_the_persons_file_before_the_render(
    tmp_path, monkeypatch
):
    """The commit flow reads what the person wrote (a ticked line, a typed
    line) before Compass.md is rendered from the platform. A render first
    would drop both, and nothing would be left to offer as a Commit. Once a
    Commit is created the feed is read again and the file is rendered."""
    path = tmp_path / "Compass.md"
    _write_compass(path, "- [x] Wrote a draft.", "- [ ] My own new line.")
    payload = _payload(_goal())
    payload["drafts"] = [_draft_item("d-1")]
    fetches = iter([payload, payload])
    seen: dict[str, str] = {}

    def fake_sync(p, payload, ui):
        seen["text"] = p.read_text(encoding="utf-8")
        return 1

    monkeypatch.setattr(
        compass_update, "fetch_platform_shared_goals", lambda: next(fetches)
    )
    monkeypatch.setattr(compass_update, "sync_compass_tasks", fake_sync)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "compass-update.py",
            "--compass-path",
            str(path),
            "--env-file",
            str(tmp_path / ".env"),
        ],
    )

    assert compass_update.main() == 0

    assert "- [x] Wrote a draft." in seen["text"]
    assert "- [ ] My own new line." in seen["text"]
    text = path.read_text(encoding="utf-8")
    assert "- [x] Wrote a draft." not in text
    assert (
        "- **Writing #sg-writing**\n  - **Start with one short chapter**\n"
        "    Write the chapter you know best, in one sitting."
    ) in text


def test_without_a_commit_the_file_is_rendered_from_the_first_feed(
    tmp_path, monkeypatch
):
    path = tmp_path / "Compass.md"
    _write_compass(path)
    fetches = []

    def fake_fetch():
        fetches.append(1)
        return _payload(_goal())

    monkeypatch.setattr(compass_update, "fetch_platform_shared_goals", fake_fetch)
    monkeypatch.setattr(compass_update, "sync_compass_tasks", lambda p, payload, ui: 0)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "compass-update.py",
            "--compass-path",
            str(path),
            "--env-file",
            str(tmp_path / ".env"),
        ],
    )

    assert compass_update.main() == 0

    assert len(fetches) == 1
    assert "- **Writing #sg-writing hunger:" in path.read_text(encoding="utf-8")


# --- the # Shared Goals requests section ----------------------------------------


def test_shared_goals_is_a_top_level_section_with_dimensions_inside(tmp_path):
    """`# Shared Goals` is a top-level section; its dimensions sit one level
    below it. With no drafts it is the only generated section."""
    path = tmp_path / "Compass.md"
    path.write_text("# TODO\n\n- [ ] Mine\n", encoding="utf-8")

    sgp.update_compass_markdown(_payload(_goal()), path)
    text = path.read_text(encoding="utf-8")

    assert text.startswith("# Shared Goals\n\n## Faith")
    assert "\n## Mind (never)\n" in text
    assert "## Shared Goals\n" not in text
    # The user's own section stays byte-identical, after the generated ones.
    assert text.endswith("# TODO\n\n- [ ] Mine\n")


def test_requests_are_grouped_by_member_after_shared_goals(tmp_path):
    """One `## <username>` group per member, in alphabetical order, each
    request a goal line with the draft indented under it. No checkbox. The
    `expected` block ends after the last group."""
    path = tmp_path / "Compass.md"
    path.write_text("# Compass\n\n## Day Notes\n\nA note.\n", encoding="utf-8")
    payload = _payload(_goal())
    payload["drafts"] = [
        _draft_item("d-1"),
        _draft_item("d-2", goal_id="sg-x", goal_title="X Goal"),
        _draft_item("d-3", goal_id="sg-y", goal_title="Y Goal"),
    ]
    payload["drafts"][1]["member"] = {"username": "anna", "display_name": "Anna"}

    sgp.update_compass_markdown(payload, path)
    text = path.read_text(encoding="utf-8")

    expected = (
        "# Shared Goals requests\n\n"
        "## anna\n\n"
        "- **X Goal #sg-x**\n"
        "  - **Start with one short chapter**\n"
        "    Write the chapter you know best, in one sitting.\n"
        "\n"
        "## member-one\n\n"
        "- **Writing #sg-writing**\n"
        "  - **Start with one short chapter**\n"
        "    Write the chapter you know best, in one sitting.\n"
        "\n"
        "- **Y Goal #sg-y**\n"
        "  - **Start with one short chapter**\n"
        "    Write the chapter you know best, in one sitting.\n"
    )
    assert expected.rstrip("\n") in text
    requests = text[
        text.index("# Shared Goals requests") : text.index("# Shared Goals\n")
    ]
    assert "- [ ]" not in requests
    # The requests section comes after the goals, and both above the user's
    # own section.
    assert (
        text.index("# Shared Goals\n")
        < text.index("# Shared Goals requests\n")
        < text.index("## Day Notes")
    )


def test_request_block_collapses_every_part_to_one_line():
    item = {
        "instruction_id": "d-9",
        "title": "Multi\n line   title",
        "body": "Body\nwith\nnewlines and  spaces",
        "status": "draft",
        "goal_id": "sg-goal",
        "goal_title": "Some\n Goal",
        "member": {"username": "partner\north"},
    }
    assert sgp.requested_instruction_block(item) == (
        "- **Some Goal #sg-goal**\n"
        "  - **Multi line title**\n"
        "    Body with newlines and spaces"
    )


def test_request_username_heading_is_one_line():
    item = _draft_item("d-1")
    item["member"] = {"username": "An\na"}
    assert sgp.request_member_heading(item) == "## An a"


def test_requests_section_rerenders_byte_identically(tmp_path):
    path = tmp_path / "Compass.md"
    path.write_text("# TODO\n\n- [ ] Mine\n", encoding="utf-8")
    payload = _payload(_goal())
    payload["drafts"] = [_draft_item("d-1")]

    sgp.update_compass_markdown(payload, path)
    first = path.read_bytes()
    sgp.update_compass_markdown(payload, path)

    assert path.read_bytes() == first


def test_own_level_two_section_after_the_requests_is_kept(tmp_path):
    """The requests section ends where a `##` heading of the user's own
    begins: its first line is not a request item. Such a section is kept,
    drafts or no drafts."""
    requests_tail = (
        "# Shared Goals requests\n\n## member-one\n\n- **Writing #sg-writing**\n"
    )
    own = "## Notes\n\n- [ ] A note of my own\n"
    path = tmp_path / "Compass.md"
    path.write_text(f"# TODO\n\n- [ ] Mine\n\n{requests_tail}\n{own}", encoding="utf-8")
    payload = _payload(_goal())

    sgp.update_compass_markdown(payload, path)  # no drafts: the section goes
    text = path.read_text(encoding="utf-8")
    assert own in text and "# Shared Goals requests" not in text
    assert text.index("# Shared Goals\n") < text.index(own)

    payload["drafts"] = [_draft_item("d-1")]
    sgp.update_compass_markdown(payload, path)
    text = path.read_text(encoding="utf-8")
    assert _draft_section(_draft_item("d-1")) in text
    assert own in text
    assert text.index("# Shared Goals requests\n") < text.index(own)


def test_own_section_with_a_bold_first_line_after_the_requests_is_kept(tmp_path):
    """Only a line that names a goal with its tag opens a request item. A
    section of the person's own that starts with any other bold bullet ends
    the requests section and is kept."""
    own = "## My reading\n\n- **Long form**\n- [ ] finish the book\n"
    requests = f"# Shared Goals requests\n\n## member-one\n\n{_draft_section(_draft_item('d-1'))}\n\n"
    path = tmp_path / "Compass.md"
    path.write_text(
        f"# Shared Goals\n\n## Faith (2d)\n\n{requests}{own}", encoding="utf-8"
    )
    payload = _payload(_goal())
    payload["drafts"] = [_draft_item("d-1")]

    sgp.update_compass_markdown(payload, path)

    text = path.read_text(encoding="utf-8")
    assert own in text
    assert _draft_section(_draft_item("d-1")) in text
    assert text.index("# Shared Goals requests\n") < text.index(own)


def test_an_unreadable_note_ends_the_run_with_a_message(tmp_path, monkeypatch, capsys):
    """The run says that the note was not updated and fails; it never reports
    an updated Compass.md for a note it could not read."""
    path = tmp_path / "Compass.md"
    path.write_text("- [ ] my own line\n", encoding="utf-8")

    def cannot_write(*args, **kwargs):
        raise OSError("locked")

    monkeypatch.setattr(
        compass_update, "fetch_platform_shared_goals", lambda: _payload(_goal())
    )
    monkeypatch.setattr(compass_update, "sync_compass_tasks", lambda p, payload, ui: 0)
    monkeypatch.setattr(compass_update, "update_compass_markdown", cannot_write)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "compass-update.py",
            "--compass-path",
            str(path),
            "--env-file",
            str(tmp_path / ".env"),
        ],
    )

    assert compass_update.main() == 1

    assert "Compass.md not updated" in capsys.readouterr().err
    assert "Compass.md updated" not in capsys.readouterr().out


def test_a_stopped_flow_leaves_the_note_and_says_so(tmp_path, monkeypatch, capsys):
    """When the person answers no, the run ends without writing Compass.md and
    says what to do next; it is not an error."""
    path = tmp_path / "Compass.md"
    path.write_text("- [ ] my own line\n", encoding="utf-8")
    written: list = []
    monkeypatch.setattr(
        compass_update, "fetch_platform_shared_goals", lambda: _payload(_goal())
    )
    monkeypatch.setattr(
        compass_update, "sync_compass_tasks", mock.Mock(side_effect=sgp.FlowStopped)
    )
    monkeypatch.setattr(
        compass_update, "update_compass_markdown", lambda p, payload: written.append(p)
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "compass-update.py",
            "--compass-path",
            str(path),
            "--env-file",
            str(tmp_path / ".env"),
        ],
    )

    assert compass_update.main() == 0

    assert written == []
    assert "run `sg` again" in capsys.readouterr().out


def test_a_note_that_cannot_be_read_is_not_overwritten(tmp_path, monkeypatch):
    """A read error is not a missing note: the file is left as it is."""
    path = tmp_path / "Compass.md"
    path.write_text("- [ ] my own line\n", encoding="utf-8")

    def cannot_read(self, *args, **kwargs):
        raise PermissionError("locked")

    monkeypatch.setattr(type(path), "read_text", cannot_read)

    with pytest.raises(OSError):
        sgp.update_compass_markdown(_payload(_goal()), path)


def test_no_drafts_removes_a_stale_requests_section(tmp_path):
    """A `# Shared Goals requests` section left from an earlier run must not
    go stale: with no draft in the feed the whole section is removed."""
    path = tmp_path / "Compass.md"
    path.write_text(EXISTING_FILE, encoding="utf-8")

    sgp.update_compass_markdown(_payload(_goal()), path)
    text = path.read_text(encoding="utf-8")

    assert "# Shared Goals requests\n" not in text
    assert "Forget me." not in text
    # The user heading that merely starts with the generated one stays.
    assert "# Shared Goals requests archive\n" in text
    assert "An archived request, kept by the user." in text
    user_tail = "# Shared Goals requests archive"
    assert (
        EXISTING_FILE[EXISTING_FILE.index(user_tail) :] == text[text.index(user_tail) :]
    )


def test_resembling_requests_heading_is_user_content(tmp_path):
    """A heading that merely resembles the generated one stays, with its body."""
    path = tmp_path / "Compass.md"
    path.write_text(EXISTING_FILE, encoding="utf-8")
    payload = _payload(_goal())
    payload["drafts"] = [_draft_item("d-1")]

    sgp.update_compass_markdown(payload, path)
    text = path.read_text(encoding="utf-8")

    assert "# Shared Goals requests archive" in text
    assert "An archived request, kept by the user." in text


def test_legacy_level_two_sections_are_migrated_in_place(tmp_path):
    """A file written by the earlier writer (`## Shared Goals`, `## Requested
    instructions`) becomes the new layout on the next run, with the user's own
    sections untouched."""
    path = tmp_path / "Compass.md"
    path.write_text(
        "# TODO\n\n- [ ] Mine\n\n"
        "## Shared Goals\n\n### Faith (2d)\n\n- **Old #sg-old hunger:2d**\n  - [ ] Old #sg-old\n\n"
        "## Requested instructions\n\n- Draft Instruction — Old: Forget me.\n",
        encoding="utf-8",
    )
    payload = _payload(_goal())
    payload["drafts"] = [_draft_item("d-1")]

    sgp.update_compass_markdown(payload, path)
    text = path.read_text(encoding="utf-8")

    assert text.startswith("# TODO\n\n- [ ] Mine\n\n# Shared Goals\n\n## Faith")
    assert "# Shared Goals requests\n\n## member-one\n" in text
    assert "\n## Shared Goals\n" not in text
    assert "Requested instructions" not in text
    assert "Draft Instruction" not in text
    assert _draft_section(_draft_item("d-1")) in text


def test_completed_goals_are_read_from_the_new_and_the_legacy_layout():
    new = "# Shared Goals\n\n## Faith\n\n- **Writing #sg-writing hunger:2d**\n  - [x] Done #sg-writing\n"
    legacy = "## Shared Goals\n\n### Faith\n\n- **Writing #sg-writing hunger:2d**\n  - [x] Done #sg-writing\n"
    for text in (new, legacy):
        goals = sgp.parse_completed_goals_from_compass_text(text)
        assert [goal["completed"] for goal in goals] == [["Done"]]


def test_new_file_bootstraps_a_quick_tasks_top_level_section(tmp_path):
    path = tmp_path / "Compass.md"

    sgp.update_compass_markdown(_payload(_goal()), path)
    text = path.read_text(encoding="utf-8")

    assert text.endswith("\n# Quick Tasks\n")


# --- the daily digest -----------------------------------------------------------


def test_digest_shares_one_requested_line_per_draft():
    payload = _payload(_goal())
    payload["drafts"] = [
        _draft_item("d-1", goal_id="sg-a", goal_title="A Goal"),
        _draft_item("d-2", goal_id="sg-b", goal_title="B Goal"),
    ]

    lines = sgp.build_platform_lines(payload)
    requested = [
        line for line in lines if line["title"].startswith("Requested instruction")
    ]

    assert len(requested) == 2
    assert requested[0]["title"] == "Requested instruction — A Goal (member-one)"
    assert (
        requested[0]["body"]
        == "Start with one short chapter: Write the chapter you know best, in one sitting."
    )
    assert requested[1]["title"] == "Requested instruction — B Goal (member-one)"


def test_digest_has_no_requested_line_without_drafts():
    lines = sgp.build_platform_lines(_payload(_goal()))
    assert all(not line["title"].startswith("Requested instruction") for line in lines)


# --- joining with --join ---------------------------------------------------------


def test_create_contract_posts_the_join_request(platform):
    response = sgp.create_contract(
        "sg-x", dimension="mind", cadence="weekly", time_minutes=30
    )
    assert response == {"ok": True}
    method, url = platform[-1][0], platform[-1][2]
    body = platform[-1][1]
    assert method == "POST"
    assert url == "https://sg.example/api/v1/goals/sg-x/contracts"
    assert body == {
        "cadence": "weekly",
        "time_minutes": 30,
        "dimension": "mind",
        "user_approved": True,
    }


def test_create_contract_accepts_the_goal_tag(platform):
    """A goal named as it stands in Compass.md, with `#`, is the same goal."""
    sgp.create_contract("#sg-x", dimension="mind", cadence="weekly", time_minutes=30)

    assert platform[-1][2] == "https://sg.example/api/v1/goals/sg-x/contracts"


def test_a_goal_that_is_not_on_the_instance_is_named_in_the_error(platform):
    def not_found(request, timeout=0):
        raise HTTPError(
            request.full_url,
            404,
            "Not Found",
            {},
            io.BytesIO(b'{"detail":{"code":"goal_not_found"}}'),
        )

    monkeypatch_urlopen = mock.patch.object(sgp, "urlopen", not_found)
    with monkeypatch_urlopen, pytest.raises(RuntimeError) as caught:
        sgp.create_contract(
            "sg-x", dimension="mind", cadence="weekly", time_minutes=None
        )

    assert "sg-x" in str(caught.value)
    assert "is not on sg.example" in str(caught.value)


def test_main_join_without_a_goal_id_says_how_to_name_it(tmp_path, monkeypatch, capsys):
    """`sg join` with no goal sends nothing and says how to name the goal. A
    `#` at the start of a word is a comment in some shells, so the tag can
    vanish from the command line."""
    import sys

    def nothing_sent(request, timeout=0):
        raise AssertionError("nothing must be sent without a goal")

    monkeypatch.setattr(sgp, "urlopen", nothing_sent)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "compass-update.py",
            "--compass-path",
            str(tmp_path / "Compass.md"),
            "join",
            "",
        ],
    )

    assert compass_update.main() == 1

    err = capsys.readouterr().err
    assert "sg join <goal_id>" in err
    assert "sg join sg-adoption" in err


def test_a_goal_without_steps_is_written_and_its_first_typed_line_is_offered(
    platform, tmp_path
):
    """A goal just joined has no Commit and so no next step: it is written as
    a headline alone, and the first line the person types under it is offered
    as a planning Commit."""
    path = tmp_path / "Compass.md"
    sgp.update_compass_markdown(_payload(_goal(next_step_text="")), path)

    text = path.read_text(encoding="utf-8")
    assert "- **Writing #sg-writing hunger:" in text
    assert "- [ ]" not in text.split("# Shared Goals")[1].split("## Will")[0]

    # The typed line goes right under the headline.
    typed = text
    head_end = typed.index("\n", typed.index("- **Writing #sg-writing")) + 1
    typed = typed[:head_end] + "  - [ ] My first step #sg-writing\n" + typed[head_end:]
    path.write_text(typed, encoding="utf-8")

    ui = FakeUI(answer=True)
    assert sgp.sync_compass_tasks(path, _payload(_goal(next_step_text="")), ui) == 1
    body = next(call[1] for call in platform if "commits" in call[2])
    assert (body["kind"], body["next_step"]) == ("planning", "My first step")


def _join_with_partners(platform, monkeypatch, partners, answer):
    """Join one goal whose partner list is `partners`; `answer` is the answer
    to the subscription question. Returns what the routine sent."""
    import sys

    calls = platform

    def dispatch(request, timeout=0):
        calls.append(
            (
                getattr(request, "method", "GET"),
                json.loads(request.data or b"null"),
                request.full_url,
            )
        )
        if "partners" in request.full_url:
            return _FakeResponse(200, {"partners": partners})
        return _FakeResponse(200, {"ok": True, "contract_id": "c-1"})

    monkeypatch.setattr(sgp, "urlopen", dispatch)

    monkeypatch.setattr("builtins.input", lambda prompt="": str(answer))
    monkeypatch.setattr(compass_update, "fetch_active_contracts", dict)
    monkeypatch.setattr(
        compass_update, "fetch_platform_shared_goals", lambda: _payload(_goal())
    )
    monkeypatch.setattr(compass_update, "sync_compass_tasks", lambda *a: 0)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "compass-update.py",
            "--compass-path",
            "/tmp/Compass.md",
            "join",
            "sg-new",
            "--dimension",
            "faith",
            "--cadence",
            "weekly",
        ],
    )
    return calls


AGENT_FORGE = {
    "partner_id": "agent-forge",
    "name": "Agent Forge",
    "description": "Turns a member's Commits into Instructions.",
}


def test_a_join_shows_the_partners_of_the_goal_and_subscribes_on_yes(
    platform, monkeypatch, capsys
):
    """After the Contract exists, each partner of the goal is shown with its
    description, and a yes subscribes the new Contract to it."""
    calls = _join_with_partners(platform, monkeypatch, [AGENT_FORGE], answer="1")

    assert compass_update.main() == 0
    out = capsys.readouterr().out
    assert "  1. Agent Forge\n     Turns a member's Commits into Instructions.\n" in out
    assert "Subscribed to: Agent Forge." in out
    subscription = [call for call in calls if "subscription" in call[2]]
    assert [(call[0], call[1]) for call in subscription] == [
        ("POST", {"partner_id": "agent-forge", "user_approved": True})
    ]
    assert subscription[0][2].endswith("/api/v1/contracts/c-1/subscription")


def test_a_blank_answer_subscribes_to_nothing(platform, monkeypatch):
    """The blank answer is the default: no subscription."""
    _join_with_partners(platform, monkeypatch, [AGENT_FORGE], answer="")

    assert compass_update.main() == 0
    assert not any("subscription" in call[2] for call in platform)


def test_a_goal_without_partners_adds_no_question(platform, monkeypatch, capsys):
    _join_with_partners(platform, monkeypatch, [], answer="y")

    assert compass_update.main() == 0
    assert "Subscribe" not in capsys.readouterr().out


def test_list_shows_the_goals_and_marks_the_joined_ones(
    platform, tmp_path, capsys, monkeypatch
):
    """`sg list` shows the public goals of the instance with a short line
    each, and says which ones the person already joined."""
    import sys

    monkeypatch.setattr(
        compass_update,
        "fetch_public_goals",
        lambda: [
            {
                "goal_id": "sg-writing",
                "title": "Writing Personal WTD text",
                "description": "Write a text.",
                "visibility": "public",
            },
            {
                "goal_id": "sg-adoption",
                "title": "Adopt Shared Goals",
                "description": "Bring it to your team.",
                "visibility": "public",
            },
            {
                "goal_id": "sg-finance",
                "title": "Finance skills",
                "description": "Keep the family books.",
                "visibility": "personal",
            },
            {
                "goal_id": "sg-homelab",
                "title": "Homelab",
                "description": "Run the services at home.",
                "visibility": "personal",
            },
        ],
    )
    monkeypatch.setattr(
        compass_update,
        "fetch_active_contracts",
        lambda: {"sg-writing": MEMBER_CONTRACT, "sg-finance": MEMBER_CONTRACT},
    )
    monkeypatch.setattr(compass_update, "sync_compass_tasks", lambda *a: 0)
    path = tmp_path / "Compass.md"
    monkeypatch.setattr(
        sys, "argv", ["compass-update.py", "--compass-path", str(path), "list"]
    )

    assert compass_update.main() == 0

    out = capsys.readouterr().out
    assert "  • sg-adoption — Adopt Shared Goals\n    Bring it to your team." in out
    assert "  • sg-writing — Writing Personal WTD text (joined)" in out
    assert "  • sg-finance — Finance skills (joined, private)" in out
    assert "  • sg-homelab — Homelab (private)" in out
    assert out.count("(joined, private)") == 1
    assert not path.exists()


def test_main_join_takes_the_members_usual_values_as_defaults(tmp_path, monkeypatch):
    """The values the member already uses most are the defaults of the two
    questions: a blank answer keeps them. With no Contract yet the cadence
    defaults to weekly and the dimension is asked."""
    import sys

    path = tmp_path / "Compass.md"
    path.write_text("# Compass\n\n## Day Notes\n\n", encoding="utf-8")
    asks: list = []

    def blank(prompt=""):
        asks.append(prompt)
        return ""

    monkeypatch.setattr("builtins.input", blank)
    monkeypatch.setattr(
        sgp, "urlopen", lambda request, timeout=0: _FakeResponse(200, {"ok": True})
    )
    monkeypatch.setattr(sgp, "load_env_file", lambda: None)
    monkeypatch.setenv("SHARED_GOALS_API_BASE_URL", "https://sg.example")
    monkeypatch.setenv("SHARED_GOALS_AGENT_KEY_ID", "test-key")
    monkeypatch.setattr(sgp.sys.stdin, "isatty", lambda: True, raising=False)
    monkeypatch.setattr(compass_update, "sync_compass_tasks", lambda *a: 0)
    monkeypatch.setattr(
        compass_update, "fetch_platform_shared_goals", lambda: _payload(_goal())
    )
    monkeypatch.setattr(
        compass_update,
        "fetch_active_contracts",
        lambda: {
            "a": {"dimension": "will", "cadence": "daily"},
            "b": {"dimension": "faith", "cadence": "weekly"},
            "c": {"dimension": "faith", "cadence": "weekly"},
        },
    )
    monkeypatch.setattr(
        sys,
        "argv",
        ["compass-update.py", "--compass-path", str(path), "join", "sg-new"],
    )

    assert compass_update.main() == 0

    # The question itself names the default; a blank answer keeps it.
    assert len(asks) == 2
    assert asks[0].startswith(
        "Contract dimension (faith | will | feeling | mind) (faith): "
    )
    assert (
        asks[1]
        == "Contract cadence (daily | weekly | monthly | occasionally) (weekly): "
    )


def test_main_join_sends_one_contract_and_continues_the_routine(tmp_path, monkeypatch):
    """A join is one Contract and nothing else: no Commit is created for it.
    Then the routine continues as usual: the questions run on the person's
    file, and Compass.md is written from a feed that shows the new goal."""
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
        calls.append(
            (
                getattr(request, "method", "GET"),
                json.loads(request.data or b"null"),
                request.full_url,
            )
        )
        return _FakeResponse(200, {"ok": True})

    monkeypatch.setattr(sgp, "urlopen", fake_urlopen)
    monkeypatch.setattr(sgp, "load_env_file", lambda: None)
    monkeypatch.setattr(compass_update, "fetch_active_contracts", dict)
    # The harness shell may already carry real platform values and .env loading
    # is stubbed, so the test's own env must be set explicitly.
    monkeypatch.setenv("SHARED_GOALS_API_BASE_URL", "https://sg.example")
    monkeypatch.setenv("SHARED_GOALS_AGENT_KEY_ID", "test-key")

    fetches: list[int] = []

    def fake_fetch():
        fetches.append(1)
        # The flow creates no Commit here, so the feed is read once.
        assert len(fetches) == 1, "one fetch per run when the sync creates no commits"
        return _payload(joined_goal)

    seen: dict[str, object] = {}

    def fake_sync(p, payload, ui):
        # The commit flow reads the person's file before the render: the note
        # is still what the person last had when the questions run.
        seen["text"] = p.read_text(encoding="utf-8")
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
    assert posts[0][1] == {
        "cadence": "weekly",
        "time_minutes": 30,
        "dimension": "mind",
        "user_approved": True,
    }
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

    def fake_urlopen(request, timeout=0):
        raise HTTPError(
            request.full_url, 403, "Forbidden", {}, io.BytesIO(b"goal is not joinable")
        )

    monkeypatch.setattr(sgp, "urlopen", fake_urlopen)
    monkeypatch.setattr(sgp, "load_env_file", lambda: None)
    monkeypatch.setattr(compass_update, "fetch_active_contracts", dict)

    def fail_fetch():
        raise AssertionError("the routine must stop after a rejected join")

    monkeypatch.setattr(compass_update, "fetch_platform_shared_goals", fail_fetch)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "compass-update.py",
            "--compass-path",
            str(path),
            "join",
            "sg-x",
            "--dimension",
            "mind",
            "--cadence",
            "weekly",
        ],
    )

    assert compass_update.main() == 1
    err = capsys.readouterr().err
    assert "Join failed" in err
    assert "goal is not joinable" in err


def test_main_join_without_terminal_requires_only_the_dimension(monkeypatch, capsys):
    import sys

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
    monkeypatch.setattr(
        compass_update.sys.stdin, "isatty", NotATty.isatty, raising=False
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "compass-update.py",
            "--compass-path",
            "/tmp/Compass.md",
            "join",
            "sg-x",
            "--cadence",
            "weekly",
        ],
    )

    assert compass_update.main() == 1
    err = capsys.readouterr().err
    assert "dimension" in err
    assert "faith | will | feeling | mind" in err

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "compass-update.py",
            "--compass-path",
            "/tmp/Compass.md",
            "join",
            "sg-x",
            "--dimension",
            "mind",
        ],
    )
    # With a dimension and no cadence, the default (weekly for a member without
    # a Contract) completes the request, and it is sent.
    sent: list = []

    def record(request, timeout=0):
        sent.append(
            (getattr(request, "method", "GET"), json.loads(request.data or b"null"))
        )
        return _FakeResponse(200, {"ok": True})

    monkeypatch.setattr(sgp, "urlopen", record)
    monkeypatch.setattr(compass_update, "fetch_active_contracts", dict)
    monkeypatch.setattr(
        compass_update, "fetch_platform_shared_goals", lambda: _payload(_goal())
    )
    monkeypatch.setattr(compass_update, "sync_compass_tasks", lambda *a: 0)
    assert compass_update.main() == 0
    posts = [(method, body) for method, body in sent if method == "POST"]
    assert [(method, body["cadence"]) for method, body in posts] == [("POST", "weekly")]


def test_main_join_asks_missing_values_before_sending(tmp_path, monkeypatch):
    """On a terminal, missing values are asked (with the allowed values listed)
    before anything is sent."""
    import sys

    path = tmp_path / "Compass.md"
    path.write_text("# Compass\n\n## Day Notes\n", encoding="utf-8")

    events: list[str] = []
    answers = iter(["mind", "daily"])

    def recording(prompt, default=None):
        events.append(f"ask:{prompt}")
        return next(answers)

    monkeypatch.setattr("builtins.input", recording)

    def fake_urlopen(request, timeout=0):
        events.append(f"send:{getattr(request, 'method', 'GET')}:{request.full_url}")
        return _FakeResponse(200, {"ok": True})

    monkeypatch.setattr(sgp, "urlopen", fake_urlopen)
    monkeypatch.setattr(sgp, "load_env_file", lambda: None)
    monkeypatch.setattr(compass_update, "fetch_active_contracts", dict)
    monkeypatch.setenv("SHARED_GOALS_API_BASE_URL", "https://sg.example")
    monkeypatch.setenv("SHARED_GOALS_AGENT_KEY_ID", "test-key")
    # Patch the attribute, not the `sys.stdin` object: the `platform` fixture
    # (from earlier tests) patched isatty on the original stdin object, and
    # replacing stdin would leave that restoration dangling.
    monkeypatch.setattr(sgp.sys.stdin, "isatty", lambda: True, raising=False)

    payload = _payload(
        {"goal_id": "sg-new", "goal_title": "New Goal", "next_step_text": "First step"}
    )
    monkeypatch.setattr(compass_update, "fetch_platform_shared_goals", lambda: payload)
    monkeypatch.setattr(compass_update, "sync_compass_tasks", lambda *a: 0)
    monkeypatch.setattr(
        sys,
        "argv",
        ["compass-update.py", "--compass-path", str(path), "join", "sg-new"],
    )

    assert compass_update.main() == 0
    assert any(
        "dimension" in e and "faith | will | feeling | mind" in e
        for e in events
        if e.startswith("ask:")
    )
    assert any(
        "cadence" in e and "daily | weekly | monthly | occasionally" in e
        for e in events
        if e.startswith("ask:")
    )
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
    monkeypatch.setattr(
        compass_update,
        "fetch_platform_shared_goals",
        lambda: {"dimensions": [], "drafts": []},
    )
    monkeypatch.setattr(
        sys,
        "argv",
        ["compass-update.py", "--env-file", str(env), "--no-sync-completed"],
    )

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


def test_a_number_without_a_partner_subscribes_to_nothing(
    platform, monkeypatch, capsys
):
    _join_with_partners(platform, monkeypatch, [AGENT_FORGE], answer="9")

    assert compass_update.main() == 0
    assert not any("subscription" in call[2] for call in platform)
    assert "No partner with the number 9." in capsys.readouterr().out


def test_without_a_terminal_sg_asks_nothing_and_sends_nothing(
    platform, tmp_path, monkeypatch, capsys
):
    """The sync core asks nothing without a terminal (a script, a cron job):
    no Commit is sent, and Compass.md is written from the platform."""
    import sys

    path = tmp_path / "Compass.md"
    _write_compass(path, "- [x] Wrote a draft.", "- [ ] Rewrite the opening.")
    monkeypatch.setattr(sgp.sys.stdin, "isatty", lambda: False)
    monkeypatch.setattr(
        compass_update, "fetch_platform_shared_goals", lambda: _payload(_goal())
    )
    monkeypatch.setattr(sys, "argv", ["compass-update.py", "--compass-path", str(path)])

    assert compass_update.main() == 0

    assert not any(method == "POST" for method, _, _ in platform)
    assert "Rewrite the opening." in path.read_text()
    assert "Create this Commit?" not in capsys.readouterr().out


def test_a_goal_already_joined_gets_no_second_contract(
    platform, tmp_path, monkeypatch, capsys
):
    """A member who runs `sg join` on a goal they already joined gets a second
    Contract, and a second line in Compass.md. The join says so and sends
    nothing; the routine still runs."""
    import sys

    path = tmp_path / "Compass.md"
    path.write_text("# Compass\n\n## Day Notes\n\n", encoding="utf-8")
    monkeypatch.setattr(
        compass_update,
        "fetch_active_contracts",
        lambda: {"sg-new": {"dimension": "faith", "cadence": "weekly"}},
    )
    monkeypatch.setattr(
        compass_update, "fetch_platform_shared_goals", lambda: _payload(_goal())
    )
    monkeypatch.setattr(compass_update, "sync_compass_tasks", lambda *a: 0)
    monkeypatch.setattr(
        sys,
        "argv",
        ["compass-update.py", "--compass-path", str(path), "join", "sg-new"],
    )

    assert compass_update.main() == 0

    assert not any(method == "POST" for method, _, _ in platform)
    assert "You already joined #sg-new (faith, weekly)." in capsys.readouterr().out
