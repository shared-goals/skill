"""Tests for `scripts/setup_shared_goals.py` — the Shared Goals onboarding flow.

The flow is user-facing, so what gets pinned is what a user sees and what lands on
disk:

  * a configured machine asks nothing (a re-run of `make install` must not nag);
  * one consent question gates three required values, and consent is what makes
    them required — an empty answer is re-asked, never saved;
  * no terminal means no question and exit 0, because a question nobody can answer
    must not fail `make install`;
  * `.env` keeps its comments and unrelated keys, and the vault profile is
    installed only when a vault path exists.

`ask` / `runner` / `isatty` are injected, so nothing here touches a real terminal,
a real vault or the network.
"""

import importlib.util
import pathlib
import re
import sys

import pytest

SCRIPTS = pathlib.Path(__file__).resolve().parent
SCRIPT = SCRIPTS / "setup_shared_goals.py"

sys.path.insert(0, str(SCRIPTS))

_spec = importlib.util.spec_from_file_location("setup_shared_goals", SCRIPT)
assert _spec is not None and _spec.loader is not None
setup = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = setup
_spec.loader.exec_module(setup)

FULL_ENV = (
    "# workplace config\n"
    'OTHER_KEY="keep me"\n'
    "\n"
    "# Shared Goals\n"
    "SHARED_GOALS_API_BASE_URL=https://api.example\n"
    "SHARED_GOALS_AGENT_KEY_ID=key-77\n"
    "OBSIDIAN_VAULT_PATH=~/Vault\n"
)


class Asker:
    """Scripted answers, in order; records the prompts it was asked."""

    def __init__(self, answers):
        self.answers = list(answers)
        self.prompts = []

    def __call__(self, prompt):
        # Answers are text, or an exception CLASS the terminal would raise. A class
        # is instantiated and raised, so a give-up reaches the code under test the
        # same way it would from Ctrl-C, and the test says only which signal.
        self.prompts.append(prompt)
        if not self.answers:
            raise EOFError
        answer = self.answers.pop(0)
        if isinstance(answer, type) and issubclass(answer, BaseException):
            raise answer()
        return answer

    @property
    def asked_keys(self):
        """Which key each prompt was for, by its distinctive wording."""
        keys = []
        for prompt in self.prompts:
            if "API URL" in prompt:
                keys.append(setup.API_URL_KEY)
            elif "Agent key" in prompt:
                keys.append(setup.AGENT_KEY_ID_KEY)
            elif "vault" in prompt:
                keys.append(setup.VAULT_PATH_KEY)
            elif "`sg`" in prompt:
                keys.append("alias")
            else:
                keys.append("consent")
        return keys


class Runner:
    """Stand-in for the terminal_profile call: records the command, reports a result.

    Reports `{code, output}` rather than a bare code because the caller tells "the
    profile was written" from "this vault has no Terminal plugin" by reading what
    the script said — exit code 0 covers both. A test therefore states which of the
    two happened, in the script's own words.
    """

    def __init__(self, code=0, output=""):
        self.calls = []
        self.code = code
        self.output = output

    def __call__(self, cmd):
        self.calls.append(list(cmd))
        return {"code": self.code, "output": self.output}


def args_of(env_file, *flags, **kwargs):
    """Parse a realistic command line: --env-file, boolean flags, then key/value flags.

    Goes through the real parser rather than building a Namespace by hand, so a
    renamed or dropped flag shows up as a failure here instead of as an attribute
    error deep inside the flow. A list value repeats its flag (--default A --default B).
    """
    argv = ["--env-file", str(env_file), *flags]
    for key, value in kwargs.items():
        # CLI flag name, argparse's own rule: underscores become hyphens.
        flag = "--" + re.sub(r"_(?=[a-z])", "-", key, count=1)
        if key.endswith("s") and isinstance(value, list):
            flag = "--" + key[:-1].replace("_", "-")
        if value == "":
            argv.append(flag)
            continue
        for item in value if isinstance(value, list) else [value]:
            argv += [flag, str(item)]
    return setup.parse_args(argv)


@pytest.fixture
def workplace(tmp_path):
    (tmp_path / "workplace").mkdir()
    return tmp_path / "workplace"


