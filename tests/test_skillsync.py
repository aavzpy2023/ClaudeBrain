import io
import lzma
import os
import tarfile

import pytest

from brain import skillsync
from brain.db import connect
from brain.skillsync import pack, pull, push, read_tree, remove, run, state, tree_hash, unpack


class FakeCloud:
    """In-memory `skills` table with skillsync.Cloud's methods."""

    def __init__(self):
        self.rows = []

    def heads(self):
        out = {}
        for r in self.rows:
            if r["name"] not in out or r["version"] > out[r["name"]]["version"]:
                out[r["name"]] = r
        return out

    def history(self, name):
        return sorted((r for r in self.rows if r["name"] == name), key=lambda r: -r["version"])

    def data(self, name, version):
        return next(r["data"] for r in self.rows if r["name"] == name and r["version"] == version)

    def add(self, name, sha, files, size, data):
        version = max((r["version"] for r in self.rows if r["name"] == name), default=0) + 1
        self.rows.append({"name": name, "version": version, "sha256": sha, "files": files, "bytes": size,
                          "deleted": data is None, "host": "pc", "created_at": "2026-11-12T10:00", "data": data})
        return version


class Computer:
    def __init__(self, tmp_path, label):
        self.root = tmp_path / label / "skills"
        self.root.mkdir(parents=True)
        self.conn = connect(tmp_path / label / "brain.db")
        self.out = []

    def say(self, *parts):
        self.out.append(" ".join(str(p) for p in parts))

    def text(self):
        text, self.out = "\n".join(self.out), []
        return text

    def write(self, name, files):
        for rel, content in files.items():
            path = self.root / name / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)

    def read(self, name, rel="SKILL.md"):
        return (self.root / name / rel).read_text()


@pytest.fixture
def two(tmp_path):
    a, b = Computer(tmp_path, "home"), Computer(tmp_path, "work")
    yield a, b, FakeCloud()
    a.conn.close()
    b.conn.close()


def test_tree_hash_and_pack_ignore_caches_keep_exec_bit_and_round_trip(tmp_path):
    folder = tmp_path / "s"
    (folder / "scripts" / "__pycache__").mkdir(parents=True)
    (folder / "SKILL.md").write_text("# s")
    (folder / "scripts" / "run.sh").write_text("echo hi")
    (folder / "scripts" / "run.sh").chmod(0o755)
    (folder / "scripts" / "__pycache__" / "x.pyc").write_bytes(b"junk")
    (folder / "link.md").symlink_to(folder / "SKILL.md")
    files, skipped = read_tree(folder)
    assert sorted(files) == ["SKILL.md", "scripts/run.sh"]
    assert files["scripts/run.sh"][1] is True and files["SKILL.md"][1] is False
    assert skipped == ["link.md"]
    assert unpack(pack(files)) == files
    os.utime(folder / "SKILL.md", (0, 0))
    assert tree_hash(read_tree(folder)[0]) == tree_hash(files)


@pytest.mark.parametrize("name", ["../evil", "/etc/passwd", "a/../../b"])
def test_unpack_refuses_entries_that_escape_the_folder(name):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        info = tarfile.TarInfo(name)
        info.size = 1
        tar.addfile(info, io.BytesIO(b"x"))
    with pytest.raises(ValueError, match="unsafe"):
        unpack(lzma.compress(buf.getvalue()))


def test_state_tells_who_changed_what():
    head = {"version": 2, "sha256": "c2", "deleted": False}
    assert state("x", None, None) == "local only"
    assert state(None, None, head) == "cloud only"
    assert state("c2", (1, "c1"), head) == "same"
    assert state("c1", (1, "c1"), head) == "cloud newer"
    assert state("h", (2, "c2"), head) == "changed here"
    assert state("h", (1, "c1"), head) == "conflict"
    assert state("h", None, head) == "differs"
    assert state("h", (2, "c2"), {**head, "deleted": True}) == "deleted in cloud"


def test_push_on_one_computer_pull_on_another_dry_run_first(two):
    a, b, cloud = two
    a.write("paper-review", {"SKILL.md": "---\ndescription: review a paper\n---\nRead it twice.",
                             "checklist.md": "- methods"})
    assert push(a.conn, cloud, a.root, ["paper-review"], say=a.say) == 0
    assert "pushed v1 (2 file(s)" in a.text()

    assert pull(b.conn, cloud, b.root, ["paper-review"], say=b.say) == 0
    out = b.text()
    assert "+ SKILL.md" in out and "+Read it twice." in out and "dry run" in out
    assert not (b.root / "paper-review").exists()

    assert pull(b.conn, cloud, b.root, ["paper-review"], yes=True, say=b.say) == 0
    assert b.read("paper-review", "checklist.md") == "- methods"
    assert push(b.conn, cloud, b.root, ["paper-review"], say=b.say) == 0
    assert "already in the cloud (v1)" in b.text()
    assert len(cloud.rows) == 1


