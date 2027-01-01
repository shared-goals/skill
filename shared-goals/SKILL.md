---
name: shared-goals
description: >
  Shared Goals platform skill for AI agents. Use when a user wants to
  join a shared goal, set a personal contract, log a commit, check
  status of active goals, or manage personal life areas.
---

# Shared Goals

Shared Goals is an open platform for joining shared purposes, committing time,
and tracking progress together with others. This skill is the agent's client:
the model of the platform, the scripts that talk to it, and the Compass routine.

## Boundaries

The architecture of the skill set and the Daily Compass background are in
[docs/architecture.md](docs/architecture.md).

- This directory is the public repository `shared-goals/skill`. Never write
  personal names, area names, machine paths or keys into a tracked file; personal
  files (area yaml, a partner's prompt, deploy notes) live in `references/`,
  which is never committed.
- The skill carries connector logic only. `sg` is the skill's command; an
  agent runs the setup directly, or a workplace repository runs it through
  `make install`.
- The README of this repository is the one home of what `sg` does and of the
  Compass.md sections; a workplace README only links to it. It is the entry
  point for newcomers: what Shared Goals is in a few lines, the person's steps
  with their `sg` commands, and the agent's setup, commands and rules. The
  architecture and the Daily Compass setup stay in this file and
  `docs/`, never in the README.
- Scripts read three sections of this file by heading: keep `## Dimensions order`,
  `## Area signal` and `## Compass signal` where they are.

## Core entities

- **Goal** — a shared purpose people join (public, invite-only, or personal).
- **Contract** — a person's time commitment to a goal. It carries exactly one
  `dimension`: the sphere the work is mostly about, chosen by the member.
- **Commit** — a logged unit of progress against a Contract. `kind` is `report`
  or `planning`; the next step of a goal is the `next_step` of its latest Commit.
- **Partner** and **Subscription** — a partner connector, and the link between
  a member's Contract and it.
- **Instruction** — a partner's advice for one Contract, drafted by the partner's
  agent and published after the partner owner approved it.

| Dimension | Meaning |
|-----|---------|
| `faith` | Acting in uncertainty toward a meaningful path |
| `will` | Obligations, contracts, routine |
| `feeling` | Creativity, hobbies, subjective experience |
| `mind` | Analysis, knowledge, cognitive work |

A Commit feeds only the dimension of its Contract. The daily digest shows the
dimensions from least-fed to most-fed, in the order of the platform's
`dimension_order`.

**When a concept question stays uncertain** — what a Contract means, why the
member chooses the dimension, what a partner is for — do not guess and do not
invent: the meaning of the platform lives in the
[Text](https://text.sharedgoals.ru/p2-180-sharedgoals/). On Hermes, make it
reusable knowledge first:

```
/learn https://text.sharedgoals.ru/p2-180-sharedgoals/
```

On another surface, fetch that page with your web tools before answering. The
API stores goals and Commits; the Text says what they mean.

## Dimensions order

faith, will, feeling, mind

## API contract

The client reads `SHARED_GOALS_API_BASE_URL` and `SHARED_GOALS_AGENT_KEY_ID`
from the environment, else from the Hermes `.env` of the profile. Every
`/api/v1` route requires the `X-Agent-Key-Id` header; a missing or deactivated
key answers `401`. Every write carries `"user_approved": true`, sent only after
the person agreed to that change. The list follows the instance repository's
`main`; probe a route once before relying on it.

- `GET /api/v1/goals` — public goals only; join a non-public goal by exact id.
- `GET /api/v1/compass/shared-goals` — the Compass.md payload: goals grouped by
  dimension with hunger days.
- `GET /api/v1/contracts`, `PATCH /api/v1/contracts/{id}` — a member's active
  Contracts; update `time_minutes` or `is_active` only.
- `POST /api/v1/goals`, `POST /api/v1/goals/{id}/contracts` — create a goal; join
  with a Contract. The body must carry `dimension`.
- `POST /api/v1/contracts/{id}/commits` — log a Commit; the only way to set a
  goal's next step.

Partners and Instructions: the member's agent reads, the partner owner's agent
writes. The owner registers a connector (`POST /api/v1/partners`: a lowercase
`partner_id`, a `name`, a `description` and the `goal_ids` it serves — one or
more), a member's agent reads the partners to offer with
`GET /api/v1/goals/{goal_id}/partners` (the caller's own partner is left out:
nobody subscribes to the connector of their own user), the member links a Contract to one, the owner drafts and publishes
an Instruction for each subscribed Contract, and the member reads the
published Instructions and the advice for a Contract. The routes and their
fields are listed in the instance repository. What the list does not say:

- An Instruction has no status field of its own: it is read from Commits with
  `source_ref = "instruction:<id>"` — `proposed` until one exists, `accepted`
  after a planning Commit, `completed` after a report Commit.
- A draft is published with `PATCH /api/v1/instructions/{id}` and
  `status: published`.

## Scripts

All scripts run from `scripts/` with `uv run --project . python <script>`.

| Script | Purpose |
|---|---|
| `daily-compass.py` | The morning digest of the areas and the goals; `--send` delivers it. |
| `daily-shared-goals-status.py` | Prints the goals as the platform reports them now; sends nothing. |
| `compass-update.py` | The `sg` command: `sg` (the same as `sg compass`) offers Commits and draft decisions on the person's Compass.md, then writes it; `sg list` shows the goals and marks the joined ones; `sg join <goal_id>` (`--dimension`/`--cadence`/`--time`) joins a goal with one Contract, offers each partner of the goal for a subscription, then runs the routine. |
| `sg_mcp.py` | The platform as tools for a chat session. |
| `partner_drafts.py` | The drafting job of a partner connector. |
| `sg_register_text.py` | Registers, lists or removes a public text. |
| `setup_shared_goals.py`, `terminal_profile.py` | The onboarding an agent runs for a person; a workplace `make install` can call it too. |

## Compass.md

`update_compass_markdown` is the only writer. It regenerates two top-level
sections, `# Shared Goals` and, while drafts exist, `# Shared Goals requests`
after it; every other part of the note is kept in place. A person's own
sections are level-1 headings too (`# TODO`): a level-2 heading written
directly below a generated section is kept, but it reads as part of that
section.

- The commit flow reads Compass.md as the person left it before the file is
  rendered; the file is written after the flow, from the feed read again when
  the routine created Commits.
- Spheres in `# Shared Goals` come in the platform's hunger order. Inside a
  sphere, goals keep the order the person gave them in Compass.md; goals new
  to the note go last in their sphere. Inside a goal, next steps (including
  Instructions) keep the person's order, matched by text; new next steps go
  last in the goal.
- Anything non-empty under a goal headline is a task (a next step). A task the
  person types there is offered as a planning Commit; if declined, it moves to
  `# Quick Tasks` and is never dropped silently.
- A goal the member already joined gets no second Contract: `sg join` says
  "You already joined #<goal_id> (dimension, cadence)" and sends nothing, so
  the goal is not listed twice in Compass.md.
- A goal just joined has no Commit and so no next step. The compass feed
  carries it all the same, the writer shows it as a headline alone, and the
  first task typed under it is offered as a planning Commit.
- A ticked next step starts the Commit flow without a permission question: one
  block lists the ticked next steps and the plan's next steps, then the routine asks
  for the minutes and a happy moment, and whether to create the Commit. It
  never asks whether to edit a value: the person who wants other values
  changes the note and runs `sg` again. A no stops the whole flow; the ticks
  of Commits created earlier in that run are cleared, the note stays as it
  is otherwise. A Commit refers to one Instruction at most (`source_ref`), so
  ticking two Instructions at once completes only the first.
- A mark the person makes (a tick) is the intent; a yes/no question belongs
  after the content it decides about is shown, never before it.
- A published Instruction is a next step under the member's goal. Kept in the
  plan it is accepted; ticked it is completed; deleted nothing is sent.
- The partner owner's requested drafts sit in `# Shared Goals requests`, one
  `## <username>` group per member: a goal entry with the title and the text
  indented under it, and no checkbox. The section is written only while a
  draft exists; the routine asks, per draft, whether to publish it, and shows
  the draft in the terminal in the same shape, without markdown marks.
- The requests section ends at the first `##` heading that does not open a
  request item, so a section of the person's own written there is kept.
- A note that exists but cannot be read is left as it is, and the run ends
  with the message that it was not updated; a new note is created only when
  none exists.
- Show a layout change as the real rendered text in chat and let the person
  name the headings; they stay short, with no word repeated in two headings.
- Before telling a person what a command does, read its entry point to the
  end: a helper's output reaches the person only through the order of calls
  in `main`.
- `render_shared_goals_section` in `daily_compass_shared.py` also serves the
  morning digest, which keeps the platform's hunger order (`dimension_order`).
  Personal ordering of Compass.md belongs in `update_compass_markdown`
  (which already re-reads the note before replacing the generated block),
  never in the shared renderer — changing the renderer reorders the morning
  digest too.
- Match parts of the generated `# Shared Goals` block by stable keys, never
  by full lines: a dimension by its sphere word (not `## Faith (2d)`), a goal
  by its `#<goal_id>` tag (not `hunger:Nd`) — hunger counts change after
  each Commit and would break a full-line match on the next run.

## Daily Compass

The morning run prints the day's focus to the agent's channel and never to
Compass.md.

The digest comes from the areas' status and the platform's goals; an area
without platform access keeps its local `references/*.yaml` definition. The
platform-backed area has two levels: a goal headline and its step lines; there
is no milestone entity. A planning Commit is a small but real investment: `done`
stays empty, the plan rides `next_step`, and the minutes default to 1.

## Area signal

Select one most-hungry Shared Goal and keep only its line for execution.

1. Prioritize exactly one Shared Goal by hunger and contract pressure.
2. Delete every other LineContext; keep only the selected goal's line.
3. Keep the selected goal's LineContext `signal` exactly as provided — it is already a copyable prompt for the next Hermes agent step, synthesized from the goal and relevant read-only Hindsight recall.
4. Preserve the selected goal's hashtag in the title.
5. Keep AreaContext `signal` empty.

## Compass signal

Write one short phrase about today's Shared Goals direction based on the prompt drafts.

## Area file format

Each file in `references/` defines one area; the file name is the area id.

```yaml
# references/example-area.yaml
name: Example Area               # human-readable name
dimensions: [faith, will]        # one or more: faith | will | feeling | mind
skill: skill-name                # hermes skill to call for status, or null
status: active                   # active | TBD
notes: ""                        # human-readable description (for ls references/)
```

## Partner owner: the drafting job

`scripts/partner_drafts.py` drafts one Instruction for each subscribed Contract
with Commits since the previous run; with nothing new it exits without calling
the model, and `--dry-run` saves nothing. It is the shared code of every partner
connector; a partner adds one local file, `references/partners/<partner_id>.md`:
optional YAML front matter with `provider`, `model` (default: the Hermes
`auxiliary` model) and `tags` (default `[wtd, published]`, the public experience
of the Text in the Hindsight bank), then the prompt. The prompt must say who the
member is not, or the model names the owner's agent in a stranger's draft.

```bash
uv run --project scripts python scripts/partner_drafts.py --partner <id> --dry-run
uv run --project scripts python scripts/partner_drafts.py --partner <id>
hermes cron create "15 * * * *" --name "<Name>" --script <entry>.py --no-agent
```

On a schedule, the entry script in `~/.hermes/scripts/` clears the proxies of
`.env` and prints only drafts and errors.

## MCP server for chat sessions

`scripts/sg_mcp.py` needs only the Python standard library; never make it import
`shared_goals_platform.py`, because a member's machine may have nothing to install.
Register it once per agent; `mcp add` asks `Enable all N tools?`, so pipe the answer:

```bash
printf 'y\n' | hermes [-p <profile>] mcp add shared-goals --command python3 --args <skill>/scripts/sg_mcp.py
```

The tools are named in the script. Read tools are free to call; a write tool
is called only after the member agreed to that exact change.

## Public texts

A public text is linked to the platform by one field on the user, `public_repo`
(`PATCH /api/v1/me`); the bond is a registration, never git ancestry. To
register one, confirm that it is a text project (`mkdocs.yml` with a `nav:`)
and the exact repository URL with the author, run `sg_register_text.py --repo
<url>` (`--clear` removes it, `--list` shows the registered texts).

## Setup for a member

An agent runs `setup_shared_goals.py` for a person, with the person's
consent. It asks for three values — instance URL, agent key id, and the path of
the folder that holds `Compass.md` — and saves them to the `.env` beside the
skill, or to the workplace `.env` when a workplace's `make install` calls it. On
every setup run it offers the `sg` command and the `Shared Goals` terminal
profile for the folder. A run without a terminal skips. `sg` is a shell function
that calls this skill's `compass-update.py` with that `.env`, so nothing else
has to be installed beside the skill.

- The setup appends its own `sg` line and changes no other line of the
  shell file; the person removes an obsolete line himself.
- The partners of a goal are offered right after the Contract exists: a
  numbered list with the name and the description in an indented block under
  each number, then one question for the numbers to subscribe to. A blank
  answer is the default and subscribes to nothing; without a terminal the list
  is printed and nothing is asked or sent.
- A command name stays short and its most frequent subcommand is the bare
  command, but `help` lists that subcommand under its own name; a default
  that is only implied reads as a missing command.
- The workplace wrapper is a shell function, not a `make` target or an alias:
  an alias cannot forward arguments, and a make target breaks on a machine
  whose checkout lacks it.
- Before changing the command's behaviour, agree on the whole list of
  commands in chat and print it in the final report.
- An argument that starts with `#` can vanish from a command line (a comment
  in some shells): accept a goal tag with and without `#`, and when a
  required argument is missing, say how to write it instead of sending the
  request. A question with allowed values offers what the person already uses
  most as its default, so Enter keeps it. An error names what the person can
  act on — the goal that is missing and where to check its id — and shows
  the status and raw detail only when the instance gave no code of its own.

## Working on the scripts

- A change to what Compass.md shows is tested through `compass-update.py` and a
  test that reads the file when the routine is called.
- After a change to the order of steps in `main`, assert that the person's own
  lines reach the flow: a test written for the new order only passes while
  the lines are being dropped.
- Before reporting a change to the writer, run the routine on a copy of the real
  note twice: the second run must give the same bytes, and the person's own
  sections must equal the original.
- Build test files with the real writer (a hand-written headline does not
  parse), never assert `hunger:Nd` by its value, and force a tty in an
  interactive test: without one the routine asks nothing, moves lines to
  `# Quick Tasks`, and offers no ticked line — the tick disappears when the
  note is rendered from the feed.
- The shell of a test run leaks into it: a shell that exports
  `OBSIDIAN_VAULT_PATH` wins over the env file (unset it with `env -u`), and
  `UV` breaks a subprocess that runs `make` (strip it).
- A test module is imported by its file name (`compass-update`), while the
  subcommand is `compass`: never replace one with the other in bulk. A REPL
  probe cannot import a hyphenated file at all (`python -c "import …"` fails
  even with its folder on the path): load it with
  `importlib.util.spec_from_file_location` and run the function directly.
- A test double of the terminal UI answers by the text of the question, never
  by position: a double fed a list in question order gives the first question
  the answer meant for another whenever the flow's order changes. Replace an
  existing positional list with a `{question text: answer}` map when you
  touch such a test.
- Replace a platform call where it is called: patch the name on the module
  that imports it (`compass_update.fetch_goals`), not only on the module
  that defines it — the caller keeps its own reference and reaches the
  network. A double of `urllib.request.urlopen` reads the method with
  `getattr(request, "method", "GET")`: a GET request carries no attribute. A
  test that counts what was sent filters by method or URL — a new read call
  (the partners of a goal after a join) adds a GET to the same record. A
  question reads its answer through `builtins.input`: patch that name
  (`monkeypatch.setattr("builtins.input", ...)`), never a prompt class. A
  question that refuses an answer asks again: give the refused answers as
  `side_effect=["-5", ""]` ending in a blank — a double that returns the
  same refused value forever hangs the loop and the whole test run.
- All output of `sg` follows one style: a titled block, bullets (`•`) for
  lists, a numbered list when the person answers with the numbers of the items
  to pick (blank = nothing), and long text in an indented block — built with
  `bullet`, `bullets` and `indented_block` in `shared_goals_platform.py`,
  printed with `print` so a terminal and a pipe show the same text. No Rich:
  a table truncates the long column on a narrow terminal, and two prompting
  paths (Rich and plain) let the tests pass on the path a person never runs.
  The questions go through one `TerminalUI` and `input()`. Test such output
  on the printed lines and on what was sent.
- Run the formatter on the files the task changed only: formatting the whole
  tree rewrites files the task did not touch and mixes their hunks into the
  change.
- A morning run may report `ok` after every area failed: read
  `logs/<stamp>.log`. What a cron job runs is stored in `~/.hermes/cron/jobs.json`.
- Platform Commits store `created_at` as naive UTC.
- Count a symbol's occurrences before calling it dead: with
  `from __future__ import annotations` a scan sees live functions as strings.
