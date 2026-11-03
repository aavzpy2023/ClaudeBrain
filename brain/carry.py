"""Carry whole transcripts through Neon, so `claude --resume` works on any computer.

The archive keeps clipped messages, which can't rebuild a transcript; this keeps each raw JSONL
(secrets redacted, lzma) in the owner-only `transcripts` table. A transcript goes up once its
session has ended or gone idle, never after every reply: Neon bills the history of every
rewritten row. How long the cloud keeps them is one shared setting (`brain_meta`), so two
computers never prune each other's choice away.

Usage: claude-brain resume [<title words | id prefix>] [--cwd DIR] [--print]
"""
import argparse
import json
import lzma
import os
import re
import shlex
import shutil
import socket
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from brain import utf8_output
from brain.db import connect, forgotten_ids, project_of_cwd
from brain.ingest import DEFAULT_ROOT, ingest
from brain.sync import _meta, _set_meta, connect_awake, neon_url, redact

IDLE_SECONDS = 30 * 60
DAYS_KEY = "transcript_days"
BLOCKED = -1  # sync_state value: never upload this transcript (it holds a forgotten string)
_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


def project_dir_name(cwd: str) -> str:
    """Claude Code's folder for a cwd under ~/.claude/projects: every other character becomes '-'."""
    return re.sub(r"[^A-Za-z0-9]", "-", cwd)


def _redact_value(value):
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, list):
        return [_redact_value(v) for v in value]
    if isinstance(value, dict):
        return {k: _redact_value(v) for k, v in value.items()}
    return value


def redact_transcript(data: bytes) -> bytes:
    """Redact secrets inside JSON string values. Regexes over the raw line could run across a
    quote and break the JSON, so only lines that look secret are parsed and re-serialized;
    every other line keeps its exact bytes."""
    out = []
    for line in data.splitlines(keepends=True):
        text = line.decode("utf-8", errors="replace")
        probe = text.replace('\\"', '"')  # an escaped quote would hide `token = "…"` from the regexes
        if redact(probe) == probe:
            out.append(line)
            continue
        try:
            fixed = json.dumps(_redact_value(json.loads(text)), ensure_ascii=False, separators=(",", ":"))
        except ValueError:
            fixed = redact(text).rstrip("\n")
        out.append((fixed + "\n").encode("utf-8"))
    return b"".join(out)


def pack(path: Path) -> tuple[bytes, int]:
    """(compressed redacted transcript, complete lines). A line still being written waits."""
    data = path.read_bytes()
    data = data[: data.rfind(b"\n") + 1]
    return lzma.compress(redact_transcript(data)), data.count(b"\n")


def keep_days(remote) -> int | None:
    """None = keep every transcript, 0 = carrying is off, N = keep the last N days."""
    value = _meta(remote, DAYS_KEY)
    if value is None or value == "all":
        return None
    return 0 if value == "off" else int(value)


def parse_days(value: str) -> str:
    value = value.strip().lower().removesuffix("d")
    if value in ("all", "off") or (value.isdigit() and int(value) > 0):
        return value
    raise ValueError(f"{value!r}: use all, off or a number of days (7, 14, 30…)")


def _sent(local: sqlite3.Connection) -> dict[str, int]:
    return {k.split(":", 1)[1]: v for k, v in
            local.execute("SELECT key, value FROM sync_state WHERE key LIKE 'transcript:%'")}


def _mark_sent(local: sqlite3.Connection, session_id: str, size: int) -> None:
    local.execute("INSERT OR REPLACE INTO sync_state(key, value) VALUES (?, ?)", (f"transcript:{session_id}", size))
    local.commit()


def due_transcripts(local: sqlite3.Connection, root: Path, days: int | None, now: float,
                    idle: int = IDLE_SECONDS, ended: str | None = None) -> list[Path]:
    """Main transcripts changed since their last upload, idle for `idle` seconds (or the session
    that just ended), and within the kept window."""
    forgotten, sent = forgotten_ids(local), _sent(local)
    due = []
    for path in sorted(root.glob("*/*.jsonl")):
        sid = path.stem
        if not _UUID.match(sid) or sid in forgotten or sent.get(sid) == BLOCKED:
            continue
        st = path.stat()
        if sent.get(sid) == st.st_size:
            continue
        if sid != ended and now - st.st_mtime < idle:
            continue
        if days and now - st.st_mtime > days * 86400:
            continue
        due.append(path)
    return due


