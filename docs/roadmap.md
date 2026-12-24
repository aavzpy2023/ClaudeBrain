# Roadmap

[Back to the README](../README.md)

- [x] Incremental, idempotent archiver for all Claude Code surfaces
- [x] Full-text search, projects, sessions, lazy digests, aliases
- [x] Real-time archiving (async `Stop` hook)
- [x] Resume workflow (native `--resume` or from the archive)
- [x] **claude.ai access** — Neon mirror + official Neon MCP connector, read-only
- [ ] Save digests from claude.ai (write grant on `digests` only, pulled back to local)
- [x] **claude.ai importer** — the official data export (`conversations.json`) for non-Code chats
- [x] Importer validated against a real export (Oct 2026: 51 chats, 924 messages)
- [ ] Assign imported claude.ai chats to projects (the export has no chat→project link)
- [x] Word variants (light stemming + prefix), `OR` / phrases / exclusions, identical locally and in Neon
- [ ] CJK-aware search (FTS5 `trigram` tokenizer / Postgres `pg_trgm`) for Chinese, Japanese, Korean
- [x] Optional local MCP server (read-only, redacted, per-client opt-in) — Claude Desktop automatic
- [ ] `mcp enable` for Cursor, Codex and Gemini CLI (today: `mcp snippet`)
- [ ] Optional semantic search — design notes:
  - Local only for free-text queries: `fastembed` (ONNX, CPU) with a **multilingual** model
    (the default `bge-small-en` is English-only), run via `uv --with fastembed` so the core
    stays dependency-free; embed in batches (not in the per-reply hook), chunk long messages,
    skip tool output, merge with keyword hits (e.g. reciprocal rank fusion).
  - Neon: pgvector stores the vectors but can't embed a new query (Neon's in-database
    `pgrag` is deprecated and English-only), so claude.ai gets **"more like this"** instead:
    `brain_similar(message_id)` ranks by the stored vector of a message found by keyword
    search — cross-language with a multilingual model.
  - ~35 MB of vectors for ~23k messages at 384 dimensions. Build it only if keyword search
    plus Claude's query expansion proves insufficient in practice.
- [ ] Topics inside a project (`phdthesis → paperdownloader / writing / tooling`), assigned while summarizing
- [x] Installer (paths, skill, settings merge, backfill, first sync)
- [x] Claude Code plugin + marketplace (local by default, cloud opt-in)
- [x] Demo GIF (CLI, including `blame`) and a social preview image
- [ ] A GIF of asking Claude in a real session
- [x] `blame` (why a file changed), `stats`, `forget`, `browse` (Datasette)
- [x] `web`: read conversations in the browser, live from Neon or local, one switch
- [x] Handoff card after `/clear`, transcript pointer after a compaction, context-size heads-up
- [ ] Session briefing: also the digest's open items, when one exists
- [x] Several computers feeding one cloud mirror
- [x] Pending tasks shared between computers, started as fresh short sessions
- [ ] `web`: close and edit pending tasks from the browser (today: CLI only)
- [x] Your own skills on every computer: versioned push/pull through Neon
- [ ] `web`: a Skills tab (versions and diffs)
- [x] Your global `CLAUDE.md` and the shared keys of `settings.json` on every computer
- [x] Every version of a paper's `paper_idea.md` and `data_sources.md` in Neon, opt-in per folder
- [ ] A table of their decisions, derived from those copies ("what did we decide about X?")
- [x] Share aliases across machines through Neon
- [x] Windows support (exec-form hooks, both path styles) — awaiting a real-machine test
- [x] Git-aware projects: same remote = same project, on any machine and in any subfolder
