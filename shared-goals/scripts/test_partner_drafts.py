#!/usr/bin/env python3
"""Tests for the partner drafting job (scripts/partner_drafts.py).

The contract under test: a partner owner runs the job hourly for one partner.
It reads the Commits of subscribed members made since the previous run, asks
the model for one draft Instruction per Contract with new Commits, and saves the
drafts in the instance for the owner's approval. With nothing new it exits
without calling the model. The partner's prompt and model settings live in a
local file that is never committed.
"""

import json

import pytest

import partner_drafts as job
import shared_goals_platform as sgp

PARTNER_FILE = """---
provider: custom:test
model: test-model
---
You are the agent-forge connector: help small-business owners adopt a personal agent.
"""

SUBSCRIPTIONS = {
    "count": 2,
    "result": [
        {
            "contract_id": "c-1",
            "member": {"username": "alex", "display_name": "Alex", "public_repo": None},
            "goal": {
                "goal_id": "sg-adoption",
                "title": "Adopt Shared Goals",
                "description": "Learn.",
            },
            "commits": [
                {
                    "kind": "planning",
                    "done": None,
                    "next_step": "Expect a first Instruction.",
                    "time_minutes": None,
                    "happy_moment": None,
                },
                {
                    "kind": "report",
                    "done": "Asked my agent.",
                    "next_step": "Keep one Instruction.",
                    "time_minutes": 20,
                    "happy_moment": "The plan appeared.",
                },
            ],
        },
        {
            "contract_id": "c-2",
            "member": {"username": "anna", "display_name": "Anna", "public_repo": None},
            "goal": {
                "goal_id": "sg-adoption",
                "title": "Adopt Shared Goals",
                "description": "Learn.",
            },
            "commits": [],
        },
    ],
}


@pytest.fixture()
def workspace(tmp_path, monkeypatch):
    """A local partner file, an empty state, and no network."""
    partners = tmp_path / "partners"
    partners.mkdir()
    (partners / "agent-forge.md").write_text(PARTNER_FILE, encoding="utf-8")
    state = tmp_path / "runtime"
    state.mkdir()
    monkeypatch.setattr(job, "PARTNER_DIR", partners)
    monkeypatch.setattr(job, "STATE_DIR", state)
    monkeypatch.setattr(sgp, "load_env_file", lambda: None)

    calls: dict[str, object] = {"since": None, "drafts": [], "prompts": []}

    def fake_list(partner_id, commits_since=None):
        calls["since"] = commits_since
        return SUBSCRIPTIONS

    def fake_draft(contract_id, title, body):
        calls["drafts"].append((contract_id, title, body))
        return {"instruction_id": "new", "status": "draft"}

    monkeypatch.setattr(sgp, "list_partner_subscriptions", fake_list)
    monkeypatch.setattr(sgp, "create_draft_instruction", fake_draft)

    def fake_llm(prompt):
        calls["prompts"].append(prompt)
        return {"title": "One small step", "body": "Do this one thing first."}

    calls["llm"] = fake_llm
    return calls


def _no_experience(query: str, tags: tuple[str, ...]) -> list[str]:
    return []


def test_first_run_reads_everything_and_drafts_for_contracts_with_commits(workspace):
    drafts = job.run(
        "agent-forge",
        llm=workspace["llm"],
        recall=_no_experience,
        now="2026-12-19T15:00:00+00:00",
    )

    assert drafts == 1
    assert workspace["since"] is None
    contract_id, title, body = workspace["drafts"][0]
    assert (contract_id, title, body) == (
        "c-1",
        "One small step",
        "Do this one thing first.",
    )
    prompt = workspace["prompts"][0]
    assert "agent-forge connector" in prompt
    assert "Expect a first Instruction." in prompt
    assert "The plan appeared." in prompt
    assert "Adopt Shared Goals" in prompt
    assert "alex" in prompt
    saved = json.loads(
        (job.STATE_DIR / "partner-agent-forge.json").read_text(encoding="utf-8")
    )
    assert saved == {"last_run_at": "2026-12-19T15:00:00+00:00"}


def test_next_run_asks_only_for_commits_after_the_previous_run(workspace):
    (job.STATE_DIR / "partner-agent-forge.json").write_text(
        json.dumps({"last_run_at": "2026-12-19T14:00:00+00:00"}), encoding="utf-8"
    )

    job.run(
        "agent-forge",
        llm=workspace["llm"],
        recall=_no_experience,
        now="2026-12-19T15:00:00+00:00",
    )

    assert workspace["since"] == "2026-12-19T14:00:00+00:00"


def test_nothing_new_means_no_model_call_and_no_draft(workspace, monkeypatch, capsys):
    empty = {**SUBSCRIPTIONS, "result": [SUBSCRIPTIONS["result"][1]]}
    monkeypatch.setattr(
        sgp, "list_partner_subscriptions", lambda partner_id, commits_since=None: empty
    )
    drafts = job.run(
        "agent-forge",
        llm=workspace["llm"],
        recall=_no_experience,
        now="2026-12-19T15:00:00+00:00",
    )

    assert drafts == 0
    assert workspace["prompts"] == []
    assert workspace["drafts"] == []
    assert "nothing new" in capsys.readouterr().out


def test_dry_run_asks_the_model_but_saves_no_draft(workspace):
    drafts = job.run(
        "agent-forge", llm=workspace["llm"], recall=_no_experience, dry_run=True
    )

    assert drafts == 1
    assert workspace["drafts"] == []
    assert not (job.STATE_DIR / "partner-agent-forge.json").exists()


def test_missing_partner_file_stops_before_any_call(workspace, tmp_path, capsys):
    assert job.main(["--partner", "nobody"]) == 1
    assert "partners/nobody.md" in capsys.readouterr().err


def test_model_settings_default_to_the_hermes_auxiliary_model(
    workspace, monkeypatch, tmp_path
):
    (job.PARTNER_DIR / "plain.md").write_text("Just a prompt.\n", encoding="utf-8")
    monkeypatch.setattr(
        job,
        "load_hermes_config",
        lambda: {"auxiliary": {"provider": "custom:aux", "model": "aux-model"}},
    )

    partner = job.load_partner("plain")

    assert partner == {
        "prompt": "Just a prompt.",
        "provider": "custom:aux",
        "model": "aux-model",
        "tags": ["wtd", "published"],
    }


def test_partner_file_can_choose_other_experience_tags(workspace, monkeypatch):
    (job.PARTNER_DIR / "own.md").write_text(
        "---\ntags: [wtd, draft]\n---\nPrompt.\n", encoding="utf-8"
    )
    monkeypatch.setattr(job, "load_hermes_config", dict)

    assert job.load_partner("own")["tags"] == ["wtd", "draft"]


def test_public_experience_from_the_text_goes_into_the_prompt(workspace):
    asked = []

    def recall(query, tags):
        asked.append((query, tags))
        return ["Планирование начинается с одного маленького шага."]

    job.run("agent-forge", llm=workspace["llm"], recall=recall)

    (query, tags) = asked[0]
    assert tags == ("wtd", "published")
    assert "Keep one Instruction." in query and "Adopt Shared Goals" in query
    prompt = workspace["prompts"][0]
    assert "Планирование начинается с одного маленького шага." in prompt


def test_an_unreachable_memory_bank_does_not_stop_the_drafting(workspace, capsys):
    def broken(query, tags):
        raise OSError("bank down")

    drafts = job.run("agent-forge", llm=workspace["llm"], recall=broken)

    assert drafts == 1
    assert "memory bank" in capsys.readouterr().err
