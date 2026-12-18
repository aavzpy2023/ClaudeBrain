# FAQ

[Back to the README](../README.md)

<details>
<summary><b>I pasted a password into a session. How do I get it out?</b></summary>

```bash
claude-brain forget text "the-password"          # dry run: where it appears
claude-brain forget text "the-password" --yes    # replace it with [REDACTED:manual]
```

It is replaced in the archive, digests and titles here, and in Neon on the next sync. Claude
Code's own transcript files still contain it — the command lists them; delete them if you
don't need to resume those sessions. **Rotate the password anyway**: forgetting it doesn't
un-leak it. Other computers keep their own local copy of *their* sessions; run it there too if
it was pasted there.

To drop whole conversations: `claude-brain forget session <id>` (several ids, or
`project <name>`). They are deleted here, from the cloud, and from your other computers on
their next sync, and they never come back — ingest and import skip forgotten sessions, even
if you keep using that session. Add `--transcripts` to delete Claude Code's files too
(those sessions can't be resumed afterwards).
</details>

<details>
<summary><b>Do I have to open each project for it to be archived / synced?</b></summary>

No. The hooks live in your **user** settings (`~/.claude/settings.json`), so they run in every
project you open, and each run scans **all** of `~/.claude/projects/`, not just the current
project: whichever session triggers it, new messages from every project are archived and
pushed. Only what changed since the last run is read (~0.1 s). The first run's backfill is
global too.

Example — a computer with 5 projects:

- The first session you open after installing (in any project) archives — and, with the cloud
  on, uploads — the existing sessions of **all 5**, in the background. With the manual installer it happens during the
  install itself.
- Afterwards you work in project A while a session of project B is still running in another
  window: B's new messages go up with the next Claude reply, whether that reply is in A or in B.
  No project waits for you to open it.

</details>

<details>
<summary><b>What happens when I install it on another computer?</b></summary>

Install the plugin there, then `claude-brain cloud connect` (the same Neon project) and
`claude-brain cloud setup` — or copy the `.env` over. When you open your first session there, the
hook:

1. archives every Claude Code session that computer still has, all projects, into its own
   local `brain.db`, and detects each session's git repo (the project folders must exist there;
   missing ones fall back to the folder name — re-check later with `claude-brain ingest --full`);
2. downloads the aliases from Neon and relabels those sessions with them (`leai` or
   `leai-cli/src` → `devleaicli`);
3. uploads messages and sessions to Neon, already under the right project names;

and from then on every reply there is archived and pushed. `claude-brain cloud status` lists
every computer and its last sync; `claude-brain sync` forces a push.

In claude.ai, sessions from both computers then appear together under the same project. Keep in
mind:

- Only what that computer still has can be recovered: until `cleanupPeriodDays` is raised
  (`/brain:setup`), Claude Code there was deleting sessions older than 30 days.
- Forgot the `.env`? Everything works locally; add it later and the next reply uploads it all.
- Each machine's local `brain.db` holds only its own sessions; the union lives in Neon. With the
  cloud on, Claude Code reads that union from every machine (offline: local only), and so does
  claude.ai.
- The first sync takes seconds to a couple of minutes depending on volume; later ones only send
  what's new.

</details>

<details>
<summary><b>Does a session merge with "the same session" on another computer?</b></summary>

There is no such thing: Claude Code gives every conversation its own id on the machine where it
happens. What merges is the **project** — sessions from all computers that belong to the same
repo (same remote) or the same aliased folder end up under one project name.

</details>
