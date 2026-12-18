"""Ask the local Codex CLI about Final Copy. No model requests or trust changes."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shlex
import signal
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from configure_hooks import EVENTS, managed_scope
from install import InstallError, PIN, checked_source


def inventory() -> tuple[dict, dict]:
    """Read host metadata through two list calls. Never print the inventory."""
    proc = subprocess.Popen(["codex", "app-server", "--disable", "apps", "--disable", "plugins"],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, encoding="utf-8")

    def request(method, params, key=None):
        payload = dict(jsonrpc="2.0", method=method, params=params)
        if key is not None:
            payload["id"] = key
        proc.stdin.write(json.dumps(payload) + "\n")
        proc.stdin.flush()
        if key is None:
            return
        for line in proc.stdout:
            message = json.loads(line)
            if message.get("id") == key and "method" not in message:
                if "error" in message:
                    raise ValueError("host request unavailable")
                return message["result"]
        raise ValueError("host closed")

    def timeout(*args):
        raise TimeoutError("host did not respond")

    previous = signal.signal(signal.SIGALRM, timeout)
    signal.alarm(30)
    try:
        request("initialize", dict(clientInfo=dict(name="final_copy_check", version="1"),
                                   capabilities=dict(experimentalApi=True)), 1)
        request("initialized", {})
        folders = [str(Path.cwd())]
        skills = request("skills/list", dict(cwds=folders, forceReload=True), 2)["data"]
        hooks = request("hooks/list", dict(cwds=folders), 3)["data"]
        if len(skills) != 1 or len(hooks) != 1 or hooks[0].get("errors"):
            raise ValueError("incomplete inventory")
        return skills[0], hooks[0]
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)
        if proc.poll() is None:
            proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        proc.stdin.close()
        proc.stdout.close()


def inspect(skills: dict, hooks: dict) -> dict[str, str]:
    candidates = [row for row in skills["skills"] if row["name"] == "final-copy"]
    installed = None
    if len(candidates) != 1:
        status = "multiple" if candidates else "missing"
    elif candidates[0]["enabled"] is not True:
        status = "disabled"
    else:
        entry = Path(candidates[0]["path"])
        installed = entry.resolve().parent
        try:
            checked_source(installed, PIN.read_text(encoding="ascii").strip())
            status = "enabled" if entry.name == "SKILL.md" else "check-path"
        except (OSError, InstallError):
            status = "different-runtime"
    result = {"skill": status}
    scopes = set()
    for event in EVENTS:
        key = event[0].lower() + event[1:]
        rows = []
        for row in hooks["hooks"]:
            if row["eventName"] != key or row.get("handlerType") != "command":
                continue
            scope = managed_scope({"type": "command", "command": row["command"]}, "codex")
            if scope:
                rows.append(row)
                scopes.add(scope)
        if len(rows) != 1:
            result[event] = "multiple" if rows else "missing"
            continue
        row = rows[0]
        args = shlex.split(row["command"])
        if row["enabled"] is not True:
            result[event] = "disabled"
        elif not Path(args[0]).is_file() or not os.access(args[0], os.X_OK):
            result[event] = "missing-python"
        elif (not installed or not Path(args[3]).is_file()
              or Path(args[3]).resolve() != installed / "scripts/session_hook.py"):
            result[event] = "different-runtime"
        elif event == "SessionStart" and row.get("matcher") != "^(compact|resume|clear)$":
            result[event] = "check-matcher"
        elif row.get("async"):
            result[event] = "check-mode"
        else:
            trust = row.get("trustStatus")
            result[event] = trust if trust in ("untrusted", "modified", "trusted", "managed") else "unknown"
    if len(scopes) > 1:
        result["sessions"] = "inconsistent"
    return result


def main() -> int:
    if os.name != "posix":
        print("Use /hooks in the Codex CLI to check the commands.")
        return 2
    try:
        result = inspect(*inventory())
    except (OSError, UnicodeError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        print("Could not verify Codex CLI status. Check the installation and inspect /hooks.")
        return 2
    for key, status in result.items():
        print(f"{key}: {status}")
    if all(status in ("enabled", "trusted", "managed") for status in result.values()):
        print("Codex CLI reports the skill and hooks ready. Use $final-copy in a new message.")
        return 0
    if any(state in ("untrusted", "modified") for state in result.values()):
        print("Review the exact UserPromptSubmit and SessionStart commands in /hooks.")
    print("Check setup and run this command again. No trust settings have been changed.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
