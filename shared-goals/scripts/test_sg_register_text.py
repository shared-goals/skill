#!/usr/bin/env python3
"""Tests for public-text registration: platform client + `sg_register_text.py`.

Everything here is network-free: `urlopen` in the platform client is replaced by
a fake recorder, so the tests pin the request (method, path, header, body) and
the user-visible output rather than a live instance.

Two layers are pinned:
  * the client functions (`get_profile` / `set_public_repo` / `list_public_texts`)
    — fail-soft to None when the environment is unconfigured;
  * the CLI — mode dispatch, URL validation, exit codes, and the rule that the
    agent key value never reaches stdout.
"""

from __future__ import annotations

import importlib.util
import io
import json
import os
import sys
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request

import pytest

SCRIPTS_DIR = Path(__file__).parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import shared_goals_platform as platform
from env_file import load_env_file

SPEC = importlib.util.spec_from_file_location(
    "sg_register_text", SCRIPTS_DIR / "sg_register_text.py"
)
assert SPEC is not None and SPEC.loader is not None
sg_register_text = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = sg_register_text
SPEC.loader.exec_module(sg_register_text)

BASE_URL = "https://platform.test"
KEY_ID = "key-secret-value-9f31"
PROFILE = {
    "id": 7,
    "username": "author",
    "display_name": "The Author",
    "public_repo": None,
}


