# Muse Factory plugin contract

**Prototype.** Muse Factory is a working prototype for supervised local use, not a production product.

The manifest `factory.plugin.json` is the contract: it names the plugin, lists the ten entrypoints and the capabilities they provide, and states the boundaries the plugin never crosses. This file describes what a host (Muse, OpenCode, T3 Code) may call and what each script returns.

## What a host calls

A host runs a script with Python 3.9+ from this repository folder. Muse Factory makes no model calls and contains no network code; it runs small local checks and reads or writes the job files named on the command line. The host uses the manifest's `entrypoints` map to find the script for each command, invokes the CLI shape below, and shows the printed verdict to the owner in plain words.

| Command | Script | CLI | Exits |
|---|---|---|---|
| `board` | `scripts/board.py` | `python scripts/board.py {init,reconcile,plan,confirm-goal,status,transition,accept,approve,report} ...` (`confirm-goal --by NAME`; no `--attempt`; `--help` prints argparse usage) | 0 ok; 1 `init`/`plan` lint flags, failed `reconcile --close-check`, or invalid transition; 2 missing board/plan/tickets, goal gate refusal, tampered log line (with line number), unknown/removed option (e.g. `--attempt`), or usage; 3 supervision lost (`status`, `reconcile`) |
| `gate` | `scripts/gate.py` | `python scripts/gate.py --red-green BASE HEAD -- COMMAND...` | 0 only when `RED-GREEN: OK`; 1 otherwise; 2 missing `--red-green` refs or command (usage on stderr). No argparse: without `--red-green` it runs `' '.join(args)` as one shell command, prints the last 40 lines and `exit=<code>`, and exits with that command's code (timeout 60s -> 124) |
| `ticket_lint` | `scripts/ticket_lint.py` | `python scripts/ticket_lint.py [--allow PATHS] [--frozen PATHS] PLAN TICKETS...` | 0 `PASS`; 1 lint errors printed; 2 usage |
| `return_check` | `scripts/return_check.py` | `python scripts/return_check.py [--repo REPO] TICKET RETURN_FILE` | 0 `ACCEPT`; 1 `REJECT` (or `GIT:` error with `--repo`); 2 `HONEST_FAIL` |
| `heartbeat` | `scripts/heartbeat.py` | `python scripts/heartbeat.py STATE [MINUTES]` (default 30) | 0 `FRESH`; 1 `STALE`; 2 `MISSING`. No argparse; reads `STATE` mtime |
| `setup` | `scripts/setup.py` | `python scripts/setup.py [--core]` | 0 pass; 1 problems found. No argparse; `--core` skips the optional skill checks; runs every `tests/test_*.py` |
| `init_project` | `scripts/init_project.py` | `python scripts/init_project.py {init-project TARGET\|init-job TARGET JOB\|check-project TARGET}` | 0 ok; 1 `check-project` errors; 2 missing template or usage |
| `failure_card` | `scripts/failure_card.py` | `python scripts/failure_card.py --title T --failed F --now N --help H [--out FILE]` | 0 card printed (and written to `--out` when given); 2 missing, empty, or usage error |
| `usage_picture` | `scripts/usage_picture.py` | `python scripts/usage_picture.py [--guard] [--json]` | Reads the local T3 caches (`~/.t3/caches/claudeAgent.json`, `codex.json`, `checkedAt`; `~/.claude.json` `fetchedAtMs` fallback) and prints used/remaining/reset/as_of/age and FRESH/STALE per window; STALE when older than 15 minutes or the reset has passed; a missing source prints UNKNOWN and no number is invented. Default: 0 if at least one source read, else 2. `--json` prints the same picture as JSON. `--guard` keeps the predispatch `ALLOW`/`BLOCK`/`UNKNOWN` verdicts from the same fresh picture; 3 if any BLOCK, else 4 if any UNKNOWN, else 0 |
| `lifecycle` | `scripts/lifecycle.py` | `python scripts/lifecycle.py [--root DIR] {deps\|install\|update\|rollback\|uninstall}` (`--help` prints argparse usage) | `deps` prints the dependency disclosure, exit 0. `install`/`update` copy `adapter/config.yaml` to `.bak` when it exists, then exit with `setup.py`'s code (2 if `scripts/setup.py` is missing). `rollback` 0 when the backup was restored, 2 when none exists. `uninstall` 0; removes only `adapter/config.yaml` and its `.bak`; `--dry-run` prints targets and deletes nothing. 2 argparse usage error |

