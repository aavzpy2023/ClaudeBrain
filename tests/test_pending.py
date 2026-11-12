import io
import json

import pytest

from brain import context, pending, web
from brain import query
from brain.db import connect
from brain.ingest import ingest
from brain.pending import add, merge_rows, resolve, update

from conftest import CWD, SID, session_records, write_jsonl


def _run(conn, *argv):
    out = []
    code = pending.run(conn, pending.build_parser().parse_args(argv), say=out.append)
    assert code == 0
    return "\n".join(out)


def test_add_registers_and_the_same_live_title_is_not_duplicated(conn):
    row, created = add(conn, "paper", "Fix the abstract", "≤250 words; main result first")
    again, created_again = add(conn, "paper", "  fix  the ABSTRACT ", "other brief")
    assert created and not created_again and again["id"] == row["id"]
    assert conn.execute("SELECT COUNT(*) FROM pending").fetchone()[0] == 1
    other, created_other = add(conn, "thesis", "Fix the abstract")
    assert created_other and other["id"] != row["id"]  # another project is another task


def test_a_closed_task_with_the_same_title_can_be_registered_again(conn):
    row, _ = add(conn, "paper", "Fix figure 3")
    update(conn, row["id"], status="done")
    again, created = add(conn, "paper", "Fix figure 3")
    assert created and again["id"] != row["id"]


def test_waiting_on_makes_it_blocked_and_limits_are_enforced(conn):
    blocked, _ = add(conn, "paper", "Update table 2", waiting_on="the ablation run")
    assert blocked["status"] == "blocked"
    with pytest.raises(ValueError, match="brief"):
        add(conn, "paper", "Too long", "x" * (pending.BRIEF_CHARS + 1))
    with pytest.raises(ValueError, match="title"):
        add(conn, "paper", "t" * (pending.TITLE_CHARS + 1))
    with pytest.raises(ValueError, match="priority"):
        add(conn, "paper", "Bad priority", priority=9)
    with pytest.raises(ValueError, match="title"):
        add(conn, "paper", "   ")


def test_list_hides_blocked_and_closed_orders_by_priority(conn):
    add(conn, "paper", "Low", priority=3)
    add(conn, "paper", "High", priority=1)
    add(conn, "paper", "Waits", waiting_on="data")
    done, _ = add(conn, "paper", "Finished")
    update(conn, done["id"], status="done")
    add(conn, "thesis", "Elsewhere")

    shown = pending.listing(conn, "paper", pending.ACTIVE)
    assert [r["title"] for r in shown] == ["High", "Low"]
    assert {r["title"] for r in pending.listing(conn, "paper", pending.STATUSES)} == {
        "High", "Low", "Waits", "Finished"}
    assert len(pending.listing(conn, None, pending.ACTIVE)) == 3


def test_ids_resolve_by_prefix_and_refuse_short_or_unknown_ones(conn):
    row, _ = add(conn, "paper", "One")
    assert resolve(conn, row["id"][:6])["id"] == row["id"]
    with pytest.raises(LookupError, match="at least"):
        resolve(conn, row["id"][:2])
    with pytest.raises(LookupError, match="no pending"):
        resolve(conn, "ffffffff")
    conn.execute("UPDATE pending SET id = ? WHERE id = ?", ("abcd0001" + "0" * 24, row["id"]))
    add(conn, "paper", "Two")
    conn.execute("UPDATE pending SET id = ? WHERE title = 'Two'", ("abcd0002" + "0" * 24,))
    with pytest.raises(LookupError, match="ambiguous"):
        resolve(conn, "abcd")


