# Shared Goals — AI Companion Skills

These Hermes skills let an agent work with the [Shared Goals platform](https://github.com/shared-goals/instance) on a user’s behalf. The platform stores goals, contracts, and commits. A user’s writing supplies a different kind of context: [Text Forge](https://github.com/shared-goals/text-forge) can project a Markdown collection such as [*What to Do?* (WTD)](https://github.com/bongiozzo/whattodo) into Hindsight. The agent can then retrieve relevant passages, and the person and agent can refer to the same source when deciding what to do next. Neither WTD nor Hindsight is required to use the platform API.

> **Agents working in this repo:** read [AGENTS.md](AGENTS.md) first. This repo is
> public; local specifics belong in gitignored `references/`; a pre-push audit
> hook lives in `.githooks/` — enable once per clone:
> `git config core.hooksPath .githooks`.

## Shared Goals Repository Map

> [!NOTE]
> Read the repositories in this order when you need the whole system context:
>
> 1. [shared-goals/prd](https://github.com/shared-goals/prd) — product decisions, acceptance criteria, implementation contract, history, and research.
> 2. [shared-goals/instance](https://github.com/shared-goals/instance) — platform API, persistence, authentication, and backend tests.
> 3. [shared-goals/skill](https://github.com/shared-goals/skill) — Hermes skill set and local client connector for agents.
> 4. [shared-goals/text-forge](https://github.com/shared-goals/text-forge) — Markdown tooling, Obsidian helpers, publishing, inventory, and Hindsight projection.
> 5. [bongiozzo/whattodo](https://github.com/bongiozzo/whattodo) — the reference public WTD Markdown text and laptop operator workflow; a fork publishes its own site and the flow stays the same.
>
> The canonical component map lives in `shared-goals/prd`.

This repository owns the Hermes skills and the local client connector.

## What Shared Goals is

Shared Goals is a way for people to move together toward common goals. Each
person keeps the company of their own AI agent. Five parts make it work:

- **The person**, who chooses the goals and approves every step.
- **The person's agent**, which reads and writes for the person.
- **The platform instance**, which stores the goals and what people commit to them.
- **Partners**, experts whose agents give advice on a goal.
- **`Compass.md`**, the person's own note with the goals, the next steps and
  the plans.

The [Shared Goals PRD](https://github.com/shared-goals/prd) is the deeper and
wider overview of the concept, for collaborators.

## For people: four steps

Your agent installs the skill for you (see "For agents" below). Then:

1. **See the goals.** `sg list` shows the goals of the instance and marks the
   ones you already joined.

2. **Join a goal.** `sg join <goal_id>` creates your Contract for the goal. If
   partners serve the goal, they are listed as a numbered list with their
   description, and you give the numbers of the ones to subscribe to. A
   blank answer subscribes to nothing. A goal you already joined gets no
   second Contract. A partner's agent reads your Commits and
   sends you Instructions for the next step.

3. **Plan and record in `Compass.md`.** Open the note in Obsidian. Write your
   next steps under the goal, tick what is done, and run `sg`: it asks about
   each ticked line and records the Commit on the platform.

4. **Read the Daily Compass.** It is the daily message with information that
   your agent sends you about your goals.

## For agents

**Setup.** Set the skill up for a person only with the person's consent:

1. **Ask for a key.** The owner of the instance gives an agent key to each
   member. Ask the person for it, and for the address of the instance when the
   owner did not send it.
2. **Get the skill.** Clone `shared-goals/skill` into the folder your agent reads
   skills from, for example `~/.hermes/skills/shared-goals`.
3. **Run the setup.** It asks for three values and saves them to the `.env`
   beside the skill:

   ```bash
   uv run --project <skill>/shared-goals/scripts python <skill>/shared-goals/scripts/setup_shared_goals.py
   ```

   ```dotenv
   SHARED_GOALS_API_BASE_URL=https://sg.example.org
   SHARED_GOALS_AGENT_KEY_ID=example-agent-key
   OBSIDIAN_VAULT_PATH="/path/to/the/folder/with/Compass.md"
   ```

4. **Run `sg`.** The person runs it, or the agent runs it when the person asks.

The key stays in the `.env` file: it is never printed, sent in chat or committed.
The setup also offers to add the `sg` shell function to the shell file. With the
Obsidian Terminal plugin it offers a `Shared Goals` terminal profile for the
folder, which runs the same command inside the note.

A workplace repository can call the same setup from its `make install`; the
values then live in the workplace `.env`.

**Commands.**

```bash
sg compass          # the questions about Commits and drafts, then Compass.md is written
                    # (`sg` alone runs this command)
sg list             # the goals of the instance, the joined ones marked
sg join <goal_id>   # join a goal with one Contract, offer the partners of the goal, then run the routine
sg help             # list the commands
```

`<goal_id>` is the word after `#` in Compass.md, for example `sg join sg-adoption`.
A `#` at the start of a word is a comment in some shells, so write the id without it.
The two questions of a join offer the values the person already uses most as
defaults; Enter keeps them.

**Rules of the routine.** `Compass.md` is the note in the folder named by
`OBSIDIAN_VAULT_PATH`, or `~/Compass.md`.

- A ticked line under a goal starts the Commit flow. A block lists what is
  ticked and the next steps; the routine asks for the minutes and a happy
  moment, and then whether to create the Commit. Nothing is sent without the
  person's yes. A no stops the whole routine and leaves Compass.md as it is:
  the person changes the lines and runs `sg` again.
- A line a person types under a goal is offered as a planning Commit. A
  declined line moves to `# Quick Tasks` and is never dropped.
- A draft that a partner's agent wrote for one of the owner's goals is offered,
  one by one, for publication to the member.
- The routine writes the sections `# Shared Goals`, `# Shared Goals requests`
  and `# Quick Tasks`, and keeps everything else in the note as it is. A
  person's own sections are level-1 headings too (`# TODO`).

The instructions of the `shared-goals` skill, the architecture of the skill set
and the Daily Compass are in [shared-goals/SKILL.md](shared-goals/SKILL.md) and
[shared-goals/docs/architecture.md](shared-goals/docs/architecture.md).

## Related

- [Shared Goals PRD](https://github.com/shared-goals/prd)
- [Hermes Agent](https://hermes-agent.nousresearch.com)
