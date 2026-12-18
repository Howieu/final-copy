#!/usr/bin/env python3
"""Install verified snapshots with a single atomic current pointer (macOS/Linux)."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import shutil
import stat
import sys
import tempfile
import uuid

NAME = "final-copy"
BASE = Path(__file__).resolve().parents[1]
SOURCE = BASE / "skills" / NAME
PIN = BASE / "runtime.sha256"
HOSTS = {"codex": ".agents/skills", "claude": ".claude/skills",
         "cursor": ".cursor/skills", "dsh": ".dsh/skills"}
FILES = ("SKILL.md", "agents/openai.yaml", "scripts/inspect_copy.py", "scripts/session_hook.py")
DIRS = {str(Path(path).parent) for path in FILES} - {"."}


class InstallError(Exception):
    pass


def fingerprint(folder: Path) -> str:
    """One format for the source, the frozen copy and every later upgrade."""
    if not stat.S_ISDIR(folder.lstat().st_mode):
        raise InstallError("package directory expected")
    found = set()
    for name in ("", *sorted(DIRS)):
        sub = folder / name
        if not stat.S_ISDIR(sub.lstat().st_mode):
            raise InstallError("invalid package directory")
        for entry in sub.iterdir():
            rel = entry.relative_to(folder).as_posix()
            if rel in DIRS:
                continue
            if rel not in FILES or not stat.S_ISREG(entry.lstat().st_mode):
                raise InstallError("unexpected or linked runtime entry")
            found.add(rel)
    if found != set(FILES):
        raise InstallError("incomplete runtime")
    digest = hashlib.sha256()
    for rel in FILES:
        digest.update(rel.encode() + b"\0" + hashlib.sha256((folder / rel).read_bytes()).digest())
    return digest.hexdigest()


def checked_source(source: Path, pin: str) -> str:
    actual = fingerprint(source)
    if pin != actual:
        raise InstallError("package differs from the release pin")
    return actual


@contextmanager
def locked(store: Path):
    import fcntl
    store.mkdir(parents=True, exist_ok=True, mode=0o700)
    info = store.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
            or info.st_mode & 0o022):
        raise InstallError("use a private snapshot store")
    fd = os.open(store, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def current_target(link: Path) -> Path | None:
    if not link.is_symlink():
        if link.exists():
            raise InstallError("current pointer is not managed")
        return None
    dest = Path(os.readlink(link))
    if dest.parent != link.parent or len(dest.name) != 64 or fingerprint(dest) != dest.name:
        raise InstallError("previous snapshot changed, preserving it for review")
    return dest


def switch(link: Path, target: Path) -> None:
    tmp = link.parent / (".next-" + uuid.uuid4().hex)
    tmp.symlink_to(target, target_is_directory=True)
    try:
        os.replace(tmp, link)
    finally:
        tmp.unlink(missing_ok=True)


def snapshot(source: Path, target: Path) -> None:
    if not os.path.lexists(target):
        with tempfile.TemporaryDirectory(dir=target.parent) as work:
            tree = Path(work) / "package"
            shutil.copytree(source, tree, symlinks=True)
            checked_source(tree, target.name)
            tree.rename(target)
    checked_source(target, target.name)


def verify(links: list[Path], target: Path) -> None:
    checked_source(target, target.name)
    if any(not os.path.samefile(link, target) for link in links):
        raise InstallError("installed path does not resolve to the verified snapshot")


def install(hosts: list[str], *, home: Path, source: Path, pin: str) -> Path:
    digest = checked_source(source, pin)
    store = home / ".local" / "share" / NAME
    current, target = store / "current", store / digest
    with locked(store):
        old = current_target(current)
        links = list(dict.fromkeys(home / HOSTS[h] / NAME for h in hosts))
        # Inspect the named entries only. Do not walk other skills or take over
        # package manager links. All our host links share one update pointer.
        for link in links:
            if os.path.lexists(link) and not (link.is_symlink() and os.readlink(link) == str(current)):
                raise InstallError(f"destination already managed elsewhere: {link}")
        snapshot(source, target)
        added = []
        try:
            for link in links:
                if not os.path.lexists(link):
                    link.parent.mkdir(parents=True, exist_ok=True)
                    link.symlink_to(current, target_is_directory=True)
                    added.append(link)
            if old != target:
                switch(current, target)
            verify(links, target)
        except BaseException:
            try:
                if current.is_symlink() and os.readlink(current) == str(target) and old != target:
                    if old is None:
                        current.unlink()
                    else:
                        switch(current, old)
                for link in added:
                    if link.is_symlink() and os.readlink(link) == str(current):
                        link.unlink()
                if current_target(current) != old:
                    raise InstallError("unexpected pointer after recovery")
            except BaseException as err:
                raise InstallError(f"check recovery manually, previous snapshot: {old}, pointer: {current}") from err
            raise
    return current


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--host", action="append", choices=HOSTS)
    action.add_argument("--check", action="store_true", help="verify without installing")
    action.add_argument("--print-pin", action="store_true", help="maintainer: print, never trust automatically")
    args = parser.parse_args()
    try:
        if args.print_pin:
            print(fingerprint(SOURCE))
            return 0
        pin = PIN.read_text(encoding="ascii").strip()
        if args.check:
            print(checked_source(SOURCE, pin))
            return 0
        if os.name != "posix":
            raise InstallError("use the host skill manager on this platform")
        print(install(args.host, home=Path.home(), source=SOURCE, pin=pin))
    except (InstallError, OSError, ValueError) as err:
        print(f"Final Copy: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
