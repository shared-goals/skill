#!/usr/bin/env python3
"""Tests for the .env reader/upserter (env_file.py).

The contract this module exists to serve: a workplace `.env` is user-owned, so
an upsert may only replace the one key it was asked about — everything else
(comments, blank lines, unrelated keys, their order) must survive verbatim.
"""

from __future__ import annotations

import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import env_file  # noqa: E402


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_load_reads_quoted_and_unquoted_values(tmp_path):
    path = tmp_path / ".env"
    path.write_text(
        'SHARED_GOALS_API_BASE_URL="https://api.example.org"\n'
        "OBSIDIAN_VAULT_PATH=/home/u/Documents/Vault\n",
        encoding="utf-8",
    )
    assert env_file.load_env_file(path) == {
        "SHARED_GOALS_API_BASE_URL": "https://api.example.org",
        "OBSIDIAN_VAULT_PATH": "/home/u/Documents/Vault",
    }


def test_load_skips_comments_and_blank_lines(tmp_path):
    path = tmp_path / ".env"
    path.write_text(
        "# a comment\n"
        "\n"
        "   \n"
        "#KEY=commented out\n"
        "A=1\n",
        encoding="utf-8",
    )
    assert env_file.load_env_file(path) == {"A": "1"}


def test_load_keeps_spaces_inside_quotes(tmp_path):
    path = tmp_path / ".env"
    path.write_text('TITLE="  spaced  out  "\n', encoding="utf-8")
    assert env_file.load_env_file(path) == {"TITLE": "  spaced  out  "}


def test_load_does_not_interpolate(tmp_path):
    """$HOME and ${OTHER} stay literal — expansion is the caller's business."""
    path = tmp_path / ".env"
    path.write_text('P="$HOME/x"\nQ=${P}/y\n', encoding="utf-8")
    assert env_file.load_env_file(path) == {"P": "$HOME/x", "Q": "${P}/y"}


def test_load_missing_file_returns_empty_dict(tmp_path):
    assert env_file.load_env_file(tmp_path / "nope.env") == {}


def test_load_invalid_line_is_skipped(tmp_path):
    """Chosen policy: skip a line that is not KEY=VALUE (no crash)."""
    path = tmp_path / ".env"
    path.write_text("not an assignment\n=missing-key\nB=2\n", encoding="utf-8")
    assert env_file.load_env_file(path) == {"B": "2"}


def test_load_last_definition_wins(tmp_path):
    path = tmp_path / ".env"
    path.write_text("A=1\nA=2\n", encoding="utf-8")
    assert env_file.load_env_file(path) == {"A": "2"}


def test_load_binary_file_is_read_as_utf8_with_replacement(tmp_path):
    path = tmp_path / ".env"
    path.write_bytes(b"A=1\n\xff\xfe\n")
    assert env_file.load_env_file(path) == {"A": "1"}


def test_upsert_creates_missing_file(tmp_path):
    path = tmp_path / "sub" / ".env"
    env_file.upsert_env_value(path, "KEY", "value")
    assert _read(path) == 'KEY="value"\n'


def test_upsert_appends_quoted_line(tmp_path):
    path = tmp_path / ".env"
    path.write_text("EXISTING=keep\n", encoding="utf-8")
    env_file.upsert_env_value(path, "NEW", "v")
    assert _read(path) == 'EXISTING=keep\nNEW="v"\n'


def test_upsert_replaces_existing_key_in_place(tmp_path):
    path = tmp_path / ".env"
    path.write_text("A=1\nB=2\nC=3\n", encoding="utf-8")
    env_file.upsert_env_value(path, "B", "9")
    assert _read(path) == 'A=1\nB="9"\nC=3\n'


def test_upsert_is_idempotent_no_duplicate_keys(tmp_path):
    path = tmp_path / ".env"
    env_file.upsert_env_value(path, "A", "1")
    env_file.upsert_env_value(path, "A", "1")
    assert _read(path) == 'A="1"\n'


def test_upsert_keeps_unrelated_lines_and_their_order(tmp_path):
    path = tmp_path / ".env"
    path.write_text(
        "# header comment\n"
        "\n"
        "FIRST=one\n"
        "SECOND=two\n"
        "# trailing comment\n",
        encoding="utf-8",
    )
    env_file.upsert_env_value(path, "SECOND", "2")
    assert _read(path) == (
        "# header comment\n"
        "\n"
        "FIRST=one\n"
        'SECOND="2"\n'
        "# trailing comment\n"
    )


def test_upsert_replaces_quoted_form_of_same_key(tmp_path):
    path = tmp_path / ".env"
    path.write_text('A="old"\n', encoding="utf-8")
    env_file.upsert_env_value(path, "A", "new")
    assert _read(path) == 'A="new"\n'
    assert env_file.load_env_file(path) == {"A": "new"}


def test_upsert_leaves_no_temp_file_behind(tmp_path):
    path = tmp_path / ".env"
    path.write_text("A=1\n", encoding="utf-8")
    env_file.upsert_env_value(path, "A", "2")
    assert [p.name for p in tmp_path.iterdir()] == [".env"]


def test_upsert_accepts_path_like_str(tmp_path):
    path = tmp_path / ".env"
    env_file.upsert_env_value(str(path), "A", "2")
    assert env_file.load_env_file(path) == {"A": "2"}
