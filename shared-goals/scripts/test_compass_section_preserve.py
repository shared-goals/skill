"""Tests for Compass.md section preservation and quick-task planning commits.

Importable standalone: ``uv run pytest test_compass_section_preserve.py -q``
must be green on its own, without the repo-level conftest fixtures.
"""

from __future__ import annotations

import builtins
import importlib.util
import sys
import tempfile
import types
from pathlib import Path
from typing import ClassVar
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


def _load_script(filename: str):
    """Load a dash-named script module by file path (same trick as test_daily_compass)."""
    path = SCRIPTS_DIR / filename
    name = path.stem.replace("-", "_")
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


sg = _load_script("shared_goals_platform.py")
compass_update = _load_script("compass-update.py")


# --- canonical payload fixtures -------------------------------------------------
# One contract shape, defined once: a goal is (goal_tag, title, platform next
# steps); a payload is one `mind` dimension over a goal list. Everything below
# is a named combination of those two builders — a file body and the payload
# that matches it are built from the same goal specs, so "payload matches file"
# is structural instead of hand-copied twice.


def _goal_spec(goal_tag: str, goal_title: str, *steps: str) -> dict:
    return {
        "goal_tag": goal_tag,
        "goal_title": goal_title,
        "next_step_text": "\n".join(steps),
    }


def _payload_from_goal_specs(*specs: dict) -> dict:
    return {
        "dimensions": [
            {
                "dimension": "mind",
                "last_fed_at": "2026-11-20T00:00:00+00:00",
                "goals": list(specs),
            }
        ]
    }


HOMELAB_COMPLETED = _goal_spec(
    "#sg-homelab", "Homelab", "Platform step one", "Platform step two"
)
FINANCE_PLANNING = _goal_spec("#sg-finance", "Finance", "Platform budget review")
MUSIC_PLANNING = _goal_spec("#sg-music", "Music", "Organize library")

# Homelab-only payload: the section renderer and the planning-sync tests steer it.
PAYLOAD = _payload_from_goal_specs(HOMELAB_COMPLETED)

# Default contract ids, keyed by goal_id (one place maps tag -> contract).
CONTRACT_IDS = {"#sg-homelab": "c-home", "#sg-finance": "c-1"}


def _contracts(*goal_tags: str) -> dict:
    """Active-contracts map for the given goal tags, ids from CONTRACT_IDS."""
    fallback = {"#sg-homelab": "c-home", "#sg-finance": "c-1", "#sg-music": "c-music"}
    return {
        tag.lstrip("#"): {"contract_id": CONTRACT_IDS.get(tag, fallback[tag])}
        for tag in goal_tags
    }


def _goal_headline(spec: dict, hunger: str | None, *, bold: bool = True) -> str:
    title = str(spec["goal_title"])
    tag = str(spec["goal_tag"])
    # A goal with hunger=None renders bare: `- Title #tag`, no hunger suffix.
    body = f"{title} {tag}" + (
        f" hunger:{hunger if hunger is not None else '0d'}" if hunger != "never" else ""
    )
    return f"- **{body}**" if bold else f"- {body}"


def _goal_task_lines(spec: dict, *, checked: tuple[int, ...] = ()) -> list[str]:
    tag = str(spec["goal_tag"])
    steps = [s for s in str(spec["next_step_text"]).split("\n") if s]
    return [
        f"  - [{'x' if i in checked else ' '}] {step} {tag}"
        for i, step in enumerate(steps)
    ]


def _dimension(
    name: str,
    *specs: dict,
    hunger: str | None = None,
    checked: tuple[int, ...] = (),
    bold: bool = True,
) -> list[str]:
    """One `## Name (hunger)` block; hunger=None means the block has no hunger."""
    label = name.capitalize()
    lines = [f"## {label}{'' if hunger is None else f' ({hunger})'}", ""]
    for spec in specs:
        lines.append(_goal_headline(spec, hunger, bold=bold))
        lines.extend(_goal_task_lines(spec, checked=checked))
    return lines


def _shared_goals_section(*blocks: list[str]) -> str:
    return "\n".join(
        ["# Shared Goals", "", *[line for block in blocks for line in block], ""]
    )


# --- file bodies, built from the goal specs above -----------------------------


# Every goal headline is bold except EMPTY_GOAL (bare, and no task lines).
# "never" hunger renders as `hunger:0d`, matching how the renderer spells it.
def _with_extra(block: list[str], *lines: str) -> list[str]:
    """Append raw (non-platform) lines to a dimension block."""
    return [*block, *lines]


# One completed homelab step + a line that is not a platform next step.
SHARED_GOALS_WITH_USER_LINE = _shared_goals_section(
    # homelab: one completed step, one platform step, plus a foreign line; the
    # finance goal carries a local-only step, so detection has something to find.
    _with_extra(
        _dimension("mind", HOMELAB_COMPLETED, hunger="2d", checked=(0,)),
        "  - [ ] My extra line #sg-homelab",
    ),
    _dimension("faith", _goal_spec("#sg-finance", "Finance", "Plan budget")),
    _dimension("will", MUSIC_PLANNING, hunger="never"),
    # An empty goal, bare headline, no task lines — the parser must drop it.
    _dimension("feeling", _goal_spec("#sg-empty", "Empty"), hunger=None, bold=False),
)

# Same three goals, no foreign line: every file line is a platform step.
SHARED_GOALS_COMPLETED_CLEAN = _shared_goals_section(
    _dimension("mind", HOMELAB_COMPLETED, hunger="2d", checked=(0,)),
    _dimension("faith", FINANCE_PLANNING),
    _dimension("will", MUSIC_PLANNING, hunger="never"),
    # An empty goal, bare headline, no task lines — the parser must drop it.
    _dimension("feeling", _goal_spec("#sg-empty", "Empty"), hunger=None, bold=False),
)