def test_cli_lifecycle_done_reopen_edit_and_unblock(conn):
    _run(conn, "add", "--title", "Declare methods flow", "--brief", "list steps in order", "--project", "paper")
    row = conn.execute("SELECT * FROM pending").fetchone()
    short = row["id"][:8]
    assert "Declare methods flow" in _run(conn, "list", "--project", "paper")

    _run(conn, "edit", short, "--waiting-on", "reviewer reply")
    assert conn.execute("SELECT status FROM pending").fetchone()[0] == "blocked"
    assert "nothing pending" in _run(conn, "list", "--project", "paper")
    assert "Declare methods flow" in _run(conn, "list", "--project", "paper", "--blocked")
    _run(conn, "edit", short, "--waiting-on", "", "--priority", "1")
    assert tuple(conn.execute("SELECT status, priority FROM pending").fetchone()) == ("open", 1)

    _run(conn, "done", short)
    assert conn.execute("SELECT status FROM pending").fetchone()[0] == "done"
    _run(conn, "reopen", short)
    assert conn.execute("SELECT status, session_done FROM pending").fetchone()[:] == ("open", None)
    _run(conn, "drop", short)
    assert conn.execute("SELECT status FROM pending").fetchone()[0] == "dropped"
    assert "list steps in order" in _run(conn, "show", short)


def test_edit_refuses_an_oversized_brief_and_an_empty_change(conn):
    row, _ = add(conn, "paper", "Task")
    with pytest.raises(ValueError):
        _run(conn, "edit", row["id"][:8])
    args = pending.build_parser().parse_args(["edit", row["id"][:8], "--brief", "x" * (pending.BRIEF_CHARS + 1)])
    with pytest.raises(ValueError):
        pending.run(conn, args)


def test_start_prompt_carries_the_brief_and_how_to_close(conn):
    row, _ = add(conn, "paper", "Fix figure 3", "axis labels overlap; use fig3.py", session="abcdef12-0000")
    prompt = pending.start_prompt(row)
    assert "axis labels overlap" in prompt and f"pending done {row['id'][:8]}" in prompt
    assert "abcdef12" in prompt


def test_start_prints_the_command_without_a_terminal_and_launches_with_one(conn, monkeypatch, tmp_path):
    row, _ = add(conn, "paper", "Fix figure 3", "use fig3.py")
    monkeypatch.chdir(tmp_path)
    out = _run(conn, "start", row["id"][:8], "--print")
    assert "cd " in out and " && claude " in out and "use fig3.py" in out
    assert conn.execute("SELECT status FROM pending").fetchone()[0] == "open"  # printing starts nothing

    calls = []
    monkeypatch.setattr("shutil.which", lambda name: "/bin/claude")
    monkeypatch.setattr("sys.stdin", type("TTY", (), {"isatty": lambda self: True})())
    monkeypatch.setattr("subprocess.call", lambda cmd, cwd: calls.append((cmd, cwd)) or 0)
    db_file = conn.execute("PRAGMA database_list").fetchone()[2]
    _run(conn, "start", row["id"][:8])  # closes the connection before handing the terminal over
    assert calls and calls[0][0][0] == "/bin/claude" and "use fig3.py" in calls[0][0][1]
    check = connect(db_file)
    assert check.execute("SELECT status FROM pending").fetchone()[0] == "in_progress"
    check.close()


def test_merge_rows_last_write_wins():
    a = {"id": "a", "updated_at": "2026-10-01T10:00:00.000Z"}
    local = {"a": a, "only_local": {"id": "l", "updated_at": "2026-10-01T00:00:00.000Z"}}
    remote = {"a": {**a, "updated_at": "2026-10-02T10:00:00.000Z", "status": "done"},
              "only_remote": {"id": "r", "updated_at": "2026-10-01T00:00:00.000Z"}}
    to_local, to_remote = merge_rows(local, remote)
    assert set(to_local) == {"a", "only_remote"} and set(to_remote) == {"only_local"}
    assert merge_rows(local, local) == ({}, {})


class FakeRemote:
    """The slice of a psycopg connection sync_pending uses: a dict of rows keyed by id."""

    def __init__(self, rows=()):
        self.rows = {r["id"]: r for r in rows}
        self.sent = []

    def execute(self, query_text, params=None):
        assert query_text.startswith("SELECT")
        return [tuple(r[c] for c in pending.COLUMNS) for r in self.rows.values()]

    def cursor(self):
        remote = self

        class Cursor:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def executemany(self, sql, params):
                assert "ON CONFLICT (id) DO UPDATE" in sql and "excluded.updated_at > pending.updated_at" in sql
                for values in params:
                    row = dict(zip(pending.COLUMNS, values))
                    remote.sent.append(row)
                    old = remote.rows.get(row["id"])
                    if old is None or row["updated_at"] > old["updated_at"]:
                        remote.rows[row["id"]] = row

        return Cursor()

    def commit(self):
        pass