@pytest.fixture
def vault(tmp_path):
    (tmp_path / "Vault").mkdir()
    return tmp_path / "Vault"


class TestNoNagging:
    def test_complete_env_is_left_alone(self, workplace, vault, tmp_path):
        env = workplace / ".env"
        env.write_text(FULL_ENV.replace("~/Vault", str(vault)), encoding="utf-8")
        before = env.read_bytes()
        # A complete config asks nothing about itself; the alias offer is the
        # one thing a configured install still asks (declined here).
        asker = Asker(["n"])
        assert (
            setup.run(
                args_of(env, shell_rc=str(tmp_path / ".zshrc")), ask=asker, isatty=True
            )
            == 0
        )
        assert env.read_bytes() == before
        assert not (tmp_path / ".zshrc").exists()

    def test_complete_env_still_offers_the_alias(self, workplace, vault, tmp_path):
        """A configured installation gains the `sg` command without
        re-running the full onboarding — the command step runs on every setup."""
        env = workplace / ".env"
        env.write_text(FULL_ENV.replace("~/Vault", str(vault)), encoding="utf-8")
        rc_file = tmp_path / ".zshrc"
        asker = Asker(["y"])
        assert (
            setup.run(args_of(env, shell_rc=str(rc_file)), ask=asker, isatty=True) == 0
        )
        assert "sg() {" in rc_file.read_text(encoding="utf-8")

    def test_missing_key_is_reported_when_not_a_terminal(self, workplace, capsys):
        env = workplace / ".env"
        env.write_text(
            "SHARED_GOALS_API_BASE_URL=https://api.example\n", encoding="utf-8"
        )
        assert setup.run(args_of(env), isatty=False) == 0
        out = capsys.readouterr().out
        assert "skip" in out
        # The user is told WHICH keys, not merely "not configured": the point of
        # the line is that the next step is knowable without opening the file.
        assert setup.AGENT_KEY_ID_KEY in out
        assert setup.VAULT_PATH_KEY in out


class TestConsent:
    def test_declined_writes_nothing(self, workplace, capsys):
        env = workplace / ".env"
        asker = Asker(["n"])
        assert setup.run(args_of(env), ask=asker, isatty=True) == 0
        assert not env.exists()
        assert "not configured" in capsys.readouterr().out
        assert asker.asked_keys == ["consent"]

    def test_one_question_then_all_three_values(self, workplace, vault):
        env = workplace / ".env"
        asker = Asker(["y", "https://api.example", "key-77", str(vault), "n"])
        assert setup.run(args_of(env, no_profile=""), ask=asker, isatty=True) == 0
        assert asker.asked_keys == [
            "consent",
            setup.API_URL_KEY,
            setup.AGENT_KEY_ID_KEY,
            setup.VAULT_PATH_KEY,
            "alias",
        ]
        values = setup.load_env_file(env)
        assert values[setup.API_URL_KEY] == "https://api.example"
        assert values[setup.AGENT_KEY_ID_KEY] == "key-77"

    def test_answered_at_the_gate_still_gates(self, workplace, vault):
        """Consent is asked once, but only when something is actually missing."""
        env = workplace / ".env"
        env.write_text(f"{setup.API_URL_KEY}=https://api.example\n", encoding="utf-8")
        asker = Asker(["y", "key-77", str(vault), "n"])
        assert setup.run(args_of(env, no_profile=""), ask=asker, isatty=True) == 0
        assert asker.asked_keys == [
            "consent",
            setup.AGENT_KEY_ID_KEY,
            setup.VAULT_PATH_KEY,
            "alias",
        ]

    def test_ctrl_c_at_a_value_leaves_the_env_untouched(self, workplace):
        env = workplace / ".env"
        asker = Asker(["y", "https://api.example", EOFError])
        assert setup.run(args_of(env), ask=asker, isatty=True) == 0
        assert not env.exists()


