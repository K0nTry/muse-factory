# Failure map

| # | Failure lived | Only permitted move |
|---|---|---|
| F1 | Pi text lane BLOCKed by the Pi harness ban | Dispatch Pi only on a non-builder lane (`ticket`/`text`) with the non-builder Rules block; Pi on a builder lane stays BLOCK |
| F2 | Goal stayed "NOT CONFIRMED by agent" because the repo said owner-run | Muse runs `confirm-goal` from the owner's verbatim words; STATE shows hash, at, by: muse |
| F3 | GSD Core absent in builder worktree → silent GSD-lite | Install GSD locally in the worktree before dispatch; no load → lane stop + Failure Card → Muse fixes or re-routes |
| F4 | Return Skills reported `missing` → REJECT | One specific correction on attempt 2: exact skill names in the ticket correction note |
| F5 | Mandated new ticket field broke shared fixtures outside May-touch → scope REJECT | PLAN puts fixtures broken by a mandated change in May-touch; mid-run: Change Request to Muse, never silent widening |
| F6 | Lint rejected an owner-assigned lane value (Effort) | Record the exception in STATE, open a fence WP; never hand-edit lint output |
| F7 | Paid/approval not visible in thread metadata | Dispatch record (ticket Paid/Approval + predispatch.log line) is the evidence; never claim readback proved cost |
| F8 | Paid ticket without approval → predispatch BLOCK | Covered by the cost lock in the plan/assignment (default 1 paid lane without a lock); paid work outside the lock goes through Muse, who brings the owner in only for cost outside the lock |
| F9 | Provider usage limit mid-lane | Stop lane; rotate to the fallback builder under the cost lock (one lane per provider pool unless the lock says more); fresh short handoff = ticket + attempt + one-line state, text or 1–2 images; attempt unchanged; Muse is told once |
| F10 | STATE kept stale BLOCKED/RUNNING lines after final verdict | STATE shows only current state (≤15 lines); superseded lines move to evidence/ |
| F11 | Check ids collided across waves | Unique C-ids in the PLAN before lock; never renumber inside tickets |
| F12 | A wave ran with no PLAN file (orchestrator built one from tickets) | No dispatch without a locked PLAN; stop to Muse |
| F13 | Read-only unit got the builder Rules block, overridden in chat | Lane-correct Rules block from the template; never override Rules in chat |
| F14 | Heartbeat stale with RUNNING work | `board.py reconcile` frees rows; fresh orchestrator thread from STATE Next |
| F15 | Lane readback MISMATCH/UNKNOWN | Stop the lane before work, relaunch with the ticket's harness/model/effort/role/permission; not an attempt |
| F16 | Duplicate watcher / 3 failed reads | Keep the single watcher; after `WATCH_READ_FAILED` restart once, then stop to Muse |
| F17 | Owner asked again for access already granted | Use `docs/access.md` grants; never re-ask |
| F18 | Below-bar work presented as progress | Muse judges the whole result against the bar; below bar = NOT DONE |
| F19 | Builder lane stuck (quiet) | Quiet -> Muse restart once (t3_thread_send mode restart, never same tool again). Second quiet -> duplicate lane on another provider (new thread; T3 cannot widen). Ember never duplicated (restart then new Ember thread from STATE). Pi/checker: restart then new thread on another free model. If Muse silent by next tick, duplicate opens without her. Duplicate also sticks -> STOP with Failure Card, Muse fixes ticket once. No automatic owner approval. Bound 24 min from first quiet. |
| F20 | Approval card parked (lane asked T3 for approval) | Interrupt at first sight within 60 s, never restart (restart re-asks and shows a second card); duplicate on a runtime that cannot ask (auto-accept-edits / full access); if the duplicate parks too, STOP with a Failure Card. T3 shows the card regardless, so zero owner contact is NOT promised; only interrupted within the bound, no click needed. A lane whose readback permission is not allow/deny-only is a MISMATCH (F15) and is never started in the normal flow. |
| F0 | Anything not in this table | Stop; Muse records it as a new lesson (lesson-route) before any fix |
