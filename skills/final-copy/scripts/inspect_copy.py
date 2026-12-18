#!/usr/bin/env python3
"""Review selected text files without printing their names, contents or search terms."""
from __future__ import annotations

import argparse
import codecs
from contextlib import ExitStack
import json
import os
from pathlib import Path
import re
import stat
import sys
import unicodedata as ud


class InputError(ValueError):
    pass


def normalize(value: str) -> str:
    return ud.normalize("NFKC", value).casefold()


def expressions(terms: str, literal: bool = False) -> list[re.Pattern]:
    words = [normalize(t.strip()) for t in terms.removeprefix("\ufeff").split("\n") if t.strip()]
    if not words or len(words) > 1024 or any(len(w) > 1024 or suspicious(w) for w in words):
        raise InputError("invalid_terms")
    rules = []
    for word in dict.fromkeys(words):
        pattern = re.escape(word)
        if not literal and re.fullmatch("[a-z][a-z0-9]*", word):
            pattern = rf"(?<![a-z0-9]){pattern}(?![a-z0-9])"
        rules.append(re.compile(pattern))
    return rules


def suspicious(text: str) -> bool:
    return any(ud.category(c) in {"Cf", "Cs"} or c in "\x00\u034f\u115f\u1160\u3164"
               or 0xE0000 <= ord(c) <= 0xE0FFF for c in text)


def read_file(path: Path, *, root: Path | None, limit: int) -> tuple[str, str]:
    if ".." in path.parts or (root is not None and ".." in root.parts):
        raise InputError("parent_component")
    if root is not None:
        root = root.absolute()
        try:
            relative = path.absolute().relative_to(root)
        except ValueError as exc:
            raise InputError("outside_root") from exc
        if not relative.parts:
            raise InputError("expected_file")
        name = relative.as_posix()
    else:
        name = path.name
    with ExitStack() as cleanup:
        if root is not None:
            # Anchor reads to the same directory descriptors used for validation.
            if os.open not in os.supports_dir_fd or not hasattr(os, "O_NOFOLLOW"):
                raise InputError("root_scan_unavailable")
            parent = None
            for part in (root, *relative.parts[:-1]):
                folder = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
                cleanup.callback(os.close, folder)
                parent = folder
            path = Path(relative.name)
        else:
            parent = None
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        flags |= getattr(os, "O_BINARY", 0)
        entry = os.stat(path, dir_fd=parent, follow_symlinks=False)
        if not stat.S_ISREG(entry.st_mode) or entry.st_size > limit:
            raise InputError("unsupported_file")
        fd = os.open(path, flags, dir_fd=parent)
        cleanup.callback(os.close, fd)
        opened = os.fstat(fd)
        if not os.path.samestat(opened, entry) or not stat.S_ISREG(opened.st_mode):
            raise InputError("changed_input")
        with os.fdopen(fd, "rb", closefd=False) as fp:
            raw = fp.read(limit + 1)
        end = os.fstat(fd)
        if (len(raw) > limit or len(raw) != opened.st_size
                or (end.st_size, end.st_mtime_ns) != (opened.st_size, opened.st_mtime_ns)):
            raise InputError("changed_input")
    if raw.startswith((codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE)):
        raise InputError("unsupported_encoding")
    codec = "utf-16" if raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)) else "utf-8-sig"
    return name, raw.decode(codec)


def inspect(files: list[Path], root: Path | None, rules: list[re.Pattern]) -> dict:
    hits, review = [], []
    for number, path in enumerate(files, start=1):
        name, body = read_file(path, root=root, limit=8 * 1024 * 1024)
        for field, value in (("path", name), ("text", body)):
            if suspicious(value):
                review.append([number, field])
            normalized = normalize(value)
            matched = sum(bool(rule.search(normalized)) for rule in rules)
            if matched:
                hits.append({"file": number, "field": field, "count": matched})
    return {"status": "MATCH" if hits else "REVIEW" if review else "CLEAR",
            "files": len(files), "matches": hits, "review": review}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--terms", type=Path, required=True)
    parser.add_argument("--root", type=Path, help="include names below this root (POSIX)")
    parser.add_argument("--literal", action="store_true", help="include partial English words")
    parser.add_argument("files", nargs="+", type=Path)
    args = parser.parse_args()
    try:
        _, terms = read_file(args.terms, root=None, limit=128 * 1024)
        result = inspect(args.files, args.root, expressions(terms, args.literal))
    except (OSError, UnicodeError, InputError) as exc:
        print(json.dumps({"status": "ERROR", "reason": str(exc) if isinstance(exc, InputError)
                          else "unreadable_input"}))
        return 2
    print(json.dumps(result))
    return int(result["status"] != "CLEAR")


if __name__ == "__main__":
    sys.exit(main())
