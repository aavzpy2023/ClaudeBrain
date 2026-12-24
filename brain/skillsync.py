"""Share your own Claude Code skills between computers through Neon.

Claude Code reads skills from disk (~/.claude/skills/<name>/), so the cloud is only the transport:
`push` stores a version of a skill folder (lzma tar) in the owner-only `skills` table and `pull`
writes one back to disk on another computer. Nothing moves on its own: a skill is instructions
Claude follows with your permissions, so `pull` shows what would change and writes only with --yes,
after backing up the folder it replaces. Versions are append-only (history, rollback); a deletion is
a version too, so the other computers learn about it. Project skills travel with git, plugin skills
with their plugin: neither is touched.

Usage: claude-brain skills [status] | push|pull|diff|log|rm <name>…   (--help for options)
"""
import argparse
import difflib
import hashlib
import io
import lzma
import os
import re
import shutil
import socket
import sqlite3
import stat
import sys
import tarfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from brain import utf8_output
from brain.db import connect, db_path
from brain.sync import connect_awake, ensure_schema, neon_url, redact

Files = dict[str, tuple[bytes, bool]]  # relative posix path -> (content, executable)

NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
SKIP_DIRS = {"__pycache__", ".git", ".venv", "venv", "node_modules", ".pytest_cache", ".mypy_cache", ".ruff_cache"}
SKIP_FILES = {".DS_Store", "Thumbs.db"}
MAX_BYTES = 5_000_000  # per skill, uncompressed: skills are text; bigger means data that belongs elsewhere
DIFF_LINES = 200
HINTS = {
    "local only": "push to share it",
    "cloud only": "pull to get it",
    "cloud newer": "pull",
    "changed here": "push",
    "conflict": "changed on both sides: diff, then push --force or pull --force",
    "differs": "never synced here: diff, then push --force or pull --force",
    "deleted in cloud": "pull removes it here; push brings it back",
}
UNDECIDED = {"differs", "conflict"}  # the user picks a side: a pull without names never does it silently


def skills_root() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "skills"


def backup_dir() -> Path:
    return db_path().parent / "skill-backups"


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def check_name(name: str) -> str:
    if not NAME.match(name):
        raise ValueError(f"not a skill name: {name!r}")
    return name


def local_skills(root: Path) -> list[str]:
    if not root.is_dir():
        return []
    return sorted(p.name for p in root.iterdir()
                  if NAME.match(p.name) and (p / "SKILL.md").is_file())


def read_tree(folder: Path) -> tuple[Files, list[str]]:
    """The skill's files, and the links left out (a link points outside what the skill owns)."""
    files: Files = {}
    skipped: list[str] = []
    for dirpath, dirnames, filenames in os.walk(folder):
        base = Path(dirpath)
        kept = []
        for d in dirnames:
            if d in SKIP_DIRS:
                continue
            if (base / d).is_symlink():
                skipped.append((base / d).relative_to(folder).as_posix())
                continue
            kept.append(d)
        dirnames[:] = sorted(kept)
        for f in sorted(filenames):
            if f in SKIP_FILES or f.endswith((".pyc", ".pyo")):
                continue
            path = base / f
            rel = path.relative_to(folder).as_posix()
            if path.is_symlink() or not path.is_file():
                skipped.append(rel)
                continue
            files[rel] = (path.read_bytes(), bool(path.stat().st_mode & stat.S_IXUSR))
    return files, skipped


def tree_hash(files: Files) -> str:
    """Hash of names, contents and executable bits, so it doesn't depend on tar bytes or mtimes."""
    h = hashlib.sha256()
    for rel in sorted(files):
        data, exe = files[rel]
        h.update(f"{rel}\0{int(exe)}\0{hashlib.sha256(data).hexdigest()}\n".encode())
    return h.hexdigest()


def pack(files: Files) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for rel in sorted(files):
            data, exe = files[rel]
            info = tarfile.TarInfo(rel)
            info.size = len(data)
            info.mode = 0o755 if exe else 0o644
            tar.addfile(info, io.BytesIO(data))
    return lzma.compress(buf.getvalue())


def unpack(blob: bytes) -> Files:
    """Refuses anything but plain files inside the folder: the cloud copy is not trusted to write
    outside ~/.claude/skills/<name>."""
    files: Files = {}
    total = 0
    with tarfile.open(fileobj=io.BytesIO(lzma.decompress(blob)), mode="r:") as tar:
        for member in tar:
            parts = PurePosixPath(member.name).parts
            if (not member.isfile() or member.name.startswith("/") or "\\" in member.name
                    or ":" in member.name or ".." in parts or not parts):
                raise ValueError(f"unsafe entry in the cloud copy: {member.name!r}")
            total += member.size
            if total > 2 * MAX_BYTES:
                raise ValueError("the cloud copy is larger than any pushed skill can be")
            files[member.name] = (tar.extractfile(member).read(), bool(member.mode & 0o111))
    return files