class TestRequiredValues:
    def test_empty_answer_is_reasked_not_saved(self, workplace):
        asker = Asker(["", "https://api.example", "key-77", str(workplace)])
        answers = setup.collect_answers({}, ask=asker)
        assert answers[setup.API_URL_KEY] == "https://api.example"
        assert asker.prompts[0] == setup.QUESTIONS[setup.API_URL_KEY]
        assert len(asker.prompts) == 4  # one re-ask, then three values

    def test_existing_value_is_not_asked_again(self, workplace):
        asker = Asker(["key-77"])
        answers = setup.collect_answers(
            {setup.API_URL_KEY: "https://kept", setup.VAULT_PATH_KEY: "~/Vault"},
            ask=asker,
        )
        assert answers[setup.API_URL_KEY] == "https://kept"
        assert asker.asked_keys == [setup.AGENT_KEY_ID_KEY]

    def test_missing_keys_lists_in_table_order(self):
        gaps = setup.missing_keys({setup.API_URL_KEY: "x"})
        assert gaps == [setup.AGENT_KEY_ID_KEY, setup.VAULT_PATH_KEY]


class TestEnvFileStaysUserOwned:
    def test_unrelated_keys_and_comments_survive(self, workplace):
        env = workplace / ".env"
        env.write_text(FULL_ENV, encoding="utf-8")
        setup.write_answers(env, {setup.AGENT_KEY_ID_KEY: "key-99"})
        text = env.read_text(encoding="utf-8")
        assert "# workplace config" in text
        assert 'OTHER_KEY="keep me"' in text
        assert "key-99" in text
        assert text.count(f"{setup.AGENT_KEY_ID_KEY}=") == 1

    def test_unchanged_value_rewrites_nothing(self, workplace):
        env = workplace / ".env"
        env.write_text(FULL_ENV, encoding="utf-8")
        answers = setup.load_env_file(env)
        setup.write_answers(env, answers)
        text = env.read_text(encoding="utf-8")
        # What matters is not the bytes of quoting but that the file still holds
        # exactly one definition per key and every unrelated line where it was:
        # re-running onboarding must not stack keys or shuffle the file.
        for key in setup.REQUIRED_KEYS:
            assert text.count(f"{key}=") == 1
        assert "# workplace config" in text
        assert 'OTHER_KEY="keep me"' in text
        assert setup.load_env_file(env) == answers


class TestVaultProfile:
    ENV_INIT = (
        'export PATH="$HOME/.local/bin:$PATH"; '
        'eval "$(/opt/homebrew/bin/brew shellenv 2>/dev/null '
        '|| /usr/local/bin/brew shellenv 2>/dev/null)"; '
    )

    def test_profile_command_bootstraps_uv_locations_and_is_home_relative(
        self, monkeypatch
    ):
        # The vault's Terminal is a non-interactive shell without the user's
        # PATH: the command must bootstrap the standard uv locations itself.
        monkeypatch.setattr(setup.Path, "home", lambda: pathlib.Path("/home/ana"))
        skill = setup.Path(setup.__file__).resolve().parent
        assert setup.profile_command(pathlib.Path("/home/ana/work/text")) == (
            f"{self.ENV_INIT}uv run --project {skill} python {skill}/compass-update.py "
            "--env-file ~/work/text/.env"
        )

    def test_profile_call_carries_vault_name_and_command(self, vault):
        runner = Runner()
        assert (
            setup.install_terminal_profile(
                str(vault), "uv run compass-update.py", "Shared Goals", runner=runner
            )
            is True
        )
        cmd = runner.calls[0]
        assert pathlib.Path(cmd[1]).name == "terminal_profile.py"
        assert cmd[cmd.index("--vault") + 1] == str(vault)
        assert cmd[cmd.index("--name") + 1] == "Shared Goals"
        # The vault's shell has no rc file, so the full command travels, not `sg`.
        assert cmd[cmd.index("--command") + 1] == "uv run compass-update.py"

    def test_full_run_installs_the_profile(self, workplace, vault):
        env = workplace / ".env"
        asker = Asker(["y", "https://api.example", "key-77", str(vault)])
        runner = Runner()
        assert setup.run(args_of(env), ask=asker, runner=runner, isatty=True) == 0
        assert len(runner.calls) == 1
        assert (
            "compass-update.py"
            in runner.calls[0][runner.calls[0].index("--command") + 1]
        )

    def test_failed_profile_fails_the_run(self, workplace, vault, capsys):
        env = workplace / ".env"
        asker = Asker(["y", "https://api.example", "key-77", str(vault)])
        assert setup.run(args_of(env), ask=asker, runner=Runner(1), isatty=True) == 1
        assert "terminal profile not installed" in capsys.readouterr().err

    def test_vault_without_plugin_is_reported_as_skip(self, workplace, vault, capsys):
        """A configured vault with no Terminal plugin is a skip, not an install.

        terminal_profile exits 0 in this case, so without reading its report the
        run would claim a profile that Obsidian will never show.
        """
        env = workplace / ".env"
        asker = Asker(["y", "https://api.example", "key-77", str(vault)])
        runner = Runner(
            output="Terminal plugin not installed in the vault — profile skipped\n"
        )
        assert setup.run(args_of(env), ask=asker, runner=runner, isatty=True) == 0
        out = capsys.readouterr().out
        assert "profile not written" in out
        assert "takes effect after an Obsidian restart" not in out

    def test_absent_vault_from_existing_env_is_skipped_not_failed(
        self, workplace, vault, capsys
    ):
        # A fully configured .env whose vault dir no longer exists (another
        # machine, a moved vault): nothing to ask — the user is not quizzed —
        # the profile step just skips.
        env = workplace / ".env"
        env.write_text(
            FULL_ENV.replace("~/Vault", str(workplace / "gone")), encoding="utf-8"
        )
        asker = Asker([])
        runner = Runner()
        assert setup.run(args_of(env), ask=asker, runner=runner, isatty=True) == 0
        assert runner.calls == []
        assert "vault directory not found" in capsys.readouterr().out

    def test_absent_vault_answer_is_reasked_until_valid(self, workplace, vault, capsys):
        # During onboarding a bad vault path must NOT reach .env: it is
        # re-asked until it resolves to an existing directory. A saved bad
        # path would poison every later sg run.
        env = workplace / ".env"
        gone = workplace / "gone"
        asker = Asker(["y", "https://api.example", "key-77", str(gone), str(vault)])
        runner = Runner()
        assert setup.run(args_of(env), ask=asker, runner=runner, isatty=True) == 0
        out = capsys.readouterr().out
        assert "vault directory not found" in out
        saved = env.read_text(encoding="utf-8")
        assert str(gone) not in saved, "a bad vault path must not be saved"
        assert str(vault) in saved
        assert len(runner.calls) == 1


