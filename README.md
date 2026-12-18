<div align="center">

# 🧠 ClaudeBrain

### Your entire Claude history — every device, every word, one place.

Claude Code in the terminal, VS Code and Desktop, plus your claude.ai chats — from your laptop,
your work PC and your phone — archived word for word, searchable forever, and one question away.

![Python](https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-FTS5-003B57?logo=sqlite&logoColor=white)
![Dependencies](https://img.shields.io/badge/core%20deps-0-brightgreen)
![Neon](https://img.shields.io/badge/cloud-Neon%20Postgres-00E599?logo=postgresql&logoColor=white)
[![tests](https://github.com/aavzpy2023/ClaudeBrain/actions/workflows/tests.yml/badge.svg)](https://github.com/aavzpy2023/ClaudeBrain/actions/workflows/tests.yml)
![License](https://img.shields.io/badge/license-MIT-yellow)

```text
/plugin marketplace add aavzpy2023/ClaudeBrain
/plugin install brain@aavzpy2023
```

<img src="assets/demo.gif" alt="claude-brain listing projects, finding 'slow', 'latency' and 'performance' across projects, and reading a session word for word" width="820">

<sub>The CLI on a sample archive. Day to day you just ask Claude — it runs these for you.</sub>

</div>

---

## The problem

Your history with Claude is the record of months of decisions, experiments and dead ends — and
today it is:

- 🧩 **Scattered.** Every computer keeps its own sessions, every app its own (terminal, VS Code,
  Desktop, claude.ai), every project folder its own files. Nothing searches across them.
- 🗑️ **Deleted.** Claude Code removes transcripts after 30 days by default, and long sessions get
  compacted, so even the live context loses the early details.
- 🗜️ **Summarized away.** A summary keeps what a model found important. The exact error message,
  the reason you rejected an approach, the number from that run are what you go back for.

## The idea

```mermaid
flowchart LR
    H["💻 Laptop<br/>CLI · VS Code · Desktop"] <-->|"saves every reply · asks"| B[("🧠 Your brain<br/>one history, word for word")]
    W["🏢 Work PC<br/>CLI · VS Code"] <-->|"saves every reply · asks"| B
    A["🌐 claude.ai<br/>web · Desktop · mobile"] <-.->|"export in · asks"| B
```

<sub>One brain, shared by every device: each one saves into it and asks it. Asking across
devices — and from claude.ai — uses the optional cloud mirror; without it, each computer asks
its own archive.</sub>

> Work with Claude exactly as always. In the background, every message from every device is
> saved — verbatim, organized by project. Whenever you need it — *"what did we decide about
> X?"*, *"pick up the session about Y"*, *"write me a report on project Z"* — ask Claude, from
> any device.

No extra app, no UI to learn, no AI summarizing at save time: **you ask in plain language,
Claude searches your complete history and answers, writes the report, or gives you the command
to resume.**

## ✨ What you get

| | |
|---|---|
| ⚡ **Nothing to remember** | Every message is archived after each reply, in the background (~0.1 s), from the CLI, VS Code and Desktop. |
| 🔎 **Find it again** | Full-text search that ignores accents and matches word variants; Claude adds synonyms and your other languages. |
| 🧭 **The why behind a file** | `blame src/model.py` lists the sessions that changed it, what you had asked for, and the commits. `git blame` tells you who and when; this tells you **why**. |
| 🌐 **Every device, one history** | Optional mirror in your own Postgres: ask from any computer, from claude.ai or from your phone. Secrets are redacted first. |
| ♻️ **Pick up where you left off** | Finds the session and gives you the command to resume it, even if it started on another computer. |
| ✅ **Pending tasks** | What Claude sets aside survives the session, and starts later as a short, fresh one. |
| 📊 **Read it, count it, export it** | A local web viewer, statistics, and Markdown notes for Obsidian. |
| 🧹 **Forget, for real** | Removes a session, a project or a leaked password, here and in the cloud. |

The core is pure Python with no dependencies: 1.5 GB of transcripts become an 18 MB database in 7 seconds.
**[See all the features →](docs/features.md)**

## How is it different?

Most memory tools help the agent remember by keeping **notes**. ClaudeBrain keeps **the conversation itself**, so you
can go back to what was really said.

| | **ClaudeBrain** | [claude-mem](https://github.com/thedotmack/claude-mem) | [memsearch](https://github.com/zilliztech/memsearch) | [basic-memory](https://github.com/basicmachines-co/basic-memory) |
|---|---|---|---|---|
| What it keeps | **The conversation, word for word** | Observations and session summaries | Summaries of each turn, with a way back to the transcript | Markdown notes that you and your AI write |
| Who writes it | **A script, no AI call** | A second agent | An LLM, by default | You and your AI |
| Search | Words and their variants | Meaning and words | Meaning and words | Meaning and words |
| Several devices | Your own Postgres, optional | Their cloud, optional | Markdown files you can version | Their cloud, or your own file sync |
| Agents it records | Claude only | Many | Many | Any MCP client |

<sub>From each project's README, December 2026. They change quickly: tell us if something is out of date.</sub>

**Choose another one** if you need search by meaning or work with several agents. They can also be combined: one of
them for day-to-day context, ClaudeBrain as the permanent record.

## 🚀 Installation

> Requirements: Claude Code, and `python3` 3.10+ with SQLite FTS5 (any python.org / distro
> build). For the optional cloud mirror also [uv](https://docs.astral.sh/uv/). Linux and macOS;
> **Windows is experimental**: the code handles it, but it has not been tested on a real machine,
> and it needs the [manual install](docs/install.md).

```text
/plugin marketplace add aavzpy2023/ClaudeBrain
/plugin install brain@aavzpy2023
```

<sub>Same from a terminal: `claude plugin marketplace add aavzpy2023/ClaudeBrain && claude plugin
install brain@aavzpy2023`. On Claude Code 2.1.275+ the one-step
`/plugin install brain --marketplace aavzpy2023/ClaudeBrain` also works. Check with
`claude plugin list` — `brain` must be listed; adding the marketplace alone installs nothing.</sub>

Then **restart Claude Code** (hooks and the `claude-brain` command load when a session starts).
That's it — **everything runs locally**:

- Archiving runs when a session starts and after every reply, in every project. The first run
  backfills the history Claude Code still has on disk (all projects at once), so your archive is
  ready before your first question and nothing waits for you to open a project.
- Ask about past work and the `/brain:recall` skill answers; the `claude-brain` command is on
  Claude's PATH while the plugin is enabled (for your own terminal, see
  [install.md](docs/install.md#claude-brain-in-your-own-terminal)).
- The database lives in `~/.local/share/claude-brain/brain.db`, outside the plugin, so updates
  and uninstalls never touch it.

Then, optionally:

| Command | What it does |
|---|---|
| `/brain:setup` | Shows what's archived and offers the two recommended settings: `cleanupPeriodDays` 3650 (Claude Code otherwise deletes transcripts after 30 days) and a permanent permission for `claude-brain`, so recall never prompts. A plugin can't change your settings by itself, so it asks |
| `/brain:cloud` | Walks you through the [cloud mirror](docs/cloud.md), step by step: several computers, and asking from claude.ai or your phone |

## 💬 Use it

Ask Claude, in any language:

```text
> what did we decide about the paper downloader architecture?
> search my history for how I set up the SSH tunnel
> pick up the session about the papers.sqlite charts
> write a report on everything in the meta-analysis project
> why is model.py like this?
```

Or run the commands yourself:

```bash
claude-brain search "timeout OR latency" --since 2026-10-01
claude-brain blame src/model.py       # the sessions that changed it, and why
claude-brain resume payments retry    # find a session by its title and continue it
claude-brain stats                    # your history in numbers
claude-brain web                      # read your conversations in the browser
```

## 📚 Documentation

| | |
|---|---|
| [Usage](docs/usage.md) | Every command, with examples: search, `blame`, `stats`, `web`, export, pending tasks, MCP, claude.ai import |
| [Install and update](docs/install.md) | Updating, manual install, the command in your own terminal |
| [Cloud and several computers](docs/cloud.md) | The Neon mirror, asking from claude.ai, what is redacted |
| [Configuration](docs/configuration.md) | Variables, files and backups |
| [FAQ](docs/faq.md) | Removing a leaked password, what happens on a second computer |
| [Features](docs/features.md) · [Data model](docs/data-model.md) | Everything it does, and what it stores |
| [Development](docs/development.md) · [Roadmap](docs/roadmap.md) · [Changelog](CHANGELOG.md) | For contributors |

## 🏗️ How it works

```mermaid
flowchart LR
    subgraph Surfaces["Claude Code"]
        CLI["🖥️ CLI"]
        VS["🧩 VS Code"]
        DK["💻 Desktop (Code)"]
    end

    CLI & VS & DK -->|write| JSONL[("~/.claude/projects/**/*.jsonl")]

    JSONL -->|"Stop hook (async, every reply)<br/>SessionEnd hook (fallback)"| ING["brain/hook.py → ingest.py<br/>incremental · idempotent · git-aware"]
    ING --> DB[("🧠 brain.db<br/>SQLite + FTS5")]
    EXPORT(["📦 claude.ai data export"]) -->|"brain/importer.py (by hand)"| DB

    YOU(["🙋 You: 'what did we decide about X?'"]) --> SKILL["/brain:recall skill"]
    SKILL -->|"claude-brain"| DB
    DB --> ANS(["📄 Answer · report · resume command"])
    SKILL -.->|save-digest| DB

    DB <-->|"brain/sync.py (after each ingest, when online)<br/>secrets redacted · aliases both ways"| NEON[("☁️ Neon Postgres")]
    PHONE(["📱 claude.ai web / mobile"]) -->|"Neon MCP connector<br/>read-only · brain_reader"| NEON
```

**Ingestion** reads each transcript from the last byte offset it saw, so a run with nothing new
costs ~0.1 s. Partial lines (a reply still being written) are left for the next run, and every
message is keyed by its UUID, so concurrent runs and re-runs never duplicate anything.

**Querying** is done by Claude itself through the `claude-brain` skill, which knows the commands
and the workflows (search → read, project → digest → report, find → resume).

What is kept, what is dropped and the tables: [docs/data-model.md](docs/data-model.md).

## ⚠️ Limitations

- Only what Claude Code still had on disk when ClaudeBrain was installed can be backfilled;
  transcripts already removed by the 30-day cleanup are gone.
- Claude Desktop / claude.ai **chat** conversations (non-Code) only arrive when you import an
  export; there is no automatic capture for them.
- Tool outputs are truncated by design; the archive preserves the conversation, not every
  byte of every command output.
- Transcripts may contain secrets you pasted into a session. The local database keeps them
  as is; the cloud mirror gets a redacted copy, but redaction is pattern-based — an unusual
  secret format can slip through. `claude-brain forget text "…"` removes a specific one.
- A computer still on a version before 0.17 keeps pushing the *session rows* of its own
  sessions that another computer forgot (not their messages) until it is updated.
- From claude.ai the brain is read-only for now: summaries can only be saved from Claude Code.
- **No semantic search.** Search matches words and their variants, not meaning: "speed
  problems" won't find "it's very slow" unless Claude expands the query (it's told to, with
  synonyms and your other languages). Embeddings would need a model and wouldn't work from
  claude.ai, so they're left as an optional idea.
- **Chinese, Japanese and Korean search is weak.** Both SQLite FTS5 (`unicode61`) and Postgres
  (`simple`) split words on spaces and punctuation; CJK text has none, so a whole sentence
  becomes one token and a word inside it isn't found (a word at the start of a sentence still
  matches as a prefix). Archiving, project names and reading sessions work in any script — see
  the [roadmap](docs/roadmap.md) for search.

## Works well with

| | | |
|---|---|---|
| 🧠 | **ClaudeBrain** | Archives every session word for word, and finds any of them later |
| 🤝 | [**Handoff**](https://github.com/aavzpy2023/handoff) | Carries the open work from one session to the next |
| 🔗 | [**claude-skills-sync**](https://github.com/aavzpy2023/claude-skills-sync) | Keeps your skills installed and up to date on every computer |

## License

[MIT](LICENSE) © 2026 Andrey