# Payload matching SHARED_GOALS_COMPLETED_CLEAN exactly: every file line of every
# goal is a platform step, so user-added-line detection must report nothing.
COMPLETED_CLEAN_PAYLOAD = _payload_from_goal_specs(
    HOMELAB_COMPLETED, FINANCE_PLANNING, MUSIC_PLANNING
)

# Single planning-only goal (finance), no completed items.
PLANNING_ONLY_GOAL_FILE = (
    _shared_goals_section(
        _with_extra(
            _dimension("mind", FINANCE_PLANNING), "  - [ ] Add quick backup #sg-finance"
        )
    )
    + "\n"
)  # the original fixture ended with an extra blank line; pinned as-is


def _payload_with_contract() -> dict:
    """Payload for the finance planning-pair: the platform offers only ONE of the
    goal's two file lines (PLANNING_ONLY_GOAL_FILE), so the other is user-added.
    Named accessor kept because several tests steer it as the sync payload.
    """
    return _payload_from_goal_specs(FINANCE_PLANNING)


# ---------------------------------------------------------------------------

# Representative Compass.md: preamble, generated sections (stale content), and
# three user-owned sections around/below them.
EXISTING_FILE = "\n".join(  # noqa: FLY002
    [
        "# My Compass",
        "",
        "Preamble line one.",
        "Preamble line two.",
        "",
        "## Day Notes",
        "",
        "- [ ] Stale day note",
        "",
        "## Journal",
        "",
        "Today I learned that things are preserved.",
        "",
        "# Shared Goals",
        "",
        "## Mind (3d)",
        "",
        "- **Old Goal #sg-oldgoal hunger:9d**",
        "  - [x] Old completed line #sg-oldgoal",
        "",
        "## Quick Tasks",
        "",
        "- [ ] Existing quick task",
        "- [ ] Another existing quick task",
        "",
        "## Notes Archive",
        "",
        "Old notes, kept verbatim.",
        "",
    ]
)


# ---------------------------------------------------------------------------
# Task 1 — section-aware update_compass_markdown
# ---------------------------------------------------------------------------


def test_user_section_survives_byte_identical_while_generated_sections_are_replaced() -> (
    None
):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "Compass.md"
        path.write_text(EXISTING_FILE, encoding="utf-8")

        sg.update_compass_markdown(PAYLOAD, path)
        text = path.read_text(encoding="utf-8")

        user_section = "## Quick Tasks\n\n- [ ] Existing quick task\n- [ ] Another existing quick task\n"
        assert user_section in text
        # the generated section really was replaced
        assert "- **Old Goal #sg-oldgoal hunger:9d**" not in text
        assert "- **Homelab #sg-homelab hunger:" in text
        # a non-generated section keeps its body verbatim, in place
        assert "## Day Notes\n\n- [ ] Stale day note\n" in text
        assert text.index("## Day Notes\n\n- [ ] Stale day note\n") < text.index(
            "## Journal"
        )


def test_preamble_before_first_heading_survives() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "Compass.md"
        path.write_text(EXISTING_FILE, encoding="utf-8")

        sg.update_compass_markdown(PAYLOAD, path)
        text = path.read_text(encoding="utf-8")

        assert text.startswith(
            "# My Compass\n\nPreamble line one.\nPreamble line two.\n"
        )
        assert text.index("# My Compass") < text.index("# Shared Goals")


def test_several_user_sections_keep_relative_order() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "Compass.md"
        path.write_text(EXISTING_FILE, encoding="utf-8")

        sg.update_compass_markdown(PAYLOAD, path)
        text = path.read_text(encoding="utf-8")

        assert text.index("## Journal") < text.index("## Quick Tasks")
        assert text.index("## Quick Tasks") < text.index("## Notes Archive")
        assert "Today I learned that things are preserved." in text
        assert "Old notes, kept verbatim." in text


def test_missing_generated_heading_is_inserted_before_first_user_section() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "Compass.md"
        path.write_text(
            "\n".join(  # noqa: FLY002
                [
                    "Preamble text.",
                    "",
                    "## Journal",
                    "",
                    "Journal body.",
                    "",
                    "## Quick Tasks",
                    "",
                    "- [ ] Quick one",
                    "",
                ]
            ),
            encoding="utf-8",
        )

        sg.update_compass_markdown(PAYLOAD, path)
        text = path.read_text(encoding="utf-8")

        # insertion order: preamble, # Shared Goals, then user sections as-is
        assert text.index("Preamble text.") < text.index("# Shared Goals")
        assert text.index("# Shared Goals") < text.index("## Journal")
        assert text.index("## Journal") < text.index("## Quick Tasks")
        assert "Journal body." in text
        assert "- [ ] Quick one" in text
        # `# Shared Goals` is the only top-level section: one inserted by the
        # writer, and the user's note has none of its own.
        assert [line for line in text.splitlines() if line.startswith("# ")] == [
            "# Shared Goals"
        ]


def test_existing_user_section_is_untouched_when_shared_goals_is_inserted() -> None:
    """A user section in a file that lacks `# Shared Goals` keeps its place
    and its body."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "Compass.md"
        path.write_text(
            "Preamble text.\n\n## Day Notes\n\n- [ ] Keep me note\n\n## Journal\n\nJournal body.\n",
            encoding="utf-8",
        )

        sg.update_compass_markdown(PAYLOAD, path)
        text = path.read_text(encoding="utf-8")

        assert "## Day Notes\n\n- [ ] Keep me note\n" in text
        assert text.count("## Day Notes") == 1
        # `# Shared Goals` is inserted at the top: after the preamble, before
        # the first `## ` section — and any user section is such a section.
        assert text.index("Preamble text.") < text.index("# Shared Goals")
        assert text.index("# Shared Goals") < text.index("## Day Notes")
        assert text.index("## Day Notes") < text.index("## Journal")
        assert "Journal body." in text


def test_user_section_only_file_keeps_it_and_gets_shared_goals_inserted() -> None:
    """A file consisting of a single user section keeps its body, and only
    `# Shared Goals` is inserted above it."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "Compass.md"
        path.write_text("## Day Notes\n\n- [ ] Keep me note\n", encoding="utf-8")

        sg.update_compass_markdown(PAYLOAD, path)
        text = path.read_text(encoding="utf-8")

        assert text.count("## Day Notes") == 1
        assert "- [ ] Keep me note" in text
        assert "# Shared Goals" in text
        # inserted before the first user section
        assert text.index("# Shared Goals") < text.index("## Day Notes")
        assert text.count("# Shared Goals") == 1
        assert "# Quick Tasks" not in text


