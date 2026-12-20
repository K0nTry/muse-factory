# Trust: read this before Quick start

Muse Factory is a rulebook plus small local checking scripts, for supervised
local use as a prototype, not a production product (`README.md`).
Muse Factory's scripts run no AI models themselves; your own agent apps do
the work, and the scripts check what they hand back (`README.md`).

## What Muse Factory reads

- `scripts/setup.py` checks that the core files listed in it exist in
  this folder, checks the Python version and that `git` is on PATH,
  and checks this folder is a git clone (`scripts/setup.py`).
- Unless you pass `--core`, `scripts/setup.py` also looks for optional
  skill files under your home folder and compares two of them by
  SHA-256 hash (`scripts/setup.py`).
- `python scripts/setup.py` runs the test files in `tests/` by
  importing them (`scripts/setup.py`).
- `scripts/init_project.py` `check-project` reads the starter docs in
  the target project's `docs/` folder and the `runs/*/PLAN.md` and
  ticket files under the target (`scripts/init_project.py`).
- `scripts/ticket_lint.py` reads the PLAN and ticket files you pass it
  (`scripts/ticket_lint.py`).
- `scripts/return_check.py` reads the ticket and Return files you pass
  it and the return template (`scripts/return_check.py`); with
  `--repo` it also runs a local `git diff --name-only` between the
  base and head named in the Return (`scripts/return_check.py`).
- `scripts/board.py` reads `PLAN.md`, `BOARD.md`, `STATE.md` and
  `GOAL-REQUEST.md` inside the job folder you pass it
  (`scripts/board.py`).
- `scripts/heartbeat.py` reads only whether the STATE file you pass it
  exists and its last-modified time (`scripts/heartbeat.py`).
- `scripts/secret_scan.py` reads tracked text files (from
  `git ls-files`, or paths you pass it) and prints only
  `file:line: TYPE`, never the matched value (`scripts/secret_scan.py`).
- `scripts/usage_picture.py` reads the local Claude usage cache
  (`~/.claude.json`) and the local Codex session files
  (`~/.codex/sessions/`) and prints percentages only — no account ids,
  tokens or session content (`scripts/usage_picture.py`).
- `scripts/supervision_watch.py` reads the local OpenCode session database
  read-only (sqlite opened in `mode=ro`) and prints only per-session state
  transitions; it never writes to that database (`scripts/supervision_watch.py`).
- `scripts/gate.py` runs the Gate command you pass it, in a shell, in
  the folder you choose (`scripts/gate.py`). That command is yours:
  Muse Factory does not limit what it can do, so only pass commands you
  trust (`scripts/gate.py`).

## What Muse Factory writes

- `scripts/setup.py` creates the local adapter config from
  `adapter/config.example.yaml` only if it does not already exist; it
  never overwrites an existing one (`scripts/setup.py`). That local
  config file is git-ignored and stays on your machine (`.gitignore`).
- `scripts/init_project.py` `init-project` creates the starter docs in
  the target's `docs/` folder from `templates/project/`, and never
  overwrites an existing file (`scripts/init_project.py`).
- `scripts/init_project.py` `init-job` creates `runs/<job>/` with
  `PLAN.md`, `STATE.md`, `BOARD.md` and the `tickets/`, `returns/`,
  `evidence/` and `rejected/` folders, and never overwrites an
  existing file (`scripts/init_project.py`).
- `scripts/board.py` writes `BOARD.md` in the job folder for its
  board commands (`scripts/board.py`), and `confirm-goal` writes the
  goal-confirmed hash, time and `Goal confirmed by: muse` lines into
  `STATE.md` (`scripts/board.py`).
- `scripts/gate.py` `--red-green` creates detached temporary git
  worktrees (base and head), copies the changed test files from head
  into the base worktree, runs your Gate command in each, then removes
  the worktrees and the temporary folder (`scripts/gate.py`).
- `scripts/supervision_watch.py` with `--state-file PATH` writes its small
  JSON state file at PATH (each session's last reported state) so it emits
  only changes; it writes no other file (`scripts/supervision_watch.py`).
- `scripts/ticket_lint.py`, `scripts/return_check.py`,
  `scripts/heartbeat.py` and `scripts/secret_scan.py` only print to
  the terminal; they write no files (`scripts/ticket_lint.py`,
  `scripts/return_check.py`, `scripts/heartbeat.py`,
  `scripts/secret_scan.py`).

## What Muse Factory never does

- Builders never push, merge, rebase, reset, or touch the default
  branch (`AGENTS.md`, `core/flow.md`).
- No secrets in tracked files: no passwords, tokens, cookies, keys or
  personal paths (`AGENTS.md`). `scripts/secret_scan.py` catches
  common secret patterns, but a clean scan is not proof that no secret
  is present (`scripts/secret_scan.py`).
- Personal models, accounts and connections stay in your local adapter
  config, never in the core (`AGENTS.md`).
- Job records stay local: each job writes under `runs/<job>/`, those
  files never enter the target project's history (`AGENTS.md`), and
  `runs/` is git-ignored (`.gitignore`).
- Muse confirms the goal from the owner's own words; no other agent
  self-confirms, and unconfirmed or drifted goals refuse dispatch
  (`AGENTS.md`).
- No script in `scripts/` imports a networking library or opens a
  network connection itself (`scripts/gate.py`,
  `scripts/secret_scan.py`, `scripts/setup.py`): the local `git` and
  shell commands they run are local, and any command you pass to
  `scripts/gate.py` is your own responsibility (`scripts/gate.py`).

## Licence

No open-source licence is granted yet; the licence decision is pending.
Third-party skills and GSD Core are referenced but not distributed with this
repository.