Notes that match the scripts:

- `board.py`: state, attempts, goal and plan hashes are computed from the append-only events log (`events.jsonl`); BOARD.md is a generated view and `reconcile` flags a hand-edited board and rewrites it from the log (exits 0 unless `--close-check` fails, exit 1, or supervision is lost, exit 3). A tampered log line makes board commands exit 2 with the line number. `init --plan`, `plan` and `transition ... RUNNING` refuse an unconfirmed or drifted goal with `GOAL GATE:` on stderr and exit 2: a plan-only drift needs a fresh Muse confirm (owner not asked); a goal drift is refused and a goal change needs the owner's new words, recorded by Muse and re-confirmed. `confirm-goal` takes `--by <name>` (declared by) and records two hashes (goal = owner words + INTENT.md + PLAN goal lines; plan = whole PLAN); it is run by Muse from the owner's own words; no other agent self-confirms — a self-confirmation is rejected. A second failure escalates the package to BLOCKED; only a recorded Muse decision unblocks it, and close-check refuses while an escalation is open. `--attempt` is abolished (unknown option, argparse exit 2). `accept` auto-writes an evidence card when it accepts a Return; a reject, a BLOCKED or a STOPPED transition auto-writes a Failure Card; a retry of the same ticket with the same model after a failure is BLOCKed. `gate.py` has no `--help` parser: any argument it does not treat as `--red-green` is run as a shell command.
- `failure_card.py`: `--help` is a required field holding the help request text, not argparse's help flag. All four fields must be non-empty. The card is always printed to stdout; `--out FILE` additionally writes the same card to `FILE`. `-h` and bare `--help` are usage errors (exit 2).
- `return_check.py`: a missing file or unreadable input raises; an `HONEST_FAIL` still requires a well-formed Return.
- Exit-code convention across the plugin: 0 means the check passed or the command succeeded; 1 means the check ran and found a problem (or a wrapped command failed); 2 means usage, missing input, refusal, or a distinct negative state (`heartbeat` MISSING, `return_check` HONEST_FAIL); 3 means `board` supervision lost or a `usage_picture --guard` BLOCK; 4 is a `usage_picture --guard` UNKNOWN. `gate.py` non-`--red-green` mode propagates the wrapped command's own exit code and reports timeout as 124.
- Wake-up measurement (`docs/wakeup-protocol.md`) runs outside the plugin: no Muse Factory code runs during a trial; the deadline is measured in the owner's channel and the recorded CSV is judged by `scripts/proof_check.py wakeup`.

## What the plugin never does

- Never pushes, merges, rebases, resets, or touches the default branch; those are outside the plugin (see `AGENTS.md`).
- Never confirms a goal on another agent's behalf: `confirm-goal` is run by Muse from the owner's own words.
- Never writes secrets or personal paths into tracked files; `scripts/secret_scan.py` checks common patterns but is not proof that none exist.
- Never adds network calls or model calls inside scripts: the predispatch/board door opens a T3 thread on the owner's T3, while the scripts stay model-free.
- Never makes a claim count as evidence: a Gate must fail on the base and pass on the head, and `return_check.py` must accept the Return.

## Failure Card

Required on every FAIL or BLOCKED return. Format template: `templates/failure-card.md`. A card has exactly three labelled fields:

1. `## 1. What failed`
2. `## 2. What you do now`
3. `## 3. Copy this if you want help` — a fenced `text` block that repeats the redacted card, self-contained and safe to paste outside this machine.

`scripts/failure_card.py` prints this shape from `--title`, `--failed`, `--now` and `--help`. Redaction is best-effort pattern matching, not a guarantee:

- Case-insensitive `api_key`, `api-key`, `apikey`, `token`, `password`, `secret` and `authorization` assignments (`:` or `=`) have their value to the end of the line replaced with `[redacted]`.
- `-----BEGIN ... PRIVATE KEY-----` blocks through their `-----END ... PRIVATE KEY-----` line are replaced with `[redacted]`.
- Windows user paths `C:\Users\<name>\` are replaced with `~\` (the drive letter is matched case-insensitively for any drive letter).
