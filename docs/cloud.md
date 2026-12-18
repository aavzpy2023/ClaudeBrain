# Cloud mirror and several computers

[Back to the README](../README.md)

## ☁️ Cloud mirror + claude.ai access (optional)

Turn it on whenever you like; until then nothing leaves your machine. Easiest: run
`/brain:cloud`. By hand:

1. Create a free [Neon](https://neon.tech) project.
2. In **your own terminal** (never in a chat — conversations get archived):
   ```bash
   claude-brain cloud connect     # hidden prompt for the connection string + the project id
   ```
   It saves them in `~/.config/claude-brain/.env`, readable only by you. (Plugin installs: the
   command isn't on your shell's PATH — `/brain:cloud` prints the full line for your machine.)
   Writing that file by hand works too: `NEON_URL=postgresql://…` (Neon → Connect, owner role)
   and `NEON_PROJECT_ID=…` (Settings → General), then `chmod 600`.
3. `claude-brain cloud setup` — tables, search functions and the read-only role `brain_reader`
   with its connector password, then uploads everything archived so far. From now on the hook
   pushes after every reply. Safe to re-run.
4. `claude-brain cloud instructions` — prints the connector URL and the claude.ai "Brain"
   project instructions, filled in with your project id
   (template: [`remote/claude_ai_instructions.md`](../remote/claude_ai_instructions.md)).

`claude-brain cloud status` shows what the cloud holds: schema version, each computer's sessions
and last sync.

**Upgrades take care of themselves.** The cloud schema carries a version; when a newer
ClaudeBrain syncs, it upgrades the schema first (one machine at a time, under a lock). It never
goes backwards: a computer still on an older ClaudeBrain keeps uploading but leaves the schema
alone, and `cloud status` there says to update it.

What reaches the cloud is redacted first: API keys, GitHub/AWS/Google/Slack tokens, JWTs,
private keys, passwords in URLs and `password=`/`token:`-style assignments become
`[REDACTED:…]`. The connector runs as `brain_reader`, a role created with SQL that can only
`SELECT` (Console-created Neon roles join `neon_superuser` and could read everything), inside
read-only transactions (`readonly=true`) and with only Neon's SQL tools exposed
(`category=querying`).

## 🔄 Who updates what

**Only your computers write; claude.ai only reads.**

```
opening or resuming a session (SessionStart hook → hook.py, background)
   └─ same as below: catches up before your first question
every Claude reply (Stop hook → hook.py, background)
   ├─ ingest.py → local brain.db          always, offline too
   └─ sync.py   ⇄ Neon                    new rows up, aliases both ways; only when online
closing a session (SessionEnd hook → hook.py)
   └─ ingest.py → local brain.db          (its last messages reach Neon with the next reply)
you, from time to time
   └─ importer.py → local brain.db        claude.ai chats; reach Neon with the next sync
```

- `sync.py` connects with the owner string in `~/.config/claude-brain/.env` — the only
  credential that can write, and it never leaves the machine.
- Offline? Archiving keeps working locally; the next reply with internet uploads the backlog.
- Neon sleeps when idle. The sync retries (3 × 8 s) so a suspended database can wake, and every
  miss is logged in `ingest.log` with its cause (`timeout`, `closed by the server`, `authentication`,
  `dns`) — that tells a sleeping Neon from a network that blocks it. `claude-brain web` waits 5 s at
  most and falls back to the local archive by itself.
- Computer off? Neon stays as of the last synced reply; claude.ai keeps answering from that.
- Chats in claude.ai / the mobile app are **not** written automatically (no hooks there) —
  bring them in from time to time with the importer (see [Importing your claude.ai chats](usage.md#importing-your-claudeai-chats)).
- Force a sync by hand: `claude-brain sync`; see where things stand: `claude-brain status`.

## 💻 Several computers

Install the plugin on each machine, then run `claude-brain cloud connect` (same Neon
project) and `claude-brain cloud setup` there. Setup sees the database is already set up: it
leaves the connector's password alone — claude.ai keeps working, nothing to redo there — and
just uploads that machine's history.
Each computer keeps its own local `brain.db` (its own sessions) and pushes into the shared
mirror, so claude.ai sees the union of all of them.

- No collisions: messages and sessions use Claude Code's global UUIDs; digests are keyed by
  `<hostname>:<local id>`, and each sync pulls the other machines' project digests down, so the
  newest one (by date) opens your next session wherever you are.
- On a new machine, the first session after installing backfills that machine's existing
  transcripts (whatever Claude Code hasn't deleted yet) and uploads them.
- **The same project adds up across machines.** A session's project is decided, most specific
  first, by: an alias on its git remote → an alias on any folder of its cwd (deepest first) →
  the repo's name (from the remote, else the repo root folder) → the cwd's last folder. The
  remote is read from `.git/config` (worktrees and submodules included, no `git` binary needed)
  the first time a session is seen and then kept, even if the folder is deleted later. So a
  clone named differently, or a session opened in `repo/src/deep`, still lands in the repo's
  project. Aliases are keyed by folder name or remote (`leai-cli` → `devleaicli` wherever it
  lives). Aliases sync both ways through Neon (last write wins), so one created at home
  relabels the work PC's sessions on its next sync — and vice versa.
- A *session* belongs to one machine (Claude Code gives each conversation its own id); it's the
  *project* that collects sessions from every computer.
- **Continue a session on another computer.** When a session ends (or after 30 min idle and
  the next sync), its whole transcript goes up to Neon once: secrets redacted, lzma (~5× smaller;
  400 MB of transcripts ≈ 75 MB). Elsewhere, `claude-brain resume` lists the latest sessions by
  title, `claude-brain resume <title words | id>` brings one into the matching project folder
  and resumes it; when you come back, the longer copy wins. Name a session with `/rename` to
  find it easily. `claude-brain cloud transcripts 7|14|30|all|off` sets how long the cloud
  keeps them (one setting for all computers; default `all`).
- With the cloud on, Claude Code on **any** machine searches the union too: read commands go to
  Neon and tag every session with its `@host` (so Claude knows where it can be resumed), falling
  back to the local archive when offline. `--local` limits a command to this machine.
- On a machine you don't fully trust (e.g. a work laptop), consider a dedicated Neon role with
  only `INSERT/UPDATE/SELECT` on the three tables instead of the owner string.
