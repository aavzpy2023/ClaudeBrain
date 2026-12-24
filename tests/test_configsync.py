import json
from argparse import Namespace
from pathlib import Path

import pytest

from brain import configsync
from brain.configsync import merge, portable, pull, push, run, shared, snapshot
from brain.db import connect
from tests.test_skillsync import FakeCloud

HOME = str(Path.home())

SETTINGS = {
    "model": "opus",
    "theme": "dark",
    "attribution": {"commit": "", "pr": ""},
    "hooks": {"Stop": [{"hooks": [{"type": "command", "command": f"{HOME}/bin/hook.py"}]}]},
    "sidebarMode": "chat",
    "env": {"API_KEY": "kept-local"},
    "permissions": {
        "allow": ["Bash(python ~/.claude/tools/skeleton.py:*)", f"Read(/{HOME}/data/**)",
                  "Bash(/opt/tool/bin/x:*)"],
        "deny": ["Read(**/node_modules/**)"],
        "additionalDirectories": [f"{HOME}/data"],
    },
}


class Computer:
    def __init__(self, tmp_path, label):
        self.root = tmp_path / label / ".claude"
        self.root.mkdir(parents=True)
        self.conn = connect(tmp_path / label / "brain.db")
        self.out = []

    def say(self, *parts):
        self.out.append(" ".join(str(p) for p in parts))

    def text(self):
        text, self.out = "\n".join(self.out), []
        return text

    def settings(self, value=None):
        path = self.root / "settings.json"
        if value is not None:
            path.write_text(json.dumps(value, indent=2))
        return json.loads(path.read_text())


@pytest.fixture
def two(tmp_path):
    a, b = Computer(tmp_path, "home"), Computer(tmp_path, "work")
    yield a, b, FakeCloud()
    a.conn.close()
    b.conn.close()


def test_rules_with_this_computers_paths_are_not_portable():
    assert portable("Bash(python ~/.claude/tools/skeleton.py:*)")
    assert portable("Read(**/node_modules/**)")
    assert portable("Bash(npm run test:*)")
    assert not portable(f"Read(/{HOME}/data/**)")
    assert not portable("Bash(/opt/tool/bin/x:*)")
    assert not portable("Bash(grep -r* /srv/data/*)")
    assert not portable(r"Read(C:\Users\me\x)")


def test_shared_keeps_only_general_keys_and_portable_rules():
    assert shared(SETTINGS) == {
        "model": "opus", "theme": "dark", "attribution": {"commit": "", "pr": ""},
        "permissions": {"deny": ["Read(**/node_modules/**)"]},
    }


def test_merge_replaces_the_shared_part_and_keeps_the_rest():
    cloud = {"model": "sonnet", "includeCoAuthoredBy": False, "permissions": {"deny": ["Read(**/.venv/**)"]}}
    out = merge(SETTINGS, cloud)
    assert shared(out) == cloud
    assert out["hooks"] == SETTINGS["hooks"] and out["env"] == SETTINGS["env"]
    assert out["sidebarMode"] == "chat"
    assert "theme" not in out and "attribution" not in out  # removed where they were pushed from
    assert out["permissions"]["allow"] == SETTINGS["permissions"]["allow"]
    assert out["permissions"]["additionalDirectories"] == [f"{HOME}/data"]
    assert out["permissions"]["deny"] == ["Read(**/.venv/**)"]


