# Configuration and backups

[Back to the README](../README.md)

| Variable / file | Default | Purpose |
|---|---|---|
| `CLAUDE_BRAIN_DB` | `~/.local/share/claude-brain/brain.db` | Database location |
| `CLAUDE_CONFIG_DIR` | `~/.claude` | Claude Code's folder: transcripts, settings, skills |
| `NEON_URL` (env or `~/.config/claude-brain/.env`) | — | Owner connection string; enables the cloud mirror (`claude-brain cloud connect` writes it) |
| `ingest.py --root` | `~/.claude/projects` | Where transcripts are read from |
| `claude-brain ingest --full` | off | Re-read every file from the start (safe: deduplicated) |
| `~/.local/share/claude-brain/context` | absent (off) | Session continuity: number of sessions to list (`claude-brain context on [N]`) |
| `~/.local/share/claude-brain/context-warn` | 120 | Context size heads-up, in thousands of tokens; 0 = off (`claude-brain context warn`) |
| `~/.local/share/claude-brain/ingest.log` | — | Hook errors end up here |

**Backups:** the database is a single file. Snapshot it safely, even while it is in use:

```bash
sqlite3 ~/.local/share/claude-brain/brain.db ".backup '/path/to/backup/brain.db'"
```

Don't put the *live* database in a synced folder (Dropbox, Drive…) — sync can corrupt a SQLite
file mid-write. Back it up there instead.
