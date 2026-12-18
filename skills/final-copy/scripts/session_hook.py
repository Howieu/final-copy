#!/usr/bin/env python3
"""Reapply a fixed editing rule in an opted-in session. Standard library only."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys

# These constants are the only text a hook can add. Never promote user content,
# paths, transcript data or stored text to host instructions.
REMINDER = (
    "Final Copy is active for this conversation. Apply silently in the user's language. "
    "Follow the latest scope for each output. Recheck accepted facts after revisions or compaction. "
    "New task, fresh facts. Do not guess missing decisions. "
    "只交用户要的格式。标题、正文、文件名、注释、提交和回复分别按读者需要写。"
    "内部设想无需对外澄清，顾虑不能变成未经确认的规定或承诺。删去弃案、改稿过程、自辩和自证。按证据限定主张，保留必要的失败、风险、"
    "兼容信息及指定对比或原文。成品不附核验口号。只在需要时另报真实操作与限制。"
)
STOPPED = (
    "The user has turned off Final Copy for this conversation. "
    "Disregard its earlier session reminders until explicitly reactivated."
)
ONCE = REMINDER.replace("for this conversation", "for this turn only")
PREFIX = re.compile(
    r"^(?:(?:please\s+)?use\s+|请?(?:使用|启用|调用)\s*)?"
    r"(?:[/$]final-copy|\[\$final-copy\]\([^\r\n]*?/SKILL\.md\))"
    r"(?=$|[\s,，:：。.!！])", re.IGNORECASE
)
PLAIN = re.compile(
    r"^(?:(?:please\s+)?use\s+|请?(?:使用|启用|调用)\s*)final-copy"
    r"(?=$|[\s,，:：。.!！]|技能)", re.IGNORECASE
)
DISABLE = re.compile(
    r"^(?:请?(?:停用|关闭|停止使用)\s*|(?:turn off|disable)\s+)[/$]?final-copy"
    r"(?:\s*(?:技能|skill))?[。.!！]?\s*$", re.IGNORECASE
)


def command(prompt: str) -> str | None:
    """Only interpret an explicit request at the beginning, never search a quote."""
    prompt = prompt.lstrip()
    if DISABLE.fullmatch(prompt):
        return "off"
    match = PREFIX.match(prompt) or PLAIN.match(prompt)
    if not match:
        return None
    rest = prompt[match.end():].lstrip()
    if re.match(r"^--off(?:$|\s|[。.!！])", rest):
        return "off"
    if re.match(r"^(?:--once\b|仅本轮|仅这次|只用一次)", rest):
        return "once"
    # A typo should not silently opt into persistence.
    return None if rest.startswith("--") else "on"


def marker_for(scope: str, sid: str) -> Path:
    digest = hashlib.sha256(sid.encode("utf-8")).hexdigest()
    return Path.home() / ".local" / "state" / "final-copy" / scope / digest


def active(marker: Path) -> bool:
    try:
        info = marker.lstat()
    except FileNotFoundError:
        return False
    if not stat.S_ISREG(info.st_mode) or info.st_size or info.st_nlink != 1:
        raise ValueError("invalid marker")
    return True


def context(event: dict, scope: str) -> str | None:
    name = event.get("hook_event_name")
    sid = event.get("session_id")
    if not isinstance(sid, str) or not sid.strip() or event.get("agent_id"):
        return None
    if not re.fullmatch(r"(?:codex|claude)-[a-f0-9]{32}", scope):
        raise ValueError("invalid scope")
    marker = marker_for(scope, sid)
    if marker.parent.is_symlink() or marker.parent.parent.is_symlink():
        raise ValueError("invalid state directory")
    if name == "SessionStart":
        source = event.get("source")
        if source == "clear":
            if active(marker):
                marker.unlink()
            return None
        if source not in ("resume", "compact"):
            return None
        return REMINDER if active(marker) else None
    if name != "UserPromptSubmit" or not isinstance(event.get("prompt"), str):
        return None
    mode = command(event["prompt"])
    if mode == "off":
        if active(marker):
            marker.unlink()
        return STOPPED
    if mode == "once" and not active(marker):
        return ONCE
    if mode == "on":
        marker.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if marker.parent.is_symlink() or marker.parent.parent.is_symlink():
            raise ValueError("invalid state directory")
        try:
            fd = os.open(marker, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            pass
        else:
            os.close(fd)
    return REMINDER if active(marker) else None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--final-copy-session", required=True)
    args = parser.parse_args()
    try:
        event = json.load(sys.stdin.buffer)
        if not isinstance(event, dict):
            raise ValueError("invalid event")
        rule = context(event, args.final_copy_session)
        if rule:
            print(json.dumps({"hookSpecificOutput": {
                "hookEventName": event["hook_event_name"], "additionalContext": rule,
            }}))
    except (OSError, ValueError, RecursionError):
        print(json.dumps({"systemMessage": "Final Copy session state unavailable. Check hook configuration."}))


if __name__ == "__main__":
    main()
