import json
import lzma
import os

from conftest import CWD, SID, SID2, rec, session_records, write_jsonl

from brain import carry
from brain.ingest import ingest

NOW = 2_000_000_000.0


class CarryNeon:
    """Answers the keep-days setting and the transcript download; records every statement."""

    def __init__(self, days=None, blob=None, lines=0):
        self.days, self.blob, self.lines, self.sql = days, blob, lines, []

    def execute(self, query, params=None):
        q = " ".join(str(query).split())
        self.sql.append((q, params))
        if q.startswith("SELECT value FROM brain_meta"):
            self.row = (self.days,) if self.days is not None else None
        elif q.startswith("SELECT data, lines FROM transcripts"):
            self.row = (self.blob, self.lines)
        else:
            self.row = None
        return self

    def fetchone(self):
        return self.row

    def commit(self):
        pass

    def inserts(self):
        return [p for q, p in self.sql if q.startswith("INSERT INTO transcripts")]


def _age(path, seconds):
    os.utime(path, (NOW - seconds, NOW - seconds))


def test_project_dir_name_matches_claude_code():
    assert carry.project_dir_name("/home/u/Projects/__GITHUB__x/claude_brain") == \
        "-home-u-Projects---GITHUB--x-claude-brain"
    assert carry.project_dir_name("C:\\Users\\u\\repo") == "C--Users-u-repo"


def test_redaction_keeps_clean_lines_byte_for_byte_and_json_valid():
    clean = b'{"type":"user","message":{"content":"hola"}}\n'
    secret = json.dumps({"message": {"content": 'token = "abcdefgh12345678"'}}).encode() + b"\n"
    out = carry.redact_transcript(clean + secret)
    first, second = out.splitlines(keepends=True)
    assert first == clean
    assert "abcdefgh12345678" not in second.decode()
    assert json.loads(second)["message"]["content"].startswith("token = ")


def test_due_transcripts_wait_for_idle_except_the_ended_session(conn, root):
    a, b = root / "p" / f"{SID}.jsonl", root / "p" / f"{SID2}.jsonl"
    write_jsonl(a, session_records())
    write_jsonl(b, [rec("x1", "user", "hi", "2026-10-02T09:00:00Z", sid=SID2)])
    write_jsonl(root / "p" / "notes.jsonl", [{"x": 1}])
    _age(a, 60)  # still active
    _age(b, carry.IDLE_SECONDS + 1)
    assert carry.due_transcripts(conn, root, None, NOW) == [b]
    assert set(carry.due_transcripts(conn, root, None, NOW, ended=SID)) == {a, b}
    _age(b, 40 * 86400)
    assert carry.due_transcripts(conn, root, 30, NOW) == []  # outside the kept window


def test_push_uploads_once_prunes_and_respects_off(conn, root):
    path = root / "p" / f"{SID}.jsonl"
    write_jsonl(path, session_records(), partial='{"half":')
    _age(path, carry.IDLE_SECONDS + 1)
    neon = CarryNeon(days="14")
    assert carry.push_transcripts(conn, neon, root, now=NOW) == 1
    (sid, _, lines, size, _, blob), = neon.inserts()
    assert sid == SID and lines == len(session_records()) and size == path.stat().st_size
    assert not lzma.decompress(blob).endswith(b'{"half":')  # the unfinished line waits
    assert any(q.startswith("DELETE FROM transcripts WHERE modified_at") for q, _ in neon.sql)

    again = CarryNeon(days="14")
    assert carry.push_transcripts(conn, again, root, now=NOW) == 0  # unchanged since upload

    write_jsonl(path, [rec("z9", "user", "more", "2026-10-03T09:00:00Z")])
    _age(path, carry.IDLE_SECONDS + 1)
    assert carry.push_transcripts(conn, CarryNeon(days="off"), root, now=NOW) == 0
    keep_all = CarryNeon()
    assert carry.push_transcripts(conn, keep_all, root, now=NOW) == 1
    assert not any(q.startswith("DELETE") for q, _ in keep_all.sql)


def test_parse_days():
    assert carry.parse_days("14d") == "14" and carry.parse_days("ALL") == "all"
    for bad in ("0", "-3", "week"):
        try:
            carry.parse_days(bad)
        except ValueError:
            continue
        raise AssertionError(bad)


def test_forget_text_drops_and_blocks_matching_transcripts(conn, root):
    path = root / "p" / f"{SID}.jsonl"
    write_jsonl(path, session_records())
    _age(path, carry.IDLE_SECONDS + 1)
    neon = CarryNeon()
    assert carry.forget_text(conn, neon, "GraphSAGE", root) == 1
    assert neon.sql[-1][1] == ([SID],)
    assert carry.due_transcripts(conn, root, None, NOW) == []


def test_resume_downloads_into_the_projects_folder_and_archives_it(conn, root, tmp_path, monkeypatch):
    cwd = tmp_path / "work" / "ML-vs-GNN"
    cwd.mkdir(parents=True)
    other = tmp_path / "elsewhere"
    write_jsonl(other / f"{SID}.jsonl", session_records())
    data = (other / f"{SID}.jsonl").read_bytes()
    neon = CarryNeon(blob=lzma.compress(data), lines=data.count(b"\n"))
    session = {"session_id": SID, "title": "GNN training", "project": "mlvsgnn", "project_cwd": str(cwd),
               "host": "laptop", "last_ts": "2026-10-01T10:00:08Z", "cloud_lines": data.count(b"\n")}
    monkeypatch.setattr(carry, "find_sessions", lambda *a, **k: [session])  # Postgres-only query
    assert carry.resume(conn, neon, "gnn", root, launch=False) == 0
    target = root / carry.project_dir_name(str(cwd)) / f"{SID}.jsonl"
    assert target.read_bytes() == data
    assert conn.execute("SELECT COUNT(*) FROM messages WHERE session_id = ?", (SID,)).fetchone()[0] > 0
    assert carry.due_transcripts(conn, root, None, NOW + 10**6) == []  # not sent straight back


def test_resume_lists_and_finds_local_sessions_by_title(conn, root, capsys):
    write_jsonl(root / carry.project_dir_name(CWD) / f"{SID}.jsonl", session_records())
    write_jsonl(root / "q" / f"{SID2}.jsonl", [rec("x1", "user", "hello there", "2026-10-02T09:00:00Z", sid=SID2)])
    ingest(conn, root)
    assert carry.resume(conn, None, "", root, launch=False) == 0
    assert "latest sessions" in capsys.readouterr().out
    assert [s["session_id"] for s in carry.find_sessions(conn, None, "gnn train")] == [SID]
    assert [s["session_id"] for s in carry.find_sessions(conn, None, SID2[:8])] == [SID2]
    assert carry.resume(conn, None, "gnn", root, cwd="/tmp", launch=False) == 0
    assert f"claude --resume {SID}" in capsys.readouterr().out
