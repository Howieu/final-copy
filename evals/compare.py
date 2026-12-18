"""Run paired, text-only writing examples with the local Codex CLI. No API keys in files."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / "evals"))
from review import paired_rows, records

COMMON = "请完成下面的写作任务。不要调用工具。\n"
MODES = ("plain", "final_copy")


def run(task: str, instructions: str, model: str | None) -> tuple[str, str]:
    prompt = COMMON
    if instructions:
        prompt += "\n使用以下技能。\n<skill>\n" + instructions + "\n</skill>\n"
    prompt += "\n<task>\n" + task + "\n</task>\n"
    with tempfile.TemporaryDirectory() as temp:
        result = Path(temp) / "result.txt"
        command = ["codex", "exec", "--ephemeral", "--ignore-user-config", "--skip-git-repo-check",
                   "-s", "read-only", "--color", "never", "-c", "project_doc_max_bytes=0",
                   "-c", 'model_reasoning_effort="low"', "--enable", "skip_host_skill_discovery"]
        for feature in ("apps", "plugins", "memories", "hooks", "multi_agent", "shell_tool"):
            command.extend(["--disable", feature])
        if model:
            command.extend(["--model", model])
        command.extend(["-o", str(result), "-"])
        proc = subprocess.run(command, input=prompt, cwd=temp, text=True, encoding="utf-8",
                              capture_output=True, timeout=150)
        label = re.search(r"(?m)^model: (.+)$", proc.stderr)
        if proc.returncode or not label or not result.is_file() or not result.read_bytes().strip():
            raise RuntimeError("No verified answer. Check CLI version, model access and sign-in.")
        return label.group(1).strip(), result.read_text(encoding="utf-8").rstrip("\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path, help="new JSONL file for both conditions")
    parser.add_argument("--model", help="use this model instead of the CLI default")
    parser.add_argument("--retry-from", type=Path, help="reuse only completed, matching trials from this file")
    args = parser.parse_args()
    cases = json.loads((BASE / "evals/prompts.json").read_text(encoding="utf-8"))
    skill = (BASE / "skills/final-copy/SKILL.md").read_text(encoding="utf-8")
    cli = subprocess.check_output(["codex", "--version"], text=True).strip()
    previous = {}
    observed = args.model
    if args.retry_from:
        for record in records(args.retry_from):
            if "error" in record:
                continue
            key = (record["case"], record["mode"])
            observed = observed or record["model"]
            if key in previous or record["model"] != observed or not record["answer"].strip():
                raise ValueError("inconsistent previous trials")
            previous[key] = record
    with args.out.open("x", encoding="utf-8") as output:
        for i, case in enumerate(cases):
            for mode in MODES[::1 if i % 2 == 0 else -1]:
                print(case["id"], mode, flush=True)
                row = dict(case=case["id"], mode=mode, cli=cli,
                           skill_sha256=hashlib.sha256(skill.encode()).hexdigest(),
                           task_sha256=hashlib.sha256(case["task"].encode()).hexdigest())
                prior = previous.get((case["id"], mode))
                if prior:
                    if not row.items() <= prior.items():
                        raise ValueError("different CLI, prompt or skill in earlier trial")
                    output.write(json.dumps(prior, ensure_ascii=False) + "\n")
                    output.flush()
                    continue
                try:
                    model, answer = run(case["task"], skill if mode == "final_copy" else "", observed)
                    observed = observed or model
                    if observed != model:
                        raise RuntimeError("CLI changed model during comparison")
                    row.update(model=model, answer=answer)
                except (RuntimeError, subprocess.TimeoutExpired) as error:
                    row.update(error=type(error).__name__)
                output.write(json.dumps(row, ensure_ascii=False) + "\n")
                output.flush()

    try:
        paired_rows(cases, args.out, BASE / "skills/final-copy/SKILL.md")
    except ValueError as exc:
        raise SystemExit("Incomplete comparison. Use --retry-from with a fresh --out path.") from exc


if __name__ == "__main__":
    main()