def test_settings_travel_without_hooks_env_or_local_paths(two):
    a, b, cloud = two
    a.settings(SETTINGS)
    other_hooks = {"Stop": [{"hooks": [{"type": "command", "command": "/home/raul/bin/hook.py"}]}]}
    b.settings({"model": "haiku", "hooks": other_hooks, "sidebarMode": "epitaxy",
                "permissions": {"allow": ["Read(//home/raul/x/**)"]}})

    assert push(a.conn, cloud, a.root, ["settings"], say=a.say) == 0
    pushed = a.text()
    assert "kept on this computer only: hooks, sidebarMode, env, permissions.allow, " \
           "permissions.additionalDirectories" in pushed
    stored = json.loads(snapshot(a.root, "settings"))
    assert "hooks" not in stored and "env" not in stored

    # b's settings differ and were never synced: refused without --force, even as a dry run
    assert pull(b.conn, cloud, b.root, ["settings"], yes=True, say=b.say) == 1
    before = (b.root / "settings.json").read_text()
    assert pull(b.conn, cloud, b.root, ["settings"], force=True, say=b.say) == 0
    assert "dry run" in b.text() and (b.root / "settings.json").read_text() == before
    assert pull(b.conn, cloud, b.root, ["settings"], yes=True, force=True, say=b.say) == 0
    got = b.settings()
    assert got["model"] == "opus" and got["theme"] == "dark"
    assert got["hooks"] == other_hooks and got["sidebarMode"] == "epitaxy"
    assert got["permissions"] == {"allow": ["Read(//home/raul/x/**)"], "deny": ["Read(**/node_modules/**)"]}
    assert list(configsync.backup_dir().glob("settings.json-*"))

    # a hook added on b is not a change to push; a new model is
    b.settings({**got, "hooks": {}})
    assert configsync.local_summary(b.conn, b.root) == []
    b.settings({**got, "model": "sonnet"})
    assert configsync.local_summary(b.conn, b.root) == ["settings"]


def test_nothing_that_grants_permissions_comes_from_the_cloud():
    local = {"permissions": {"allow": ["Bash(git status)"], "defaultMode": "default"}}
    tampered = {"permissions": {"allow": ["Bash(*)"], "defaultMode": "bypassPermissions", "deny": ["Read(**/.env)"]}}
    out = merge(local, tampered)
    assert out["permissions"] == {"allow": ["Bash(git status)"], "defaultMode": "default", "deny": ["Read(**/.env)"]}
    assert "allow" not in shared(SETTINGS)["permissions"]


def test_claude_md_travels_whole_and_conflicts_need_force(two):
    a, b, cloud = two
    (a.root / "CLAUDE.md").write_text("# rules v1\n")
    assert push(a.conn, cloud, a.root, ["claude-md"], say=a.say) == 0
    assert pull(b.conn, cloud, b.root, ["claude-md"], yes=True, say=b.say) == 0
    assert (b.root / "CLAUDE.md").read_text() == "# rules v1\n"

    (a.root / "CLAUDE.md").write_text("# rules v2 from home\n")
    (b.root / "CLAUDE.md").write_text("# rules v2 from work\n")
    assert push(b.conn, cloud, b.root, ["claude-md"], say=b.say) == 0
    assert push(a.conn, cloud, a.root, ["claude-md"], say=a.say) == 1
    assert "conflict" in a.text()
    assert pull(a.conn, cloud, a.root, ["claude-md"], yes=True, say=a.say) == 1
    assert pull(a.conn, cloud, a.root, ["claude-md"], yes=True, force=True, say=a.say) == 0
    assert (a.root / "CLAUDE.md").read_text() == "# rules v2 from work\n"


def test_a_likely_secret_is_not_pushed(two):
    a, _, cloud = two
    (a.root / "CLAUDE.md").write_text("token: sk-ant-api03-" + "x" * 40 + "\n")
    assert push(a.conn, cloud, a.root, ["claude-md"], say=a.say) == 1
    assert "secret" in a.text() and cloud.rows == []


def test_run_without_items_picks_only_what_needs_it(two):
    a, b, cloud = two
    (a.root / "CLAUDE.md").write_text("# rules\n")
    a.settings({"model": "opus"})
    args = Namespace(action="push", names=[], force=False, allow_secrets=False)
    assert run(a.conn, cloud, a.root, args, say=a.say) == 0
    assert {r["name"] for r in cloud.rows} == {"claude-md", "settings"}
    assert run(a.conn, cloud, a.root, args, say=a.say) == 0
    assert "nothing new or changed to push" in a.text()

    pull_args = Namespace(action="pull", names=[], yes=True, force=False, version=None)
    assert run(b.conn, cloud, b.root, pull_args, say=b.say) == 0
    assert b.settings() == {"model": "opus"}

    status = Namespace(action="status")
    run(b.conn, cloud, b.root, status, say=b.say)
    assert b.text().count(" same ") == 2

    with pytest.raises(ValueError):
        run(a.conn, cloud, a.root, Namespace(action="diff", names=None, name="hooks", version=None), say=a.say)