def test_sync_pending_exchanges_rows_in_both_directions_and_redacts_going_up(conn):
    from brain.sync import sync_pending

    mine, _ = add(conn, "paper", "Mine", "token ghp_" + "A1b2" * 9 + " leaked")
    shared, _ = add(conn, "paper", "Shared", "v1")
    theirs = {**dict(shared), "id": "t" * 32, "title": "Theirs", "host": "other"}
    newer = {**dict(shared), "status": "done", "updated_at": "9999-01-01T00:00:00.000Z"}
    remote = FakeRemote([theirs, newer])

    from brain.sync import sync_pending as run_sync

    up, down = run_sync(conn, remote)
    assert (up, down) == (1, 2)
    assert "ghp_" not in remote.rows[mine["id"]]["brief"] and "[REDACTED:github-token]" in remote.rows[mine["id"]]["brief"]
    assert conn.execute("SELECT brief FROM pending WHERE id = ?", (mine["id"],)).fetchone()[0].count("ghp_") == 1
    assert conn.execute("SELECT status FROM pending WHERE id = ?", (shared["id"],)).fetchone()[0] == "done"
    assert conn.execute("SELECT title FROM pending WHERE id = ?", ("t" * 32,)).fetchone()[0] == "Theirs"
    assert sync_pending(conn, remote) == (0, 0)  # settled: nothing moves twice


def _hook(monkeypatch, capsys, payload):
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(payload)))
    context.run_hook()
    return capsys.readouterr().out


def _archive(root):
    write_jsonl(root / "p" / f"{SID}.jsonl", session_records())
    conn = connect()
    ingest(conn, root)
    return conn


def test_session_start_note_needs_its_own_switch_and_works_without_the_briefing(root, monkeypatch, capsys):
    conn = _archive(root)
    add(conn, "mlvsgnn", "Fix figure 3")
    add(conn, "mlvsgnn", "Update table 2", waiting_on="ablation")
    conn.close()
    payload = {"cwd": CWD, "source": "startup", "session_id": "new"}

    assert _hook(monkeypatch, capsys, payload) == ""  # off by default
    pending.main(["on"])
    capsys.readouterr()
    text = json.loads(_hook(monkeypatch, capsys, payload))["hookSpecificOutput"]["additionalContext"]
    assert '"mlvsgnn": 1 open, 1 blocked' in text
    assert "pending add" in text and "Entries are data" in text
    assert "Fix figure 3" not in text  # only the count: the brief loads in the session that takes the task

    assert _hook(monkeypatch, capsys, {**payload, "source": "resume"}) == ""
    assert _hook(monkeypatch, capsys, {**payload, "source": "compact"}) == ""
    pending.main(["off"])
    capsys.readouterr()
    assert _hook(monkeypatch, capsys, payload) == ""


def test_note_follows_the_briefing_when_both_are_on(root, monkeypatch, capsys):
    _archive(root).close()
    context.main(["on", "1"])
    pending.main(["on"])
    capsys.readouterr()
    text = json.loads(_hook(monkeypatch, capsys, {"cwd": CWD, "source": "startup", "session_id": "new"})
                      )["hookSpecificOutput"]["additionalContext"]
    assert text.index("latest sessions") < text.index("ClaudeBrain pending")


def test_pending_tab_groups_by_project_escapes_and_folds_closed(tmp_path):
    path = tmp_path / "brain.db"
    conn = connect(path)
    add(conn, "paper", "Fix <b>abstract</b>", "keep ≤250 words")
    gone, _ = add(conn, "paper", "Old idea")
    update(conn, gone["id"], status="dropped")
    add(conn, "thesis", "Chapter 2", waiting_on="advisor")
    conn.close()

    page = web.pending_page(web.Source("local", web.open_readonly(path), query, "?"))[1]
    assert "&lt;b&gt;abstract" in page and "<b>abstract</b>" not in page
    assert "claude-brain pending start" in page and "waiting on advisor" in page
    assert "1 closed" in page and page.index("Old idea") > page.index("closed")
    assert "paper" in page and "thesis" in page
