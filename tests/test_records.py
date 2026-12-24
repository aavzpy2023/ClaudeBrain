from argparse import Namespace

import pytest

from brain import forget, records
from brain.configsync import notice_file
from brain.db import connect
from brain.skillsync import base
from tests.test_skillsync import FakeCloud


class Computer:
    def __init__(self, tmp_path, label):
        self.root = tmp_path / label / "crab"
        (self.root / ".git").mkdir(parents=True)  # a repo without remote: the project is the folder's name
        self.conn = connect(tmp_path / label / "brain.db")
        self.out = []

    def say(self, *parts):
        self.out.append(" ".join(str(p) for p in parts))

    def text(self):
        text, self.out = "\n".join(self.out), []
        return text

    def write(self, text, name="paper_idea.md", folder="."):
        path = self.root / folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def read(self, name="paper_idea.md"):
        return (self.root / name).read_text()

    def cli(self, cloud, *argv, folder="."):
        args = records.build_parser().parse_args(argv)
        if args.action != "status":
            args.folder = self.root / folder
        return records.run(self.conn, cloud, args, say=self.say)

    def sync(self, cloud):
        return records.auto_sync(self.conn, cloud)


@pytest.fixture
def two(tmp_path):
    a, b = Computer(tmp_path, "home"), Computer(tmp_path, "work")
    yield a, b, FakeCloud()
    a.conn.close()
    b.conn.close()


def test_nothing_is_copied_until_the_folder_is_switched_on(two):
    a, _, cloud = two
    a.write("v1")
    assert a.sync(cloud) == [] and cloud.rows == []
    with pytest.raises(ValueError, match="records on"):
        a.cli(cloud, "push")
    assert a.cli(cloud, "on") == 0
    assert [r["name"] for r in cloud.rows] == ["crab/paper_idea.md"]


def test_the_sync_adds_a_version_only_when_a_file_changed(two):
    a, _, cloud = two
    a.write("v1")
    a.write("rows", "data_sources.md")
    a.cli(cloud, "on")
    assert a.sync(cloud) == [] and len(cloud.rows) == 2
    a.write("v2")
    assert a.sync(cloud) == []
    assert [(r["name"], r["version"]) for r in cloud.rows] == [
        ("crab/paper_idea.md", 1), ("crab/data_sources.md", 1), ("crab/paper_idea.md", 2)]
    (a.root / "paper_idea.md").unlink()  # a file gone here is not a deletion there
    assert a.sync(cloud) == [] and len(cloud.rows) == 3


def test_off_stops_copying_and_keeps_the_cloud(two):
    a, _, cloud = two
    a.write("v1")
    a.cli(cloud, "on")
    records.turn_off(a.conn, a.root, say=a.say)
    a.write("v2")
    assert a.sync(cloud) == [] and len(cloud.rows) == 1


def test_a_file_travels_to_another_computer_only_by_hand(two):
    a, b, cloud = two
    a.write("v1")
    a.cli(cloud, "on")
    assert b.cli(cloud, "on") == 0  # nothing here yet, but the cloud has it
    assert "records pull paper_idea.md" in b.text()
    assert b.cli(cloud, "pull", "paper_idea.md") == 0
    assert "dry run" in b.text() and not (b.root / "paper_idea.md").exists()
    b.cli(cloud, "pull", "paper_idea.md", "--yes")
    assert b.read() == "v1"

    a.write("v2")
    a.sync(cloud)
    assert "newer on pc" in b.sync(cloud)[0] and b.read() == "v1"

    b.write("mine")  # both sides moved
    assert "differs" in b.sync(cloud)[0]
    assert len(cloud.rows) == 2 and b.read() == "mine"
    assert b.cli(cloud, "pull", "paper_idea.md", "--yes") == 1
    b.text()
    assert b.cli(cloud, "pull", "paper_idea.md", "--yes", "--force") == 0
    assert b.read() == "v2" and "backup" in b.text()
    assert [p.read_text() for p in records.backup_dir().iterdir()] == ["mine"]


def test_an_older_version_can_be_compared_and_brought_back(two):
    a, _, cloud = two
    a.write("v1\n")
    a.cli(cloud, "on")
    a.write("v2\n")
    a.sync(cloud)
    a.text()
    a.cli(cloud, "diff", "paper_idea.md", "--version", "1")
    assert "-v2" in a.text()
    a.cli(cloud, "log", "paper_idea.md")
    assert "2 version(s)" in a.text()
    assert a.cli(cloud, "pull", "paper_idea.md", "--version", "1", "--yes") == 0
    assert a.read() == "v1\n"
    with pytest.raises(ValueError):
        a.cli(cloud, "pull", "--version", "1")


