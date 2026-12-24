"""Keep every version of a paper's own record in Neon: paper_idea.md (decisions, claims) and
data_sources.md (where the data come from).

The files are the truth and this only copies them, so the hooks never write one: the sync that runs
after each reply uploads a new version when a file changed here (auto_sync), and bringing a version
down is always `records pull`, a dry run until --yes. Off until `records on` is run in the paper's
folder, on each computer: these files hold the argument of an unpublished paper, and are often kept
out of git on purpose. Same versions, conflicts and hashes as `skills` (table `records`, owner only).

A cloud name is `<project>/<path inside the repo>`, so two papers in one repo don't mix and another
computer's clone gets the same name.

Usage: claude-brain records [status] | on|off [folder] | push|pull|diff|log [file]
"""
import argparse
import socket
import sqlite3
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from brain import utf8_output
from brain.configsync import backup, write_file
from brain.db import connect, db_path, project_of_cwd
from brain.gitrepo import find_repo
from brain.skillsync import (HINTS, MAX_BYTES, Cloud, Files, _cloud_label, _when, base, diff_lines, pack, secrets_in,
                             set_base, state, tree_hash, unpack, with_cloud)

FILES = ("paper_idea.md", "data_sources.md")
SYNC_TABLE = "records_sync"


class RecordsCloud(Cloud):
    TABLE = "records"


def backup_dir() -> Path:
    return db_path().parent / "records-backups"


def cloud_prefix(conn: sqlite3.Connection, folder: Path) -> tuple[str, str]:
    """(project, what goes before the file name in the cloud) for a folder."""
    project = project_of_cwd(conn, str(folder))
    root = find_repo(str(folder))[1]
    inside = folder.relative_to(root).as_posix() if root else "."
    return project, project if inside == "." else f"{project}/{inside}"