def test_edits_flow_both_ways_and_a_conflict_is_refused_until_forced(two):
    a, b, cloud = two
    a.write("s", {"SKILL.md": "v1"})
    push(a.conn, cloud, a.root, ["s"], say=a.say)
    pull(b.conn, cloud, b.root, ["s"], yes=True, say=b.say)

    b.write("s", {"SKILL.md": "v2 from work"})
    assert push(b.conn, cloud, b.root, ["s"], say=b.say) == 0
    assert pull(a.conn, cloud, a.root, ["s"], yes=True, say=a.say) == 0
    assert a.read("s") == "v2 from work"

    a.write("s", {"SKILL.md": "v3 from home"})
    b.write("s", {"SKILL.md": "v3 from work"})
    push(a.conn, cloud, a.root, ["s"], say=a.say)
    assert push(b.conn, cloud, b.root, ["s"], say=b.say) == 1
    assert "conflict" in b.text()
    assert pull(b.conn, cloud, b.root, ["s"], yes=True, say=b.say) == 1
    assert "changed here" in b.text() and b.read("s") == "v3 from work"

    assert pull(b.conn, cloud, b.root, ["s"], yes=True, force=True, say=b.say) == 0
    assert b.read("s") == "v3 from home"
    backups = sorted(skillsync.backup_dir().glob("s-*.tar.xz"))
    with tarfile.open(backups[-1]) as tar:
        assert tar.extractfile("s/SKILL.md").read() == b"v3 from work"


def test_a_likely_secret_is_not_pushed_unless_allowed(two):
    a, _, cloud = two
    a.write("deploy", {"SKILL.md": "use token ghp_" + "a" * 36})
    assert push(a.conn, cloud, a.root, ["deploy"], say=a.say) == 1
    assert "SKILL.md" in a.text() and not cloud.rows
    assert push(a.conn, cloud, a.root, ["deploy"], allow_secrets=True, say=a.say) == 0


def test_rm_deletes_everywhere_with_backups_and_history_allows_rollback(two):
    a, b, cloud = two
    a.write("old", {"SKILL.md": "first"})
    push(a.conn, cloud, a.root, ["old"], say=a.say)
    a.write("old", {"SKILL.md": "second"})
    push(a.conn, cloud, a.root, ["old"], say=a.say)
    pull(b.conn, cloud, b.root, ["old"], yes=True, say=b.say)

    assert remove(a.conn, cloud, a.root, "old", say=a.say) == 0
    assert (a.root / "old").exists() and len(cloud.rows) == 2
    assert remove(a.conn, cloud, a.root, "old", yes=True, say=a.say) == 0
    assert not (a.root / "old").exists() and cloud.heads()["old"]["deleted"]

    args = skillsync.build_parser().parse_args(["pull", "--all", "--yes"])
    assert run(b.conn, cloud, b.root, args, say=b.say) == 0
    assert not (b.root / "old").exists()

    assert pull(b.conn, cloud, b.root, ["old"], yes=True, version=1, say=b.say) == 0
    assert b.read("old") == "first"
    assert "push --force old" in b.text()


def test_pull_refuses_to_replace_a_link_or_a_foreign_folder(two):
    a, b, cloud = two
    a.write("s", {"SKILL.md": "x"})
    push(a.conn, cloud, a.root, ["s"], say=a.say)
    (b.root / "s").mkdir()
    (b.root / "s" / "notes.txt").write_text("mine")
    assert pull(b.conn, cloud, b.root, ["s"], yes=True, say=b.say) == 1
    assert (b.root / "s" / "notes.txt").exists()


def test_status_and_push_all_pick_only_new_or_changed_skills(two):
    a, _, cloud = two
    a.write("one", {"SKILL.md": "1"})
    a.write("two", {"SKILL.md": "2"})
    (a.root / "not-a-skill").mkdir()
    assert skillsync.local_summary(a.conn, a.root) == (2, 2)
    args = skillsync.build_parser().parse_args(["push", "--all"])
    assert run(a.conn, cloud, a.root, args, say=a.say) == 0
    assert {r["name"] for r in cloud.rows} == {"one", "two"}
    assert skillsync.local_summary(a.conn, a.root) == (2, 0)
    a.write("two", {"SKILL.md": "2b"})
    a.text()
    run(a.conn, cloud, a.root, skillsync.build_parser().parse_args([]), say=a.say)
    out = a.text()
    assert "one" in out and "same" in out and "changed here" in out
    with pytest.raises(ValueError):
        run(a.conn, cloud, a.root, skillsync.build_parser().parse_args(["push"]), say=a.say)


def test_pull_all_names_what_differs_and_force_brings_it(two):
    a, b, cloud = two
    a.write("one", {"SKILL.md": "home"})
    push(a.conn, cloud, a.root, ["one"], say=a.say)
    b.write("one", {"SKILL.md": "work"})
    parse = skillsync.build_parser().parse_args
    assert run(b.conn, cloud, b.root, parse(["pull", "--all", "--yes"]), say=b.say) == 1
    out = b.text()
    assert "claude-brain skills pull one --force --yes" in out and "nothing new" not in out
    assert b.read("one") == "work"
    assert run(b.conn, cloud, b.root, parse(["pull", "--all", "--yes", "--force"]), say=b.say) == 0
    assert b.read("one") == "home"
