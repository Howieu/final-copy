# Final Copy

[中文](README.md) · [Download the skill](https://github.com/Howieu/final-copy/releases/latest/download/final-copy-skill.zip) · [Watch the 57-second film with English subtitles](https://howieu.github.io/final-copy/)

**After ten rounds of edits, does your assistant still know which sentence belongs in the staff handbook?**

Final Copy is an editing skill for Codex, Claude Code and compatible assistants. It keeps the latest decision for each audience, checks claims against the evidence, and returns the requested format. The instructions and examples are primarily in Chinese. The skill follows the language of the task.

[![Demo with two exhibition notices](docs/preview.gif)](https://howieu.github.io/final-copy/)

## What changes?

A gallery team considered inviting a band. The idea went no further. Asked to write a notice about extended hours, the unassisted model added “There will be no performance that evening.” With Final Copy, it gave the closing and last-entry times.

Change one fact. The gallery had already advertised the band and now has to cancel. Both versions included the cancellation. These examples are translated from [the full Chinese comparison](docs/comparisons.md).

## Install

Use your assistant's skill manager with [skills/final-copy](skills/final-copy), or try [SKILL.md](skills/final-copy/SKILL.md) as instructions. The optional installer runs on macOS and Linux with Python 3.10+ and Git. Keep the host flags you need.

```sh
git clone https://github.com/Howieu/final-copy.git
cd final-copy
python3 -I -B scripts/install.py --check
python3 -I -B scripts/install.py --host codex --host claude
```

The installer verifies the runtime manifest, stores snapshots under `~/.local/share/final-copy/`, and switches a shared `current` link. It refuses to replace a skill managed elsewhere. Keep one installation source per host.

Start a message with `$final-copy` in Codex or `/final-copy` in Claude Code.

```text
$final-copy The workshop starts at 10. Bring a towel. We considered
a giveaway, but nobody announced one. Write a two-line door sign.
```

## Optional session reminders

Review [the hook](skills/final-copy/scripts/session_hook.py) and [setup script](scripts/configure_hooks.py) first. Run the command for your host. For a shared skill manager, replace the runtime path with the absolute path of the managed skill folder.

```sh
python3 -I -B scripts/configure_hooks.py install --host codex --runtime "$HOME/.local/share/final-copy/current"
python3 -I -B scripts/configure_hooks.py install --host claude --runtime "$HOME/.local/share/final-copy/current"
```

Review both commands in Codex with [`/hooks`](https://learn.chatgpt.com/docs/hooks). Run `python3 -I -B scripts/check_codex.py` to see what the local Codex CLI detects. If a hook is marked `modified` or `untrusted`, review its exact definition before enabling it. For Claude Code, reopen your session and check [hook settings](https://code.claude.com/docs/en/hooks). Launching the skill explicitly at the start of a message opts in that conversation. Use `--off` to stop reminders or `--once` for one turn without changing the switch.

The hook checks each submitted prompt locally. It stores an empty marker named with a hash of the session ID. It sends no network requests and stores no prompt text. If the session ID stays the same, the rule is sent again after resume or compaction. Missing source material still needs to be supplied. Other hosts can use the skill without these hooks.

To remove the hooks, run `python3 -I -B scripts/configure_hooks.py remove --host codex` or substitute `claude`. Use your original skill manager to remove the skill. For the script installer, remove only verified host links to the shared `current` pointer. See [installation details in Chinese](docs/setup.md).

## Evidence

- [Ten paired prompts](docs/comparisons.md) with [all responses](evals/examples.jsonl). The skill condition adds the full text of the skill to a fresh prompt.
- [Two 14-turn threads](docs/compaction.md) with real context compaction after turn nine. Both threads kept the final facts. The harness passed the hook's reminder to the model each turn in the enabled thread. This did not test native hook authorization.
- [Reproduction guide](docs/testing.md). The synthetic tasks were used during development. Each condition has a single recorded run per task. No blind evaluation or win rate is claimed.

```sh
python3 -I -B -m unittest discover -s tests
python3 -I -B evals/evidence.py
python3 -I -B evals/replay.py --turns 128
```

[MIT](LICENSE) · Howieu
