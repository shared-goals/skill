#!/usr/bin/env python3
"""Tests for the Obsidian Terminal profile installer (terminal_profile.py)."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
from pathlib import Path

SCRIPTS_DIR = Path(__file__).parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)  # type: ignore[attr-defined]
    return module


tp = _load_module("terminal_profile_det", SCRIPTS_DIR / "terminal_profile.py")

# The profile shape as it appears in a live vault's data.json: field set and
# value types must stay byte-exact, so this literal is the contract.
COMMAND = "uv run compass-update.py --env-file ~/work/whattodo/.env"
EXPECTED_PROFILE = {
    "type": "integrated",
    "name": "Compass",
    "args": ["-c", COMMAND],
    "environment": [],
    "executable": "/bin/zsh",
    "followTheme": True,
    "platforms": {"darwin": True, "linux": True},
    "pythonExecutable": "python3",
    "restoreHistory": False,
    "rightClickAction": "copyPaste",
    "successExitCodes": ["0", "SIGINT", "SIGTERM"],
    "terminalOptions": {"documentOverride": None},
    "win32Backend": "conpty",
}

UNRELATED_PROFILE = {
    "type": "integrated",
    "name": "Existing",
    "args": ["-l"],
    "environment": [["FOO", "bar"]],
    "executable": "/bin/zsh",
    "followTheme": False,
    "platforms": {"darwin": True},
    "pythonExecutable": "python",
    "restoreHistory": True,
    "rightClickAction": "menu",
    "successExitCodes": [0, 1],  # note: ints here, strings in the new profile
    "terminalOptions": {"documentOverride": {"y": 1}},
    "win32Backend": "conpty",
}


def _run(argv: list[str]) -> tuple[int, str, str]:
    """Run main() with argv; return (exit code, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    old_argv = sys.argv
    sys.argv = argv
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = tp.main()
    except SystemExit as exc:  # pragma: no cover - argparse errors only
        code = exc.code if isinstance(exc.code, int) else 2
    finally:
        sys.argv = old_argv
    return code, out.getvalue(), err.getvalue()


def _vault(tmp: str) -> tuple[Path, Path]:
    """Return (vault dir, data.json path) for a temp vault."""
    vault = Path(tmp)
    data = vault / ".obsidian" / "plugins" / "terminal" / "data.json"
    return vault, data


def _write_data(data: Path, payload: object) -> None:
    data.parent.mkdir(parents=True, exist_ok=True)
    data.write_text(json.dumps(payload, indent="\t"), encoding="utf-8")


def _read_data(data: Path) -> dict:
    return json.loads(data.read_text(encoding="utf-8"))


def test_build_profile_matches_live_shape_exactly() -> None:
    assert tp.build_profile(COMMAND, "Compass") == EXPECTED_PROFILE


def test_default_profile_name_is_shared_goals() -> None:
    """The palette-visible name follows the platform concept, not the file."""
    assert tp.DEFAULT_PROFILE_NAME == "Shared Goals"


def test_main_without_name_uses_default_profile_name() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        vault, data = _vault(tmp)
        _write_data(data, {"profiles": {}})
        code, _out, _err = _run(
            ["terminal_profile.py", "--vault", str(vault), "--command", COMMAND]
        )
        assert code == 0
        assert "Shared Goals" in _read_data(data)["profiles"]


def test_plugin_absent_skips_with_zero_exit_and_creates_nothing() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        vault, data = _vault(tmp)
        code, out, _err = _run(
            ["terminal_profile.py", "--vault", str(vault), "--command", COMMAND]
        )
        assert code == 0
        assert "Terminal plugin not installed" in out
        assert not data.exists()
        assert not (vault / ".obsidian").exists()
        assert list(vault.iterdir()) == []


def test_malformed_data_json_fails_loud() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        vault, data = _vault(tmp)
        data.parent.mkdir(parents=True, exist_ok=True)
        data.write_text("{not json", encoding="utf-8")
        code, _out, err = _run(
            ["terminal_profile.py", "--vault", str(vault), "--command", COMMAND]
        )
        assert code == 1
        assert "not readable as valid JSON" in err
        assert data.read_text(encoding="utf-8") == "{not json"


def test_missing_profiles_key_is_created_and_other_keys_preserved() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        vault, data = _vault(tmp)
        original = {"defaultProfile": "x", "yankExitCode": 0, "profiles": None}
        _write_data(data, original)
        code, out, _err = _run(
            [
                "terminal_profile.py",
                "--vault",
                str(vault),
                "--command",
                COMMAND,
                "--name",
                "Compass",
            ]
        )
        assert code == 0
        assert "added" in out
        written = _read_data(data)
        assert written["profiles"] == {"Compass": EXPECTED_PROFILE}
        assert written["defaultProfile"] == "x"
        assert written["yankExitCode"] == 0


def test_existing_unrelated_profile_is_preserved_verbatim() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        vault, data = _vault(tmp)
        _write_data(data, {"profiles": {"Existing": UNRELATED_PROFILE}})
        # Compass is appended last, so the Existing block is the tail of the
        # original file and can be compared byte-for-byte after the rewrite.
        before = data.read_text(encoding="utf-8")
        tail = before[before.index('"Existing"') :]
        code, _out, _err = _run(
            [
                "terminal_profile.py",
                "--vault",
                str(vault),
                "--command",
                COMMAND,
                "--name",
                "Compass",
            ]
        )
        assert code == 0
        raw = data.read_text(encoding="utf-8")
        written = _read_data(data)
        assert written["profiles"]["Existing"] == UNRELATED_PROFILE
        assert set(written["profiles"]) == {"Existing", "Compass"}
        # Byte-identical tail: Existing keeps its key order, its int-typed
        # successExitCodes and its indentation; only the original closing braces
        # ("\n\t}\n}\n") are replaced by a comma and the new profile.
        assert raw[raw.index('"Existing"') :].startswith(tail[: len(tail) - 5])
        assert '\n\t\t},\n\t\t"Compass"' in raw
        assert '"1"' not in raw


def test_idempotent_second_run_writes_nothing() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        vault, data = _vault(tmp)
        _write_data(data, {"profiles": {}})
        argv = ["terminal_profile.py", "--vault", str(vault), "--command", COMMAND]
        assert _run(argv)[0] == 0
        # The first (real) change owes exactly one backup.
        assert data.with_name("data.json.bak").exists()
        first = data.stat()
        code, out, _err = _run(argv)
        assert code == 0
        assert "up to date" in out
        after = data.stat()
        assert (after.st_mtime_ns, after.st_size) == (first.st_mtime_ns, first.st_size)
        assert data.with_name("data.json.bak").exists()
        assert not data.with_name("data.json.tmp").exists()


def test_backup_created_once_and_never_overwritten() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        vault, data = _vault(tmp)
        bak = data.with_name("data.json.bak")
        original = {"profiles": {}}
        _write_data(data, original)

        assert (
            _run(["terminal_profile.py", "--vault", str(vault), "--command", COMMAND])[
                0
            ]
            == 0
        )
        assert _read_data(bak) == original

        # A later change must keep the first backup untouched (escape hatch).
        marker = bak.read_text(encoding="utf-8")
        changed = dict(_read_data(data))
        changed["userAdded"] = True
        _write_data(data, changed)
        code, out, _err = _run(
            [
                "terminal_profile.py",
                "--vault",
                str(vault),
                "--command",
                "make -C ~/other sg",
            ]
        )
        assert code == 0
        assert "updated" in out
        assert bak.read_text(encoding="utf-8") == marker
        assert _read_data(data)["userAdded"] is True


def test_written_file_keeps_success_exit_codes_as_strings() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        vault, data = _vault(tmp)
        _write_data(data, {"profiles": {}})
        assert (
            _run(
                [
                    "terminal_profile.py",
                    "--vault",
                    str(vault),
                    "--command",
                    COMMAND,
                    "--name",
                    "Compass",
                ]
            )[0]
            == 0
        )
        raw = data.read_text(encoding="utf-8")
        codes = _read_data(data)["profiles"]["Compass"]["successExitCodes"]
        assert codes == ["0", "SIGINT", "SIGTERM"]
        assert all(isinstance(c, str) for c in codes)
        # Re-serialization must not coerce "0" into 0.
        assert '"0"' in raw


def test_custom_name_lands_under_that_key() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        vault, data = _vault(tmp)
        _write_data(data, {"profiles": {"Existing": UNRELATED_PROFILE}})
        code, _out, _err = _run(
            [
                "terminal_profile.py",
                "--vault",
                str(vault),
                "--command",
                COMMAND,
                "--name",
                "WTodo",
            ]
        )
        assert code == 0
        written = _read_data(data)
        assert set(written["profiles"]) == {"Existing", "WTodo"}
        assert written["profiles"]["WTodo"]["name"] == "WTodo"
        assert written["profiles"]["WTodo"]["args"] == ["-c", COMMAND]
