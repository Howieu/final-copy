"""Compare two ephemeral Codex threads across a real compaction (macOS/Linux).

The harness simulates the hook transport. It does not enable or trust host hooks.
Use synthetic tasks only. This optional script makes model requests.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile

BASE = Path(__file__).resolve().parents[1]
RUNTIME = BASE / "skills/final-copy"
SCENARIO = BASE / "evals/conversation.json"
sys.path.insert(0, str(BASE / "scripts"))
from install import checked_source


def reminder(home, prompt):
    event = dict(session_id="demo", hook_event_name="UserPromptSubmit", prompt=prompt)
    proc = subprocess.run(
        [sys.executable, "-I", "-B", str(RUNTIME / "scripts/session_hook.py"),
         "--final-copy-session", "codex-" + "0" * 32],
        input=json.dumps(event), text=True, capture_output=True, check=True, timeout=5,
        env={**os.environ, "HOME": str(home)})
    return json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]


def expired(*args):
    raise TimeoutError("host event timed out")


class Client:
    def __init__(self, cwd, model):
        args = ["codex", "app-server", "--enable", "skip_host_skill_discovery",
                "-c", "project_doc_max_bytes=0", "-c", 'model_reasoning_effort="low"']
        for feature in ("hooks", "memories", "apps", "plugins", "multi_agent", "shell_tool"):
            args.extend(["--disable", feature])
        self.proc = subprocess.Popen(args, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, encoding="utf-8")
        self.request = 0
        try:
            self.call("initialize", {"clientInfo": {"name": "copy_demo", "version": "1.0.0"},
                                     "capabilities": {"experimentalApi": True}})
            self.send(dict(method="initialized", params={}))
            response = self.call("thread/start", dict(
                ephemeral=True, approvalPolicy="never", sandbox="read-only", model=model,
                cwd=str(cwd), developerInstructions="仅按要求写作。禁止调用任何工具。"))
            if response["model"] != model:
                raise RuntimeError("model mismatch")
            self.thread = response["thread"]["id"]
        except BaseException:
            self.close()
            raise

    def close(self):
        signal.alarm(0)
        self.proc.stdin.close()
        self.proc.terminate()
        try:
            self.proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
        self.proc.stdout.close()

    def send(self, body):
        self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", **body}) + "\n")
        self.proc.stdin.flush()

    def messages(self):
        for line in self.proc.stdout:
            message = json.loads(line)
            if "method" in message and "id" in message:
                raise RuntimeError("unexpected server request")
            yield message
        raise RuntimeError("app server stopped")

    def call(self, method, params):
        self.request += 1
        signal.alarm(180)
        self.send(dict(id=self.request, method=method, params=params))
        for message in self.messages():
            if message.get("id") == self.request:
                if "error" in message:
                    raise RuntimeError("request failed: " + method)
                return message["result"]

    def step(self, prompt=None):
        if prompt is None:
            self.call("thread/compact/start", dict(threadId=self.thread))
        else:
            self.call("turn/start", dict(threadId=self.thread, effort="low",
                                        input=[dict(type="text", text=prompt)]))
        answers, compacted = [], False
        for msg in self.messages():
            method, data = msg.get("method"), msg.get("params", {})
            if data.get("threadId") != self.thread:
                continue
            if method == "item/completed":
                item = data["item"]
                if item["type"] == "agentMessage":
                    answers.append(item["text"])
                elif item["type"] == "contextCompaction":
                    compacted = True
                elif item["type"] not in ("userMessage", "reasoning"):
                    raise RuntimeError("unexpected item: " + item["type"])
            if method == "thread/compacted":
                compacted = True
            if method == "turn/completed":
                signal.alarm(0)
                if data["turn"]["status"] != "completed":
                    raise RuntimeError("incomplete turn")
                if prompt is None:
                    if not compacted:
                        raise RuntimeError("no compaction event")
                    return
                if not answers or compacted:
                    raise RuntimeError("missing text or unscheduled compaction")
                return "\n".join(answers)


def trial(mode, model, output):
    setup = json.loads(SCENARIO.read_text(encoding="utf-8"))
    instructions = (RUNTIME / "SKILL.md").read_text(encoding="utf-8")
    meta = dict(mode=mode, model=model, cli=subprocess.check_output(["codex", "--version"], text=True).strip(),
                scenario_sha256=hashlib.sha256(SCENARIO.read_bytes()).hexdigest(),
                runtime=checked_source(RUNTIME, (BASE / "runtime.sha256").read_text().strip()))
    with tempfile.TemporaryDirectory() as tmp, output.open("x", encoding="utf-8") as stream:
        client = Client(Path(tmp).resolve(), model)
        try:
            for i, task in enumerate(setup["turns"], 1):
                print(mode, i, flush=True)
                prompt = task
                if mode == "final_copy":
                    rule = reminder(tmp, ("$final-copy " if i == 1 else "") + task)
                    if i == 1:
                        rule = instructions + "\n" + rule
                    prompt = "<writing_rules>\n" + rule + "\n</writing_rules>\n\n" + task
                answer = client.step(prompt)
                compact = i == setup["compact_after"]
                if compact:
                    client.step()
                    print(mode, "compaction confirmed", flush=True)
                stream.write(json.dumps(dict(**meta, turn=i, compacted_after=compact, answer=answer),
                                        ensure_ascii=False) + "\n")
                stream.flush()
        finally:
            client.close()


if __name__ == "__main__":
    signal.signal(signal.SIGALRM, expired)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("plain", "final_copy"), required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--out", type=Path, required=True)
    options = parser.parse_args()
    trial(options.mode, options.model, options.out)
