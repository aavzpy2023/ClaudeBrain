# Changelog

## 0.28.0
- **Every version of your paper's record**: `claude-brain records on`, in a paper's folder, copies its
  `paper_idea.md` and `data_sources.md` to your Neon after each reply that changed them. Off by default and switched
  on folder by folder, on each computer. `records log`, `diff` and `pull [--version N]` read them back; pull is a
  dry run until `--yes`. `forget project` and `forget text` reach these copies.
- Fix: `config pull` and `skills pull --all` said "nothing new in the cloud" when a copy differed but had never been
  synced on this computer, or had changed on both sides. They now name what they leave out and how to bring it, and
  `--force` includes it.
- Cloud schema v7 (table `records`), applied automatically on the next sync.

## 0.27.1
- Fix: on Python 3.10, a claude.ai export date whose fraction did not have 3 or 6 digits was stored as it came
  instead of in UTC.
- README shortened: the reference is now in `docs/`, and this changelog in its own file. The comparison with
  other tools was checked again against their READMEs.
- Tests run on GitHub Actions, on Python 3.10 and 3.12.

## 0.27.0
- **Your config on every computer**: `claude-brain config [status] | push | pull | diff | log`, for
  `~/.claude/CLAUDE.md` (whole) and the shared keys of `~/.claude/settings.json` (model, `deny`/`ask` rules
  without local paths, attribution…). Pull merges those keys into the other computer's file and leaves hooks,
  `env`, `allow` rules, `defaultMode`, `sidebarMode` and local-path rules alone: nothing that grants permissions
  comes from the cloud.
- `claude-brain config auto on`: the hooks' sync pushes and pulls them by itself when only one side changed;
  conflicts are reported at the next session start and never resolved alone. Same safeguards as skills; never automatic.
- Cloud schema v6 (table `config`), applied automatically on the next sync.

## 0.26.0
- **Pending tasks that outlive the session**: `claude-brain pending add|list|show|start|done|drop|reopen|edit`.
  Claude registers what it defers with a self-contained brief; `pending start <id>` opens a fresh Claude
  session on one task with that brief as its first prompt. Tasks have a priority (P1–P3) and can be blocked
  (`--waiting-on`). They sync between computers through Neon (last change wins per task) and the claude.ai
  connector can read them.
- `claude-brain pending on|off`: a SessionStart note with the project's open/blocked count and the rule for
  registering deferred tasks. Independent of `context on`.
- `web`: a Pending tab, one folder per project; `claude-brain status` shows the open count.
- The recall skill answers "what is pending?" from the task list instead of searching the history.
- **Your skills on every computer**: `claude-brain skills [status] | push | pull | diff | log | rm`. Versioned
  (append-only, rollback with `pull --version`), conflicts detected per computer, pull is a dry run with the
  diff until `--yes` and backs up the folder it replaces, likely secrets refused. Never automatic.
- Cloud schema v5 (tables `pending` and `skills`), applied automatically on the next sync.

## 0.25.0
- **Continue a session on another computer**: `claude-brain resume [<title words | id>]` lists the
  latest sessions of every computer by name, brings the chosen one's whole transcript from Neon
  into this computer's project folder and runs `claude --resume` there. Transcripts go up once, when
  a session ends (SessionEnd hook, in the background) or after 30 min idle — secrets redacted, lzma
  (~5× smaller), in an owner-only table the claude.ai connector can't read. The longer copy always
  wins, so coming back never rolls a session back. `claude-brain cloud transcripts 7|14|30|all|off`
  sets how long the cloud keeps them (shared, default `all`). Cloud schema v3.
- A session archived on two computers stays with the one holding the newer copy instead of
  switching host on every sync.
- `web`: a Digests tab with the saved summaries, one folder per project, latest version first.