def test_absent_file_bootstraps_with_quick_tasks_seed() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "Compass.md"
        assert not path.exists()

        sg.update_compass_markdown(PAYLOAD, path)
        text = path.read_text(encoding="utf-8")

        assert "# Shared Goals" in text
        assert "# Quick Tasks" in text
        assert len([line for line in text.splitlines() if line.startswith("# ")]) == 2
        assert text.index("# Shared Goals") < text.index("# Quick Tasks")
        # seeded empty section: no checkbox items under it
        quick_tail = text.split("# Quick Tasks", 1)[1]
        assert "- [ ]" not in quick_tail


def test_update_is_idempotent() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "Compass.md"
        path.write_text(EXISTING_FILE, encoding="utf-8")

        sg.update_compass_markdown(PAYLOAD, path)
        first = path.read_text(encoding="utf-8")
        sg.update_compass_markdown(PAYLOAD, path)
        second = path.read_text(encoding="utf-8")

        assert first == second


def test_resembling_user_heading_is_preserved() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "Compass.md"
        path.write_text(EXISTING_FILE, encoding="utf-8")

        sg.update_compass_markdown(PAYLOAD, path)
        text = path.read_text(encoding="utf-8")

        assert "## Notes Archive" in text
        assert "Old notes, kept verbatim." in text


# ---------------------------------------------------------------------------
# Task 2 — parse: incomplete-only goals
# ---------------------------------------------------------------------------

SHARED_GOALS_WITH_USER_LINE = "\n".join(  # noqa: FLY002
    [
        "# Shared Goals",
        "",
        "## Mind (2d)",
        "",
        "- **Homelab #sg-homelab hunger:2d**",
        "  - [x] Platform step one #sg-homelab",
        "  - [ ] Platform step two #sg-homelab",
        "  - [ ] My extra line #sg-homelab",
        "",
        "## Faith (1d)",
        "",
        "- **Finance #sg-finance hunger:1d**",
        "  - [ ] Plan budget #sg-finance",
        "",
        "## Will (never)",
        "",
        "- **Music #sg-music hunger:0d**",
        "  - [ ] Organize library #sg-music",
        "",
        "## Feeling (never)",
        "",
        "- **Empty #sg-empty hunger:0d**",
        "",
    ]
)

SHARED_GOALS_COMPLETED_CLEAN = "\n".join(  # noqa: FLY002
    [
        "# Shared Goals",
        "",
        "## Mind (2d)",
        "",
        "- Homelab #sg-homelab hunger:2d",
        "  - [x] Platform step one #sg-homelab",
        "  - [ ] Platform step two #sg-homelab",
        "",
        "## Faith (1d)",
        "",
        "- Finance #sg-finance hunger:1d",
        "  - [ ] Platform budget review #sg-finance",
        "",
        "## Will (never)",
        "",
        "- Music #sg-music hunger:0d",
        "  - [ ] Organize library #sg-music",
        "",
        "## Feeling (never)",
        "",
        "- Empty #sg-empty hunger:0d",
        "",
    ]
)


def test_parse_returns_incomplete_only_goals_and_drops_empty_goals() -> None:
    goals = sg.parse_completed_goals_from_compass_text(SHARED_GOALS_WITH_USER_LINE)
    by_id = {g["goal_id"]: g for g in goals}

    assert "sg-homelab" in by_id
    assert by_id["sg-homelab"]["completed"] == ["Platform step one"]
    assert by_id["sg-homelab"]["incomplete"] == ["Platform step two", "My extra line"]

    assert "sg-finance" in by_id
    assert by_id["sg-finance"]["completed"] == []
    assert by_id["sg-finance"]["incomplete"] == ["Plan budget"]

    # goal with neither completed nor incomplete items is not returned
    assert "sg-empty" not in by_id

    # output shape unchanged
    assert set(by_id["sg-finance"].keys()) == {
        "goal_tag",
        "goal_id",
        "goal_title",
        "completed",
        "incomplete",
    }


# ---------------------------------------------------------------------------
# Task 2 — detect_user_added_steps
# ---------------------------------------------------------------------------


def test_detect_user_added_steps_is_tag_and_order_insensitive() -> None:
    goals = sg.parse_completed_goals_from_compass_text(SHARED_GOALS_WITH_USER_LINE)
    added = sg.detect_user_added_steps(goals, PAYLOAD)

    # Only the genuinely foreign line is reported: the platform line is
    # recognized despite its appended tag, and goals absent from the payload
    # (finance/music) are not reported as user-added.
    assert added == {"sg-homelab": ["My extra line"]}


def test_detect_user_added_steps_empty_when_all_lines_are_platform_steps() -> None:
    goals = sg.parse_completed_goals_from_compass_text(SHARED_GOALS_WITH_USER_LINE)
    payload = {
        "dimensions": [
            {
                "dimension": "mind",
                "last_fed_at": "2026-11-20T00:00:00+00:00",
                "goals": [
                    {
                        "goal_tag": "#sg-homelab",
                        "goal_title": "Homelab",
                        "next_step_text": "Platform step two\nMy extra line\nPlatform step one",
                    }
                ],
            }
        ]
    }

    added = sg.detect_user_added_steps(goals, payload)

    assert added == {}


# ---------------------------------------------------------------------------
# Task 2 — move_lines_to_quick_tasks
# ---------------------------------------------------------------------------


