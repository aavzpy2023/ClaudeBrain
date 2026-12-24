"""Share the global Claude Code config between computers through Neon, like `skills`.

Two items: `claude-md` is ~/.claude/CLAUDE.md, whole. `settings` is only the part of
~/.claude/settings.json that means the same on every computer (SHARED_KEYS, and the `deny`/`ask`
rules that name no path of this computer). The file is never split: push uploads that part, pull
writes it back into the other computer's settings.json and leaves the rest (hooks, env, allow rules,
defaultMode, sidebarMode, rules with local paths) as it was. Nothing that grants power travels:
hooks run commands, and `allow`/`defaultMode` let Claude act without asking, so whoever can write to
the cloud could widen them on every computer. Restrictions are safe to receive.
By hand, pull is a dry run with the diff until --yes and backs up first. With `config auto on`, the
hooks' sync also moves them, but only when one side alone changed (auto_sync); a conflict waits for
the user, reported at the next SessionStart.

Usage: claude-brain config [status] | push|pull [settings|claude-md]… | diff|log <item> | auto on|off
"""
import argparse
import json
import os
import re
import shutil
import socket
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from brain import utf8_output
from brain.db import db_path
from brain.skillsync import (HINTS, MAX_BYTES, UNDECIDED, Cloud, Files, _cloud_label, _when, base, diff_lines, pack,
                             say_left_out, secrets_in, set_base, state, tree_hash, unpack, with_cloud)

ITEMS = {"claude-md": "CLAUDE.md", "settings": "settings.json"}
ALIASES = {"claude-md": "claude-md", "claude.md": "claude-md", "settings": "settings", "settings.json": "settings"}
SYNC_TABLE = "config_sync"
SHARED_KEYS = ("model", "modelSettings", "attribution", "includeCoAuthoredBy", "cleanupPeriodDays",
               "switchModelsOnFlag", "theme")
RULE_LISTS = ("ask", "deny")  # never "allow" (see the docstring)
# An absolute path inside a rule (`Read(//home/x/…)`, `Bash(/opt/x:*)`, `C:\\…`): it only exists on
# the computer that wrote it. `~/…` and `**/…` mean the same everywhere.
ABS_PATH = re.compile(r"(?:^|[\s(=:'\"])(?:/{1,2}[^\s/*()]+/|[A-Za-z]:[\\/]|\\\\)")


class ConfigCloud(Cloud):
    TABLE = "config"


def claude_dir() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def backup_dir() -> Path:
    return db_path().parent / "config-backups"


def item_name(text: str) -> str:
    name = ALIASES.get(text.casefold())
    if name is None:
        raise ValueError(f"not a config item: {text!r} (settings or claude-md)")
    return name


def portable(rule) -> bool:
    return isinstance(rule, str) and str(Path.home()) not in rule and not ABS_PATH.search(rule)


def shared(settings: dict) -> dict:
    """The part of settings.json that travels."""
    out = {k: settings[k] for k in SHARED_KEYS if k in settings}
    perms = settings.get("permissions")
    if isinstance(perms, dict):
        part = {}
        for k in RULE_LISTS:
            rules = [r for r in perms.get(k) or [] if portable(r)]
            if rules:
                part[k] = rules
        if part:
            out["permissions"] = part
    return out


def merge(local: dict, cloud: dict) -> dict:
    """`local` with its shared part replaced by `cloud`: shared(merge(local, cloud)) == cloud. A
    shared key missing from the cloud is removed here (it was removed there); everything else (allow
    rules included) and rules naming this computer's paths stay. Only RULE_LISTS are read from the
    cloud's permissions, so a cloud copy carrying `allow` or `defaultMode` still can't set them."""
    out = dict(local)
    for k in SHARED_KEYS:
        if k in cloud:
            out[k] = cloud[k]
        else:
            out.pop(k, None)
    had = isinstance(local.get("permissions"), dict)
    perms = dict(local["permissions"]) if had else {}
    theirs = cloud.get("permissions", {})
    for k in RULE_LISTS:
        rules = list(theirs.get(k, []))
        rules += [r for r in perms.get(k) or [] if not portable(r) and r not in rules]
        if rules:
            perms[k] = rules
        else:
            perms.pop(k, None)
    if perms or had:
        out["permissions"] = perms
    return out


def kept_here(settings: dict) -> list[str]:
    """What of settings.json stays on this computer, for the push message."""
    kept = [k for k in settings if k not in SHARED_KEYS and k != "permissions"]
    perms = settings.get("permissions")
    if isinstance(perms, dict):
        kept += [f"permissions.{k}" for k in perms if k not in RULE_LISTS]
        local_rules = sum(1 for k in RULE_LISTS for r in perms.get(k) or [] if not portable(r))
        if local_rules:
            kept.append(f"{local_rules} permission rule(s) with this computer's paths")
    return kept