## 0.24.0
- **`claude-brain tokens`**: token usage recorded from the transcripts (one row per reply — Claude Code
  repeats a reply's usage on every block, so it is deduplicated). Totals, models, projects, and the
  cost of opening a session (median / p90, by week). Existing archives are backfilled by one re-read
  of the transcripts. Local only; forgetting a session removes its usage.

## 0.23.0
- **Digests sync between computers, like conversations**: each sync also pulls the project digests
  written on your other machines, so a new session anywhere opens with the newest one, and the next
  automatic refresh builds on it instead of on a stale local copy. Newest wins by date.

## 0.22.0
- **Self-updating project digests**: after real work (an edit, a write, a `git commit`, or a long
  discussion) the Stop hook starts a detached `claude -p` that rewrites the project's digest from
  the previous one plus only what is new — at most every 3 hours, on your subscription, marked `[auto]`.
  `CLAUDE_BRAIN_AUTODIGEST=1` switches it off.
- **The digest opens every session**: with `context on`, the briefing leads with the project's digest
  (cut at 3000 characters) before the list of latest sessions.
- **A sleeping Neon no longer looks like an outage**: the sync retries (3 × 8 s), `ingest.log` records
  why each attempt failed, and `claude-brain web` waits 5 s at most before showing the local archive.

## 0.21.0
- **`claude-brain web` reads Neon live**: a ☁️ Cloud / 💻 Local switch in the header. Cloud shows
  every computer's sessions the moment they sync (labelled `@host`); Local is instant and offline.
  An unreachable cloud offers the local archive. Search hits link to the exact message.

## 0.20.0
- **`claude-brain web`**: read your conversations in the browser — latest sessions, projects,
  each session as a chat (tool calls folded, code formatted, resume command), search with
  highlighted hits. Standard library only, 127.0.0.1 only, read-only, everything escaped,
  other sites' requests refused.

## 0.19.0
- **Session continuity** (part of `claude-brain context on`): after `/clear`, the new session
  gets a handoff card of the one you left — your last requests, how it ended, files edited,
  commits (~300 tokens); after a compaction, a pointer to the verbatim transcript; and you get
  a heads-up (no tokens) when a conversation passes 120k tokens, then every 40k more.
  `claude-brain context warn <K> | off` sets it. So `/clear` at a natural break loses nothing.

## 0.18.1
- Demo GIF now shows `blame`; social preview image for link sharing (`assets/social-preview.png`).
- The recall skill knows `browse` is for the user's own terminal.

## 0.18.0
- **`claude-brain browse`**: the archive in your browser through Datasette (via uv) — facets,
  full-text search, canned queries; local and read-only.

## 0.17.0
- **`claude-brain forget`** `session <id>… | project <name> | text "<string>"`: deletes sessions
  (or replaces a leaked string with `[REDACTED:manual]`) in the archive, digests and titles, and
  in Neon on the next sync. A dry run until `--yes`. Forgotten sessions leave a tombstone that
  ingest and import respect and that other computers pull, so they never come back.
  `--transcripts` also deletes Claude Code's own files.
- Cloud schema v2 (the `forgotten` table), applied automatically on the next sync.

## 0.16.0
- **`claude-brain stats`**: your history in numbers — messages and words, busiest day, longest
  streak, hours of the day, top projects, sources and tools; per project or period (`--since`),
  and across computers with the cloud on. Shown by `/brain:setup` and the manual installer.
  Also an MCP tool.
- Windows: output is always UTF-8, so `→`, `·` and the charts can't crash a command in a
  Windows pipe; the hook log is written as UTF-8 too.

## 0.15.0
- **`claude-brain blame <file>`**: the sessions that changed a file (Edit/Write calls and shell
  commands, any clone, any machine, Windows paths too), the request you made before each change,
  and the commits made during that session. Also an MCP tool and part of the recall skill.
- Fix: a Windows path read on Linux (or the reverse) no longer resolves against the current
  folder when looking for its git repo.

## 0.14.0
- **Simpler, safer cloud setup.** `claude-brain cloud connect` asks for the connection string
  with hidden input in your own terminal and saves it privately; `claude-brain cloud setup` does
  the rest and is all a second computer needs. It sets the connector's password only when
  there is none, so re-running it (or setting up another machine) never breaks claude.ai.
- **Self-upgrading cloud schema**, forward only: every sync upgrades an older schema under a
  lock and leaves a newer one alone, so an outdated machine can't roll it back.
- `claude-brain cloud status`: schema version, each computer's sessions and last sync.
- `status` and `cloud` commands warn when the `.env` is readable by others or owned by another
  user. `cloud reader-password` now only rotates, on request.

## 0.13.0
- **Session briefing (opt-in):** `claude-brain context on [N]` starts every new session with
  your latest N sessions in that project — ~120 tokens, local only, silent on errors. Off by
  default; `/brain:setup` offers it. `status` shows it. Untitled throwaway sessions are skipped.
- README: removed a leftover duplicate of the old comparison table.

## 0.12.1
- README: demo GIF (real CLI output on a sample archive, regenerated by `assets/make_demo.py`)
  and a fuller, honest comparison with AI-memory tools.

## 0.12.0
- **Optional MCP server** for Claude Desktop and other agents: read-only `search`, `recent`,
  `projects`, `project`, `session`, every device when the cloud is on, secrets redacted by
  default. `claude-brain mcp enable | disable | status | snippet`; off by default. A stable
  launcher (refreshed by the hooks) keeps client configs valid across plugin updates.
- `query.render()` returns a command's text, shared by the CLI and the MCP server.

## 0.11.0
- `claude-brain export <project> | --all --out DIR`: Markdown notes per session (Obsidian
  properties, role headings, summary callouts) plus a project index; secrets redacted by default;
  only changed notes rewritten; every device's sessions when the cloud is on.

## 0.10.0
- **Every device from every device.** With the cloud on, `search`, `recent`, `session`,
  `projects` and `project` answer from Neon, so Claude Code on any computer sees the sessions of
  all of them; offline they fall back to the local archive with a note, and `--local` keeps a
  command on this machine. Every session is tagged `@host`, and Claude won't offer a native
  resume for a session that lives on another machine.
- Neon `sessions.host`; `brain_search`, `brain_recent` and `brain_project` return it for claude.ai.
- Tests can no longer reach a real Neon database (global isolation fixture).

## 0.9.1
- The recall skill and the claude.ai instructions read "sections" / "secciones" in history
  questions as *sessions* (a frequent slip): "which sections do we have in X?" lists X's sessions.

## 0.9.0
- New async `SessionStart` hook (plugin and manual install): the archive catches up when a
  session opens, so a fresh install — or a week away — is ready before your first question.

## 0.8.4
- README installs in two steps (`marketplace add`, then `install brain@aavzpy2023`), which works
  on every Claude Code version, and says to verify with `claude plugin list`: on a first real
  install the one-step command only added the marketplace.

## 0.8.3
- `/brain:setup` ends with a restart notice when the plugin was installed in the current session
  (hooks and `claude-brain` only load when a session starts).

## 0.8.2
- First real plugin install: right after installing, the plugin's `bin/` isn't on the PATH until
  the session restarts. The skill and commands now fall back to
  `${CLAUDE_PLUGIN_ROOT}/bin/claude-brain`; the README says to restart after installing.

## 0.8.1
- New positioning: *your entire Claude history — every device, every word, one place*. README
  opens with the problem (scattered, deleted, summarized away), a cross-device diagram and an
  honest comparison with AI-memory tools; plugin and marketplace descriptions match.

## 0.8.0
- Better search, the same locally and in Neon: each word matches its variants (light
  Spanish/English-style stemming + prefix), `a OR b`, `"exact phrase"`, `-exclude`; any input is
  safe. Neon now splits paths, URLs and hyphenated words like the local index, so both return
  identical results.
- The skill and the claude.ai instructions tell Claude to widen searches with synonyms and the
  user's other languages before concluding something isn't there.
- Sync always connects to Neon's direct endpoint: through the pooled one, session state such as
  `SET ROLE` can leak between clients.

## 0.7.0
- **Claude Code plugin**: `/plugin install brain --marketplace aavzpy2023/ClaudeBrain` installs
  everything local — hooks, the `/brain:recall` skill, the `claude-brain` command. Cloud stays
  optional: `/brain:setup` and `/brain:cloud` guide the rest.
- `claude-brain` CLI: recall, `ingest`, `import`, `status`, `cloud init | reader-password |
  instructions | sync`.
- No personal data in the repo: claude.ai instructions are a template filled from
  `NEON_PROJECT_ID`.
- Sync runs through `uv --with psycopg` (no venv inside the plugin folder); the hook finds uv
  itself and stays local-only until `NEON_URL` exists.
- `install.py` kept for Windows / no plugins, now with `--uninstall`.

## 0.6.2
- Docs, skill triggers and claude.ai instructions in English; the skill now says it works in any
  language.
- Project names keep letters of any script (`项目`, `проект`) instead of dropping non-ASCII
  letters; accents are still stripped (`Tésis` → `tesis`, `Straße` → `strasse`).
- Documented the CJK search limitation.

## 0.6.1
- Importer adapted to the real 2026 export: a manifest of per-category zips, projects as one file
  each; reads only `conversations*`/`projects*` zips from a folder, deduplicates zip + extracted
  copies, keeps document titles and the conversation `summary`, drops injected prompt blocks.

## 0.6.0
- `brain/importer.py`: imports the claude.ai data export (zip, folder or `conversations.json`),
  idempotently; `--inspect` describes an export without importing. Chats in a claude.ai Project
  join the project of that name; others go to `claudeai`. New origin `claude-ai`.

## 0.5.0
- Projects follow git: sessions store their repo (`sessions.repo`, normalized remote) and the
  repo's name becomes the default project, so subfolders and differently named clones merge.
- Aliases can target a git remote (any URL form); aliasing an existing repo path covers both its
  folder name and its remote. Remote credentials are never stored.
- `ingest.py --full` re-checks folders that previously looked like non-repos.

## 0.4.0
- Aliases are keyed by **folder name** instead of absolute path (deepest matching folder wins),
  so they hold on every machine; old path aliases migrate automatically.
- Aliases sync both ways through Neon (`aliases` table, last write wins) and relabel sessions.
- Windows support: hooks call `brain/hook.py` in exec form (no shell), POSIX and Windows paths
  both understood, forward-slash paths in the skill and permission rule.

## 0.3.0
- `brain/install.py`: one-command, idempotent installer (skill rendered with local paths,
  hooks + permission merged into settings.json with backup, backfill, first sync).
- Several computers can share one Neon mirror; remote digests keyed by `<hostname>:<id>`
  (schema auto-upgrades with `sync.py --init`).
- `CLAUDE_CONFIG_DIR` honored for transcripts and settings.
- README: who updates Neon, multi-computer setup.

## 0.2.1
- `brain_reader` needs a password: the Neon connector logs in as that role (documented in `remote/`).
- claude.ai connector URL now adds `category=querying`: 5 SQL tools instead of ~46 Neon
  management tools, so "my projects" is answered from the archive, not with Neon projects.

## 0.2.0
- Neon Postgres mirror: incremental push (`brain/sync.py`), offline-safe, secret redaction.
- `remote/schema.sql`: accent-insensitive FTS, `brain_*` SQL functions, read-only `brain_reader` role.
- claude.ai connector + project instructions to query the brain from web and mobile.

## 0.1.0
- First release: archiver, query CLI, `claude-brain` skill, `Stop` + `SessionEnd` hooks.
- Projects from normalized folder names (leading year dropped), aliases for exceptions.
- Custom `/rename` titles take precedence over AI-generated ones.
- Compaction summaries and away-recaps stored as first-class `summary` messages.