def test_a_likely_secret_is_reported_and_not_copied(two):
    a, _, cloud = two
    a.write("v1")
    a.cli(cloud, "on")
    a.write("key ghp_" + "a" * 36)
    assert "looks like a secret" in a.sync(cloud)[0] and len(cloud.rows) == 1


def test_two_papers_of_one_repo_keep_their_own_copies(two):
    a, _, cloud = two
    a.write("one", folder="papers/one")
    a.write("two", folder="papers/two")
    a.cli(cloud, "on", folder="papers/one")
    a.cli(cloud, "on", folder="papers/two")
    assert {r["name"] for r in cloud.rows} == {"crab/papers/one/paper_idea.md", "crab/papers/two/paper_idea.md"}


def test_a_folder_without_the_files_is_refused(two):
    a, _, cloud = two
    with pytest.raises(ValueError, match="neither"):
        a.cli(cloud, "on")
    assert records.folders(a.conn) == []


def test_forgetting_the_project_stops_every_computer(two):
    a, b, cloud = two
    for pc in (a, b):
        pc.write("v1")
        pc.cli(cloud, "on")
    forget.forget_project_digests(a.conn, "crab")
    assert records.folders(a.conn) == [] and base(a.conn, "crab/paper_idea.md", records.SYNC_TABLE) is None
    assert [tuple(r) for r in a.conn.execute("SELECT op, arg FROM pending_remote")] == [("project_digests", "crab")]

    cloud.rows.clear()  # what records.forget_project leaves in Neon
    cloud.rows.append({"name": "crab/paper_idea.md", "version": 2, "sha256": "", "files": 0, "bytes": 0,
                       "deleted": True, "host": "pc", "created_at": "2026-12-24T10:00", "data": None})
    assert "forgotten on pc" in b.sync(cloud)[0]
    assert len(cloud.rows) == 1 and records.folders(b.conn) == [] and b.read() == "v1"
    assert b.cli(cloud, "on") == 0 and cloud.rows[-1]["version"] == 3  # asked for again, by hand


def test_a_forgotten_text_switches_off_the_folder_that_still_has_it(two, tmp_path):
    a, _, cloud = two
    a.write("the leaked-string here")
    a.cli(cloud, "on")
    args = Namespace(kind="text", targets=["leaked-string"], yes=False, transcripts=False)
    forget.run(args, a.conn, tmp_path / "projects", a.say)
    assert "paper records of" in a.text() and len(records.folders(a.conn)) == 1  # dry run
    args.yes = True
    forget.run(args, a.conn, tmp_path / "projects", a.say)
    assert records.folders(a.conn) == []


def test_forget_text_rewrites_the_versions_that_hold_it():
    cloud = FakeCloud()
    for text in (b"the leaked-string here", b"clean"):
        files = {"paper_idea.md": (text, False)}
        cloud.add("crab/paper_idea.md", records.tree_hash(files), 1, len(text), records.pack(files))

    class Remote:
        updates = []

        def execute(self, query, params=None):
            if query.startswith("SELECT"):
                return [(r["name"], r["version"], r["data"]) for r in cloud.rows]
            self.updates.append(params)

    assert records.forget_text(Remote(), "leaked-string", "[X]") == 1
    data, sha, size, name, version = Remote.updates[0]
    files = records.unpack(data)
    assert files == {"paper_idea.md": (b"the [X] here", False)}
    assert (sha, size, name, version) == (records.tree_hash(files), 12, "crab/paper_idea.md", 1)


def test_a_failure_does_not_stop_the_sync(two, capsys, monkeypatch):
    from brain.sync import sync_records

    a, _, _ = two
    a.write("v1")
    a.cli(FakeCloud(), "on")

    class Broken:
        rolled_back = False

        def execute(self, *_):
            raise RuntimeError("no such table")

        def rollback(self):
            self.rolled_back = True

    remote = Broken()
    sync_records(a.conn, remote)
    assert remote.rolled_back and "paper records not copied" in capsys.readouterr().err
    assert not notice_file().exists()
