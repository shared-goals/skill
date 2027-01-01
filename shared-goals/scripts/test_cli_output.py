"""Terminal list output: one shared formatting home for `sg` lists.

Modules are imported inside tests on purpose: sibling test modules overwrite
`sys.modules["shared_goals_platform"]` at collection time, and importing
`compass-update` earlier at collection would bind it to another instance.
Lazy imports leave collection exactly as it is without this file.
"""

import importlib


def test_goal_bullet_formats_id_title_and_marks():
    import shared_goals_platform as sgp

    joined = {"sg-writing", "sg-finance"}
    assert sgp.goal_bullet(
        {"goal_id": "sg-writing", "title": "Writing Personal WTD text"},
        joined,
    ) == "  • sg-writing — Writing Personal WTD text (joined)"
    assert (
        sgp.goal_bullet(
            {"goal_id": "sg-finance", "title": "Finance", "visibility": "personal"},
            joined,
        )
        == "  • sg-finance — Finance (joined, private)"
    )
    assert (
        sgp.goal_bullet(
            {"goal_id": "sg-homelab", "title": "Homelab", "visibility": "personal"},
            joined,
        )
        == "  • sg-homelab — Homelab (private)"
    )


def test_indented_block_treats_none_like_an_empty_description():
    import shared_goals_platform as sgp

    assert sgp.indented_block(None) == "    (no description)"
    assert sgp.indented_block("  ", "     ") == "     (no description)"


def test_entry_blocks_separate_items_with_one_blank_line_without_a_tail():
    import shared_goals_platform as sgp

    text = sgp.entry_blocks(
        [("  • a — A", "First description."), ("  • b — B", None)]
    )
    assert text == (
        "  • a — A\n    First description.\n\n  • b — B\n    (no description)"
    )
    assert not text.startswith("\n")
    assert not text.endswith("\n")


def test_show_goals_has_clean_spacing_between_and_after_items(capsys):
    compass_update = importlib.import_module("compass-update")
    goals = [
        {
            "goal_id": "sg-adoption",
            "title": "Adopt Shared Goals",
            "description": "Bring it to your team.",
            "visibility": "public",
        },
        {
            "goal_id": "sg-writing",
            "title": "Write",
            "description": "Write a text.",
            "visibility": "public",
        },
    ]
    compass_update.TerminalUI().show_goals(goals, {"sg-writing"})

    out = capsys.readouterr().out
    assert (
        out.startswith("  • sg-adoption — Adopt Shared Goals\n    Bring it to your team.\n\n")
    )
    assert out.endswith("  • sg-writing — Write (joined)\n    Write a text.\n")
    assert not out.endswith("\n\n")


def test_offer_partners_separates_partners_like_goals(monkeypatch, capsys):
    compass_update = importlib.import_module("compass-update")
    monkeypatch.setattr(
        compass_update,
        "fetch_goal_partners",
        lambda _goal_id: [
            {"partner_id": "forge", "name": "First", "description": "One desc."},
            {"partner_id": "robbo", "name": "Second", "description": None},
        ],
    )
    monkeypatch.setattr(compass_update.sys.stdin, "isatty", lambda: False, raising=False)

    compass_update.offer_partners(compass_update.TerminalUI(), "c-1", "sg-one")

    out = capsys.readouterr().out
    assert (
        "  1. First\n     One desc.\n\n  2. Second\n     (no description)\n" in out
    )
