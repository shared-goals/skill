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

- This directory is the public repository `shared-goals/skill`. Never write
  personal names, area names, machine paths or keys into a tracked file; personal
  files (area yaml, a partner's prompt, deploy notes) live in `references/`,
  which is never committed.
- The skill carries connector logic only. `sg` is the skill's command; the
  workplace repository only runs the setup through `make install`.
- The README of this repository is the one home of what `sg` does and of the
  Compass.md sections (`### Updating Compass.md`). A workplace README keeps
  only what a person does there — `make install`, `sg` — and links to it;
  a copy of the description drifts at the next change.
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

Partners and Instructions (the member's agent reads, the partner owner's agent
writes):

- `POST /api/v1/partners` — the owner registers a connector (`partner_id`, a
  lowercase slug).
- `POST /api/v1/contracts/{id}/subscription` — a member links a Contract to one
  partner.
- `GET /api/v1/partners/{id}/subscriptions` — for the owner: each subscribed
  Contract with the member, the goal and the Commits; `?commits_since=` keeps
  only later ones.
- `POST /api/v1/contracts/{id}/instructions`,
  `PATCH /api/v1/instructions/{id}` — the owner drafts an Instruction, edits a
  draft or publishes it (`status: published`).
- `GET /api/v1/contracts/{id}/instructions` — the member's published
  Instructions. Their status is read from Commits with
  `source_ref = "instruction:<id>"`: `proposed`, `accepted` after a planning
  Commit, `completed` after a report Commit.
- `GET /api/v1/contracts/{id}/advice` — the published Instructions still
  unanswered, else the platform's plain recommendation.

## Scripts

All scripts run from `scripts/` with `uv run --project . python <script>`.

| Script | Purpose |
|---|---|
| `daily-compass.py` | The morning digest of the areas and the goals; `--send` delivers it. |
| `daily-shared-goals-status.py` | Prints the goals as the platform reports them now; sends nothing. |
| `compass-update.py` | The `sg` command: `sg` (the same as `sg compass`) offers Commits and draft decisions on the person's Compass.md, then writes it; `sg join <goal_id>` (`--dimension`/`--cadence`/`--time`) joins a goal with one Contract before the run. |
| `sg_mcp.py` | The platform as tools for a chat session. |
| `partner_drafts.py` | The drafting job of a partner connector. |
| `sg_register_text.py` | Registers, lists or removes a public text. |
| `setup_shared_goals.py`, `terminal_profile.py` | The onboarding a workplace `make install` calls. |

## Compass.md

`update_compass_markdown` is the only writer. It regenerates two top-level
sections, `# Shared Goals` and, while drafts exist, `# Shared Goals requests`
after it; every other part of the note is kept in place. A
person's own sections are level-1 headings too (`# TODO`): a level-2 heading
written directly below a generated section is kept, but it reads as part of
that section.
- A generated section whose sub-headings are free text (`## <username>`)
  ends at a known heading or at the first `##` heading that does not open a
  request item: without that rule, a `##` section of the person's own at the
  end of the note is indistinguishable from a generated group and gets
  overwritten.
- A heading-level change migrates the earlier writer's headings in place.
- A read error is not a missing note: bootstrap a new file only when it does
  not exist, and leave a file that cannot be read as it is; a routine that
  writes the file afterwards ends with a message that it was not updated,
  never with a line of success.
- Show a layout change as the real rendered text in chat and let the person
  name the headings; they stay short, with no word repeated in two headings.
- A draft shown in the terminal keeps the Compass.md shape without markdown
  marks (who asks and for which goal, then the title, then the text): the
  person reads one item, not two wordings of it.
- Any non-empty line under a goal headline is a task. A line a person types
  there is offered as a planning Commit; if declined, it moves to
  `# Quick Tasks` and is never dropped silently.
- A ticked line becomes a report Commit after a question; a Commit refers to
  one Instruction at most (`source_ref`), so ticking two Instructions at once
  completes only the first.
- A published Instruction is a step line under the member's goal. Kept in the
  plan it is accepted; ticked it is completed; deleted nothing is sent.
- The partner owner's requested drafts sit in `# Shared Goals requests`, one
  `## <username>` group per member, each draft a goal line with the title and
  the text indented under it and no checkbox. The section is written only
  while a draft exists (a heading left from an earlier run is removed when
  none is left); the routine asks, per draft, whether to publish it.
- Before telling a person what a command does, read its entry point to the
  end: a helper's output reaches the person only through the order of calls
  in `main`, so a fix in the helper is invisible until the entry point calls
  it at the right moment.
- The commit flow reads Compass.md as the person left it BEFORE the file is
  rendered, and the file is written after the flow, from the feed read again
  when the routine created Commits. A render placed before the questions
  rebuilds the goals from the platform and drops every ticked or typed line,
  so nothing is left to offer as a Commit.

## Daily Compass

The morning run prints the day's focus to the agent's channel and never to
Compass.md.

- The digest comes from the areas' status and the platform's goals. An area
  without platform access keeps its local `references/*.yaml` definition.
- The platform-backed area has two levels: a goal headline and its step lines.
  There is no milestone entity.
- A planning Commit is a small but real investment: `done` stays empty, the
  plan rides `next_step`, and the minutes default to 1.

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
with Commits since the previous run. It is the shared code of every partner
connector; a partner adds one local file, `references/partners/<partner_id>.md`:
optional YAML front matter with `provider`, `model` (default: the Hermes
`auxiliary` model) and `tags` (default `[wtd, published]`, the public experience
of the Text in the Hindsight bank), then the prompt. The prompt must say who the
member is not, or the model names the owner's agent in a stranger's draft.

```bash
uv run --project scripts python scripts/partner_drafts.py --partner <id> --dry-run
uv run --project scripts python scripts/partner_drafts.py --partner <id>
```

With nothing new the job exits without calling the model. `--dry-run` saves
nothing and does not move the last-run marker. On a schedule, a no-agent script
in `~/.hermes/scripts/` clears the proxies of `.env` and prints only drafts and
errors:

```bash
hermes cron create "15 * * * *" --name "<Name>" --script <entry>.py --no-agent
```

## MCP server for chat sessions

`scripts/sg_mcp.py` needs only the Python standard library; never make it import
`shared_goals_platform.py`, because a member's machine may have nothing to install.
Register it once per agent; `mcp add` asks `Enable all N tools?`, so pipe the answer:

```bash
printf 'y\n' | hermes [-p <profile>] mcp add shared-goals --command python3 --args <skill>/scripts/sg_mcp.py
```

Tools: `sg_get_me`, `sg_search_goals`, `sg_get_contracts`, `sg_get_compass`,
`sg_create_contract`, `sg_create_commit`, `sg_subscribe`, `sg_get_instructions`,
`sg_get_advice`, `sg_list_subscriptions`, `sg_create_instruction`,
`sg_publish_instruction`. Read tools are free to call; a write tool is called
only after the member agreed to that exact change.

## Public texts

A public text is linked to the platform by one field on the user, `public_repo`,
written with `PATCH /api/v1/me`; `GET /api/v1/texts` lists the authors. The bond
is a registration, never git ancestry. Platform data that changes at runtime
lives in the instance database; git owns content and build config only. Design
notes: `references/public-manifests.md`.

To register a text: confirm it is a text project (`mkdocs.yml` with a `nav:`),
confirm the exact repository URL with the author, run `sg_register_text.py --repo
<url>` (`--clear` removes it), then check with `--list`.

## Setup for a member

The workplace's `make install` runs `setup_shared_goals.py`. With the person's
consent it asks for three values — instance URL, agent key id, private vault path
— saves them to the workplace `.env`, and offers the `sg` command and the
`Shared Goals` terminal profile for the vault. A run without a terminal skips.
`sg` is a shell function that calls this skill's `compass-update.py` with the
workplace `.env`, so it needs no command in the workplace. The offer of `sg`
must run on every setup run, also when the values exist.

- The setup appends its own `sg` line and changes no other line of the
  shell file: never remove or rewrite a line the person has, even one an
  earlier setup wrote — he removes an obsolete line himself.
- A command name stays short and its most frequent subcommand is the bare
  command, but `help` lists that subcommand under its own name next to the
  others; a default that is only implied reads as a missing command.
- The workplace wrapper is a shell function, not a `make` target or an alias:
  an alias cannot forward arguments, and a make target breaks on a machine
  whose checkout lacks it.
- Before changing the command's behaviour, agree on the whole list of
  commands in chat and print it in the final report; the person reads the
  list, not the argparse choices.

## Working on the scripts

- A change to what Compass.md shows is tested through `compass-update.py` and a
  test that reads the file when the routine is called.
- After a change to the order of steps in `main`, assert that the person's own
  lines reach the flow: a test written for the new order only (does the new
  output appear?) passes while the lines are being dropped.
- Before reporting a change to the writer, run the routine on a copy of the real
  note and then a second time: the second run must give the same bytes, and the
  person's own sections must equal the original. A hand-written fixture hides
  layout cases a real note has.
- Hunger is a number of days, so a test never asserts `hunger:Nd` by its value.
- An interactive test forces a tty: without one the routine asks nothing and
  moves lines to `# Quick Tasks`. Build test files with the real writer; a
  hand-written headline does not parse.
- Strip `UV` from the environment of a subprocess that runs `make`.
- A shell that exports `OBSIDIAN_VAULT_PATH` wins over the env file (the file fills
  only missing keys): to run the routine against another vault, unset it
  (`env -u OBSIDIAN_VAULT_PATH …`) — a real run that stops on the inherited
  path is a false failure, not a code defect.
- A test module is imported by its file name (`compass-update`), while the
  subcommand is `compass`: never replace one with the other in bulk.
- To debug a morning run, read `logs/<stamp>.log`: a run may report `ok` after
  every area failed, and a cron entry's `ok` says only that it ran.
- `hermes cron` stores what a job runs in `~/.hermes/cron/jobs.json`.
- Platform Commits store `created_at` as naive UTC.
- Commit a fix before a refactor, and count a symbol's occurrences before calling
  it dead: with `from __future__ import annotations` a scan sees live functions as strings.
