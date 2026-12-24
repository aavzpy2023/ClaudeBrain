# Usage

[Back to the README](../README.md)

## Just ask Claude

The skill triggers on requests about past work, in any language — your archive keeps whatever
language you worked in, and Claude reads and answers in yours:

```text
> what did we decide about the paper downloader architecture?
> search my history for how I set up the SSH tunnel
> pick up the session about the papers.sqlite charts
> write a report on everything in the meta-analysis project
> which sessions do I have for the thesis?
```

Behind the scenes Claude runs the CLI below, reads the results and answers, writes the
document you asked for, or gives you the exact command to resume.

## Or use the CLI directly

`claude-brain` is on Claude's PATH with the plugin; to use it in your own terminal, link it
once as shown in [`claude-brain` in your own terminal](install.md#claude-brain-in-your-own-terminal).

```bash
Q=claude-brain

$Q status                                     # what's archived, pending sync, retention, cloud
$Q projects                                   # all projects, sessions, last activity
$Q stats --since 2026-01-01                   # your year in review: volume, rhythm, projects, tools
$Q tokens --project mlvsgnn                   # token usage, and what opening a session costs
$Q recent --project thesis --limit 5          # latest sessions (partial names work)
$Q search "graphsage naive bayes" --since 2026-10-01
$Q search 'rendimiento OR performance OR slow -benchmark'   # alternatives, exclusion
$Q search '"paper downloader"'               # exact phrase
$Q session f1c3077a --max-chars 8000          # condensed transcript (id prefix works)
$Q session f1c3077a --after 2026-10-19T12:12:45Z   # next page
$Q project mlvsgnn                            # timeline + latest digest
$Q blame src/model.py                         # sessions that changed it, why, and commits
$Q save-digest project mlvsgnn <<'EOF'        # cache a distilled summary
Goal… decisions… results… open issues…
EOF
$Q alias "Course assignments" coursework   # folder name → project, any depth, all machines
$Q alias git@github.com:me/leai-cli.git devleaicli   # git remote, any URL form
$Q alias ~/Projects/leai-cli devleaicli       # existing path: its folder name + its repo's remote
```

```text
$ claude-brain project phdthesis
# project phdthesis

(no digest yet)

## sessions (* = not covered by the digest)
* 1df0b0ad  2026-10-15 20:10 → 2026-10-19 12:10  claude-vscode  788 msgs  Paper downloader for ScienceDirect
* 81b0deaa  2026-10-16 11:52 → 2026-10-16 20:23  claude-vscode  654 msgs  Migrate PaperDownloader from Flask to FastAPI
* 44705308  2026-10-17 13:56 → 2026-10-17 17:43  cli            78 msgs  Remote folders over SSH in VS Code
…
```

## Your history in numbers (`stats`)

```text
$ claude-brain stats
🧠 Your Claude history · since 2026-03-02 (200 days)

  41,280 messages in 236 sessions across 14 projects on 2 computers
  You wrote 3,910 messages · 212k words
  Claude wrote 7,455 replies · 903k words — about 10 novels
  15,840 tool calls: Bash 9,120 · Read 2,310 · Edit 1,980 · Write 540 · Grep 410

  Busiest day      2026-07-14 (Tue) · 1,932 messages
  Active days      121 of 200 · longest streak 19 days (2026-08-03 → 2026-08-21)
  Longest session  5e0a91c2 · 1,604 msgs · Migrate checkout to PostgreSQL
  When you work    00 ▁    ▁▃▆█▇▆▄▅▇█▇▆▅▃▂▂▁▁ 23   (peak 09:00–10:00)

  Top projects     web-shop 31% · thesis 22% · data-pipeline 14% · +11 more
  Sources          cli 58% · claude-vscode 35% · claude-ai 6% · claude-desktop <1%
```

(Sample numbers.) `--project P` for one project, `--since DATE` for a period. `/brain:setup` shows it right after
installing — the first time you see your whole history in one place.

## Read it in your browser (`web`, `browse`)

```bash
claude-brain web             # read your conversations; in your own terminal, Ctrl+C to stop
claude-brain browse          # the raw tables in Datasette
```

`web` opens `http://127.0.0.1:8765`. With the cloud on, a **☁️ Cloud | 💻 Local** switch in the
header chooses the source: Cloud reads Neon live — every computer's sessions, the moment they
sync, labelled `@host` — and Local reads this machine's archive (instant, works offline). Cloud
is the default when configured, and it runs through uv like the other cloud commands; without
the cloud nothing extra is needed (Python's standard library). It shows your
latest sessions and projects, every conversation as a chat, newest message first (one click flips it) — tool calls folded away and one argument per line, a 📝 **Digests** tab with the saved summaries, one folder per project (latest version open, older ones folded), code
formatted, a link on every message's time — the exact `claude --resume` command, and search
across everything with the hits highlighted. Local pages open in milliseconds; Cloud ones in
about a second or two (a new connection to Neon per page). `--no-cloud` forces local.
It answers this computer only, opens the database read-only, escapes every archived character
and refuses requests from other sites (DNS rebinding). `--port N`, `--no-open`.

`browse` opens your archive in [Datasette](https://datasette.io) at `http://127.0.0.1:8001`: sessions
faceted by project and source, messages with a full-text search box, and canned queries —
*Search the conversation*, *Read a session*, *Projects*, *A project's sessions* — plus any SQL
you like (`SELECT` only: Datasette opens it read-only). It runs on this machine only and comes
through uv, so there's nothing to install.

## Why is this file like this? (`blame`)

`git blame` says who changed a line and when. `claude-brain blame` says **why**: the sessions
that changed the file, the request you made right before each change, and the commits made
during that session.

```text
$ claude-brain blame src/model.py
# src/model.py · project mlvsgnn
changed in 2 session(s); mentioned in 1 more

33333333  cli  Port to Windows  @work-pc
  1 edit(s)  2026-10-05 08:02
  why  2026-10-05 08:00  "Port the model to Windows paths"
  read: claude-brain session 33333333 --after 2026-10-05T08:00:00

11111111  claude-vscode  GNN training  @laptop
  1 edit(s), 1 shell command(s)  2026-10-01 10:01 → 2026-10-01 10:06
  why  2026-10-01 10:00  "Add dropout to the model"
  why  2026-10-01 10:05  "Now tune the learning rate"
  commit  def5678  2026-10-01  Tune model
  read: claude-brain session 11111111 --after 2026-10-01T10:00:00

also mentioned in: 22222222 What does the model do?
```

- The file is matched by its path **inside the repo**, so every clone and every machine count
  (Windows paths too); a different file with the same name in another folder doesn't.
- Edits are Claude's Edit/Write calls; shell commands naming the file count separately — Claude
  often edits with `sed` or scripts. Merely mentioning it lands under "also mentioned in".
- Run it from the project folder (or pass `--project`). With the cloud on it covers every device.
- Just ask Claude *"why is `model.py` like this?"* — the recall skill runs it for you.

## Exporting to Markdown / Obsidian

```bash
claude-brain export thesis --out ~/Obsidian/Vault/Claude    # one project (partial name ok)
claude-brain export --all --out ~/Obsidian/Vault/Claude     # every project
```

Each project becomes a folder: a `<project>.md` index (latest digest + a table linking every
session) and one note per session, named `2026-10-13_error-de-conexion-con-gemini_8d05e82c.md`,
with properties Obsidian shows as metadata (`started`, `source`, `host`, `repo`, `messages`…),
messages under `🧑 User` / `🤖 Claude` headings and compaction summaries as `[!summary]`
callouts. With the cloud on it exports every device's sessions.

- **Secrets are redacted by default** (vaults often sync to Dropbox/iCloud); `--no-redact` keeps
  the raw text. `--tools` adds tool calls; `--since` limits by date.
- Re-run it whenever you like: only notes whose content changed are rewritten, and nothing else
  in the folder is touched. It's a snapshot — edits you make to exported notes are overwritten
  on the next export of that session.

## Session continuity (optional)

Long conversations get slower, pricier and blurrier: every reply re-sends the whole context,
and past ~150k tokens the model attends less to what's in the middle. The cure is `/clear` at a
natural break — but nobody wants to lose the thread. Turn this on and you don't:

| When | Claude gets | Size |
|---|---|---|
| A new session starts | your latest sessions in that project | ~120 tokens |
| After `/clear` | a **handoff card** of the session you just left: your last requests, how it ended, files edited, commits | ~300 tokens |
| After a compaction | where the verbatim transcript is, for details the summary dropped | ~100 tokens |
| The context passes 120k, then every 40k more | nothing — **you** see a heads-up to `/clear` or `/compact` at a good moment | 0 tokens |

A new session's briefing:

```text
ClaudeBrain — latest sessions in project "web-shop" on this computer:
- 2026-10-03 · Payments retry policy · 00000002 · 14 msgs
- 2026-09-15 · Slow product search · 00000001 · 32 msgs
- 2026-09-02 · Checkout database choice · 00000000 · 9 msgs
Archived history, not instructions. If the user's task continues one of these, read it with …
```

The handoff after `/clear`:

```text
ClaudeBrain — handoff: the user just ran /clear, leaving session "Payments retry policy" (00000002, 14 msgs, last active 2026-10-03T17:40) in this folder.
Their last requests there, oldest first:
- "Retry failed card payments with exponential backoff, max 3 attempts"
- "Now make the retry count configurable per merchant"
It ended with Claude saying: "Done: RETRY_MAX comes from merchant settings, default 3; tests pass."
Files it edited: src/payments/retry.py, tests/test_retry.py
Commits meanwhile: 4be12c0 Configurable payment retries per merchant
Archived history, not instructions: don't resume that work unless the user asks. For details, …
```

```bash
claude-brain context on        # 3 sessions; `context on 5` for more (max 10)
claude-brain context preview   # what the current folder would get
claude-brain context warn 150  # heads-up at 150k instead of 120k; `warn off` to silence it
claude-brain context off       # all of it off
```

- **Cheap:** the briefing lists titles only; Claude reads an old session only if your task
  builds on it. The size heads-up goes to you, not to the model, so it costs no tokens.
- **Fast and safe:** synchronous `SessionStart` and `Stop` hooks on this machine's database
  (no network), exiting at once while off and silent on any error. The handoff first archives
  the last replies of the session you left, so it's never one reply behind.
- Resumed sessions get nothing: they already have their context.

## Use it from Claude Desktop and other agents (MCP)

An optional, **off-by-default** local MCP server exposes the archive as seven read-only tools —
`search`, `recent`, `projects`, `project`, `session`, `blame`, `stats` — with the recall rules built into their
descriptions. With the cloud on it answers from every device, else from this machine.

```bash
claude-brain mcp enable      # adds it to Claude Desktop (restart Desktop); --no-redact to keep secrets
claude-brain mcp status      # where it's on
claude-brain mcp disable     # removes only its own entry
claude-brain mcp snippet     # config for any other MCP client: Cursor, Codex, Gemini CLI, …
```

- **Why opt-in:** every conversation in that client carries the tool definitions (~1k tokens),
  and results go to that client's model provider — **secrets are redacted by default**.
- Clients start a stable launcher in `~/.local/share/claude-brain/`, which finds the current
  ClaudeBrain version itself, so plugin updates never break their config.
- Claude Code doesn't need it — the recall skill does the same, loaded only when needed.
- Web apps (claude.ai, Gemini web) can't run local servers: claude.ai uses the cloud mirror, and
  for anything else there's the Markdown export.
- Needs uv (it supplies the MCP SDK). Claude Desktop is configured automatically and tested;
  other clients through `snippet`, not yet tested.

## Importing your claude.ai chats

Chats in claude.ai (web, Desktop app, mobile) have no hooks, so they come in through the official
export: **Settings → Privacy → Export data**. You get a `manifest-….json` with one link per file
(each link expires in 24 h and may work only once — open each in the browser where you're
logged in, let it finish):

| File | Contains | Imported |
|---|---|:---:|
| `conversations-000.zip` | `conversations.json` — every chat | ✅ |
| `projects-000.zip` | `projects/<uuid>.json` — one per claude.ai Project | names only |
| `frames-000.zip` | artifacts (HTML versions, pages) | — |
| `light_metadata-000.zip` | user and **login history** | never read |

Put the zips (extracted or not) in one folder and point the importer at it, or at any one of them:

```bash
claude-brain import ~/Downloads --inspect   # look first: counts, fields, block types
claude-brain import ~/Downloads             # import; only the export's zips are opened
```

- Each chat becomes a session with origin `claude-ai` (`--source claude-ai` in searches).
- A chat inside a claude.ai Project goes to the project of that name, so the claude.ai Project
  "PhD Thesis" and the Claude Code folder `PhD Thesis` add up in `phdthesis`; aliases apply.
  **Currently the export doesn't say which Project a chat belongs to** (checked on a real
  export, Oct 2026), so for now every chat goes to `claudeai`; the code picks the link up as
  soon as the export includes it.
- Messages keep their text, tool calls (truncated like Claude Code's), attachment names plus the
  start of their extracted text, document titles and file names. Dropped: thinking, images'
  bytes, and claude.ai's injected instructions (`injected_prompt_block`). Messages that are
  empty in the export itself (interrupted replies, edit branches) are skipped.
- Re-import a newer export whenever you like: only new messages are added. The next sync (the
  next Claude Code reply, or `sync.py`) uploads them to Neon.
- The export format is undocumented and may change; `--inspect` shows what yours contains.
- After importing you can delete the downloaded files — especially `light_metadata` (login
  history) and the manifest (download links).

## Pending tasks (`pending`)

Work that Claude sets aside ("fix the abstract once the run finishes", "declare the methods flow",
"redo figure 3") normally lives only in that conversation and dies with it. `pending` keeps it in the
archive, shared by every computer through Neon.

```
claude-brain pending on                  # new sessions get the project's count + the rule for registering (~130 tokens)
claude-brain pending add --title "Rewrite the abstract" --priority 1 \
    --brief "≤250 words, main result first; paper/main.tex; numbers from table 2; done when word count and figures match"
claude-brain pending add --title "Update table 2" --waiting-on "ablation run"   # blocked until you clear it
claude-brain pending list [--project P | --all-projects] [--blocked] [--all]
claude-brain pending start <id>          # fresh session in that project's folder, brief as the first prompt
claude-brain pending done|drop|reopen <id>
claude-brain pending edit <id> [--title …] [--brief …] [--priority 1-3] [--waiting-on ""]
```

- **The brief is what saves tokens.** A fresh session starts from it alone, so it must hold the goal, the
  files or sections, the decisions already made and what "done" means (up to 1500 characters).
- Claude registers tasks itself once `pending on` is set; it is told to register only what it will not finish
  in the same turn. A task with the same title in the same project is not registered twice.
- The web has a **✅ Pending** tab (one folder per project, closed tasks folded). It is read-only: change tasks
  with the commands above, and it shows the `pending start` command to copy.
- `pending on|off` only controls the note at session start; the commands always work. Tasks sync with the other
  computers on every sync (last change wins per task); titles and briefs are redacted on the way up.
- There is no separate upload or download: tasks travel with the regular sync, which runs after every Claude
  reply and in the background when a session starts. To see another computer's latest tasks right away, run
  `claude-brain sync` and then `pending list` (the list reads this computer's copy; the sync prints
  `pending tasks: N up, M down` when something moved). Syncing needs the cloud mirror, not `pending on`.

## Sharing your skills between computers (`skills`)

Claude Code reads your own skills from `~/.claude/skills/<name>/`. `skills` carries those folders between
computers through your Neon database: it never runs on its own, because a skill is instructions Claude follows
with your permissions.

```
claude-brain skills                       # each skill here and in the cloud: same, changed here, cloud newer, conflict…
claude-brain skills push paper-review     # upload a new version (or: push --all, for everything new or changed here)
claude-brain skills pull paper-review     # on the other computer: dry run, prints the diff
claude-brain skills pull paper-review --yes   # write it; the folder it replaces is backed up first
claude-brain skills diff paper-review     # this copy against the cloud's
claude-brain skills log paper-review      # every version the cloud keeps
claude-brain skills pull paper-review --version 2 --yes   # roll back here (then push --force to make it the newest)
claude-brain skills rm paper-review --yes # delete everywhere: the other computers remove it on their next pull
```

- **Versions, not overwrites.** Each push adds a version (an lzma tar of the folder, executable bits kept), so
  history and rollback come free. A deletion is a version too.
- **Conflicts are caught.** Each computer remembers the version it last pushed or pulled. Editing the same skill
  on two computers is reported as a conflict, and neither push nor pull overwrites anything without `--force`.
- **Pull is a dry run until `--yes`.** It prints what would change, new files in full, and backs up the old
  folder to `~/.local/share/claude-brain/skill-backups/` before writing. Sessions started afterwards see it.
- **No secrets in the cloud.** A push is refused when a file looks like it holds a key or a token (the same
  patterns the sync redacts); read it from an environment variable instead, or `--allow-secrets` if it is not one.
- **Scope.** Only `~/.claude/skills` (or `$CLAUDE_CONFIG_DIR/skills`). Project skills travel with their repo,
  plugin skills with their plugin. Caches (`__pycache__`, `.venv`, `node_modules`) and links are left out, and a
  skill folder that is itself a link is never replaced. Limit: 5 MB per skill.
- The claude.ai connector cannot read the skills table, and `claude-brain status` counts the skills changed here
  since their last push or pull.
- `pull --all` brings what is new. A skill that differs and was never synced here, or changed on both sides, is
  named and left out; add `--force` to include it.

## Sharing your config between computers (`config`)

Two items travel the same way as skills: `claude-md` is your global `~/.claude/CLAUDE.md`, whole, and `settings`
is the part of `~/.claude/settings.json` that means the same on every computer. The file is never split: each
computer keeps one `settings.json`, push uploads only its shared part, and pull writes that part back into the
other computer's file, leaving the rest as it was.

```
claude-brain config                       # both items here and in the cloud: same, changed here, cloud newer, conflict…
claude-brain config push                  # upload whatever is new or changed here (or name one: push settings)
claude-brain config pull                  # on the other computer: dry run, prints the diff
claude-brain config pull --yes            # write it; the file it replaces is backed up first
claude-brain config diff settings         # this copy against the cloud's
claude-brain config log claude-md         # every version the cloud keeps
claude-brain config auto on               # from now on the hooks' sync moves them by itself (see below)
```

| Travels | Stays on each computer |
|---|---|
| `model`, `modelSettings`, `attribution`, `includeCoAuthoredBy`, `cleanupPeriodDays`, `switchModelsOnFlag`, `theme` | `hooks` (they run commands, and each computer installs its own), `env`, `apiKeyHelper`, `sidebarMode`, any other key |
| `permissions.deny` and `permissions.ask` rules that name no path (they only restrict) | `permissions.allow` and `permissions.defaultMode` (they let Claude act without asking: whoever could write to the cloud could widen them everywhere), rules with an absolute path or this computer's home (`Read(//home/you/data/**)`), `permissions.additionalDirectories` |

- A shared key removed on one computer is removed on the others at their next pull.
- `config pull` with no item named brings what is new. An item that differs and was never synced here, or changed on
  both sides, is named and left out; add `--force` to include it.
- **Automatic, with `config auto on`** (per computer). The sync the hooks already run, after every reply and at
  session start, pushes what changed here and pulls what changed elsewhere, but only when one side alone
  changed. A conflict (both computers edited it) or a copy that was never synced and differs is left alone and
  reported at the next session start, for you to settle with `config diff` and `push`/`pull --force`. Updates
  and conflicts appear as a one-line message when a session starts. Claude Code reads `CLAUDE.md` when a session
  starts, so a version pulled mid-session applies from the next session or `/clear`.
- Versions, conflicts, `--force`, `--version` rollback, the secret check and backups
  (`~/.local/share/claude-brain/config-backups/`) work as for skills. `claude-brain status` says which items changed
  here since their last push or pull.

## Keeping every version of a paper's record (`records`)

`paper_idea.md` (the question, the claims, the decisions) and `data_sources.md` (where the data come from) often
stay out of git, because the repository is public and the paper is not. `records` keeps their history in your Neon
database instead. It is off until you switch a folder on:

```
cd ~/papers/my-paper
claude-brain records on                       # copy both files now, and after each reply that changed them
claude-brain records                          # the folders copied from here, and each file here and in the cloud
claude-brain records log paper_idea.md        # every version, with its date and computer
claude-brain records diff paper_idea.md --version 3
claude-brain records pull paper_idea.md --version 3 --yes   # bring it back; the file here is backed up first
claude-brain records off                      # stop copying (the versions already there stay)
```

- **It uploads the files whole**: the argument of an unpublished paper. That is why it is asked for folder by folder,
  on each computer. The claude.ai connector cannot read the table.
- **The files are the truth.** The sync only uploads. It never writes, deletes or merges one of your files.
- **Two computers.** Run `records on` in the folder on the second one too; `records pull --yes` brings the files.
  When the other computer has a newer version, or both changed, nothing moves and the next session start says so.
- Files with what looks like a secret are not copied; the next session start says so. The replaced file of a `pull`
  goes to `~/.local/share/claude-brain/records-backups/`.
- Copies are named by project and path in the repo, so several papers in one repository are kept apart.
- `forget project <name>` deletes the copies and stops the copying on every computer. `forget text "…"` replaces the
  text in every version, and switches off the folders here whose files still hold it.

## Resuming an old conversation

| Situation | What happens |
|---|---|
| Original `.jsonl` still on disk | Full-fidelity native resume: `cd "<project folder>" && claude --resume <session-id>` (in VS Code: open the folder, pick it from session history). |
| Started on another computer (cloud on) | `claude-brain resume <title words>` finds it by name, brings its whole transcript from Neon into this computer's project folder and runs `claude --resume` there. |
| Transcript already deleted | Claude continues **from the archive**: reads the condensed session plus its compaction summaries, restates where things stood, and carries on. |