def test_move_lines_appends_items_under_existing_quick_tasks_section() -> None:
    result = sg.move_lines_to_quick_tasks(EXISTING_FILE, ["My extra line"])

    assert "- [ ] My extra line" in result
    quick = result.split("## Quick Tasks", 1)[1].split("##", 1)[0]
    assert "- [ ] Existing quick task" in quick
    assert "- [ ] Another existing quick task" in quick
    assert "- [ ] My extra line" in quick
    assert quick.index("- [ ] Another existing quick task") < quick.index(
        "- [ ] My extra line"
    )
    # rest of the file untouched
    assert "Today I learned that things are preserved." in result


def test_move_lines_creates_section_at_end_of_file_when_absent() -> None:
    text = "# Preamble\n\n## Journal\n\nJournal body.\n"

    result = sg.move_lines_to_quick_tasks(text, ["Orphan one", "Orphan two"])

    assert result.index("## Journal") < result.index("# Quick Tasks")
    tail = result.split("# Quick Tasks", 1)[1]
    assert "- [ ] Orphan one" in tail
    assert "- [ ] Orphan two" in tail


def test_move_lines_with_empty_lines_leaves_text_unchanged() -> None:
    result = sg.move_lines_to_quick_tasks(EXISTING_FILE, [])
    assert result == EXISTING_FILE


# ---------------------------------------------------------------------------
# Task 2 — compass-update orchestration
# ---------------------------------------------------------------------------


class FakeConsole:
    def __init__(self) -> None:
        self.lines: list[str] = []

    def print(self, *args, **kwargs) -> None:
        self.lines.append(" ".join(str(a) for a in args))


_NO_ANSWER = object()


class FakeUI:
    """Scriptable `ui` for sg.sync_compass_tasks: canned answers + call logs.

    Consumes the test's own `answers` list in place — the old prompt fakes popped
    from it, and `assert answers == []` is the guard that no extra prompt was
    asked. The two "no edit" answers are only consumed on the plain branch:
    Rich's `Confirm.edit` takes the default without a keystroke when stdin is not
    a tty, so the list is sized by `compass_update.Confirm is None`.
    """

    def __init__(self, *, answers=None, console=None) -> None:
        self.answers = answers if answers is not None else []
        self.console = console
        self.lines: list[str] = []
        self.yes_no_prompts: list[str] = []
        self.yes_no_defaults: list[bool] = []
        self.minutes_calls: list[tuple[str, int | None]] = []
        # Explicit answer for optional_minutes; _NO_ANSWER means "user typed
        # nothing" (blank), which must resolve to the caller's `default`.
        self.minutes_answer = _NO_ANSWER
        self.happy_calls: list[str] = []
        self.preview_calls: list[tuple[str, str, str | None]] = []
        self.show_completed_calls: list[tuple[str, str, list[str], list[str]]] = []

    @staticmethod
    def _rich() -> bool:
        """Whether the Rich prompting path is live (same module-level flag the
        loaded scripts gate on, so the fake stays in step with them)."""
        return compass_update.Confirm is not None

    def _next(self, prompt: str) -> str:
        print(prompt, end=" ", flush=True)
        return str(self.answers.pop(0))

    def yes_no(self, prompt: str, default: bool = True) -> bool:
        self.yes_no_prompts.append(prompt)
        self.yes_no_defaults.append(default)
        if self._rich() and not self.answers:
            # Rich's Confirm.ask reads stdin; under pytest's capture that is an
            # OSError instead of the EOF->default fallback seen on a real pipe.
            # With no canned answer left the fake mirrors the intent of an
            # interactive-default: take the prompt's default.
            return default
        raw = self._next(prompt)
        if not raw:
            return default
        return raw.strip().lower() in {"y", "yes"}

    def optional_minutes(
        self, goal_title: str, *, default: int | None = None
    ) -> int | None:
        self.minutes_calls.append((goal_title, default))
        # Blank answer semantics: whatever `default` says. The old tests canned
        # this answer as None and never passed a default, so the old behaviour
        # (blank -> skip -> None) is what they keep seeing.
        if self.minutes_answer is not _NO_ANSWER:
            return self.minutes_answer
        return default

    def happy_moment(self, goal_title: str) -> str | None:
        self.happy_calls.append(goal_title)
        return None

    def commit_field_preview(
        self, goal_title: str, *, done: str, next_step: str | None
    ) -> tuple[str, str | None]:
        self.preview_calls.append((goal_title, done, next_step))
        if self._rich():
            # Mirror RichUI's non-tty behavior without touching stdin: Confirm
            # falls back to its default (no edit), which is what the canned
            # tests assert. An "edit" flow is covered by the RichUI unit test.
            self.yes_no_prompts.append("Edit done value?")
            self.yes_no_defaults.append(False)
            self.yes_no_prompts.append("Edit next step value?")
            self.yes_no_defaults.append(False)
            if self.console:
                self.console.print(
                    f"Commit preview for '{goal_title}': done={done!r} next_step={next_step!r}"
                )
            if self.answers and self.answers[0].lower() in {"y", "yes"}:
                self.answers.pop(0)
                done = self._next("New done value:").strip() or done
            if self.answers and self.answers[0].lower() in {"y", "yes"}:
                self.answers.pop(0)
                next_step = self._next("New next step value:").strip() or None
            return done, next_step

        print("-" * 60)
        print(f"Commit preview for '{goal_title}':")
        print("-" * 60)
        print("done:")
        print((done or "(empty)").strip())
        print()
        print("next step:")
        print((next_step or "(none)").strip())
        print("-" * 60)
        if self.yes_no("Edit done value?", default=False):
            raw = self._next("New done value:")
            if raw:
                done = raw
        if self.yes_no("Edit next step value?", default=False):
            next_step = self._next("New next step value:").strip() or None
        return done, next_step

    def note(self, message: str) -> None:
        self.lines.append(message)
        if self.console:
            self.console.print(message)

    def show_completed(
        self,
        goal_title: str,
        goal_tag: str,
        completed: list[str],
        incomplete: list[str],
    ) -> None:
        self.show_completed_calls.append((goal_title, goal_tag, completed, incomplete))


