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

## For people: five steps

You need no tools of your own: your agent does the work, and you approve each
step.

1. **Ask for a key.** The owner of the instance gives you an agent key.

2. **Pass the key to your agent.** Copy the lines under "For agents", put your
   key in place of `<KEY>` and paste them into the chat with your agent.

3. **Follow the instructions of your agent.** The agent installs the skill
   set and tells you where your note `Compass.md` is.

4. **Choose goals and subscriptions.** The agent shows you the goals; name the
   ones you want to join. When a goal has partners, the agent shows each one
   with its description; name the ones you want to subscribe to.

5. **Write your expectations and plans.** Tell the agent what you expect from
   a goal, and write your next steps under the goal in `Compass.md`.

Then tick what is done and tell your agent. It asks about each ticked line and
records the Commit. In a terminal on your own computer the same work is done
with two commands:

```bash
sg list             # the goals of the instance; joined and private ones marked
sg join <goal_id>   # join a goal, choose the partners to subscribe to
```

## For agents

### The install prompt

A person passes the key in these lines. Treat the key as a secret: write it to
the `.env` file and never print it, send it in chat or commit it.

```
Install Shared Goals for me.
Instance: https://sg.example.org
My agent key: <KEY>
Guide: https://github.com/shared-goals/skill#for-agents
```

### What to do, in order

Ask for the person's yes before each step that changes something.

1. **Install the skill set on your host.** Clone `shared-goals/skill` into the
   folder your agent reads skills from, for example `~/.hermes/skills/shared-goals`.
   You need `git` and [uv](https://docs.astral.sh/uv/).

2. **Write the `.env` file** beside the skill with the three values: the
   address of the instance, the key, and the folder of `Compass.md`. Without
   a terminal the setup writes the file when all three are given; in a
   terminal it asks for them:

   ```bash
   uv run --project <skill>/shared-goals/scripts python <skill>/shared-goals/scripts/setup_shared_goals.py --no-profile \
     --default SHARED_GOALS_API_BASE_URL=https://sg.example.org \
     --default SHARED_GOALS_AGENT_KEY_ID=<KEY> \
     --default OBSIDIAN_VAULT_PATH="/path/to/the/folder/with/Compass.md"
   ```

3. **Learn the concept from the source.** The meaning of the platform lives in
   the [Text](https://text.sharedgoals.ru/p2-180-sharedgoals/). On Hermes, run
   `/learn https://text.sharedgoals.ru/p2-180-sharedgoals/` once; return to it
   whenever a concept question stays uncertain.

4. **Give the person their note.** `Compass.md` is the person's note with the
   goals, the next steps and the plans, and the person edits it in Obsidian on
   the person's computer — always; a note the person cannot open is no note.
   When you run on the person's computer, install Obsidian and create or find
   the vault yourself. When you run elsewhere, instruct the person to install
   Obsidian and to run the install script of the suite: the `sg` command from
   `shared-goals/skill` and the text tooling from `shared-goals/text-forge`,
   optionally with a personal text as a fork of `bongiozzo/whattodo`. When the
   person's Hermes Desktop app connects their computer, you can run these
   steps yourself instead of instructing.

5. **Show the goals and join.** Read the goals with `sg list` or the tool
   `sg_search_goals`. Ask which ones the person wants and, for each, the
   dimension (`faith`, `will`, `feeling`, `mind`) and the cadence (`daily`,
   `weekly`, `monthly`, `occasionally`). Join with `sg join <goal_id>` or the
   tool `sg_create_contract`. A goal already joined gets no second Contract.

6. **Show the partners and subscribe.** When a goal has partners, show each
   one with its description and ask which ones the person wants. Subscribe
   with `sg join` in a terminal or the tool `sg_subscribe`.

7. **Ask what the person expects from the goal.** Offer the answer as the first
   planning Commit of the goal.

8. **Explain the routine.** The person writes next steps under the goal in
   `Compass.md`, ticks what is done, and tells the agent or runs `sg`.

### Where things live

| Place | What is there |
|---|---|
| The person's computer, always | `Compass.md` in an Obsidian vault, which the person edits; the `sg` command and its `.env`, from the suite |
| The agent's host | The skill set and the `.env` file with the key |

On one computer both rows are one folder. When the agent runs elsewhere, the
agent reaches the note through the person's Hermes Desktop app, or the person
runs `sg` in the terminal of the vault.

To run the questions in chat, a cloud agent registers the MCP server of the
skill: the section "MCP server for chat sessions" in
[shared-goals/SKILL.md](shared-goals/SKILL.md).

### Setup pitfalls and guardrails

- The key belongs to the person's agent only. It stays in the `.env` file.
- Nothing goes to the platform without the person's yes: a Contract, a
  subscription, a Commit.
- `sg` asks its questions in a terminal. Without a terminal it sends nothing,
  so a cloud agent asks in chat and uses the tools of `sg_mcp.py`.
- A `#` at the start of a word is a comment in some shells: write a goal id
  without it, for example `sg join sg-adoption`. The id is the word after `#`
  in `Compass.md`.
- The two questions of a join offer the values the person already uses most;
  Enter keeps them.

The setup also offers to add the `sg` shell function to the shell file. With
the Obsidian Terminal plugin it offers a `Shared Goals` terminal profile for the
folder, which runs the same command inside the note. A workplace repository can
call the same setup from its `make install`; the values then live in the
workplace `.env`.

**Commands.**

```bash
sg compass          # the questions about Commits and drafts, then Compass.md is written
                    # (`sg` alone runs this command)
sg list             # the goals of the instance; joined and private ones marked
sg join <goal_id>   # join a goal with one Contract, offer the partners of the goal, then run the routine
sg help             # list the commands
```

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
