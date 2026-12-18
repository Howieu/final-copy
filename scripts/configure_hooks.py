#!/usr/bin/env python3
"""Opt in to per-session reminders for Codex or Claude Code on POSIX."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import secrets
import shlex
import stat
import sys
import tempfile

EVENTS = ("UserPromptSubmit", "SessionStart")
DEFAULT_RUNTIME = Path(__file__).resolve().parents[1] / "skills" / "final-copy"


def config_file(host: str) -> Path:
    if host == "codex":
        return Path(os.getenv("CODEX_HOME") or Path.home() / ".codex") / "hooks.json"
    return Path(os.getenv("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "settings.json"


def unique(items):
    obj = dict(items)
    if len(obj) != len(items):
        raise ValueError("duplicate JSON keys")
    return obj


def managed_scope(handler: dict, host: str) -> str | None:
    if handler.get("type") != "command":
        return None
    value = handler.get("command")
    if not isinstance(value, str) or "--final-copy-session" not in value:
        return None
    args = shlex.split(value)
    if (len(args) == 6 and args[1:3] == ["-I", "-B"]
            and Path(args[3]).name == "session_hook.py" and args[4] == "--final-copy-session"
            and re.fullmatch(host + "-[a-f0-9]{32}", args[5])):
        return args[5]
    return None


def make_group(event: str, runtime: Path, scope: str) -> dict:
    script = runtime / "scripts" / "session_hook.py"
    cmd = shlex.join([sys.executable, "-I", "-B", str(script), "--final-copy-session", scope])
    group = {"hooks": [{"type": "command", "command": cmd, "timeout": 5}]}
    if event == "SessionStart":
        group["matcher"] = "^(compact|resume|clear)$"
    return group


def read_config(path: Path) -> tuple[bytes | None, int]:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None, 0o600
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("expected a regular, unlinked settings file")
    return path.read_bytes(), stat.S_IMODE(info.st_mode)


def save(path: Path, data: dict, before: bytes | None, mode: int) -> None:
    encoded = (json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        name = Path(tmp.name)
        try:
            tmp.write(encoded)
            tmp.flush()
            os.fsync(tmp.fileno())
            os.fchmod(tmp.fileno(), mode)
            if read_config(path) != (before, mode):
                raise ValueError("settings changed during update")
            os.replace(name, path)
        finally:
            name.unlink(missing_ok=True)


def configure(action: str, host: str, runtime: Path) -> str:
    path = config_file(host)
    if not path.is_absolute() or not runtime.is_absolute():
        raise ValueError("use absolute paths")
    before, mode = read_config(path)
    data = json.loads(before if before is not None else b"{}", object_pairs_hook=unique)
    if not isinstance(data, dict) or not isinstance(data.get("hooks", {}), dict):
        raise ValueError("invalid settings structure")
    groups = data.setdefault("hooks", {})
    found = {}
    for event in EVENTS:
        if not isinstance(groups.get(event, []), list):
            raise ValueError("invalid event list")
        for group in groups.get(event, []):
            if not isinstance(group, dict) or not isinstance(group.get("hooks"), list):
                raise ValueError("invalid hook group")
            for handler in group["hooks"]:
                if not isinstance(handler, dict):
                    raise ValueError("invalid handler")
                scope = managed_scope(handler, host)
                if scope:
                    if event in found or len(group["hooks"]) != 1:
                        raise ValueError("ambiguous hook configuration")
                    found[event] = (scope, group)
    scopes = {item[0] for item in found.values()}
    if len(scopes) > 1:
        raise ValueError("inconsistent session hook scopes")
    scope = next(iter(scopes), host + "-" + secrets.token_hex(16))
    desired = {event: make_group(event, runtime, scope) for event in EVENTS}
    available = (runtime / "scripts" / "session_hook.py").is_file()
    disabled = data.get("disableAllHooks") is True
    if action == "status":
        if not found:
            return "absent"
        if disabled:
            return "disabled"
        return "configured" if available and all(
            event in found and found[event][1] == desired[event] for event in EVENTS
        ) else "needs-update"
    if action == "install" and (disabled or not available):
        raise ValueError("hooks disabled or runtime missing")
    if action == "remove" and not found:
        return "absent"
    for event in EVENTS:
        if event in found:
            old = found[event][1]
            if action == "remove":
                groups[event].remove(old)
                if not groups[event]:
                    del groups[event]
            else:
                groups[event][groups[event].index(old)] = desired[event]
        elif action == "install":
            groups.setdefault(event, []).append(desired[event])
    if not groups:
        data.pop("hooks")
    if before is None or json.loads(before) != data:
        save(path, data, before, mode)
    return "configured" if action == "install" else "removed"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("install", "remove", "status"))
    parser.add_argument("--host", required=True, choices=("codex", "claude"))
    parser.add_argument("--runtime", type=Path, default=DEFAULT_RUNTIME)
    args = parser.parse_args()
    if os.name != "posix":
        parser.error("automatic hook configuration currently requires macOS or Linux")
    try:
        result = configure(args.action, args.host, args.runtime.expanduser())
    except (OSError, ValueError, RecursionError) as exc:
        print(f"Hook setup failed ({type(exc).__name__}). Check settings JSON, permissions and paths.", file=sys.stderr)
        return 1
    print(f"{args.host}: {result}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