class TestShellAlias:
    MARKER = "# added by shared-goals setup"

    def test_alias_appended_once_and_idempotent(self, workplace, tmp_path):
        rc_file = tmp_path / ".zshrc"
        env = workplace / ".env"
        env.write_text(FULL_ENV, encoding="utf-8")
        assert (
            setup.ensure_shell_alias(
                str(rc_file), "/home/ana/work/text", ask=lambda _: "y"
            )
            == "added"
        )
        text = rc_file.read_text(encoding="utf-8")
        # A shell function that calls the skill directly: no workplace target.
        skill = setup._home_relative(str(setup.Path(setup.__file__).resolve().parent))
        assert (
            f"sg() {{ uv run --project {skill} python {skill}/compass-update.py "
            f'--env-file /home/ana/work/text/.env "$@"; }}' in text
        )
        assert self.MARKER in text
        # Idempotent: a second run replaces, never duplicates.
        assert (
            setup.ensure_shell_alias(
                str(rc_file), "/home/ana/work/text", ask=lambda _: "y"
            )
            == "present"
        )
        assert rc_file.read_text(encoding="utf-8") == text

    def test_the_rc_file_keeps_every_line_it_had(self, workplace, tmp_path):
        """`sg` is appended; the setup never edits or removes what was there."""
        rc_file = tmp_path / ".zshrc"
        rc_file.write_text(
            "export A=1\nalias compass='my own thing'\n", encoding="utf-8"
        )
        assert (
            setup.ensure_shell_alias(str(rc_file), "/w", ask=lambda _: "y") == "added"
        )
        text = rc_file.read_text(encoding="utf-8")
        assert text.startswith("export A=1\nalias compass='my own thing'\n")
        assert "sg() {" in text

    def test_alias_declined_writes_nothing(self, workplace, tmp_path):
        rc_file = tmp_path / ".zshrc"
        assert (
            setup.ensure_shell_alias(str(rc_file), "/w", ask=lambda _: "n")
            == "declined"
        )
        assert not rc_file.exists()

    def test_existing_foreign_sg_command_left_alone(self, workplace, tmp_path):
        rc_file = tmp_path / ".zshrc"
        rc_file.write_text("sg() { my own thing; }\n", encoding="utf-8")
        assert (
            setup.ensure_shell_alias(str(rc_file), "/w", ask=lambda _: "y") == "foreign"
        )
        assert rc_file.read_text(encoding="utf-8") == "sg() { my own thing; }\n"


