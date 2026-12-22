# Stations

Thirteen stations, each a tool with a fixed role, input, output, fence and evidence; model: your choice.

## S1 — Pi text/ticket lane

Role: Text in, text out; writes tickets, never a builder.
Input: Locked PLAN section.
Output: Ticket files under `runs/<job>/tickets/`.
Fence: `predispatch.py` lane rule (Pi only on non-builder lanes), text Rules block (`templates/ticket-text.md`), orchestrator check that HEAD and `git status` are unchanged after a text lane.
Evidence: predispatch ALLOW line and `ticket_lint` PASS.

## S2 — Intent card and Muse goal confirmation

Role: Muse records owner words verbatim, writes the intent card, runs confirm-goal.
Input: Owner words once.
Output: `GOAL-REQUEST.md`, `INTENT.md`, STATE confirmation lines.
Fence: `board.py` goal gate (hash unchanged), `Goal confirmed by: muse` record, predispatch 7-section intent check.
Evidence: STATE hash/at/by lines.

## S3 — Architect

Role: One plan-mode call for large jobs; writes ARCH and PLAN, never builds or verifies.
Input: Supervisor scope and target repo.
Output: Locked PLAN.
Fence: `core/flow.md` Architect section.
Evidence: PLAN in the job folder.

## S4 — Orchestrator

Role: One lane, fable-loop, named skill-load proof; runs the dispatch loop, verifies mechanically, never codes.
Input: LINTED tickets.
Output: Verified DONE packages, STATE and BOARD updates.
Fence: Predispatch cost-lock fence (no model name is forced for the orchestrator), readback, thread-read proof of fable-loop load.
Evidence: Readback file and `predispatch.log`.

## S5 — Builder

Role: Max effort; on a usage hit a fallback builder continues, one lane per provider pool unless the cost lock says more, fresh short handoff (text or 1–2 images).
Input: One ticket.
Output: Commits on its work branch and a Return.
Fence: the cost lock in the plan/assignment in `cost_policy.yaml`, `predispatch.py` file-conflict check on every dispatch, handoff rule in `docs/failure-map.md`.
Evidence: Return and gate output.

## S6 — GSD execution-only

Role: Builder loads GSD Core (mandatory execution-only) and names it in the Return; no load stops the lane and sends Muse a fix-or-re-route decision with evidence (Muse fixes or re-routes; the owner is brought in only via Muse for cost outside the cost lock, irreversible deletion, publishing, or a goal change).
Input: Ticket and local GSD install in the worktree.
Output: `gsd=core:<name>` in the Return.
Fence: Canonical Rules line, `return_check.py` GSD proof, flow/roles text.
Evidence: `evidence/gsd-load-WP-nn.txt`.

## S7 — Predispatch

Role: Returns ALLOW or stops before every dispatch; one log line per check. Parallel paid lanes only under the cost lock in the plan/assignment (default 1 without a lock); one lane per provider pool unless the lock says more; an uncommitted policy change BLOCKs; file-conflict check on every dispatch.
Input: Ticket fields.
Output: ALLOW/BLOCK verdict.
Fence: `scripts/predispatch.py` (log format fixed).
Evidence: `predispatch.log` line.

## S8 — Watcher

Role: Readback at launch, live EVENT classification, silent while healthy, messages Muse only on DONE, QUESTION, BLOCKED or usage.
Input: Lane thread events.
Output: MATCH/MISMATCH/UNKNOWN readback and classified events.
Fence: `scripts/supervision_watch.py` readback (harness, model, effort, role, permission) and the message policy in docs.
Evidence: `readback-WP-nn.txt` and watch log.

## S9 — Failure map and lesson route

Role: One permitted move per lived failure; anything else stops to Muse; every correction becomes a fence at the lowest correct layer.
Input: Lived failure.
Output: Failure-map row or ledger defect entry.
Fence: `docs/failure-map.md`, `AGENTS.md` non-negotiable, `docs/run-ledger.md` fence rule.
Evidence: `ledger.jsonl` defect with `fence_status`.

## S10 — Board streaming

Role: `board init --plan` creates every WP row TODO at once; tickets dispatch as they lint.
Input: Locked PLAN.
Output: `BOARD.md` rows.
Fence: `scripts/board.py` (goal gate refuses unconfirmed or drifted goals).
Evidence: `BOARD.md` Ticket LINTED states.

## S11 — Gate and Return check

Role: Red-green Gate per package, Return ACCEPT.
Input: Builder branch base..head.
Output: RED-GREEN: OK / ACCEPT.
Fence: `scripts/gate.py --red-green` and `scripts/return_check.py`.
Evidence: `WP-nn.verify.txt`.

## S12 — Delivery test

Role: A new Muse given only a clean clone of the integrated tree raises the line and closes a Medium job with no owner help.
Input: Clean clone and one fixed owner-words message.
Output: Closed job folder.
Fence: Pass criteria — close-check, Returns ACCEPT with named GSD, `Goal confirmed by: muse`, predispatch ALLOW before every RUNNING including the Pi ticket lane, readback MATCH per lane, zero owner messages after the first.
Evidence: Delivery-test folder.

## S13 — Run ledger and defect fences

Role: Every hardening item exercised and logged.
Input: Each dispatch and verify.
Output: Append-only `events.jsonl` records and the per-WP report from `python scripts/board.py report`.
Fence: the hash-chained `events.jsonl` log written by `scripts/board.py`; `board.py report` prints per-WP model/attempts/failures/cost; drills under `runs/<job>/drills/`.
Evidence: `events.jsonl` and the report output.