def read_settings(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path} is not valid JSON ({exc}); fix it first") from exc
    if not isinstance(data, dict):
        raise ValueError(f"{path} is not a JSON object")
    return data


def _json(obj, sort: bool) -> bytes:
    return (json.dumps(obj, indent=2, sort_keys=sort, ensure_ascii=False) + "\n").encode()


def snapshot(root: Path, name: str) -> bytes | None:
    """What this computer would push: CLAUDE.md as it is, or the shared part of settings.json as
    sorted JSON (so key order and the local-only part never count as a change)."""
    path = root / ITEMS[name]
    if not path.is_file():
        return None
    if name == "claude-md":
        return path.read_bytes()
    return _json(shared(read_settings(path)), sort=True)


def _files(name: str, data: bytes | None) -> Files:
    return {} if data is None else {ITEMS[name]: (data, False)}


def _sha(name: str, data: bytes | None) -> str | None:
    return None if data is None else tree_hash(_files(name, data))


def rendered(root: Path, name: str, incoming: bytes) -> bytes:
    """The whole file to write here for the cloud's `incoming`."""
    if name == "claude-md":
        return incoming
    path = root / ITEMS[name]
    local = read_settings(path) if path.is_file() else {}
    return _json(merge(local, json.loads(incoming)), sort=False)


def backup(path: Path, folder: Path | None = None) -> Path:
    target = (folder or backup_dir()) / f"{path.name}-{datetime.now().strftime('%Y%m%d-%H%M%S-%f')}"
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(path, target)
    return target


def write_file(path: Path, data: bytes) -> None:
    """Written aside and renamed over, so Claude Code never reads half a file."""
    incoming = path.with_name(f".{path.name}.incoming")
    incoming.write_bytes(data)
    if path.exists():
        shutil.copymode(path, incoming)
    path.parent.mkdir(parents=True, exist_ok=True)
    os.replace(incoming, path)


def _cloud_files(cloud, name: str, row: dict) -> Files:
    files = unpack(cloud.data(name, row["version"]))
    if set(files) != {ITEMS[name]} or tree_hash(files) != row["sha256"]:
        raise ValueError(f"{name}: the cloud copy of v{row['version']} doesn't match its hash; not written")
    return files


def status(conn, cloud, root: Path, say=print) -> int:
    heads = cloud.heads()
    say(f"config in {root} and in the cloud (this computer: {socket.gethostname()})")
    for name, filename in ITEMS.items():
        head = heads.get(name)
        st = state(_sha(name, snapshot(root, name)), base(conn, name, SYNC_TABLE), head)
        if st == "gone":
            st = "not here or in the cloud"
        cloud_part = _cloud_label(head) if head else "—"
        say(f"  {name:<10} {filename:<14} {st:<17} {cloud_part:<42} {HINTS.get(st, '')}".rstrip())
    return 0


def push(conn, cloud, root: Path, names: list[str], force: bool = False, allow_secrets: bool = False,
         say=print) -> int:
    heads = cloud.heads()
    code = 0
    for name in names:
        path = root / ITEMS[name]
        data = snapshot(root, name)
        if data is None:
            say(f"{name}: {path} doesn't exist here")
            code = 1
            continue
        files = _files(name, data)
        sha = tree_hash(files)
        head = heads.get(name)
        st = state(sha, base(conn, name, SYNC_TABLE), head)
        if st == "same":
            set_base(conn, name, head["version"], sha, SYNC_TABLE)
            say(f"{name}: already in the cloud (v{head['version']})")
            continue
        if st in ("conflict", "cloud newer", "differs") and not force:
            say(f"{name}: {st}, the cloud has {_cloud_label(head)}. See `claude-brain config diff {name}`, "
                f"then pull it, or push --force to make this copy the newest version")
            code = 1
            continue
        if len(data) > MAX_BYTES:
            say(f"{name}: {len(data) / 1e6:.1f} MB is too big (limit {MAX_BYTES / 1e6:.0f} MB)")
            code = 1
            continue
        if secrets_in(files) and not allow_secrets:
            say(f"{name}: what looks like a secret is in {path}. Move it out, or push --allow-secrets "
                f"if it is not one")
            code = 1
            continue
        version = cloud.add(name, sha, 1, len(data), pack(files))
        set_base(conn, name, version, sha, SYNC_TABLE)
        say(f"{name}: pushed v{version} ({len(data) / 1000:.1f} kB)")
        if name == "settings":
            say(f"  shared: {', '.join(json.loads(data)) or 'nothing'}")
            kept = kept_here(read_settings(path))
            if kept:
                say(f"  kept on this computer only: {', '.join(kept)}")
    return code