def folders(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute("SELECT folder, project, prefix FROM records_folders ORDER BY folder").fetchall()


def registered(conn: sqlite3.Connection, folder: Path) -> sqlite3.Row:
    row = conn.execute("SELECT folder, project, prefix FROM records_folders WHERE folder = ?",
                       (str(folder.resolve()),)).fetchone()
    if row is None:
        raise ValueError(f"{folder.resolve()} is not being copied: run `claude-brain records on` in the paper's folder")
    return row


def file_names(names: list[str]) -> list[str]:
    for name in names:
        if name not in FILES:
            raise ValueError(f"not a paper record: {name!r} ({' or '.join(FILES)})")
    return list(dict.fromkeys(names)) or list(FILES)


def _files(folder: str, name: str) -> Files:
    path = Path(folder) / name
    return {name: (path.read_bytes(), False)} if path.is_file() else {}


def _state(conn, heads: dict, row, name: str) -> tuple[Files, str | None, str]:
    key = f"{row['prefix']}/{name}"
    files = _files(row["folder"], name)
    sha = tree_hash(files) if files else None
    return files, sha, state(sha, base(conn, key, SYNC_TABLE), heads.get(key))


def push(conn, cloud, row, names: list[str], force: bool = False, allow_secrets: bool = False, say=print) -> int:
    heads = cloud.heads()
    code = 0
    for name in names:
        key = f"{row['prefix']}/{name}"
        head = heads.get(key)
        files, sha, st = _state(conn, heads, row, name)
        if not files:
            say(f"{name}: not in {row['folder']}")
            code = 1
        elif st == "same":
            set_base(conn, key, head["version"], sha, SYNC_TABLE)
            say(f"{name}: already in the cloud (v{head['version']})")
        elif st in ("conflict", "cloud newer", "differs") and not force:
            say(f"{name}: {st}, the cloud has {_cloud_label(head)}. See `claude-brain records diff {name}`, "
                f"then pull it, or push --force to make this copy the newest version")
            code = 1
        elif len(files[name][0]) > MAX_BYTES:
            say(f"{name}: too big (limit {MAX_BYTES / 1e6:.0f} MB)")
            code = 1
        elif secrets_in(files) and not allow_secrets:
            say(f"{name}: it holds what looks like a secret. Take it out, or `claude-brain records push {name} "
                f"--allow-secrets` if it is not one")
            code = 1
        else:
            size = len(files[name][0])
            version = cloud.add(key, sha, 1, size, pack(files))
            set_base(conn, key, version, sha, SYNC_TABLE)
            say(f"{name}: copied as v{version} ({size / 1000:.1f} kB)")
    return code


def _cloud_files(cloud, key: str, name: str, target: dict) -> Files:
    files = unpack(cloud.data(key, target["version"]))
    if set(files) != {name} or tree_hash(files) != target["sha256"]:
        raise ValueError(f"{name}: the cloud copy of v{target['version']} doesn't match its hash; not written")
    return files


def _target(cloud, key: str, version: int | None) -> dict | None:
    """The version asked for (None = the newest), or None when the cloud holds no such copy."""
    rows = cloud.history(key)
    row = next((r for r in rows if version is None or r["version"] == version), None)
    return None if row is None or row["deleted"] else row


def pull(conn, cloud, row, names: list[str], yes: bool = False, force: bool = False, version: int | None = None,
         say=print) -> int:
    code = 0
    for name in names:
        key = f"{row['prefix']}/{name}"
        path = Path(row["folder"]) / name
        target = _target(cloud, key, version)
        if target is None:
            say(f"{name}: {'not in the cloud' if version is None else f'the cloud has no v{version}'}")
            code = 1
            continue
        if path.is_symlink():
            say(f"{name}: {path} is a link; update the file where it points instead")
            code = 1
            continue
        here = _files(row["folder"], name)
        sha = tree_hash(here) if here else None
        if sha == target["sha256"]:
            set_base(conn, key, target["version"], sha, SYNC_TABLE)
            say(f"{name}: up to date (v{target['version']})")
            continue
        synced = base(conn, key, SYNC_TABLE)
        if sha is not None and (synced is None or sha != synced[1]) and not force:
            say(f"{name}: changed here since its last copy. Push it first, or pull --force to replace it "
                f"(a backup is kept)")
            code = 1
            continue
        new = _cloud_files(cloud, key, name, target)
        say(f"{name}: write {_cloud_label(target)} into {path}")
        for line in diff_lines(here, new):
            say(line)
        if not yes:
            say(f"  dry run: nothing written. Add --yes to write {path}")
            continue
        if here:
            say(f"  backup of the old file: {backup(path, backup_dir())}")
        write_file(path, new[name][0])
        set_base(conn, key, target["version"], target["sha256"], SYNC_TABLE)
        say("  written")
    return code


def diff(cloud, row, names: list[str], version: int | None = None, say=print) -> int:
    code = 0
    for name in names:
        key = f"{row['prefix']}/{name}"
        target = _target(cloud, key, version)
        if target is None:
            say(f"{name}: {'not in the cloud' if version is None else f'the cloud has no v{version}'}")
            code = 1
            continue
        lines = diff_lines(_files(row["folder"], name), _cloud_files(cloud, key, name, target))
        say(f"{name}: here → {_cloud_label(target)}" if lines else f"{name}: same as v{target['version']}")
        for line in lines:
            say(line)
    return code


def log(cloud, row, names: list[str], say=print) -> int:
    for name in names:
        rows = cloud.history(f"{row['prefix']}/{name}")
        say(f"{name}: {len(rows) or 'no'} version(s)")
        for r in rows:
            size = "deleted" if r["deleted"] else f"{r['bytes'] / 1000:.1f} kB, {r['sha256'][:8]}"
            say(f"  v{r['version']:<4} {_when(r['created_at'])}  {r['host']:<20} {size}")
    return 0


def status(conn, cloud, say=print) -> int:
    rows = folders(conn)
    if not rows:
        say(f"off: no folder is copied on this computer. Run `claude-brain records on` where {FILES[0]} is")
        return 0
    heads = cloud.heads()
    say(f"paper records copied from this computer ({socket.gethostname()}):")
    for row in rows:
        say(f"  {row['folder']}  (cloud: {row['prefix']})")
        for name in FILES:
            head = heads.get(f"{row['prefix']}/{name}")
            st = _state(conn, heads, row, name)[2]
            st = "not here or in the cloud" if st == "gone" else st
            say(f"    {name:<16} {st:<17} {_cloud_label(head) if head else '—':<42} {HINTS.get(st, '')}".rstrip())
    return 0


def turn_on(conn, cloud, folder: Path, say=print) -> int:
    folder = folder.resolve()
    project, prefix = cloud_prefix(conn, folder)
    heads = cloud.heads()
    here = [n for n in FILES if (folder / n).is_file()]
    there = [n for n in FILES if (h := heads.get(f"{prefix}/{n}")) and not h["deleted"]]
    if not here and not there:
        raise ValueError(f"neither {' nor '.join(FILES)} is in {folder}, or in the cloud for {prefix}")
    other = conn.execute("SELECT folder FROM records_folders WHERE prefix = ? AND folder != ?",
                         (prefix, str(folder))).fetchone()
    if other:
        raise ValueError(f"{other[0]} is already copied as {prefix}: run `claude-brain records off` there first")
    conn.execute("INSERT OR REPLACE INTO records_folders (folder, project, prefix) VALUES (?, ?, ?)",
                 (str(folder), project, prefix))
    conn.commit()
    say(f"on for {folder}: after each reply, a new version of {' and '.join(FILES)} goes whole to your Neon "
        f"database when it changed (as {prefix}). The claude.ai connector can't read them")
    code = push(conn, cloud, registered(conn, folder), here, say=say) if here else 0
    for name in there:
        if name not in here:
            say(f"{name}: only in the cloud; `claude-brain records pull {name} --yes` brings it")
    return code


def turn_off(conn, folder: Path, say=print) -> int:
    row = registered(conn, folder)
    conn.execute("DELETE FROM records_folders WHERE folder = ?", (row["folder"],))
    conn.commit()
    say(f"off for {row['folder']}. The versions already copied stay in the cloud")
    return 0


def auto_sync(conn, cloud) -> list[str]:
    """What the hooks' sync does for the folders switched on: upload what changed here, and only
    report the rest. Returns the lines for the user."""
    rows = folders(conn)
    if not rows:
        return []
    heads = cloud.heads()
    notices = []
    for row in rows:
        for name in FILES:
            key = f"{row['prefix']}/{name}"
            head = heads.get(key)
            _, sha, st = _state(conn, heads, row, name)
            where = f"{name} of {row['project']}"
            out: list[str] = []
            if st == "same":
                if base(conn, key, SYNC_TABLE) != (head["version"], sha):
                    set_base(conn, key, head["version"], sha, SYNC_TABLE)
            elif st in ("local only", "changed here"):
                if push(conn, cloud, row, [name], say=out.append):
                    notices.append(f"{where} not copied: {out[-1].split(': ', 1)[-1]}")
            elif st == "deleted in cloud":
                # Forgotten on another computer: uploading it again would undo that.
                conn.execute("DELETE FROM records_folders WHERE folder = ?", (row["folder"],))
                conn.commit()
                notices.append(f"{row['project']} was forgotten on {head['host']}, so its paper records are no longer "
                               f"copied from {row['folder']} (`claude-brain records on` there starts again)")
                break
            elif st == "cloud newer":
                notices.append(f"{where} is newer on {head['host']}: `claude-brain records pull {name}` in "
                               f"{row['folder']}")
            elif st in ("conflict", "differs"):
                notices.append(f"{where} differs from the copy of {head['host']}, so it is not copied: in "
                               f"{row['folder']}, `claude-brain records diff {name}`, then `records push {name} "
                               f"--force` or `records pull {name} --force --yes`")
    return notices


def forget_local(conn: sqlite3.Connection, project: str) -> set[str]:
    """Stop copying the project's folders here; returns every name its copies may have in the cloud
    (a folder switched on before an alias keeps the name it had)."""
    mine = [r for r in folders(conn) if project in (r["project"], project_of_cwd(conn, r["folder"]))]
    for row in mine:
        conn.execute("DELETE FROM records_folders WHERE folder = ?", (row["folder"],))
        conn.executemany(f"DELETE FROM {SYNC_TABLE} WHERE name = ?", [(f"{row['prefix']}/{n}",) for n in FILES])
    conn.commit()
    return {project} | {r["project"] for r in mine}


def folders_with(conn: sqlite3.Connection, text: str) -> list[str]:
    needle = text.encode("utf-8")
    return [r["folder"] for r in folders(conn)
            if any(needle in data for n in FILES for data, _ in _files(r["folder"], n).values())]


def forget_project(remote, project: str) -> None:
    """Delete the project's copies, leaving a `deleted` version that stops the other computers from
    uploading theirs again (auto_sync)."""
    remote.execute(
        "INSERT INTO records (name, version, sha256, files, bytes, deleted, host, data) "
        "SELECT name, max(version) + 1, '', 0, 0, true, %s, NULL FROM records WHERE project = %s GROUP BY name",
        (socket.gethostname(), project))
    remote.execute("DELETE FROM records WHERE project = %s AND NOT deleted", (project,))


def forget_text(remote, text: str, replacement: str) -> int:
    """Replace `text` in every version kept; returns versions changed. They are compressed, so each
    one is opened here instead of in SQL."""
    needle, changed = text.encode("utf-8"), 0
    rows = list(remote.execute("SELECT name, version, data FROM records WHERE NOT deleted"))
    for name, version, blob in rows:
        files = unpack(bytes(blob))
        if not any(needle in data for data, _ in files.values()):
            continue
        clean = {rel: (data.replace(needle, replacement.encode("utf-8")), x) for rel, (data, x) in files.items()}
        remote.execute("UPDATE records SET data = %s, sha256 = %s, bytes = %s WHERE name = %s AND version = %s",
                       (pack(clean), tree_hash(clean), sum(len(d) for d, _ in clean.values()), name, version))
        changed += 1
    return changed


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="claude-brain records",
        description=f"keep every version of a paper's {' and '.join(FILES)} in Neon (off until `records on`)")
    sub = parser.add_subparsers(dest="action")
    sub.add_parser("status", help="the folders copied from this computer, and each file here and in the cloud (default)")
    for action, text in (("on", "copy this folder's files after each reply that changed them"),
                         ("off", "stop copying them (the cloud keeps the versions it has)")):
        p = sub.add_parser(action, help=text)
        p.add_argument("folder", nargs="?", type=Path, default=Path("."))
    for action, text in (("push", "copy them now"), ("pull", "write the cloud's version here (a dry run without --yes)"),
                         ("diff", "the file here against the cloud's"), ("log", "the versions the cloud keeps")):
        p = sub.add_parser(action, help=text)
        p.add_argument("names", nargs="*", metavar="file", help=f"{' or '.join(FILES)} (default: both)")
        p.add_argument("--folder", type=Path, default=Path("."), help="the paper's folder (default: this one)")
        if action == "push":
            p.add_argument("--force", action="store_true", help="even if the cloud has a version never seen here")
            p.add_argument("--allow-secrets", action="store_true", help="even if it looks like it holds a secret")
        if action == "pull":
            p.add_argument("--yes", action="store_true", help="write it (the replaced file is backed up first)")
            p.add_argument("--force", action="store_true", help="even over changes made here and not copied")
        if action in ("pull", "diff"):
            p.add_argument("--version", type=int, help="an older version (name one file)")
    return parser


def run(conn, cloud, args, say=print) -> int:
    action = args.action or "status"
    if action == "status":
        return status(conn, cloud, say)
    if action == "on":
        return turn_on(conn, cloud, args.folder, say)
    row = registered(conn, args.folder)
    if getattr(args, "version", None) is not None and len(args.names) != 1:
        raise ValueError(f"--version needs exactly one file: {' or '.join(FILES)}")
    names = file_names(args.names)
    if action == "push":
        return push(conn, cloud, row, names, args.force, args.allow_secrets, say)
    if action == "pull":
        return pull(conn, cloud, row, names, args.yes, args.force, args.version, say)
    if action == "diff":
        return diff(cloud, row, names, args.version, say)
    return log(cloud, row, names, say)


def main(argv=None) -> None:
    utf8_output()
    args = build_parser().parse_args(argv)
    if args.action == "off":  # needs no cloud, so it always works
        conn = connect()
        try:
            turn_off(conn, args.folder)
        except ValueError as exc:
            sys.exit(f"error: {exc}")
        finally:
            conn.close()
        return
    with_cloud("paper records", lambda local, remote: run(local, RecordsCloud(remote), args))


if __name__ == "__main__":
    main()
