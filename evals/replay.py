"""Replay synthetic host events with fresh hook processes, no model or host edits."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

SCRIPT = Path(__file__).resolve().parents[1] / "skills/final-copy/scripts/session_hook.py"


def replay(home: Path, host: str, turns: int) -> dict:
    command = [sys.executable, "-I", "-B", str(SCRIPT), "--final-copy-session", host + "-" + "0"*32]
    env = {**os.environ, "HOME": str(home), "USERPROFILE": str(home)}

    def invoke(sid, *, prompt=None, source=None):
        event = "SessionStart" if source else "UserPromptSubmit"
        body = {"hook_event_name": event, "session_id": sid}
        if source:
            body["source"] = source
        else:
            body["prompt"] = prompt
        result = subprocess.run(command, input=json.dumps(body), capture_output=True,
                                text=True, check=True, env=env, timeout=5)
        if not result.stdout:
            return ""
        response = json.loads(result.stdout)["hookSpecificOutput"]
        if response["hookEventName"] != event:
            raise ValueError("wrong event")
        return response["additionalContext"]

    def require(condition, label):
        if not condition:
            raise RuntimeError(label)

    trigger = ("$" if host == "codex" else "/") + "final-copy"
    require(not invoke("A", prompt="普通问题"), "premature")
    reminder = invoke("A", prompt=trigger + " 编辑示例")
    require("Final Copy is active" in reminder and "编辑示例" not in reminder, "activation")
    compact = resumes = 0
    for turn in range(1, turns + 1):
        if turn % 16 == 0:
            require(invoke("A", source="compact") == reminder, "compact")
            compact += 1
        if turn % 32 == 0:
            require(invoke("A", source="resume") == reminder, "resume")
            require(not invoke("B", prompt="也定稿"), "cross-session reminder")
            resumes += 1
        require(invoke("A", prompt="继续") == reminder, f"turn {turn}")
    files = [file for file in home.rglob("*") if file.is_file()]
    require(len(files) == 1 and files[0].stat().st_size == 0, "unexpected storage")
    require("turned off" in invoke("A", prompt=trigger + " --off"), "off")
    require(not invoke("A", prompt="继续") and not invoke("A", source="compact"), "still active")
    return {"format": host, "follow_ups": turns, "compactions": compact, "resumes": resumes,
            "after_off": "quiet", "state_bytes": 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--turns", type=int, default=128)
    args = parser.parse_args()
    if not 1 <= args.turns <= 4096:
        parser.error("choose 1–4096 turns")
    for host in ("codex", "claude"):
        with tempfile.TemporaryDirectory() as home:
            print(json.dumps(replay(Path(home), host, args.turns)), flush=True)


if __name__ == "__main__":
    main()