def _text(data: bytes) -> str | None:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def secrets_in(files: Files) -> list[str]:
    found = []
    for rel, (data, _) in sorted(files.items()):
        text = _text(data)
        if text is not None and redact(text) != text:
            found.append(rel)
    return found


def diff_lines(old: Files, new: Files, old_label: str = "here", new_label: str = "cloud",
               limit: int = DIFF_LINES) -> list[str]:
    """What turning `old` into `new` changes: one line per file, then the text diffs (new files in
    full, so a pulled skill can be read before it is written)."""
    summary, body = [], []
    for rel in sorted(set(old) | set(new)):
        if old.get(rel) == new.get(rel):
            continue
        a, b = old.get(rel), new.get(rel)
        mark = "+" if a is None else "-" if b is None else "~"
        a_text = "" if a is None else _text(a[0])
        b_text = "" if b is None else _text(b[0])
        note = ""
        if a_text is None or b_text is None:
            note = " (binary)"
        elif a is not None and b is not None and a_text == b_text:
            note = " (executable bit)"
        summary.append(f"  {mark} {rel}{note}")
        if a_text is not None and b_text is not None and a_text != b_text:
            body += difflib.unified_diff(a_text.splitlines(), b_text.splitlines(),
                                         f"{old_label}/{rel}", f"{new_label}/{rel}", lineterm="")
    if len(body) > limit:
        body = body[:limit] + [f"… {len(body) - limit} more diff line(s)"]
    return summary + body


class Cloud:
    """The `skills` table in Neon. Tests use an in-memory stand-in with the same methods."""

    TABLE = "skills"
    COLUMNS = "name, version, sha256, files, bytes, deleted, host, created_at"

    def __init__(self, remote):
        self.remote = remote

    def _rows(self, sql: str, params: tuple = ()) -> list[dict]:
        cur = self.remote.execute(sql, params)
        names = [d.name for d in cur.description]
        return [dict(zip(names, row)) for row in cur.fetchall()]

    def heads(self) -> dict[str, dict]:
        return {r["name"]: r for r in self._rows(
            f"SELECT DISTINCT ON (name) {self.COLUMNS} FROM {self.TABLE} ORDER BY name, version DESC")}

    def history(self, name: str) -> list[dict]:
        return self._rows(f"SELECT {self.COLUMNS} FROM {self.TABLE} WHERE name = %s ORDER BY version DESC", (name,))

    def data(self, name: str, version: int) -> bytes | None:
        row = self.remote.execute(f"SELECT data FROM {self.TABLE} WHERE name = %s AND version = %s",
                                  (name, version)).fetchone()
        return bytes(row[0]) if row and row[0] is not None else None

    def add(self, name: str, sha: str, files: int, size: int, data: bytes | None) -> int:
        """Append a version (data None = a deletion); two computers pushing the same skill at the same
        instant collide on the primary key instead of overwriting each other."""
        version = self.remote.execute(
            f"INSERT INTO {self.TABLE} (name, version, sha256, files, bytes, deleted, host, data) "
            f"SELECT %s, coalesce(max(version), 0) + 1, %s, %s, %s, %s, %s, %s FROM {self.TABLE} WHERE name = %s "
            "RETURNING version",
            (name, sha, files, size, data is None, socket.gethostname(), data, name)).fetchone()[0]
        self.remote.commit()
        return version


def base(conn: sqlite3.Connection, name: str, table: str = "skill_sync") -> tuple[int, str] | None:
    """The version this computer last pushed or pulled, and its hash: what tells edits made here
    from edits made elsewhere."""
    row = conn.execute(f"SELECT version, sha256 FROM {table} WHERE name = ?", (name,)).fetchone()
    return (row[0], row[1]) if row else None


def set_base(conn: sqlite3.Connection, name: str, version: int, sha: str, table: str = "skill_sync") -> None:
    conn.execute(f"INSERT OR REPLACE INTO {table} (name, version, sha256, synced_at) VALUES (?, ?, ?, ?)",
                 (name, version, sha, _now()))
    conn.commit()


def drop_base(conn: sqlite3.Connection, name: str, table: str = "skill_sync") -> None:
    conn.execute(f"DELETE FROM {table} WHERE name = ?", (name,))
    conn.commit()


