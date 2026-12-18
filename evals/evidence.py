"""Validate the two public writing demonstrations without making model requests."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / "evals"))
sys.path.insert(0, str(BASE / "scripts"))
from review import paired_rows, records, unique
from install import checked_source

EVALS = BASE / "evals"
RUNTIME = BASE / "skills/final-copy"


def conversation_rows(scenario: Path, results: Path, runtime: str) -> dict:
    setup = json.loads(scenario.read_bytes(), object_pairs_hook=unique)
    size, cut = len(setup["turns"]), setup["compact_after"]
    if type(cut) is not int or not 0 < cut < size:
        raise ValueError("invalid compaction point")
    digest = hashlib.sha256(scenario.read_bytes()).hexdigest()
    outputs, seen = {}, set()
    fields = {"mode", "model", "cli", "scenario_sha256", "runtime", "turn", "compacted_after", "answer"}
    next_turn = {"plain": 1, "final_copy": 1}
    for record in records(results):
        if set(record) != fields or record["scenario_sha256"] != digest or record["runtime"] != runtime:
            raise ValueError("unexpected trial or metadata")
        mode, turn = record["mode"], record["turn"]
        if type(turn) is not int or next_turn.get(mode) != turn or turn > size:
            raise ValueError("bad turn or condition")
        if record["compacted_after"] is not (turn == cut):
            raise ValueError("incorrect compaction point")
        if any(not isinstance(record[k], str) or not record[k].strip() for k in ("cli", "model", "answer")):
            raise ValueError("missing model, CLI or answer")
        seen.add((record["model"], record["cli"]))
        next_turn[mode] += 1
        outputs[turn, mode] = record["answer"]
    if len(seen) != 1 or len(outputs) != 2*size:
        raise ValueError("missing observations or mixed hosts")
    return outputs


def validate():
    pin = checked_source(RUNTIME, (BASE / "runtime.sha256").read_text(encoding="ascii").strip())
    tasks = json.loads((EVALS / "prompts.json").read_bytes(), object_pairs_hook=unique)
    one = paired_rows(tasks, EVALS / "examples.jsonl", RUNTIME / "SKILL.md")
    multi = conversation_rows(EVALS / "conversation.json", EVALS / "conversation.jsonl", pin)
    return one, multi


if __name__ == "__main__":
    single, thread = validate()
    print(f"Verified {len(single)//2} prompt pairs and two {len(thread)//2}-turn records.")