class Recorder:
    """Fake urlopen: replays canned responses, records every Request."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def __call__(self, request, timeout=None):
        self.calls.append(request)
        if not self.responses:
            raise AssertionError("fake urlopen ran out of canned responses")
        return _FakeResponse(self.responses.pop(0))


class _FakeResponse:
    def __init__(self, payload):
        if isinstance(payload, Exception):
            # A canned failure: raised, so a transport error reaches the code
            # under test the way the real urlopen would deliver it.
            raise payload
        self._body = json.dumps(payload).encode("utf-8")

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


def _http_error(request, code, detail):
    return HTTPError(
        request.full_url,
        code,
        "error",
        {"Content-Type": "application/json"},
        io.BytesIO(json.dumps(detail).encode("utf-8")),
    )


@pytest.fixture
def configured(monkeypatch):
    """A configured machine: env set, env-file loading stubbed, urlopen faked."""
    monkeypatch.setenv("SHARED_GOALS_API_BASE_URL", BASE_URL)
    monkeypatch.setenv("SHARED_GOALS_AGENT_KEY_ID", KEY_ID)
    monkeypatch.setattr(platform, "load_env_file", lambda *a, **k: None)


def _run(monkeypatch, argv, recorder):
    """Run main(argv) with a faked urlopen; capture stdout and stderr separately."""
    monkeypatch.setattr(platform, "urlopen", recorder)
    out = io.StringIO()
    err = io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        try:
            # argv is passed explicitly (not via sys.argv): the CLI contract under
            # test is main(argv), and a caller that ignores argv would fail here.
            code = sg_register_text.main(argv)
        except SystemExit as exc:  # argparse usage errors exit the process
            code = exc.code
    out_text = out.getvalue()
    # Usage/config errors are part of the dialog too: tests that assert on the
    # message should not care which stream it took.
    return code, out_text + err.getvalue(), recorder


# Client (Task 1) -------------------------------------------------------------


class TestProfileClient:
    def test_get_profile_sends_get_with_agent_key(self, configured, monkeypatch):
        recorder = Recorder({**PROFILE, "public_repo": "https://git.test/author/text"})
        monkeypatch.setattr(platform, "urlopen", recorder)

        profile = platform.get_profile()

        assert profile == {**PROFILE, "public_repo": "https://git.test/author/text"}
        (request,) = recorder.calls
        assert request.get_method() == "GET"
        assert request.full_url == f"{BASE_URL}/api/v1/me"
        assert request.get_header("X-agent-key-id") == KEY_ID

    def test_get_profile_is_none_when_env_unset(self, monkeypatch):
        monkeypatch.delenv("SHARED_GOALS_API_BASE_URL", raising=False)
        monkeypatch.delenv("SHARED_GOALS_AGENT_KEY_ID", raising=False)
        monkeypatch.setattr(platform, "load_env_file", lambda *a, **k: None)
        monkeypatch.setattr(platform, "urlopen", _no_network)

        assert platform.get_profile() is None

    def test_get_profile_is_none_when_host_is_unreachable(
        self, configured, monkeypatch
    ):
        # Reads stay fail-soft: a dead platform reads as None, it never raises.
        monkeypatch.setattr(
            platform,
            "urlopen",
            lambda *a, **k: (_ for _ in ()).throw(URLError("refused")),
        )

        assert platform.get_profile() is None
        assert platform.list_public_texts() is None

    def test_set_public_repo_patches_json_payload(self, configured, monkeypatch):
        recorder = Recorder({**PROFILE, "public_repo": "https://git.test/author/text"})
        monkeypatch.setattr(platform, "urlopen", recorder)

        profile = platform.set_public_repo("https://git.test/author/text")

        assert profile["public_repo"] == "https://git.test/author/text"
        (request,) = recorder.calls
        assert request.get_method() == "PATCH"
        assert request.full_url == f"{BASE_URL}/api/v1/me"
        assert request.get_header("X-agent-key-id") == KEY_ID
        assert request.get_header("Content-type") == "application/json"
        assert json.loads(request.data.decode("utf-8")) == {
            "public_repo": "https://git.test/author/text"
        }

    def test_set_public_repo_none_clears_the_field(self, configured, monkeypatch):
        recorder = Recorder({**PROFILE, "public_repo": None})
        monkeypatch.setattr(platform, "urlopen", recorder)

        profile = platform.set_public_repo(None)

        assert profile["public_repo"] is None
        (request,) = recorder.calls
        assert request.get_method() == "PATCH"
        assert json.loads(request.data.decode("utf-8")) == {"public_repo": None}

    def test_set_public_repo_raises_runtime_error_on_422(self, configured, monkeypatch):
        def refuse(request, timeout=None):
            raise _http_error(request, 422, {"detail": "url must be http(s)"})

        monkeypatch.setattr(platform, "urlopen", refuse)

        with pytest.raises(RuntimeError) as excinfo:
            platform.set_public_repo("ftp://git.test/x")
        assert "422" in str(excinfo.value)
        assert "url must be http(s)" in str(excinfo.value)

    def test_set_public_repo_is_none_when_env_unset(self, monkeypatch):
        monkeypatch.delenv("SHARED_GOALS_API_BASE_URL", raising=False)
        monkeypatch.delenv("SHARED_GOALS_AGENT_KEY_ID", raising=False)
        monkeypatch.setattr(platform, "load_env_file", lambda *a, **k: None)
        monkeypatch.setattr(platform, "urlopen", _no_network)

        assert platform.set_public_repo("https://git.test/author/text") is None

    def test_list_public_texts_gets_texts_endpoint(self, configured, monkeypatch):
        payload = {
            "texts": [
                {
                    "username": "a",
                    "display_name": "A",
                    "public_repo": "https://git.test/a/text",
                }
            ]
        }
        recorder = Recorder(payload)
        monkeypatch.setattr(platform, "urlopen", recorder)

        assert platform.list_public_texts() == payload
        (request,) = recorder.calls
        assert request.get_method() == "GET"
        assert request.full_url == f"{BASE_URL}/api/v1/texts"
        assert request.get_header("X-agent-key-id") == KEY_ID

    def test_list_public_texts_is_none_when_env_unset(self, monkeypatch):
        monkeypatch.delenv("SHARED_GOALS_API_BASE_URL", raising=False)
        monkeypatch.delenv("SHARED_GOALS_AGENT_KEY_ID", raising=False)
        monkeypatch.setattr(platform, "load_env_file", lambda *a, **k: None)
        monkeypatch.setattr(platform, "urlopen", _no_network)

        assert platform.list_public_texts() is None


def _no_network(*_args, **_kwargs):
    raise AssertionError("a network call was attempted in a network-free test")


# CLI: register / clear (Task 2) ---------------------------------------------


class TestRegisterCli:
    def test_register_shows_previous_then_updated_repo(self, monkeypatch):
        recorder = Recorder(
            PROFILE, {**PROFILE, "public_repo": "https://git.test/author/text"}
        )
        code, out, _ = _run(
            monkeypatch,
            [
                "--repo",
                "https://git.test/author/text",
                "--base-url",
                BASE_URL,
                "--key-id",
                KEY_ID,
            ],
            recorder,
        )

        assert code == 0
        current, updated = out.splitlines()[-2:]
        assert "none" in current.lower()
        assert "https://git.test/author/text" in updated
        assert "author" in updated and "The Author" in updated
        assert [c.full_url for c in recorder.calls] == [
            f"{BASE_URL}/api/v1/me",
            f"{BASE_URL}/api/v1/me",
        ]
        assert [c.get_method() for c in recorder.calls] == ["GET", "PATCH"]

    def test_clear_sends_null_payload(self, monkeypatch):
        # The reply deliberately carries a username with spaces and an empty
        # display_name: the reply must be read from the JSON fields, never by
        # splitting the printed line back apart.
        recorder = Recorder(
            {
                **PROFILE,
                "public_repo": "https://git.test/author/text",
                "username": "ann smith",
                "display_name": "",
            },
            {
                **PROFILE,
                "public_repo": None,
                "username": "ann smith",
                "display_name": "",
            },
        )
        code, out, _ = _run(
            monkeypatch,
            ["--clear", "--base-url", BASE_URL, "--key-id", KEY_ID],
            recorder,
        )

        assert code == 0
        (get_req, patch_req) = recorder.calls
        assert get_req.get_method() == "GET"
        assert patch_req.get_method() == "PATCH"
        assert json.loads(patch_req.data.decode("utf-8")) == {"public_repo": None}
        current, updated = out.splitlines()[-2:]
        assert current == "Current: ann smith — none — https://git.test/author/text"
        assert updated == "Updated: ann smith — none — none"

    def test_key_value_never_printed(self, monkeypatch):
        recorder = Recorder(
            PROFILE, {**PROFILE, "public_repo": "https://git.test/author/text"}
        )
        code, out, _ = _run(
            monkeypatch,
            [
                "--repo",
                "https://git.test/author/text",
                "--base-url",
                BASE_URL,
                "--key-id",
                KEY_ID,
            ],
            recorder,
        )

        assert code == 0
        assert KEY_ID not in out


# CLI: list ---------------------------------------------------------------


class TestListCli:
    def test_list_prints_one_line_per_text(self, monkeypatch):
        payload = {
            "texts": [
                {
                    "username": "anna",
                    "display_name": "Anna T.",
                    "public_repo": "https://git.test/anna/text",
                },
                {
                    "username": "boris",
                    "display_name": "Boris V.",
                    "public_repo": "https://git.test/boris/book",
                },
            ]
        }
        code, out, recorder = _run(
            monkeypatch,
            ["--list", "--base-url", BASE_URL, "--key-id", KEY_ID],
            Recorder(payload),
        )

        assert code == 0
        lines = out.splitlines()
        assert "anna — Anna T. — https://git.test/anna/text" in lines
        assert "boris — Boris V. — https://git.test/boris/book" in lines
        (request,) = recorder.calls
        assert request.full_url == f"{BASE_URL}/api/v1/texts"

    def test_list_with_no_texts_is_not_an_error(self, monkeypatch):
        code, out, _ = _run(
            monkeypatch,
            ["--list", "--base-url", BASE_URL, "--key-id", KEY_ID],
            Recorder({"texts": []}),
        )

        assert code == 0
        assert out.strip()

    def test_list_ignores_non_dict_entries(self, monkeypatch):
        # A malformed entry must not print a line of `none — none — none` noise.
        payload = {
            "texts": [
                "junk",
                {
                    "username": "anna",
                    "display_name": "Anna",
                    "public_repo": "https://git.test/a/t",
                },
            ]
        }
        code, out, _ = _run(
            monkeypatch,
            ["--list", "--base-url", BASE_URL, "--key-id", KEY_ID],
            Recorder(payload),
        )

        assert code == 0
        assert out.splitlines() == ["anna — Anna — https://git.test/a/t"]


# CLI: validation and exit codes -------------------------------------------


class TestCliValidation:
    @pytest.mark.parametrize(
        "bad", ["ftp://git.test/x", "not-a-url", "https://", "https:// git.test/x"]
    )
    def test_bad_repo_url_exits_2_without_http(self, monkeypatch, bad):
        code, out, recorder = _run(
            monkeypatch,
            ["--repo", bad, "--base-url", BASE_URL, "--key-id", KEY_ID],
            Recorder(PROFILE),
        )

        assert code == 2
        assert recorder.calls == []
        assert "https://" in out

    def test_overlong_repo_url_exits_2_without_http(self, monkeypatch):
        long_url = "https://git.test/" + "x" * 512
        code, out, recorder = _run(
            monkeypatch,
            ["--repo", long_url, "--base-url", BASE_URL, "--key-id", KEY_ID],
            Recorder(PROFILE),
        )

        assert code == 2
        assert recorder.calls == []

    def test_unreachable_platform_says_so_rather_than_no_texts(self, monkeypatch):
        # "No public texts registered" must mean the listing is genuinely empty.
        # A dead host says "unavailable" — the two states cannot read the same.
        recorder = Recorder(
            URLError("connection refused"), URLError("connection refused")
        )
        code, out, _ = _run(
            monkeypatch,
            ["--list", "--base-url", BASE_URL, "--key-id", KEY_ID],
            recorder,
        )

        assert code == 1
        assert "unavailable" in out.lower()
        assert "No public texts" not in out

    def test_unreachable_current_profile_writes_nothing(self, monkeypatch):
        # The "what do you have now?" read must not swallow a rejection: on a
        # dead credential the write would still run and report a half-truth.
        recorder = Recorder(
            _http_error(
                Request(BASE_URL + "/api/v1/me"),
                401,
                {"detail": {"code": "invalid_agent_key"}},
            )
        )
        code, out, _ = _run(
            monkeypatch,
            [
                "--repo",
                "https://git.test/author/text",
                "--base-url",
                BASE_URL,
                "--key-id",
                KEY_ID,
            ],
            recorder,
        )

        assert code == 1
        assert "agent key rejected" in out
        assert recorder.calls[0].get_method() == "GET"
        assert [c.get_method() for c in recorder.calls] == ["GET"]

    def test_no_mode_exits_2(self, monkeypatch):
        code, _out, recorder = _run(
            monkeypatch, ["--base-url", BASE_URL, "--key-id", KEY_ID], Recorder(PROFILE)
        )

        assert code == 2
        assert recorder.calls == []

    @pytest.mark.parametrize(
        "argv",
        [
            ["--repo", "https://git.test/a", "--clear"],
            ["--repo", "https://git.test/a", "--list"],
            ["--clear", "--list"],
        ],
    )
    def test_more_than_one_mode_exits_2(self, monkeypatch, argv):
        code, _out, recorder = _run(
            monkeypatch,
            argv + ["--base-url", BASE_URL, "--key-id", KEY_ID],
            Recorder(PROFILE),
        )

        assert code == 2
        assert recorder.calls == []

    def test_missing_env_names_both_variables(self, monkeypatch):
        monkeypatch.delenv("SHARED_GOALS_API_BASE_URL", raising=False)
        monkeypatch.delenv("SHARED_GOALS_AGENT_KEY_ID", raising=False)
        monkeypatch.setattr(platform, "load_env_file", lambda *a, **k: None)

        code, out, recorder = _run(monkeypatch, ["--list"], Recorder(PROFILE))

        assert code == 2
        assert "SHARED_GOALS_API_BASE_URL" in out
        assert "SHARED_GOALS_AGENT_KEY_ID" in out
        assert recorder.calls == []

    def test_env_file_fills_env_and_cli_overrides_it(self, monkeypatch, tmp_path):
        env = tmp_path / ".env"
        env.write_text(
            "SHARED_GOALS_API_BASE_URL=https://from-env-file.test\n"
            'SHARED_GOALS_AGENT_KEY_ID="key-from-file"\n'
            "OTHER_KEY=keep\n",
            encoding="utf-8",
        )
        monkeypatch.delenv("SHARED_GOALS_API_BASE_URL", raising=False)
        monkeypatch.delenv("SHARED_GOALS_AGENT_KEY_ID", raising=False)

        code, out, recorder = _run(
            monkeypatch,
            ["--list", "--env-file", str(env), "--key-id", KEY_ID],
            Recorder({"texts": []}),
        )

        assert code == 0
        (request,) = recorder.calls
        # --key-id overrides the file; the URL still comes from the file.
        assert request.full_url == "https://from-env-file.test/api/v1/texts"
        assert request.get_header("X-agent-key-id") == KEY_ID
        assert "key-from-file" not in out

    def test_env_file_values_used_when_no_cli_override(self, monkeypatch, tmp_path):
        env = tmp_path / ".env"
        env.write_text(
            f"SHARED_GOALS_API_BASE_URL=https://from-env-file.test\nSHARED_GOALS_AGENT_KEY_ID={KEY_ID}\n",
            encoding="utf-8",
        )
        monkeypatch.delenv("SHARED_GOALS_API_BASE_URL", raising=False)
        monkeypatch.delenv("SHARED_GOALS_AGENT_KEY_ID", raising=False)

        code, _out, recorder = _run(
            monkeypatch, ["--list", "--env-file", str(env)], Recorder({"texts": []})
        )

        assert code == 0
        (request,) = recorder.calls
        assert request.full_url == "https://from-env-file.test/api/v1/texts"
        assert request.get_header("X-agent-key-id") == KEY_ID

    def test_existing_env_beats_the_env_file(self, monkeypatch, tmp_path):
        env = tmp_path / ".env"
        env.write_text(
            f"SHARED_GOALS_API_BASE_URL=https://from-env-file.test\nSHARED_GOALS_AGENT_KEY_ID={KEY_ID}\n",
            encoding="utf-8",
        )
        monkeypatch.setenv("SHARED_GOALS_API_BASE_URL", BASE_URL)
        monkeypatch.delenv("SHARED_GOALS_AGENT_KEY_ID", raising=False)

        code, _out, recorder = _run(
            monkeypatch, ["--list", "--env-file", str(env)], Recorder({"texts": []})
        )

        assert code == 0
        (request,) = recorder.calls
        assert request.full_url == f"{BASE_URL}/api/v1/texts"

    def test_401_exits_1_without_leaking_the_key(self, monkeypatch):
        def refuse(request, timeout=None):
            raise _http_error(request, 401, {"detail": {"code": "invalid_agent_key"}})

        code, out, _ = _run(
            monkeypatch, ["--list", "--base-url", BASE_URL, "--key-id", KEY_ID], refuse
        )

        assert code == 1
        assert "agent key rejected" in out
        assert KEY_ID not in out

    def test_422_prints_instance_detail(self, monkeypatch):
        def refuse(request, timeout=None):
            raise _http_error(
                request, 422, {"detail": "public_repo must be an http(s) URL"}
            )

        code, out, _ = _run(
            monkeypatch,
            [
                "--repo",
                "https://git.test/author/text",
                "--base-url",
                BASE_URL,
                "--key-id",
                KEY_ID,
            ],
            refuse,
        )

        assert code == 1
        assert "public_repo must be an http(s) URL" in out
        assert KEY_ID not in out

    def test_other_http_error_exits_1_without_leaking_the_key(self, monkeypatch):
        def refuse(request, timeout=None):
            raise _http_error(request, 500, {"detail": "boom"})

        code, out, _ = _run(
            monkeypatch, ["--list", "--base-url", BASE_URL, "--key-id", KEY_ID], refuse
        )

        assert code == 1
        assert "500" in out
        assert KEY_ID not in out


# Env loading helper ------------------------------------------------------


class TestLoadEnvInto:
    def test_loads_only_missing_keys_and_reports_what_is_absent(
        self, monkeypatch, tmp_path
    ):
        env = tmp_path / ".env"
        env.write_text(
            f"SHARED_GOALS_API_BASE_URL=https://from-file.test\nSHARED_GOALS_AGENT_KEY_ID={KEY_ID}\n",
            encoding="utf-8",
        )
        monkeypatch.setenv("SHARED_GOALS_API_BASE_URL", BASE_URL)
        monkeypatch.delenv("SHARED_GOALS_AGENT_KEY_ID", raising=False)

        missing = sg_register_text.load_env_into(env)

        assert missing == []
        assert os.environ["SHARED_GOALS_API_BASE_URL"] == BASE_URL
        assert os.environ["SHARED_GOALS_AGENT_KEY_ID"] == KEY_ID

    def test_missing_file_yields_both_variable_names(self, monkeypatch, tmp_path):
        monkeypatch.delenv("SHARED_GOALS_API_BASE_URL", raising=False)
        monkeypatch.delenv("SHARED_GOALS_AGENT_KEY_ID", raising=False)

        missing = sg_register_text.load_env_into(tmp_path / "absent.env")

        assert missing == ["SHARED_GOALS_API_BASE_URL", "SHARED_GOALS_AGENT_KEY_ID"]

    def test_reads_the_env_file_from_cwd_by_default(
        self, monkeypatch, tmp_path, cwd_with_env
    ):
        monkeypatch.delenv("SHARED_GOALS_API_BASE_URL", raising=False)
        monkeypatch.delenv("SHARED_GOALS_AGENT_KEY_ID", raising=False)

        code, _out, recorder = _run(monkeypatch, ["--list"], Recorder({"texts": []}))

        assert code == 0
        (request,) = recorder.calls
        assert request.full_url == "https://cwd.test/api/v1/texts"


@pytest.fixture
def cwd_with_env(monkeypatch, tmp_path):
    env = tmp_path / ".env"
    env.write_text(
        "SHARED_GOALS_API_BASE_URL=https://cwd.test\nSHARED_GOALS_AGENT_KEY_ID=key-from-cwd\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    return tmp_path


# Contract sanity: load_env_file is the documented helper -----------------


def test_load_env_file_helper_still_parses(tmp_path):
    env = tmp_path / ".env"
    env.write_text("SHARED_GOALS_API_BASE_URL=https://x.test\n", encoding="utf-8")

    assert load_env_file(env) == {"SHARED_GOALS_API_BASE_URL": "https://x.test"}