def state(local_sha: str | None, synced: tuple[int, str] | None, head: dict | None) -> str:
    if head is None:
        return "local only" if local_sha else "gone"
    if head["deleted"]:
        return "deleted in cloud" if local_sha else "deleted"
    if local_sha is None:
        return "cloud only"
    if local_sha == head["sha256"]:
        return "same"
    if synced is None:
        return "differs"
    here = local_sha != synced[1]
    there = head["version"] > synced[0]
    if here and there:
        return "conflict"
    if there:
        return "cloud newer"
    return "changed here" if here else "differs"


def _local(root: Path, name: str) -> tuple[Files, str | None]:
    folder = root / name
    if not (folder / "SKILL.md").is_file():
        return {}, None
    files, _ = read_tree(folder)
    return files, tree_hash(files)


def _when(value) -> str:
    return str(value)[:16].replace("T", " ")


def _cloud_label(head: dict) -> str:
    return f"v{head['version']} · {head['host']} · {_when(head['created_at'])}"


def backup(name: str, folder: Path) -> Path:
    """The whole folder as it was (links and caches included), before a pull or rm replaces it."""
    target = backup_dir() / f"{name}-{datetime.now().strftime('%Y%m%d-%H%M%S-%f')}.tar.xz"
    target.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(target, "w:xz") as tar:
        tar.add(folder, arcname=name)
    return target


def write_tree(folder: Path, files: Files | None) -> None:
    """Replace the folder with `files` (None removes it), built aside first so a failure midway
    leaves the old skill in place."""
    incoming = folder.with_name(f".{folder.name}.incoming")
    if incoming.exists():
        shutil.rmtree(incoming)
    if files is not None:
        for rel, (data, exe) in files.items():
            path = incoming / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            if exe:
                path.chmod(path.stat().st_mode | 0o111)
    if folder.exists():
        shutil.rmtree(folder)
    if files is not None:
        folder.parent.mkdir(parents=True, exist_ok=True)
        incoming.rename(folder)


def status(conn, cloud, root: Path, say=print) -> int:
    heads = cloud.heads()
    here = set(local_skills(root))
    names = sorted(here | {n for n, h in heads.items() if not h["deleted"] or n in here})
    if not names:
        say(f"no skills in {root} or in the cloud")
        return 0
    say(f"skills in {root} and in the cloud (this computer: {socket.gethostname()})")
    for name in names:
        _, sha = _local(root, name)
        head = heads.get(name)
        st = state(sha, base(conn, name), head)
        cloud_part = _cloud_label(head) if head else "—"
        hint = HINTS.get(st, "")
        say(f"  {name:<28} {st:<17} {cloud_part:<42} {hint}".rstrip())
    return 0


def push(conn, cloud, root: Path, names: list[str], force: bool = False, allow_secrets: bool = False,
         say=print) -> int:
    heads = cloud.heads()
    code = 0
    for name in names:
        folder = root / check_name(name)
        if not (folder / "SKILL.md").is_file():
            say(f"{name}: no skill here ({folder}/SKILL.md is missing)")
            code = 1
            continue
        files, skipped = read_tree(folder)
        for rel in skipped:
            say(f"{name}: left out {rel} (a link)")
        sha = tree_hash(files)
        head = heads.get(name)
        st = state(sha, base(conn, name), head)
        if st == "same":
            set_base(conn, name, head["version"], sha)
            say(f"{name}: already in the cloud (v{head['version']})")
            continue
        if st in ("conflict", "cloud newer", "differs") and not force:
            say(f"{name}: {st}, the cloud has {_cloud_label(head)}. See `claude-brain skills diff {name}`, "
                f"then pull it, or push --force to make this copy the newest version")
            code = 1
            continue
        size = sum(len(data) for data, _ in files.values())
        if size > MAX_BYTES:
            say(f"{name}: {size / 1e6:.1f} MB is too big for a skill (limit {MAX_BYTES / 1e6:.0f} MB)")
            code = 1
            continue
        leaks = secrets_in(files)
        if leaks and not allow_secrets:
            say(f"{name}: what looks like a secret is in {', '.join(leaks)}. Read it from an environment "
                f"variable instead, or push --allow-secrets if it is not one")
            code = 1
            continue
        version = cloud.add(name, sha, len(files), size, pack(files))
        set_base(conn, name, version, sha)
        say(f"{name}: pushed v{version} ({len(files)} file(s), {size / 1000:.1f} kB)")
    return code


