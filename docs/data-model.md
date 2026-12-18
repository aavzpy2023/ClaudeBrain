# What gets stored

[Back to the README](../README.md)

| Role | Content | Shown by default |
|---|---|:---:|
| `user` | Your messages, minus injected noise (`<system-reminder>`, IDE selections…) | ✅ |
| `assistant` | Claude's prose replies, in full | ✅ |
| `summary` | Claude Code's own compaction summaries and "while you were away" recaps — dense gold | ✅ |
| `tool` | Tool calls (input truncated to 300 chars) and results (truncated to 200 chars) | `--tools` |

Dropped entirely: thinking blocks, meta messages, task notifications, API bookkeeping, images.
Imported claude.ai chats use the same roles (their conversation `summary`, when present, as `summary`).
Subagent messages are kept but flagged (`--sidechain` to include them).

## Data model

```mermaid
erDiagram
    PROJECT ||--o{ SESSION : "git remote, folder name or alias"
    SESSION ||--o{ MESSAGE : contains
    PROJECT ||--o{ DIGEST : "summarized by"
    SESSION ||--o{ DIGEST : "summarized by"
    ALIAS }o--|| PROJECT : "renames"
    PROJECT ||--o{ PENDING : "deferred work"

    SESSION {
        text session_id PK
        text project
        text project_cwd
        text entrypoint "cli | claude-vscode | claude-desktop | claude-ai"
        text title "AI title, or your /rename"
        text first_ts
        text last_ts
        int  msg_count
        text repo "normalized git remote, if any"
    }
    ALIAS {
        text folder PK "folder name or git remote"
        text project
        text updated_at "last write wins across machines"
    }
    MESSAGE {
        text uuid PK
        text session_id FK
        text ts
        text role "user | assistant | summary | tool"
        int  is_sidechain
        text text "FTS5-indexed"
    }
    PENDING {
        text id PK "uuid"
        text project
        text title
        text brief "self-contained: what a fresh session reads"
        text status "open | blocked | in_progress | done | dropped"
        int  priority "1 high .. 3 low"
        text updated_at "last write wins across machines"
    }
    DIGEST {
        int  id PK
        text scope "project | session"
        text key
        text covers_until_ts
        text content
    }
```
