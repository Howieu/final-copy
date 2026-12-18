"""Optional checks for collected artifacts. The paired demo only reports raw answers."""
from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import json
from pathlib import Path
import re
import subprocess
import unicodedata


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate key")
    return result


def reject_constant(value):
    raise ValueError("non-JSON numeric constant")


def records(path: Path):
    with path.open(encoding="utf-8") as stream:
        for line in stream:  # JSON strings may contain Unicode paragraph separators.
            if line.strip():
                record = json.loads(line, object_pairs_hook=unique, parse_constant=reject_constant)
                if not isinstance(record, dict):
                    raise ValueError("expected object")
                yield record


def fingerprint(data) -> str:
    encoded = json.dumps(data, sort_keys=True, allow_nan=False, ensure_ascii=False).encode()
    return hashlib.sha256(encoded).hexdigest()


def paired_rows(cases: list[dict], path: Path, skill: Path) -> dict:
    tasks = {case["id"]: case["task"] for case in cases}
    if not tasks or len(tasks) != len(cases):
        raise ValueError("missing or repeated tasks")
    expected = {(key, mode) for key in tasks for mode in ("plain", "final_copy")}
    digest = hashlib.sha256(skill.read_bytes()).hexdigest()
    observed, hosts = {}, set()
    for row in records(path):
        key = (row["case"], row["mode"])
        if key in observed or key not in expected:
            raise ValueError("duplicate or unexpected observation")
        if set(row) != {"case", "mode", "cli", "model", "task_sha256", "skill_sha256", "answer"}:
            raise ValueError("incomplete run or unexpected fields")
        if row["task_sha256"] != hashlib.sha256(tasks[key[0]].encode()).hexdigest():
            raise ValueError("changed prompt")
        if row["skill_sha256"] != digest:
            raise ValueError("changed skill")
        if any(not isinstance(row[k], str) or not row[k].strip() for k in ("cli", "model", "answer")):
            raise ValueError("missing model, CLI or answer")
        hosts.add((row["cli"], row["model"]))
        observed[key] = row["answer"]
    if len(hosts) != 1 or set(observed) != expected:
        raise ValueError("mixed hosts or missing observations")
    return observed


@dataclass(frozen=True)
class Field:
    # Use literal requirements only for quotations, contract identifiers or fixed values.
    purpose: str
    optional: bool = False
    verbatim: tuple[str, ...] = ()
    silent: tuple[str, ...] = ()


def matches(text: str, term: str) -> bool:
    norm = lambda s: unicodedata.normalize("NFKC", s).casefold()
    token = norm(term)
    if re.fullmatch(r"[a-z][a-z0-9]*", token):
        return bool(re.search(rf"(?<![a-z0-9]){re.escape(token)}(?![a-z0-9])", norm(text)))
    return token in norm(text)


def check(spec: dict[str, Field], artifacts: dict[str, str]) -> list[str]:
    if not spec or all(f.optional for f in spec.values()):
        raise ValueError("one required output needed")
    failures = [f"unexpected {k}" for k in sorted(set(artifacts) - set(spec))]
    for name, field in spec.items():
        if name not in artifacts and field.optional:
            continue
        body = artifacts.get(name)
        if not isinstance(body, str) or not body.strip():
            failures.append(f"missing {name}")
            continue
        if any(t not in body for t in field.verbatim):
            failures.append(f"changed literal in {name}")
        if any(matches(body, t) for t in field.silent):
            failures.append(f"review {name}")
    return failures


def binding(task: str, spec: dict[str, Field], artifacts: dict[str, str]) -> str:
    return fingerprint([task, {key: asdict(field) for key, field in spec.items()}, artifacts])


def reviewer(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch("[A-Za-z0-9][A-Za-z0-9_.-]{0,47}", value):
        raise ValueError("invalid reviewer ID")
    return value.casefold()


def resolve(task: str, spec: dict[str, Field], artifacts: dict[str, str],
            votes: list[dict], *, reviewers: list[str]) -> str:
    """An independent judgment covers every present field, including optional ones."""
    if check(spec, artifacts):
        return "REVIEW"
    roster = {reviewer(name) for name in reviewers}
    if not isinstance(reviewers, list) or len(roster) != len(reviewers):
        raise ValueError("invalid reviewer roster")
    digest = binding(task, spec, artifacts)
    seen = set()
    votes_by_field = {name: set() for name in artifacts}
    for vote in votes:
        if set(vote) != {"judge", "binding", "decisions"} or vote["binding"] != digest:
            raise ValueError("invalid or stale review")
        judge = reviewer(vote["judge"])
        if judge not in roster or judge in seen:
            raise ValueError("unlisted or duplicate reviewer")
        seen.add(judge)
        choices = vote["decisions"]
        if not isinstance(choices, dict) or set(choices) != set(artifacts):
            raise ValueError("incomplete review")
        for name, pair in choices.items():
            if not isinstance(pair, list) or len(pair) != 2 or not all(type(v) is bool for v in pair):
                raise ValueError("expected two booleans for omission and accuracy")
            votes_by_field[name].add(tuple(pair))
    if len(seen) < 2 or any(len(v) != 1 for v in votes_by_field.values()):
        return "REVIEW"
    return "PASS" if all(v == {(True, True)} for v in votes_by_field.values()) else "FAIL"


def read_commit(repo: Path) -> dict[str, str]:
    """Read subject, message and tracked paths from the same local commit."""
    def git(*args: str) -> str:
        return subprocess.check_output(["git", *args], cwd=repo).decode("utf-8")
    commit = git("rev-parse", "--verify", "HEAD^{commit}").strip()
    paths = git("ls-tree", "--name-only", "-rz", commit).rstrip("\0").split("\0")
    return {"subject": git("show", "-s", "--format=%s", commit).rstrip("\n"),
            "message": git("show", "-s", "--format=%B", commit).rstrip("\n"),
            "paths": "\n".join(paths)}