def _payload_with_contract() -> dict:
    return {
        "dimensions": [
            {
                "dimension": "mind",
                "last_fed_at": "2026-11-20T00:00:00+00:00",
                "goals": [
                    {
                        "goal_tag": "#sg-finance",
                        "goal_title": "Finance",
                        "next_step_text": "Platform budget review",
                    }
                ],
            }
        ]
    }


def test_sync_shows_candidate_lines_before_the_add_question() -> None:
    """The Add-N-lines question must not be about invisible content: the
    candidate lines are printed first, only then is the question asked."""

    class OrderUI(FakeUI):
        def __init__(self, answers):
            super().__init__(answers=answers)
            self.events = []

        def note(self, message):
            self.events.append(("note", message))
            super().note(message)

        def yes_no(self, prompt, default=True):
            self.events.append(("ask", prompt))
            return super().yes_no(prompt, default)

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "Compass.md"
        path.write_text(PLANNING_ONLY_GOAL_FILE, encoding="utf-8")
        ui = OrderUI(answers=["y"])

        with (
            mock.patch.object(
                sg, "fetch_active_contracts", return_value=_contracts("#sg-finance")
            ),
            mock.patch.object(sg, "create_commit"),
            mock.patch.object(sg.sys.stdin, "isatty", lambda: True),
        ):
            sg.sync_compass_tasks(path, _payload_with_contract(), ui)

        shown = [e for e in ui.events if e[0] == "note"]
        asked = [i for i, e in enumerate(ui.events) if e[0] == "ask"]
        assert shown, "no candidate lines were shown"
        assert "Add quick backup" in "\n".join(text for _, text in shown)
        # The lines appear before the first Add-question.
        first_note = ui.events.index(shown[0])
        assert first_note < asked[0]


def test_sync_prompts_and_creates_planning_commit_for_user_added_lines() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "Compass.md"
        path.write_text(PLANNING_ONLY_GOAL_FILE, encoding="utf-8")
        contracts = _contracts("#sg-finance")
        ui = FakeUI(answers=["y"])

        with (
            mock.patch.object(sg, "fetch_active_contracts", return_value=contracts),
            mock.patch.object(sg, "create_commit") as create,
            mock.patch.object(sg.sys.stdin, "isatty", lambda: True),
        ):
            created = sg.sync_compass_tasks(path, _payload_with_contract(), ui)

        assert created == 1
        create.assert_called_once()
        args, kwargs = create.call_args
        assert args[0] == "c-1"
        assert kwargs["done"] is None
        assert kwargs["kind"] == "planning"
        assert kwargs["next_step"] == "Platform budget review\nAdd quick backup"
        # blank minutes answer + planning default of 1 -> 1 minute recorded
        assert kwargs["time_minutes"] == 1
        assert kwargs["happy_moment"] is None
        assert kwargs["source_ref"] == sg.commit_source_ref(
            "sg-finance", [], ["Platform budget review", "Add quick backup"]
        )
        # exactly one prompt (the planning prompt): no minutes/happy prompts consumed
        assert ui.yes_no_prompts == ["Add 1 line(s) to 'Finance' next steps?"]
        assert ui.yes_no_defaults == [True]
        assert ui.minutes_calls == [("Finance", 1)]
        assert ui.happy_calls == []
        # Accepted planning commit: the line lives on the platform now, it must
        # NOT also be moved into # Quick Tasks (duplication regression guard).
        final_text = path.read_text(encoding="utf-8")
        assert "# Quick Tasks" not in final_text


def test_sync_declined_lines_move_to_quick_tasks() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "Compass.md"
        path.write_text(PLANNING_ONLY_GOAL_FILE, encoding="utf-8")
        contracts = _contracts("#sg-finance")
        ui = FakeUI(answers=["n"], console=FakeConsole())

        with (
            mock.patch.object(sg, "fetch_active_contracts", return_value=contracts),
            mock.patch.object(sg, "create_commit") as create,
            mock.patch.object(sg.sys.stdin, "isatty", lambda: True),
        ):
            created = sg.sync_compass_tasks(path, _payload_with_contract(), ui)

        assert created == 0
        create.assert_not_called()
        assert ui.yes_no_prompts == ["Add 1 line(s) to 'Finance' next steps?"]
        text = path.read_text(encoding="utf-8")
        assert "# Quick Tasks" in text
        quick = text.split("# Quick Tasks", 1)[1]
        # exactly ONE copy of the declined line in Quick Tasks (the move list is
        # pre-seeded — a second extend would duplicate it)
        assert quick.count("- [ ] Add quick backup") == 1
        assert any("Add quick backup" in line for line in ui.lines)


def test_sync_non_tty_moves_lines_with_notice_and_no_prompts() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "Compass.md"
        path.write_text(PLANNING_ONLY_GOAL_FILE, encoding="utf-8")
        contracts = _contracts("#sg-finance")
        ui = FakeUI(answers=[], console=FakeConsole())
        stdin_not_tty = types.SimpleNamespace(isatty=lambda: False)

        with (
            mock.patch.object(sg, "fetch_active_contracts", return_value=contracts),
            mock.patch.object(sg, "create_commit") as create,
            mock.patch.object(sg.sys, "stdin", stdin_not_tty),
        ):
            created = sg.sync_compass_tasks(path, _payload_with_contract(), ui)

        assert created == 0
        create.assert_not_called()
        assert ui.yes_no_prompts == []
        text = path.read_text(encoding="utf-8")
        assert "# Quick Tasks" in text
        assert "- [ ] Add quick backup" in text
        assert any("Add quick backup" in line for line in ui.lines)


