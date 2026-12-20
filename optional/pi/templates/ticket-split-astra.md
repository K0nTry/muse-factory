<!--
Optional Pi prompt layer — ticket-split prompt (Astra-style, default OFF).
Source: https://promptessor.com/blog/gpt-6-3-astra-prompting-guide
Given to Pi / Step 5 by the Orchestrator (core/flow.md, Ticket split).
-->
# Ticket-split prompt: locked PLAN -> Muse Factory tickets

Give this prompt to Pi / Step 5 with the locked PLAN attached so Pi splits it into one ticket per work package.

OBJECTIVE:
- Emit one ticket per work package in `runs/<job>/tickets/WP-000.md`, following the PLAN format in `templates/PLAN.md`.
- Ticket skeleton = `templates/ticket.md` copied word for word, including every dispatch field (`Harness`, `Lane`, `Model`, `Effort`, `Paid`, `Approval` with the `Paid: no` / `Approval: not-required` vs `Paid: yes` approval-required rule) and the trailing `Rules:` block verbatim.
- Copy `Goal`, `Milestone`, `Plan rev`, `Difficulty`, `Depends on`, `May touch` paths, `Context` (ARCH excerpt), `Reads`, `Tasks`, `Checks` (`C-01: ...`), `Gate`, and `Gate resource` verbatim from the PLAN. Invent nothing.

AUTHORIZED OPERATIONS:
- Read only the locked PLAN and repo specs (`templates/PLAN.md`, `templates/ticket.md`, `templates/return.md`, `core/flow.md`, `core/rules.md`).
- Write only under `runs/<job>/tickets/`. No code edits, no commits, no branch actions, no builder dispatch, and no post-init edits to `BOARD.md`.
- Right after writing tickets, run `python scripts/board.py init runs/<job>` to create TODO rows in `runs/<job>/BOARD.md` and report any `FLAG` lines.

CONSTRAINTS:
- At most 5 tasks per ticket (`1.` .. `5.`); every PLAN check covered with identical id and text; paths strictly inside PLAN `Allowed paths` and never in `Frozen`.
- Streaming split (`core/flow.md`): critical path and dependents first, lookahead one wave / N; interface-dependent tickets only after predecessor is `DONE`. Drifting `TODO` -> `STALE` (re-split, re-lint); never silently alter `RUNNING`/`VERIFY`; never rewrite `DONE`.
- Lint after writing with `scripts/ticket_lint.py`:
  `python scripts/ticket_lint.py <PLAN> runs/<job>/tickets/ --allow <allowed> --frozen <frozen>`
  Must print `PASS` (exit 0). On failure, retry once; a second failure stops to the supervisor. Never edit the PLAN silently (raise a Change Request).

OUTPUT:
1. Ticket files under `runs/<job>/tickets/WP-000.md`.
2. Split report mapping each WP to its ticket, `board.py init` FLAG lines, the real `scripts/ticket_lint.py` command/exit/output (anything unrun under `UNCHECKED`), and any PLAN ambiguity.