class TestHomeExpansion:
    @pytest.mark.parametrize(
        "given,expected",
        [
            ("~/Vault", str(pathlib.Path.home()) + "/Vault"),
            ("~", str(pathlib.Path.home())),
            ("/abs/Vault", "/abs/Vault"),
            ("$HOME/Vault", "$HOME/Vault"),
            ("", ""),
        ],
    )
    def test_expansion_is_home_prefix_only(self, given, expected):
        # `$HOME/...` is deliberately NOT expanded: .env stores what the user
        # typed, and two layers of expansion would rewrite their intent.
        assert setup.expand_home(given) == expected


class TestAgentSetup:
    """An agent has no terminal: the person gave every value in the install
    prompt, and the agent passes them with --default."""

    def test_every_value_given_writes_the_env_without_a_terminal(
        self, workplace, tmp_path
    ):
        env = workplace / ".env"
        vault = tmp_path / "Vault"
        vault.mkdir()

        rc = setup.run(
            args_of(
                env,
                "--no-profile",
                defaults=[
                    f"{setup.API_URL_KEY}=https://sg.example.org",
                    f"{setup.AGENT_KEY_ID_KEY}=sg_1",
                    f"{setup.VAULT_PATH_KEY}={vault}",
                ],
            ),
            runner=Runner(),
            isatty=False,
        )

        assert rc == 0
        assert setup.load_env_file(env) == {
            setup.API_URL_KEY: "https://sg.example.org",
            setup.AGENT_KEY_ID_KEY: "sg_1",
            setup.VAULT_PATH_KEY: str(vault),
        }

    def test_a_missing_value_sends_the_agent_back_to_the_person(
        self, workplace, tmp_path
    ):
        env = workplace / ".env"

        rc = setup.run(
            args_of(
                env,
                "--no-profile",
                defaults=[
                    f"{setup.API_URL_KEY}=https://sg.example.org",
                    f"{setup.AGENT_KEY_ID_KEY}=sg_1",
                ],
            ),
            runner=Runner(),
            isatty=False,
        )

        assert rc == 0
        assert not env.exists()


class TestCli:
    def test_no_arguments_configure_the_skill_own_env_file(self, monkeypatch):
        """A member may have no workplace repository that keeps a `.env`: run
        with no arguments, the setup reads and writes the `.env` beside the
        skill, and `sg` points there."""
        skill = pathlib.Path("/skills/shared-goals")
        monkeypatch.setattr(setup, "SKILL_SCRIPTS", skill / "scripts")
        seen = {}

        def capture(args):
            seen["env"] = pathlib.Path(args.env_file)
            return 0

        monkeypatch.setattr(setup, "run", capture)

        assert setup.main([]) == 0
        assert seen["env"] == skill / ".env"
        assert setup.parse_args([]).workplace == str(skill)

    def test_defaults_cover_what_is_asked(self, workplace, vault):
        """--default answers a key silently; the rest are still asked.

        The flag exists for scripted probes, where a test wants a known config
        without scripting ten answers -- and it must not become a way to skip
        consent or to invent values the user never offered.
        """
        env = workplace / ".env"
        asker = Asker(["y", str(vault), "n"])
        rc = setup.run(
            args_of(
                env,
                defaults=[
                    f"{setup.API_URL_KEY}=https://d",
                    f"{setup.AGENT_KEY_ID_KEY}=k",
                ],
            ),
            ask=asker,
            runner=Runner(),
            isatty=True,
        )
        assert rc == 0
        assert asker.asked_keys == ["consent", setup.VAULT_PATH_KEY, "alias"]
        values = setup.load_env_file(env)
        assert values[setup.API_URL_KEY] == "https://d"
        assert values[setup.AGENT_KEY_ID_KEY] == "k"
        assert values[setup.VAULT_PATH_KEY] == str(vault)