def test_sync_completed_goal_flow_unchanged_and_does_not_offer_user_added_line() -> (
    None
):
    # No line of any goal is foreign to the platform payload, so the existing
    # completed-goal flow runs exactly as before: one commit for homelab, no
    # planning prompt for the planning-only goals, and no file write from the
    # sync step at all.
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "Compass.md"
        path.write_text(SHARED_GOALS_COMPLETED_CLEAN, encoding="utf-8")
        contracts = _contracts("#sg-homelab", "#sg-finance")
        # homelab: commit? y, edit done? n, edit next? n. Rich's Confirm.edit
        # takes the default without a keystroke when stdin is not a tty, so the
        # two "n" answers only reach input() on the plain branch.
        answers = ["y", "n", "n"] if compass_update.Confirm is None else ["y"]
        contract_ids: list[str] = []

        def fake_create(contract_id, **kwargs):
            contract_ids.append(contract_id)
            return {"ok": True}

        ui = FakeUI(answers=answers, console=FakeConsole())

        with (
            mock.patch.object(sg, "fetch_active_contracts", return_value=contracts),
            mock.patch.object(sg, "create_commit", side_effect=fake_create),
            mock.patch.object(sg.sys.stdin, "isatty", lambda: True),
        ):
            created = sg.sync_compass_tasks(path, COMPLETED_CLEAN_PAYLOAD, ui)

        assert created == 1
        assert contract_ids == ["c-home"]
        # answers are consumed from the canonical list, not FakeUI's copy
        assert answers == []
        # the music goal is planning-only but has no contract, so it is skipped
        # before any prompt; nothing was user-added, so nothing was moved.
        assert ui.yes_no_prompts == [
            "Create commit for this goal?",
            "Edit done value?",
            "Edit next step value?",
        ]
        assert ui.minutes_calls == [("Homelab", None)]
        assert ui.happy_calls == ["Homelab"]
        assert ui.preview_calls == [
            ("Homelab", "Platform step one", "Platform step two")
        ]
        assert path.read_text(encoding="utf-8") == SHARED_GOALS_COMPLETED_CLEAN