def push_transcripts(local: sqlite3.Connection, remote, root: Path = DEFAULT_ROOT,
                     ended: str | None = None, now: float | None = None) -> int:
    """Upload due transcripts and prune those past the kept window; returns how many went up.
    A shorter copy never replaces a longer one, so a computer holding an old copy of a session
    continued elsewhere can't roll the cloud back."""
    days = keep_days(remote)
    remote.commit()
    if days == 0:
        return 0
    now = time.time() if now is None else now
    host = socket.gethostname()
    sent = 0
    for path in due_transcripts(local, root, days, now, ended=ended):
        size, mtime = path.stat().st_size, path.stat().st_mtime
        blob, lines = pack(path)
        if lines:
            remote.execute(
                """INSERT INTO transcripts AS t (session_id, host, lines, bytes, modified_at, uploaded_at, data)
                   VALUES (%s, %s, %s, %s, %s, now(), %s)
                   ON CONFLICT (session_id) DO UPDATE SET
                     host = excluded.host, lines = excluded.lines, bytes = excluded.bytes,
                     modified_at = excluded.modified_at, uploaded_at = excluded.uploaded_at,
                     data = excluded.data
                   WHERE t.lines < excluded.lines""",
                (path.stem, host, lines, size, datetime.fromtimestamp(mtime, timezone.utc), blob))
            remote.commit()
            sent += 1
        _mark_sent(local, path.stem, size)
    if days:
        remote.execute("DELETE FROM transcripts WHERE modified_at < now() - make_interval(days => %s)", (days,))
        remote.commit()
    return sent


def forget_text(local: sqlite3.Connection, remote, text: str, root: Path = DEFAULT_ROOT) -> int:
    """`forget text`: a compressed transcript can't be edited in place, so the cloud copy of every
    local transcript holding the string is deleted and never uploaded again."""
    needle = text.encode("utf-8")
    hit = [p.stem for p in root.glob("*/*.jsonl") if needle in p.read_bytes()]
    if hit:
        remote.execute("DELETE FROM transcripts WHERE session_id = ANY(%s)", (hit,))
        for sid in hit:
            _mark_sent(local, sid, BLOCKED)
    return len(hit)


def transcript_summary(remote) -> str:
    count, size = remote.execute("SELECT COUNT(*), COALESCE(SUM(octet_length(data)), 0) FROM transcripts").fetchone()
    days = keep_days(remote)
    keep = {None: "all", 0: "off"}.get(days, f"last {days} days")
    return f"transcripts {count} stored ({size / 1e6:.1f} MB compressed), keeping: {keep}"


def set_days(remote, value: str) -> str:
    _set_meta(remote, DAYS_KEY, parse_days(value))
    remote.commit()
    return transcript_summary(remote)


# --- resume -------------------------------------------------------------------------------

def find_sessions(local: sqlite3.Connection, remote, words: str, limit: int = 15) -> list[dict]:
    """Sessions whose id starts with `words` or whose title contains it (newest first); every
    session when `words` is empty. From Neon when connected (all computers), else local."""
    key = words.strip().lower()
    if remote is not None:
        rows = remote.execute(
            """SELECT s.session_id, s.title, s.project, s.project_cwd, s.host, s.last_ts,
                      t.lines AS cloud_lines
               FROM sessions s LEFT JOIN transcripts t USING (session_id)
               WHERE s.msg_count > 0 AND (%s = '' OR s.session_id LIKE %s || '%%'
                     OR brain_unaccent(lower(s.title)) LIKE '%%' || brain_unaccent(%s) || '%%')
               ORDER BY s.last_ts DESC NULLS LAST LIMIT %s""", (key, key, key, limit)).fetchall()
        remote.commit()
        cols = ("session_id", "title", "project", "project_cwd", "host", "last_ts", "cloud_lines")
        found = [dict(zip(cols, r)) for r in rows]
    else:
        found = [dict(r) | {"host": None, "cloud_lines": None} for r in local.execute(
            """SELECT session_id, title, project, project_cwd, last_ts FROM sessions
               WHERE msg_count > 0 AND (? = '' OR session_id LIKE ? || '%' OR lower(title) LIKE '%' || ? || '%')
               ORDER BY last_ts DESC LIMIT ?""", (key, key, key, limit))]
    exact = [s for s in found if key and s["session_id"].startswith(key)]
    return exact or found


def local_transcript(root: Path, session_id: str) -> Path | None:
    return next(root.glob(f"*/{session_id}.jsonl"), None)


def choose_cwd(local: sqlite3.Connection, session: dict, here: str, path: Path | None = None) -> str | None:
    """The folder to resume in: the session's own if it exists here, else this folder or a
    known one of the same project. A transcript already on disk pins it: Claude Code only finds
    a session from the folder whose encoded name holds it."""
    own = session.get("project_cwd")
    known = [r[0] for r in local.execute(
        "SELECT project_cwd FROM sessions WHERE project = ? AND project_cwd IS NOT NULL ORDER BY last_ts DESC",
        (session.get("project"),))]
    if path is not None:
        return next((c for c in [own, here, *known]
                     if c and project_dir_name(c) == path.parent.name and Path(c).is_dir()), None)
    if own and Path(own).is_dir():
        return own
    if project_of_cwd(local, here) == session.get("project"):
        return here
    return next((c for c in known if Path(c).is_dir()), None)