def pull(conn, cloud, root: Path, names: list[str], yes: bool = False, force: bool = False,
         version: int | None = None, say=print) -> int:
    heads = cloud.heads()
    code = 0
    for name in names:
        head = heads.get(check_name(name))
        if head is None:
            say(f"{name}: not in the cloud")
            code = 1
            continue
        target = head if version is None else next(
            (r for r in cloud.history(name) if r["version"] == version), None)
        if target is None:
            say(f"{name}: the cloud has no v{version} (see `claude-brain skills log {name}`)")
            code = 1
            continue
        folder = root / name
        if folder.is_symlink():
            say(f"{name}: {folder} is a link; update the skill where it points instead")
            code = 1
            continue
        here, sha = _local(root, name)
        if sha is None and folder.exists() and any(folder.iterdir()):
            say(f"{name}: {folder} exists but holds no SKILL.md; move it away first")
            code = 1
            continue
        if target["deleted"]:
            new = None
            if sha is None:
                drop_base(conn, name)
                say(f"{name}: deleted in the cloud, and not here either")
                continue
        else:
            if sha == target["sha256"]:
                set_base(conn, name, target["version"], sha)
                say(f"{name}: up to date (v{target['version']})")
                continue
            new = unpack(cloud.data(name, target["version"]))
            if tree_hash(new) != target["sha256"]:
                say(f"{name}: the cloud copy of v{target['version']} doesn't match its hash; not written")
                code = 1
                continue
        synced = base(conn, name)
        if sha is not None and (synced is None or sha != synced[1]) and not force:
            say(f"{name}: changed here since its last push or pull. Push it first, or pull --force "
                f"to replace it (a backup is kept)")
            code = 1
            continue
        say(f"{name}: {'delete' if new is None else 'write'} {_cloud_label(target)}")
        for line in diff_lines(here, new or {}):
            say(line)
        if not yes:
            say(f"  dry run: nothing written. Add --yes to {'remove' if new is None else 'write'} {folder}")
            continue
        if folder.exists():
            say(f"  backup of the old folder: {backup(name, folder)}")
        write_tree(folder, new)
        if new is None:
            drop_base(conn, name)
            say("  removed")
        else:
            set_base(conn, name, target["version"], target["sha256"])
            say("  written: sessions started from now on see it")
            if version is not None and version != head["version"]:
                say(f"  the cloud's newest is still v{head['version']}: push --force {name} to make "
                    f"this one the newest everywhere")
    return code


def diff(conn, cloud, root: Path, name: str, version: int | None = None, say=print) -> int:
    rows = cloud.history(check_name(name))
    target = rows[0] if rows and version is None else next((r for r in rows if r["version"] == version), None)
    if target is None:
        say(f"{name}: {'not in the cloud' if not rows else f'the cloud has no v{version}'}")
        return 1
    here, _ = _local(root, name)
    new = {} if target["deleted"] else unpack(cloud.data(name, target["version"]))
    lines = diff_lines(here, new)
    say(f"{name}: this computer vs the cloud's {_cloud_label(target)}{' (deleted)' if target['deleted'] else ''}")
    for line in lines or ["  identical"]:
        say(line)
    return 0


def log(cloud, name: str, say=print) -> int:
    rows = cloud.history(check_name(name))
    if not rows:
        say(f"{name}: not in the cloud")
        return 1
    for r in rows:
        what = "deleted" if r["deleted"] else f"{r['files']} file(s), {r['bytes'] / 1000:.1f} kB, {r['sha256'][:8]}"
        say(f"  v{r['version']:<4} {_when(r['created_at'])}  {r['host']:<20} {what}")
    return 0


def remove(conn, cloud, root: Path, name: str, yes: bool = False, say=print) -> int:
    head = cloud.heads().get(check_name(name))
    folder = root / name
    in_cloud = head is not None and not head["deleted"]
    here = (folder / "SKILL.md").is_file()
    if not in_cloud and not here:
        say(f"{name}: no such skill here or in the cloud")
        return 1
    if in_cloud:
        say(f"{name}: mark deleted in the cloud (its versions stay in `skills log`); the other computers "
            f"remove it on their next `skills pull`")
    if here:
        say(f"{name}: {'leave the link ' + str(folder) + ' alone' if folder.is_symlink() else 'remove ' + str(folder) + ' (a backup is kept)'}")
    if not yes:
        say("  dry run: nothing changed. Add --yes to do it")
        return 0
    if in_cloud:
        say(f"  cloud: v{cloud.add(name, '', 0, 0, None)} marks it deleted")
    if here and not folder.is_symlink():
        say(f"  backup: {backup(name, folder)}")
        write_tree(folder, None)
    drop_base(conn, name)
    return 0