def pull(conn, cloud, root: Path, names: list[str], yes: bool = False, force: bool = False,
         version: int | None = None, say=print) -> int:
    heads = cloud.heads()
    code = 0
    for name in names:
        head = heads.get(name)
        target = head if version is None or head is None else next(
            (r for r in cloud.history(name) if r["version"] == version), None)
        if target is None or target["deleted"]:
            say(f"{name}: {'not in the cloud' if head is None else f'the cloud has no v{version}'}")
            code = 1
            continue
        path = root / ITEMS[name]
        if path.is_symlink():
            say(f"{name}: {path} is a link; update the file where it points instead")
            code = 1
            continue
        data = snapshot(root, name)
        sha = _sha(name, data)
        if sha == target["sha256"]:
            set_base(conn, name, target["version"], sha, SYNC_TABLE)
            say(f"{name}: up to date (v{target['version']})")
            continue
        new = _cloud_files(cloud, name, target)
        synced = base(conn, name, SYNC_TABLE)
        if sha is not None and (synced is None or sha != synced[1]) and not force:
            say(f"{name}: changed here since its last push or pull. Push it first, or pull --force "
                f"to replace it (a backup is kept)")
            code = 1
            continue
        say(f"{name}: write {_cloud_label(target)} into {path}")
        for line in diff_lines(_files(name, data), new):
            say(line)
        if name == "settings":
            say("  only the shared keys change; hooks, env, sidebarMode and rules with this computer's "
                "paths stay as they are")
        if not yes:
            say(f"  dry run: nothing written. Add --yes to write {path}")
            continue
        if path.exists():
            say(f"  backup of the old file: {backup(path)}")
        write_file(path, rendered(root, name, new[ITEMS[name]][0]))
        set_base(conn, name, target["version"], target["sha256"], SYNC_TABLE)
        say("  written: sessions started from now on use it")
        if version is not None and version != head["version"]:
            say(f"  the cloud's newest is still v{head['version']}: push --force {name} to make "
                f"this one the newest everywhere")
    return code


def diff(conn, cloud, root: Path, name: str, version: int | None = None, say=print) -> int:
    rows = cloud.history(name)
    target = rows[0] if rows and version is None else next((r for r in rows if r["version"] == version), None)
    if target is None:
        say(f"{name}: {'not in the cloud' if not rows else f'the cloud has no v{version}'}")
        return 1
    new = _cloud_files(cloud, name, target)
    say(f"{name}: this computer vs the cloud's {_cloud_label(target)}")
    for line in diff_lines(_files(name, snapshot(root, name)), new) or ["  identical"]:
        say(line)
    return 0


def log(cloud, name: str, say=print) -> int:
    rows = cloud.history(name)
    if not rows:
        say(f"{name}: not in the cloud")
        return 1
    for r in rows:
        say(f"  v{r['version']:<4} {_when(r['created_at'])}  {r['host']:<20} "
            f"{r['bytes'] / 1000:.1f} kB, {r['sha256'][:8]}")
    return 0


def local_summary(conn: sqlite3.Connection, root: Path | None = None) -> list[str]:
    """Items that exist here and changed since this computer last pushed or pulled them (or never
    did): no cloud needed."""
    root = root or claude_dir()
    changed = []
    for name in ITEMS:
        try:
            sha = _sha(name, snapshot(root, name))
        except ValueError:
            sha = "unreadable"
        if sha is not None and ((b := base(conn, name, SYNC_TABLE)) is None or b[1] != sha):
            changed.append(name)
    return changed


def auto_file() -> Path:
    return db_path().parent / "config-auto"


def notice_file() -> Path:
    return db_path().parent / "config-notice"


def auto_enabled() -> bool:
    return auto_file().is_file()


def add_notices(lines: list[str]) -> None:
    """Queue lines for the next SessionStart to show the user; a line already queued isn't repeated
    (a conflict is found again on every sync until it is resolved)."""
    if not lines:
        return
    path = notice_file()
    queued = path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
    new = [line for line in lines if line not in queued]
    if new:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(queued + new) + "\n", encoding="utf-8")


def take_notices() -> str | None:
    path = notice_file()
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8").strip()
    path.unlink(missing_ok=True)
    return text or None


