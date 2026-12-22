---
name: factory
description: "Use when starting Muse Factory work in a fresh Muse or OpenCode session: route by role, follow the ticket, and prove done with gates and returns."
---

# Muse Factory

Load this in a fresh Muse or OpenCode session when starting Muse Factory work.

## Flow

1. Read `docs/access.md` first, then `docs/muse.md`, then `core/roles.md`, then only your section in `core/flow.md`.
2. The ticket is the source of truth. `BOARD.md` is a computed map.
3. Build only inside the ticket's may-touch list; one commit per task.
4. Prove the Gate red on the base and green on the head (`scripts/gate.py`).
5. Hand back a Return with real output; `scripts/return_check.py` must accept it.
6. On FAIL or BLOCKED, attach a Failure Card (`scripts/failure_card.py`).

## Predispatch usage check

Before dispatching any builder/agent, run `python scripts/usage_picture.py` (real local sources: T3 caches `~/.t3/caches/claudeAgent.json` and `~/.t3/caches/codex.json` `usageLimits.windows`; Claude fallback `~/.claude.json` cachedUsageUtilization `fetchedAtMs`; Codex fallback latest session `rate_limits`). It prints per-window used/remaining, reset, as_of, age and FRESH/STALE (15-minute freshness on checkedAt/fetchedAtMs), or UNKNOWN; `--json` emits the same structured.

- At **≥90%** of either window for a paid provider/model: do **not** start a big paid job. Route to a free model, or ask the owner.
- A small necessary paid call may proceed, with a warning stated to the owner first.
- UNKNOWN means unreadable: say so honestly; do not invent percentages. Fall back to hit-in-thread (limit error in session) + rotate to another free model within attempts.
- T3 caches expose usage (`checkedAt` + `usageLimits.windows[].usedPercent/resetsAt`); `opencode stats` is aggregate-only (no remaining quota, no per-model percent).
- Run `python scripts/usage_picture.py --guard` before dispatch: prints `ALLOW|BLOCK|UNKNOWN <provider> <window> <pct>% resets <iso>`; BLOCK only on a FRESH window ≥90%, STALE/reset-passed/missing is UNKNOWN; exit 0 allow / 3 block / 4 unknown.
- On exit 3 (BLOCK): do not dispatch to that provider; rotate to a free model or ask the owner.
- On exit 4 (UNKNOWN): source unreadable — say so, do not invent percentages; fall back to hit-in-thread + free rotation within attempts.

## Hard boundaries

- Builders never push, merge, rebase, reset, or touch the default branch.
- No secrets or personal paths in tracked files.
- At most 2 attempts per package (1 try + 1 retry); one correction before any redesign. Attempts exhausted go to Muse first (fix or re-route), never straight to the owner.
- Muse records owner words verbatim in GOAL-REQUEST.md + INTENT.md + PLAN goal lines and runs `python scripts/board.py confirm-goal runs/<job>`; nobody below Muse runs it; owner never runs machinery.
- Muse confirms the goal from the owner's verbatim words; agents below Muse must not self-confirm.

## Pointers

- Roles: `core/roles.md`
- Flow: `core/flow.md`
- Plugin contract: `docs/plugin-contract.md`