def local_summary(conn: sqlite3.Connection, root: Path | None = None) -> tuple[int, int]:
    """(skills here, how many changed since this computer last pushed or pulled them): no cloud needed."""
    root = root or skills_root()
    names = local_skills(root)
    changed = sum(1 for n in names if (b := base(conn, n)) is None or b[1] != _local(root, n)[1])
    return len(names), changed


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="claude-brain skills",
        description="share your own skills (~/.claude/skills) between computers through Neon")
    sub = parser.add_subparsers(dest="action")
    sub.add_parser("status", help="every skill here and in the cloud, and what to do with it (default)")
    p = sub.add_parser("push", help="upload a new version of skills from this computer")
    p.add_argument("names", nargs="*")
    p.add_argument("--all", action="store_true", help="every skill new or changed here")
    p.add_argument("--force", action="store_true", help="even if the cloud has a version this computer never saw")
    p.add_argument("--allow-secrets", action="store_true", help="push even if a file looks like it holds a secret")
    p = sub.add_parser("pull", help="write the cloud's version here (a dry run without --yes)")
    p.add_argument("names", nargs="*")
    p.add_argument("--all", action="store_true", help="every skill new, newer or deleted in the cloud")
    p.add_argument("--yes", action="store_true", help="write it (the replaced folder is backed up first)")
    p.add_argument("--force", action="store_true", help="even over changes made here and not pushed")
    p.add_argument("--version", type=int, help="an older version (rollback)")
    p = sub.add_parser("diff", help="this computer's copy against the cloud's")
    p.add_argument("name")
    p.add_argument("--version", type=int)
    p = sub.add_parser("log", help="the versions the cloud keeps")
    p.add_argument("name")
    p = sub.add_parser("rm", help="delete a skill everywhere (a dry run without --yes)")
    p.add_argument("name")
    p.add_argument("--yes", action="store_true")
    return parser


def _pick(conn, cloud, root: Path, args, wanted: set[str]) -> list[str]:
    if args.names:
        return args.names
    if not args.all:
        raise ValueError(f"name the skill(s) to {args.action}, or pass --all")
    heads = cloud.heads()
    pool = set(local_skills(root)) | set(heads)
    return sorted(n for n in pool if state(_local(root, n)[1], base(conn, n), heads.get(n)) in wanted)


def say_left_out(names: list[str], command: str, say) -> None:
    for name in names:
        say(f"{name}: differs from the cloud copy, left out. See `claude-brain {command} diff {name}`, then "
            f"`claude-brain {command} pull {name} --force --yes` to replace it (a backup is kept)")


def run(conn, cloud, root: Path, args, say=print) -> int:
    action = args.action or "status"
    if action == "status":
        return status(conn, cloud, root, say)
    if action == "push":
        names = _pick(conn, cloud, root, args, {"local only", "changed here"})
        if not names:
            say("nothing new or changed to push")
        return push(conn, cloud, root, names, args.force, args.allow_secrets, say)
    if action == "pull":
        wanted = {"cloud only", "cloud newer", "deleted in cloud"}
        names = _pick(conn, cloud, root, args, wanted | UNDECIDED if args.force else wanted)
        left = [] if args.names or args.force else _pick(conn, cloud, root, args, UNDECIDED)
        if not names and not left:
            say("nothing new in the cloud")
        code = pull(conn, cloud, root, names, args.yes, args.force, args.version, say)
        say_left_out(left, "skills", say)
        return 1 if left else code
    if action == "diff":
        return diff(conn, cloud, root, args.name, args.version, say)
    if action == "log":
        return log(cloud, args.name, say)
    return remove(conn, cloud, root, args.name, args.yes, say)


def with_cloud(what: str, work) -> None:
    """Connect to Neon (schema up to date), run work(local_conn, remote) and exit with its code.
    Shared by `skills` and `config`, which both move files only through the cloud."""
    url = neon_url()
    if not url:
        sys.exit(f"{what} travel through the cloud mirror, which is off: run `claude-brain cloud connect` "
                 "and `claude-brain cloud setup` first")
    try:
        import psycopg
    except ImportError:
        sys.exit(f"{what} need uv to fetch the Postgres driver: https://docs.astral.sh/uv/")
    try:
        remote = connect_awake(url)
    except psycopg.OperationalError:
        sys.exit("cloud unreachable: nothing changed (Neon may still be waking up; try again)")
    with remote:
        ensure_schema(remote)
        local = connect()
        try:
            code = work(local, remote)
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            code = 2
        finally:
            local.close()
    if code:
        sys.exit(code)


def main(argv=None) -> None:
    utf8_output()
    args = build_parser().parse_args(argv)
    with_cloud("skills", lambda local, remote: run(local, Cloud(remote), skills_root(), args))


if __name__ == "__main__":
    main()