def auto_sync(conn, cloud, root: Path) -> list[str]:
    """What the hooks' sync does when `config auto` is on: fast-forward only. Changed here and not
    in the cloud → push; newer in the cloud and untouched here → pull (backed up). Anything else (a
    conflict, a copy never synced that differs, a likely secret) is left alone and reported. Returns
    the lines for the user."""
    heads = cloud.heads()
    notices = []
    for name, filename in ITEMS.items():
        try:
            sha = _sha(name, snapshot(root, name))
        except ValueError as exc:
            notices.append(f"{filename} not synced: {exc}")
            continue
        head = heads.get(name)
        st = state(sha, base(conn, name, SYNC_TABLE), head)
        out: list[str] = []
        if st == "same":
            if base(conn, name, SYNC_TABLE) != (head["version"], sha):
                set_base(conn, name, head["version"], sha, SYNC_TABLE)
        elif st in ("local only", "changed here"):
            if push(conn, cloud, root, [name], say=out.append):
                notices.append(f"{filename} not uploaded: {out[-1].split(': ', 1)[-1]}")
        elif st in ("cloud only", "cloud newer"):
            if pull(conn, cloud, root, [name], yes=True, say=out.append):
                notices.append(f"{filename} not updated: {out[-1].split(': ', 1)[-1]}")
            else:
                notices.append(f"{filename} updated from {head['host']} (v{head['version']}); "
                               f"the old one is in {backup_dir()}")
        elif st in ("conflict", "differs"):
            notices.append(f"{filename} changed here and on {head['host']}, so it is not synced: "
                           f"`claude-brain config diff {name}`, then `config push {name} --force` "
                           f"or `config pull {name} --force --yes`")
    return notices


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="claude-brain config",
        description="share ~/.claude/CLAUDE.md and the shared keys of ~/.claude/settings.json between "
                    "computers through Neon (items: settings, claude-md; none named = every item that needs it)")
    sub = parser.add_subparsers(dest="action")
    sub.add_parser("status", help="each item here and in the cloud, and what to do with it (default)")
    p = sub.add_parser("push", help="upload a new version from this computer")
    p.add_argument("names", nargs="*", metavar="item")
    p.add_argument("--force", action="store_true", help="even if the cloud has a version this computer never saw")
    p.add_argument("--allow-secrets", action="store_true", help="push even if it looks like it holds a secret")
    p = sub.add_parser("pull", help="write the cloud's version here (a dry run without --yes)")
    p.add_argument("names", nargs="*", metavar="item")
    p.add_argument("--yes", action="store_true", help="write it (the replaced file is backed up first)")
    p.add_argument("--force", action="store_true", help="even over changes made here and not pushed")
    p.add_argument("--version", type=int, help="an older version (rollback; name one item)")
    p = sub.add_parser("diff", help="this computer's copy against the cloud's")
    p.add_argument("name", metavar="item")
    p.add_argument("--version", type=int)
    p = sub.add_parser("log", help="the versions the cloud keeps")
    p.add_argument("name", metavar="item")
    p = sub.add_parser("auto", help="let the hooks' sync push and pull them when only one side changed")
    p.add_argument("switch", nargs="?", choices=["on", "off", "status"], default="status")
    return parser


def switch(value: str, say=print) -> int:
    if value == "on":
        auto_file().parent.mkdir(parents=True, exist_ok=True)
        auto_file().touch()
        say("on: every sync (after each reply and at session start) pushes what changed here and pulls "
            "what changed elsewhere; conflicts are only reported, at the next session start")
    elif value == "off":
        auto_file().unlink(missing_ok=True)
        say("off: CLAUDE.md and settings move only with `config push` / `config pull`")
    else:
        say("on" if auto_enabled() else "off (optional: claude-brain config auto on)")
    return 0


def _pick(conn, cloud, root: Path, names: list[str], wanted: set[str]) -> list[str]:
    if names:
        return list(dict.fromkeys(item_name(n) for n in names))
    heads = cloud.heads()
    return [n for n in ITEMS
            if state(_sha(n, snapshot(root, n)), base(conn, n, SYNC_TABLE), heads.get(n)) in wanted]


def run(conn, cloud, root: Path, args, say=print) -> int:
    action = args.action or "status"
    if action == "status":
        return status(conn, cloud, root, say)
    if action == "push":
        names = _pick(conn, cloud, root, args.names, {"local only", "changed here"})
        if not names:
            say("nothing new or changed to push")
        return push(conn, cloud, root, names, args.force, args.allow_secrets, say)
    if action == "pull":
        if args.version is not None and len(args.names) != 1:
            raise ValueError("--version needs exactly one item: settings or claude-md")
        wanted = {"cloud only", "cloud newer"}
        names = _pick(conn, cloud, root, args.names, wanted | UNDECIDED if args.force else wanted)
        left = [] if args.names or args.force else _pick(conn, cloud, root, args.names, UNDECIDED)
        if not names and not left:
            say("nothing new in the cloud")
        code = pull(conn, cloud, root, names, args.yes, args.force, args.version, say)
        say_left_out(left, "config", say)
        return 1 if left else code
    if action == "diff":
        return diff(conn, cloud, root, item_name(args.name), args.version, say)
    return log(cloud, item_name(args.name), say)


def main(argv=None) -> None:
    utf8_output()
    args = build_parser().parse_args(argv)
    if args.action == "auto":
        switch(args.switch)
        return
    with_cloud("config items", lambda local, remote: run(local, ConfigCloud(remote), claude_dir(), args))


if __name__ == "__main__":
    main()