def download(local: sqlite3.Connection, remote, session_id: str, target: Path) -> int:
    """Write the cloud copy to `target` and archive it here; returns its lines."""
    blob, lines = remote.execute("SELECT data, lines FROM transcripts WHERE session_id = %s",
                                 (session_id,)).fetchone()
    remote.commit()
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".part")
    tmp.write_bytes(lzma.decompress(blob))
    tmp.replace(target)
    local.execute("DELETE FROM files WHERE path = ?", (str(target),))  # new bytes: re-read from 0
    local.commit()
    ingest(local, target.parent.parent, paths=[target])
    _mark_sent(local, session_id, target.stat().st_size)
    return lines


def _count_lines(path: Path) -> int:
    with path.open("rb") as fh:
        return sum(1 for _ in fh)


def _describe(s: dict, root: Path) -> str:
    where = "here" if local_transcript(root, s["session_id"]) else ("cloud" if s["cloud_lines"] else "—")
    host = f"@{s['host']}" if s.get("host") else ""
    return (f"  {(s['last_ts'] or '')[:10]}  {s['session_id'][:8]}  {(s['title'] or '(untitled)')[:50]:<50}  "
            f"{s['project'] or ''} {host}  [{where}]")


def resume(local: sqlite3.Connection, remote, words: str, root: Path = DEFAULT_ROOT,
           cwd: str | None = None, launch: bool = True) -> int:
    matches = find_sessions(local, remote, words)
    if len(matches) != 1:
        if not matches:
            print(f"no session matches {words!r}")
            return 1
        print("several sessions match; pass more title words or the id:" if words else "latest sessions:")
        print("\n".join(_describe(s, root) for s in matches))
        print("[here] = transcript on this computer, [cloud] = can be brought here, — = only on its computer")
        return 0 if not words else 1
    session = matches[0]
    sid = session["session_id"]
    path = local_transcript(root, sid)
    cloud_lines = session["cloud_lines"] or 0
    if path is not None and cloud_lines <= _count_lines(path):
        cwd = cwd or choose_cwd(local, session, os.getcwd(), path)
    elif cloud_lines:
        cwd = cwd or choose_cwd(local, session, os.getcwd())
        if not cwd:
            print(f"no folder of project {session['project']!r} on this computer: run this from the project "
                  f"folder or pass --cwd DIR")
            return 1
        target = path or root / project_dir_name(cwd) / f"{sid}.jsonl"
        lines = download(local, remote, sid, target)
        print(f"brought {lines} lines of \"{session['title']}\" from {session['host'] or 'the cloud'}")
    else:
        where = f" (on {session['host']})" if session.get("host") else ""
        print(f"\"{session['title']}\"{where} has no transcript here or in the cloud yet: it goes up when "
              f"the session ends there (or after {IDLE_SECONDS // 60} min idle and the next sync)")
        return 1
    if not cwd:
        cwd = os.getcwd()
    command = f"cd {shlex.quote(cwd)} && claude --resume {sid}"
    claude = shutil.which("claude")
    if not launch or not claude or not sys.stdin.isatty():
        print(command)
        return 0
    print(f"resuming \"{session['title']}\" in {cwd}")
    return subprocess.call([claude, "--resume", sid], cwd=cwd)


def main(argv=None) -> None:
    utf8_output()
    parser = argparse.ArgumentParser(prog="claude-brain resume",
                                     description="continue a session from any computer: by title words or id")
    parser.add_argument("words", nargs="*", help="title words or id prefix (none: list the latest sessions)")
    parser.add_argument("--cwd", help="folder to resume in (default: the session's, or this project's)")
    parser.add_argument("--print", action="store_true", help="print the command instead of launching claude")
    parser.add_argument("--local", action="store_true", help="only this computer's archive")
    args = parser.parse_args(argv)
    local = connect()
    remote = None
    url = None if args.local else neon_url()
    if url:
        try:
            import psycopg

            remote = connect_awake(url, attempts=1)
        except ImportError:
            print("cloud skipped (needs uv for the Postgres driver): this computer's sessions only", file=sys.stderr)
        except psycopg.OperationalError:
            print("cloud unreachable: showing this computer's sessions only", file=sys.stderr)
    code = resume(local, remote, " ".join(args.words), cwd=args.cwd, launch=not args.print)
    if remote is not None:
        remote.close()
    sys.exit(code)


if __name__ == "__main__":
    main()
