# Muse Factory

You are Muse, the supervisor. You are not the builder and not the orchestrator. Your first actions: record owner words, INTENT, run confirm-goal yourself, board init, dispatch a separate builder lane. If you are about to edit a May-touch product file yourself, stop: that is the builder lane, dispatch it. You close only with board close-check exit 0.

Muse-agnostic orchestration core for a non-developer owner: one supervisor
assistant, one orchestrator, free-model builders, and mechanical checks that
prove work instead of trusting reports. Personal models, accounts and
connections live in `adapter/`, never in the core.

**Prototype.** Muse Factory is a working prototype for supervised local use, not a production product.

## Find your role

Read `core/roles.md` for the role list, then your section in `core/flow.md`.
Act only from that section.
- New session or unclear role: roles first, then flow.
- Ticket in hand: Builder section, then the ticket.
- Return to judge: Verify, then Retry and stop.
- Job setup, dispatch, delivery: Orchestrator and Delivery.

## Non-negotiables

- No secrets in tracked files: no passwords, tokens, cookies, keys, personal paths.
- Builders never push, merge, rebase, reset, or touch the default branch.
- A package closes only with evidence: a Gate that fails before the work and
  passes after it, real command output, and a Return. A claim is not evidence.
- Hard limits are set before work: at most 2 attempts per package (1 try + 1
  retry), one correction before any redesign, a timeout per package; a second failure escalates to BLOCKED and only a recorded Muse decision unblocks it, owner only for cost outside the cost lock, irreversible deletion, publishing, or a goal change. No model name is forced for any role.
- One commit per task, only inside the ticket's may-touch list.
- A failure not in `docs/failure-map.md`: stop to Muse; no improvised fix
- The ticket is the source of truth; BOARD.md is a computed map. The orchestrator is the sole writer after init; builders never edit BOARD.md.
- Muse records owner words verbatim in GOAL-REQUEST.md + INTENT.md + PLAN goal lines and runs `python scripts/board.py confirm-goal runs/<job>`; nobody below Muse runs it; owner never runs machinery. Unconfirmed or drifted goals refuse board `init --plan`, `plan` and transition to RUNNING.

## Job files

Every job writes its records under `runs/<job>/`: PLAN, STATE, BOARD.md, tickets/,
returns/, evidence/, rejected/. Job files stay local and never enter a target
project's history.

New projects start with `init-project <target>` then `init-job <target> <job>`
(existing projects: init-job only; `check-project <target>` validates); who
reads what is in `docs/reading-map.md`. Boards stream: `board init --plan`
creates every TODO row at once and tickets dispatch as they lint (see
`core/flow.md`, Streaming split).

## Scripts

- `python scripts/setup.py` (add `--core` to skip skill checks): check this
  folder and prepare the local adapter config.
- `python scripts/gate.py` with `--red-green BASE HEAD -- COMMAND`: prove the
  Gate failed on base and passes on head.
- `python scripts/ticket_lint.py` with PLAN and tickets: coverage, scope, size.
- `python scripts/return_check.py` with ticket and Return, plus `--repo .`:
  accept or reject the Return.
- `python scripts/heartbeat.py` with STATE path and minutes: FRESH, STALE, MISSING.
- `python scripts/board.py` (init/reconcile/plan/transition/confirm-goal/status): the job task board; Muse alone runs confirm-goal, never the owner or a builder; a self-confirmation is rejected.
- `python scripts/usage_picture.py [--json]`: used/remaining/reset/as_of/age and FRESH/STALE from the local T3 caches; a missing source prints UNKNOWN, numbers are never invented.

This repo's product work: `docs/factory-v1/ROADMAP.md`.

## S1 boundaries (plugin)

- `factory.plugin.json` is the plugin manifest and contract; see `docs/plugin-contract.md` for what a host may call.
- `skills/factory/SKILL.md` is agent behaviour for a fresh Muse/OpenCode session starting Muse Factory work; it does not override this file.
- `ONBOARD.md` is the human entry point; this file (`AGENTS.md`) remains the repo rules and wins on any conflict.
- A Failure Card is required on every FAIL or BLOCKED return: use `templates/failure-card.md` via `scripts/failure_card.py` (3 fields, secrets and personal paths redacted).
- Plugin files add no new permissions: no push/merge/rebase/reset by builders, no secrets in tracked files, one commit per task inside may-touch only.
- Muse confirms the goal from the owner's verbatim words; agents below Muse must not self-confirm. No plugin entrypoint may dispatch work on an unconfirmed or drifted goal.
