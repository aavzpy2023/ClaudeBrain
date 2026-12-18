# Installing and updating

[Back to the README](../README.md)

The plugin install is in the README. Here: updates, the manual install, and the command in your own terminal.

## Updating

Plugins aren't updated on their own. On **each computer**, from a terminal:

```bash
claude plugin marketplace update aavzpy2023
claude plugin update brain@aavzpy2023
```

Then restart Claude Code (hooks load when a session starts). `claude plugin list` shows the
installed version. Your database, settings and cloud connection are untouched, and the cloud
schema upgrades itself on the next sync. Update every computer you use: one still on an old
version won't apply what you `forget` elsewhere. With the manual install, `git pull` and run
`install.py` again instead.

<details>
<summary><b>Manual install</b> — Windows, or without plugins</summary>

The plugin's hooks call `python3`, which most Windows installs don't have. The manual installer
writes hooks with the exact interpreter that runs it, so use it there (or if you don't use
plugins). **Use one or the other, not both** — both would run the hooks.

```bash
git clone https://github.com/aavzpy2023/ClaudeBrain.git ~/Projects/ClaudeBrain
python3 ~/Projects/ClaudeBrain/brain/install.py          # Windows: py -3 brain\install.py
```

| Step | What it does |
|---|---|
| Skill | Renders the skill with this machine's paths into `~/.claude/skills/claude-brain/` |
| Hooks | Async `SessionStart` and `Stop` hooks (ingest, then sync if Neon is configured, then a detached digest refresh when real work is pending) and a `SessionEnd` hook (ingest), exec form, no shell |
| Permission | Allows the skill's exact command, so queries never prompt |
| Retention | Raises `cleanupPeriodDays` to 3650 |
| Backfill | Archives everything Claude Code still has on disk |
| Cloud | With `NEON_URL` already set: creates the remote schema and uploads |

It merges into `~/.claude/settings.json` without touching your other settings, replaces its
own previous hooks instead of duplicating them, and leaves a backup in
`settings.json.bak-claudebrain`. Honors `CLAUDE_CONFIG_DIR`. Open `/hooks` once (or restart
Claude Code) afterwards. `python3 brain/install.py --uninstall` removes its hooks, permission
and skill — e.g. before switching to the plugin — and keeps your database.

On Windows the files live under your user folder: `%USERPROFILE%\.claude\` for Claude Code,
`%USERPROFILE%\.local\share\claude-brain\brain.db` for the database. Claude's own queries go
through its Bash tool (Git Bash), hence the forward-slash paths in the skill. Windows support is
not yet tested on a real machine.

</details>

## `claude-brain` in your own terminal

Neither install puts `claude-brain` on **your** shell's PATH: the plugin adds it to Claude's
PATH only, and the manual installer doesn't touch it. Typing `claude-brain …` in a terminal
gives `command not found` until you link it once, from a clone (the plugin's own folder changes
with every version, so a link to it breaks on the next update):

```bash
# Linux / macOS (~/.local/bin must be on your PATH)
mkdir -p ~/.local/bin
ln -s ~/Projects/ClaudeBrain/bin/claude-brain ~/.local/bin/claude-brain
claude-brain context preview    # check
```

On Windows, save a `claude-brain.cmd` in any folder on your PATH:

```bat
@py -3 "%USERPROFILE%\Projects\ClaudeBrain\bin\claude-brain" %*
```

Without the link, call it by its full path: `python3 ~/Projects/ClaudeBrain/bin/claude-brain …`.
