"""Order of goals inside a sphere and of next steps inside a goal in Compass.md.

Spheres keep the platform's hunger order; the person's arrangement of goals
within a sphere and of next steps within a goal survives a sync.
Importable standalone: ``uv run pytest test_compass_order.py -q``.
"""

from __future__ import annotations

import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import shared_goals_platform as sgp


def _goal(gid: str, title: str, *steps: str, instructions: list | None = None) -> dict:
    return {
        "goal_id": gid,
        "goal_tag": f"#{gid}",
        "goal_title": title,
        "next_step_text": "\n".join(steps),
        "instructions": instructions or [],
    }


def _instruction(iid: str, title: str) -> dict:
    return {
        "instruction_id": iid,
        "partner_id": "p1",
        "title": title,
        "body": "do it",
        "status": "accepted",
    }


def _payload(*spheres: tuple[str, list[dict]]) -> dict:
    order = [name for name, _ in spheres]
    return {
        "dimension_order": order,
        "dimensions": [
            {
                "dimension": name,
                "last_fed_at": None,
                "goals": goals,
            }
            for name, goals in spheres
        ],
    }


def _sync(tmp_path: Path, before: str, payload: dict) -> str:
    path = tmp_path / "Compass.md"
    path.write_text(before, encoding="utf-8")
    sgp.update_compass_markdown(payload, path)
    return path.read_text(encoding="utf-8")


def _section(text: str) -> str:
    start = text.index("# Shared Goals\n")
    rest = text[start + len("# Shared Goals\n"):]
    end = rest.find("\n# ")
    return rest[:end] if end != -1 else rest


def _sphere_part(section: str, label: str, next_label: str | None = None) -> str:
    start = section.index(f"## {label} ")
    if next_label is None:
        return section[start:]
    end = section.index(f"## {next_label} ", start)
    return section[start:end]


def test_spheres_follow_hunger_order_while_goals_keep_personal_order(tmp_path):
    before = """# Shared Goals

## Will (never)

- **Second #g-b hunger:5d**
  - [ ] b1 #g-b

- **First #g-a hunger:5d**
  - [ ] a1 #g-a

## Faith (2d)

- **F #g-f hunger:2d**
  - [ ] f1 #g-f

# My Notes

mine
"""
    payload = _payload(
        ("faith", [_goal("g-f", "F", "f1")]),
        (
            "will",
            [
                _goal("g-a", "First", "a1"),
                _goal("g-b", "Second", "b1"),
                _goal("g-new", "Just joined", "n1"),
            ],
        ),
    )

    text = _sync(tmp_path, before, payload)
    section = _section(text)

    # Spheres in platform hunger order, not the person's Will-before-Faith.
    assert section.index("## Faith ") < section.index("## Will ")
    will = _sphere_part(section, "Will")
    # Goals in the person's order inside Will; a new goal at the end of Will.
    assert will.index("#g-b hunger:") < will.index("#g-a hunger:")
    assert will.index("#g-a hunger:") < will.index("#g-new hunger:")
    assert "# My Notes" in text


def test_next_steps_keep_personal_order_and_new_tasks_go_last(tmp_path):
    ins_old = _instruction("i-old", "Old instruction")
    ins_new = _instruction("i-new", "New instruction")
    ins_mid = _instruction("i-mid", "Middle instruction")
    before = f"""# Shared Goals

## Mind (never)

- **M #g-m hunger:3d**
  - [ ] {sgp.instruction_step_text(ins_old)} #g-m
  - [ ] step two #g-m
  - [ ] {sgp.instruction_step_text(ins_mid)} #g-m
  - [ ] step one #g-m
"""
    payload = _payload(
        (
            "mind",
            [
                _goal(
                    "g-m",
                    "M",
                    "step one",
                    "step two",
                    "step three (new)",
                    instructions=[ins_mid, ins_old, ins_new],
                )
            ],
        )
    )

    text = _sync(tmp_path, before, payload)
    section = _section(text)
    part = _sphere_part(section, "Mind")

    order = [
        part.index("Instruction from p1 — Old instruction"),
        part.index("step two #g-m"),
        part.index("Instruction from p1 — Middle instruction"),
        part.index("step one #g-m"),
    ]
    assert order == sorted(order)
    # Tasks unknown to the file go after all kept tasks, in platform order.
    assert part.index("step one #g-m") < part.index("step three (new) #g-m")
    assert part.index("step three (new) #g-m") < part.index(
        "Instruction from p1 — New instruction"
    )


def test_hunger_counter_change_keeps_task_order_and_done_tasks_stay_gone(tmp_path):
    before = """# Shared Goals

## Mind (10d)

- **M #g-m hunger:10d**
  - [ ] third #g-m
  - [x] done and committed #g-m
  - [ ] first #g-m
"""
    # After the commit the platform reports a fresh hunger and a new next step.
    payload = _payload(("mind", [_goal("g-m", "M", "first", "fresh after commit")]))

    part = _sphere_part(_section(_sync(tmp_path, before, payload)), "Mind")

    assert "done and committed" not in part
    assert part.index("first #g-m") < part.index("fresh after commit #g-m")


def test_a_goal_stays_in_its_contract_sphere_even_if_moved_in_compass(tmp_path):
    before = """# Shared Goals

## Faith (never)

- **Mind goal #g-m hunger:never**
  - [ ] m1 #g-m
"""
    payload = _payload(
        ("faith", [_goal("g-f", "Faith goal", "f1")]),
        ("mind", [_goal("g-m", "Mind goal", "m1")]),
    )

    section = _section(_sync(tmp_path, before, payload))

    assert "#g-m" not in _sphere_part(section, "Faith", "Mind")
    assert "#g-m" in _sphere_part(section, "Mind")


def test_a_new_note_keeps_platform_order_for_goals_and_tasks(tmp_path):
    payload = _payload(
        ("mind", [_goal("g-m", "M", "first", "second"), _goal("g-m2", "M2", "x")])
    )
    path = tmp_path / "Compass.md"

    sgp.update_compass_markdown(payload, path)
    section = _section(path.read_text(encoding="utf-8"))

    assert section.index("#g-m hunger:") < section.index("#g-m2 hunger:")
    assert section.index("first #g-m") < section.index("second #g-m")