def test_main_prints_final_summary_line(capsys) -> None:
    """The run must end with one explicit success line: the operator reads
    the terminal after the flow and needs a single glance verdict."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "Compass.md"
        path.write_text(SHARED_GOALS_COMPLETED_CLEAN, encoding="utf-8")
        args = types.SimpleNamespace(
            command="compass",
            env_file=None,
            compass_path=str(path),
            no_sync_completed=True,
        )
        with (
            mock.patch.object(compass_update, "parse_args", return_value=args),
            mock.patch.object(
                compass_update,
                "fetch_platform_shared_goals",
                return_value={"dimensions": []},
            ),
            mock.patch.object(compass_update, "update_compass_markdown"),
            mock.patch.object(compass_update, "sync_compass_tasks", return_value=2),
        ):
            args.no_sync_completed = False
            exit_code = compass_update.main()
        printed = capsys.readouterr().out
        assert exit_code == 0
        assert "Shared Goals: 2 commit(s) created, Compass.md updated" in printed


def test_main_fetches_payload_before_syncing() -> None:
    calls: list[str] = []
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "Compass.md"
        path.write_text(SHARED_GOALS_WITH_USER_LINE, encoding="utf-8")
        args = types.SimpleNamespace(
            command="compass", compass_path=str(path), no_sync_completed=False
        )

        def fake_sync(path, payload, ui):
            calls.append("sync")
            assert isinstance(payload, dict)
            return 0

        with (
            mock.patch.object(compass_update, "parse_args", return_value=args),
            mock.patch.object(
                compass_update,
                "fetch_platform_shared_goals",
                side_effect=lambda: calls.append("fetch") or PAYLOAD,
            ),
            mock.patch.object(
                compass_update, "sync_compass_tasks", side_effect=fake_sync
            ),
            mock.patch.object(compass_update, "update_compass_markdown"),
        ):
            rc = compass_update.main()

        assert rc == 0
        assert calls == ["fetch", "sync"]


def test_main_refetches_payload_after_sync_creates_commits() -> None:
    """When the flow created a Commit, the feed is read again and the file is
    rendered from the REFRESHED payload, or freshly committed next steps
    vanish from Compass.md in the very run that created them."""
    old_payload = {"dimensions": []}
    new_payload = {
        "dimensions": [
            {
                "dimension": "mind",
                "goals": [
                    {
                        "goal_tag": "#sg-x",
                        "goal_title": "X",
                        "next_step_text": "fresh step",
                    }
                ],
            }
        ]
    }
    fetches = iter([old_payload, new_payload])
    rendered: list[object] = []
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "Compass.md"
        path.write_text(SHARED_GOALS_WITH_USER_LINE, encoding="utf-8")
        args = types.SimpleNamespace(
            command="compass", compass_path=str(path), no_sync_completed=False
        )

        with (
            mock.patch.object(compass_update, "parse_args", return_value=args),
            mock.patch.object(
                compass_update,
                "fetch_platform_shared_goals",
                side_effect=lambda: next(fetches),
            ),
            mock.patch.object(compass_update, "sync_compass_tasks", return_value=1),
            mock.patch.object(
                compass_update,
                "update_compass_markdown",
                side_effect=lambda payload, p, **kw: rendered.append(payload),
            ),
        ):
            rc = compass_update.main()

    assert rc == 0
    assert rendered == [new_payload]


def test_main_skips_refetch_when_sync_creates_no_commits() -> None:
    """No commits were created — the platform did not change, one fetch is enough."""
    the_payload = {"dimensions": []}
    fetch_count = []
    rendered: list[object] = []
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "Compass.md"
        path.write_text(SHARED_GOALS_WITH_USER_LINE, encoding="utf-8")
        args = types.SimpleNamespace(
            command="compass", compass_path=str(path), no_sync_completed=False
        )

        def fake_fetch() -> dict:
            fetch_count.append(1)
            return the_payload

        with (
            mock.patch.object(compass_update, "parse_args", return_value=args),
            mock.patch.object(
                compass_update, "fetch_platform_shared_goals", side_effect=fake_fetch
            ),
            mock.patch.object(compass_update, "sync_compass_tasks", return_value=0),
            mock.patch.object(
                compass_update,
                "update_compass_markdown",
                side_effect=lambda payload, p, **kw: rendered.append(payload),
            ),
        ):
            rc = compass_update.main()

    assert rc == 0
    assert len(fetch_count) == 1
    assert rendered == [the_payload]


def test_parse_strips_bold_markers_from_goal_title() -> None:
    parsed = sg.parse_completed_goals_from_compass_text(
        "# Shared Goals\n\n- **Photo #sg-photo hunger:2d**\n  - [ ] task #sg-photo\n"
    )
    assert parsed[0]["goal_title"] == "Photo"


def test_env_file_option_loads_workplace_env_before_fetch(
    monkeypatch, tmp_path
) -> None:
    """`--env-file` must feed the platform fetch: the vault-side flow runs in
    shells whose environment lacks the workplace .env, and fetch_platform falls
    back to the Hermes .env, which does not carry Shared Goals keys."""
    import argparse as _argparse
    import os as _os

    env_file = tmp_path / ".env"
    env_file.write_text(
        'SHARED_GOALS_API_BASE_URL="http://probe.example"\n'
        'SHARED_GOALS_AGENT_KEY_ID="probe-key"\n',
        encoding="utf-8",
    )
    monkeypatch.delenv("SHARED_GOALS_API_BASE_URL", raising=False)
    monkeypatch.delenv("SHARED_GOALS_AGENT_KEY_ID", raising=False)

    args = _argparse.Namespace(
        command="compass",
        env_file=str(env_file),
        compass_path=str(tmp_path / "Compass.md"),
        no_sync_completed=True,
    )
    captured: dict[str, str] = {}

    def fake_fetch() -> dict:
        captured["url"] = _os.environ.get("SHARED_GOALS_API_BASE_URL", "")
        captured["key"] = _os.environ.get("SHARED_GOALS_AGENT_KEY_ID", "")
        return {"dimensions": []}

    monkeypatch.setattr(compass_update, "parse_args", lambda: args)
    monkeypatch.setattr(compass_update, "fetch_platform_shared_goals", fake_fetch)
    monkeypatch.setattr(
        compass_update, "update_compass_markdown", lambda payload, path: None
    )

    assert compass_update.main() == 0
    assert captured == {"url": "http://probe.example", "key": "probe-key"}


def test_parse_accepts_any_content_line_under_a_goal() -> None:
    """Any non-empty line under a goal headline is a task — bullet, checkbox,
    tab indent or bare text. Nothing a user types under a goal may be silently
    invisible to the parser (and thus wiped by regeneration)."""
    parsed = sg.parse_completed_goals_from_compass_text(
        "# Shared Goals\n\n"
        "- **Homelab #sg-homelab hunger:77d**\n"
        "  - [ ] dashed checkbox task #sg-homelab\n"
        "\tbackup and monitor ruse mtproto with ssh tunnel\n"
        "remove sber ruse proxy?\n"
    )
    assert len(parsed) == 1
    assert parsed[0]["incomplete"] == [
        "dashed checkbox task",
        "backup and monitor ruse mtproto with ssh tunnel",
        "remove sber ruse proxy?",
    ]
    assert parsed[0]["completed"] == []


def test_parse_keeps_bare_text_tasks_outside_goal_blocks() -> None:
    """Bare text only becomes a task INSIDE a goal block; a stray line after a
    heading with no goal above must not materialize a goal."""
    parsed = sg.parse_completed_goals_from_compass_text(
        "# Shared Goals\n\n## Mind (2d)\n\n- No goals in this dimension.\n"
    )
    assert parsed == []


def test_parse_accepts_plain_dash_lines_as_tasks() -> None:
    """A line under a goal without a checkbox is still a task — the checkbox
    only marks completion. Users paste plain lines under goals."""
    parsed = sg.parse_completed_goals_from_compass_text(
        "# Shared Goals\n\n"
        "- **Photo #sg-photo hunger:2d**\n"
        "  - [ ] checkbox task #sg-photo\n"
        "- plain task without checkbox\n"
        "  - another plain line\n"
    )
    assert len(parsed) == 1
    assert parsed[0]["incomplete"] == [
        "checkbox task",
        "plain task without checkbox",
        "another plain line",
    ]
    assert parsed[0]["completed"] == []


def test_parse_ends_goal_block_at_headings() -> None:
    """A plain line after a dimension heading (e.g. "- No goals in this
    dimension.") must not attach to the previous goal's block."""
    parsed = sg.parse_completed_goals_from_compass_text(
        "# Shared Goals\n\n"
        "## Faith (1d)\n\n"
        "- **WTD text #sg-wtd-writing hunger:1d**\n"
        "  - [ ] real task #sg-wtd-writing\n"
        "\n"
        "## Mind (2d)\n\n"
        "- No goals in this dimension.\n"
    )
    assert len(parsed) == 1
    assert parsed[0]["goal_id"] == "sg-wtd-writing"
    assert parsed[0]["incomplete"] == ["real task"]


def test_main_keeps_none_payload_error_path() -> None:
    args = types.SimpleNamespace(
        command="compass",
        compass_path="/nonexistent/Compass.md",
        no_sync_completed=True,
    )
    with (
        mock.patch.object(compass_update, "parse_args", return_value=args),
        mock.patch.object(
            compass_update, "fetch_platform_shared_goals", return_value=None
        ),
    ):
        rc = compass_update.main()
    assert rc == 1


PLANNING_ONLY_GOAL_FILE = "\n".join(  # noqa: FLY002
    [
        "# Shared Goals",
        "",
        "## Mind (1d)",
        "",
        "- **Finance #sg-finance hunger:1d**",
        "  - [ ] Platform budget review #sg-finance",
        "  - [ ] Add quick backup #sg-finance",
        "",
    ]
)


def test_planning_commit_sends_planning_kind_and_minutes_default_one() -> None:
    # Planning is not reporting: the commit must be tagged `planning`, and the
    # minutes prompt must offer 1 as its blank default (a planning act still
    # costs about a minute of real attention).
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "Compass.md"
        path.write_text(PLANNING_ONLY_GOAL_FILE, encoding="utf-8")
        contracts = _contracts("#sg-finance")
        ui = FakeUI(answers=["y"])
        # blank answer -> default must win
        ui.minutes_answer = _NO_ANSWER

        with (
            mock.patch.object(sg, "fetch_active_contracts", return_value=contracts),
            mock.patch.object(sg, "create_commit") as create,
            mock.patch.object(sg.sys.stdin, "isatty", lambda: True),
        ):
            created = sg.sync_compass_tasks(path, _payload_with_contract(), ui)

        assert created == 1
        create.assert_called_once()
        args, kwargs = create.call_args
        assert args[0] == "c-1"
        assert kwargs["kind"] == "planning"
        assert kwargs["done"] is None
        assert kwargs["time_minutes"] == 1
        # the prompt itself was asked with default=1
        assert ui.minutes_calls == [("Finance", 1)]


def test_completed_commit_sends_report_kind_and_minutes_prompt_default_none() -> None:
    # The completed/report flow keeps today's semantics: kind=report and a blank
    # minutes answer means "skip" (None), never an invented 1.
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "Compass.md"
        path.write_text(SHARED_GOALS_COMPLETED_CLEAN, encoding="utf-8")
        contracts = _contracts("#sg-homelab", "#sg-finance")
        answers = ["y", "n", "n"] if compass_update.Confirm is None else ["y"]
        ui = FakeUI(answers=answers, console=FakeConsole())
        ui.minutes_answer = _NO_ANSWER

        with (
            mock.patch.object(sg, "fetch_active_contracts", return_value=contracts),
            mock.patch.object(sg, "create_commit") as create,
            mock.patch.object(sg.sys.stdin, "isatty", lambda: True),
        ):
            created = sg.sync_compass_tasks(path, COMPLETED_CLEAN_PAYLOAD, ui)

        assert created == 1
        create.assert_called_once()
        _args, kwargs = create.call_args
        assert kwargs["kind"] == "report"
        assert kwargs["done"] == "Platform step one"
        assert kwargs["time_minutes"] is None
        assert ui.minutes_calls == [("Homelab", None)]


def test_rich_ui_optional_minutes_blank_resolves_to_default() -> None:
    """Real RichUI adapter: blank input must yield the caller's default.

    Covers both branches of the adapter:
    - the Rich branch, exercised with stand-ins for `Prompt`/`IntPrompt` (rich is
      not installed in the uv env, so a real Rich object is unavailable);
    - the plain `input()` fallback branch, exercised for real — that is the
      branch actually shipped on a host without rich.
    """
    import contextlib
    import io

    console = FakeConsole()

    class PromptStub:
        """`Prompt.ask` stand-in: returns `answer`, records prompt + default."""

        answer: ClassVar[str] = ""
        calls: ClassVar[list[dict]] = []

        @classmethod
        def ask(cls, prompt, default=None, console=None, **kwargs):
            cls.calls.append({"prompt": prompt, "default": default})
            return cls.answer

    class IntPromptStub:
        """`IntPrompt` stand-in — only its truthiness gates the Rich branch."""

        @staticmethod
        def ask(prompt, default=None, console=None, **kwargs):
            raise AssertionError("the adapter prompts through Prompt, not IntPrompt")

    # The gate (`IntPrompt is not None`) and the call (`Prompt.ask`) are two
    # different symbols, so both must be swapped for the Rich branch to run.
    int_gate = mock.patch.object(compass_update, "IntPrompt", IntPromptStub)
    text_gate = mock.patch.object(compass_update, "Prompt", PromptStub)
    int_gate.__enter__()
    text_gate.__enter__()
    try:
        ui = compass_update.RichUI(console)
        ask_log = PromptStub.calls

        PromptStub.answer = "  "
        with contextlib.redirect_stdout(io.StringIO()):
            assert ui.optional_minutes("Finance", default=1) == 1
        assert "(blank = 1)" in ask_log[-1]["prompt"]

        # blank answer + no default -> skip (today's report semantics unchanged)
        PromptStub.answer = ""
        with contextlib.redirect_stdout(io.StringIO()):
            assert ui.optional_minutes("Finance") is None
        assert "(blank to skip)" in ask_log[-1]["prompt"]

        # non-numeric answer keeps today's "give up" behaviour: default wins
        PromptStub.answer = "ten"
        with contextlib.redirect_stdout(io.StringIO()):
            assert ui.optional_minutes("Finance", default=1) == 1
        with contextlib.redirect_stdout(io.StringIO()):
            assert ui.optional_minutes("Finance") is None

        # a real number beats the default
        PromptStub.answer = "7"
        with contextlib.redirect_stdout(io.StringIO()):
            assert ui.optional_minutes("Finance", default=1) == 7
        assert "(blank = 1)" in ask_log[-1]["prompt"]

        # a negative answer is clamped, as before
        PromptStub.answer = "-5"
        with contextlib.redirect_stdout(io.StringIO()):
            assert ui.optional_minutes("Finance", default=1) == 0
    finally:
        # Explicit unwinding: mock.patch.stopall() would tear down patches that
        # belong to the enclosing scope as well.
        text_gate.__exit__(None, None, None)
        int_gate.__exit__(None, None, None)

    # --- plain input() fallback branch, exercised for real when it is live ---
    if compass_update.Prompt is not None:
        # With rich installed the adapter never reaches input(); the Rich branch
        # above is the live one, so skip rather than fake an unreachable path.
        return
    with (
        mock.patch.object(builtins, "input", lambda prompt="": ""),
        contextlib.redirect_stdout(io.StringIO()),
    ):
        assert (
            compass_update.RichUI(console).optional_minutes("Finance", default=1) == 1
        )
        assert compass_update.RichUI(console).optional_minutes("Finance") is None
    with (
        mock.patch.object(builtins, "input", lambda prompt="": "7"),
        contextlib.redirect_stdout(io.StringIO()),
    ):
        assert (
            compass_update.RichUI(console).optional_minutes("Finance", default=1) == 7
        )
