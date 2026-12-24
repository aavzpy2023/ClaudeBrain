# Development

[Back to the README](../README.md)

```bash
uv run pytest                      # in-memory fixtures and temp databases, a few seconds
claude plugin validate .           # plugin + marketplace manifests
claude --plugin-dir .              # try the plugin from a checkout, without installing it
```

```
.claude-plugin/
  plugin.json        plugin manifest (name "brain", shown as ClaudeBrain)
  marketplace.json   this repo is its own marketplace
hooks/hooks.json     SessionStart + Stop (async: ingest + sync), SessionEnd (ingest) → brain/hook.py;
                     SessionStart + Stop (sync) → brain/context.py (continuity, off by default)
skills/recall/       the recall skill (/brain:recall); install.py renders it for manual installs
commands/            /brain:setup and /brain:cloud
bin/claude-brain     CLI on Claude's PATH while the plugin is enabled
brain/
  cli.py       claude-brain subcommands
  db.py        schema, connection, project naming rules
  ingest.py    incremental JSONL → SQLite archiver
  hook.py      what the hooks run: ingest, then sync; logs errors, never fails
  carry.py     whole transcripts through Neon: upload on session end, `resume` anywhere
  pending.py   claude-brain pending: deferred tasks, the SessionStart note, `start`
  skillsync.py claude-brain skills: your ~/.claude/skills through Neon, versioned, explicit push/pull
  configsync.py claude-brain config: ~/.claude/CLAUDE.md and the shared keys of settings.json, same rules
  records.py   claude-brain records: a paper's paper_idea.md and data_sources.md, copied by the sync, opt-in
  context.py   optional continuity: briefing, /clear handoff, size heads-up (claude-brain context)
  blame.py     claude-brain blame: sessions that changed a file, why, and commits
  stats.py     claude-brain stats: volume, rhythm, streaks, projects, tools
  tokens.py    claude-brain tokens: token usage per model/project, and the cost of opening a session
  forget.py    claude-brain forget: sessions, projects or a string — tombstones, synced
  web.py       claude-brain web: read-only conversation viewer, Cloud/Local switch (stdlib http.server)
  datasette.json  `claude-brain browse`: hidden tables, facets, full-text search, canned queries
  remote.py    the read commands against Neon (all devices), run through uv
  export.py    Markdown/Obsidian export over any read API
  mcp_server.py   read-only MCP server (stdio) over the same read API, run through uv
  mcp_launch.py   stable launcher clients point at; finds the current version
  mcp_setup.py    claude-brain mcp enable | disable | status | snippet
  gitrepo.py   repo root + normalized remote of a folder, straight from .git files
  importer.py  claude.ai data export → sessions with origin claude-ai
  query.py     search / sessions / projects / digests — library + CLI
  sync.py      push to Neon (watermarks, redaction, offline-safe) — psycopg via uv
  install.py   manual installer (Windows / no plugins), --uninstall
remote/
  schema.sql   Postgres mirror, brain_* query functions, read-only role
  claude_ai_instructions.md   template for the claude.ai connector + project
tests/         synthetic transcripts, temp databases
docs/          the reference the README links to
context.md     index for Claude: where each rule lives
assets/        demo.gif / make_demo.py (from a synthetic archive), social-preview.png / make_social.py
```

The query layer is plain functions over a `sqlite3.Connection`, so an MCP server could reuse it
as is.