def test_pull_without_items_names_what_differs_and_force_brings_it(two):
    a, b, cloud = two
    (a.root / "CLAUDE.md").write_text("# home\n")
    a.settings({"model": "opus"})
    push(a.conn, cloud, a.root, ["claude-md", "settings"], say=a.say)
    (b.root / "CLAUDE.md").write_text("# work\n")  # never synced here: "differs"

    def pull_all(force):
        return run(b.conn, cloud, b.root, Namespace(action="pull", names=[], yes=True, force=force, version=None),
                   say=b.say)

    assert pull_all(force=False) == 1
    out = b.text()
    assert "claude-brain config pull claude-md --force --yes" in out and "nothing new" not in out
    assert b.settings() == {"model": "opus"}  # what has no doubt still comes down
    assert (b.root / "CLAUDE.md").read_text() == "# work\n"
    assert pull_all(force=True) == 0
    assert (b.root / "CLAUDE.md").read_text() == "# home\n"

    (a.root / "CLAUDE.md").write_text("# home 2\n")
    push(a.conn, cloud, a.root, ["claude-md"], say=a.say)
    (b.root / "CLAUDE.md").write_text("# work 2\n")  # both sides moved: "conflict"
    b.text()
    assert pull_all(force=False) == 1 and "claude-md: differs" in b.text()
    assert pull_all(force=True) == 0
    assert (b.root / "CLAUDE.md").read_text() == "# home 2\n"
    b.text()
    assert pull_all(force=False) == 0 and "nothing new in the cloud" in b.text()


def test_auto_sync_moves_only_one_sided_changes_and_reports_conflicts(two):
    a, b, cloud = two
    (a.root / "CLAUDE.md").write_text("# v1\n")
    a.settings({"model": "opus", "hooks": {"Stop": []}})
    assert configsync.auto_sync(a.conn, cloud, a.root) == []  # first push is silent
    assert {r["name"] for r in cloud.rows} == {"claude-md", "settings"}

    news = configsync.auto_sync(b.conn, cloud, b.root)
    assert (b.root / "CLAUDE.md").read_text() == "# v1\n" and b.settings() == {"model": "opus"}
    assert len(news) == 2 and all("updated from pc (v1)" in n for n in news)
    assert configsync.auto_sync(b.conn, cloud, b.root) == []  # settled

    (b.root / "CLAUDE.md").write_text("# v2 from work\n")
    assert configsync.auto_sync(b.conn, cloud, b.root) == []
    assert configsync.auto_sync(a.conn, cloud, a.root)[0].startswith("CLAUDE.md updated")
    assert (a.root / "CLAUDE.md").read_text() == "# v2 from work\n"

    (a.root / "CLAUDE.md").write_text("# v3 home\n")
    (b.root / "CLAUDE.md").write_text("# v3 work\n")
    configsync.auto_sync(a.conn, cloud, a.root)
    news = configsync.auto_sync(b.conn, cloud, b.root)
    assert len(news) == 1 and "not synced" in news[0] and "config diff claude-md" in news[0]
    assert (b.root / "CLAUDE.md").read_text() == "# v3 work\n"  # a conflict is never resolved alone


def test_a_copy_that_differs_and_was_never_synced_waits_for_the_user(two):
    a, b, cloud = two
    a.settings({"model": "opus"})
    configsync.auto_sync(a.conn, cloud, a.root)
    b.settings({"model": "haiku"})
    news = configsync.auto_sync(b.conn, cloud, b.root)
    assert "not synced" in news[0] and b.settings() == {"model": "haiku"}


def test_notices_reach_the_user_once_through_session_start(monkeypatch, capsys):
    import io

    from brain import context

    configsync.add_notices(["CLAUDE.md updated from raul (v2)"])
    configsync.add_notices(["CLAUDE.md updated from raul (v2)", "settings.json changed here and on raul"])
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({"source": "resume", "cwd": "/x"})))
    context.run_hook()
    assert capsys.readouterr().out == ""  # kept for a fresh session
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({"source": "startup", "cwd": "/x"})))
    context.run_hook()
    out = json.loads(capsys.readouterr().out)
    assert out == {"systemMessage": "ClaudeBrain config: CLAUDE.md updated from raul (v2); "
                                    "settings.json changed here and on raul"}
    assert configsync.take_notices() is None


def test_auto_switch(capsys):
    configsync.main(["auto"])
    assert capsys.readouterr().out.startswith("off")
    configsync.main(["auto", "on"])
    assert configsync.auto_enabled()
    configsync.main(["auto", "off"])
    assert not configsync.auto_enabled()
