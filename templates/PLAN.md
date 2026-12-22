# PLAN
Context: <repo, baseline commit, date, and why this job exists>
Plan rev: <rev-token>
Goal milestone: <M1>
Goal: <one line: the owner's goal>
Covers requests: <comma-separated R-numbers from INTENT's Owner requests this plan covers; the Pi side resolves every difference against that list before confirmation; none = INTENT has no numbered requests>
Done means: <observable done condition>
Not-count example: <what does NOT count as done>
Design anchors: <doc#heading, ...>
Reads refs are doc#heading relative to the project root and are validated (see docs/reading-map.md).
Architecture (ARCH): <the architecture for this job; this section is the ARCH>
Non-goals: <what this job explicitly will not do>
Allowed paths: <comma-separated paths tickets may touch>
Frozen: <comma-separated paths no ticket may change>
Cost lock: cost_lock: <n = max parallel paid lanes this job may run; delete this line or set cost_lock: 1 for the default of 1. A ticket header cost_lock: <n> overrides this line.>
Models: <owner-chosen per station; dispatch logic forces no model name for any station>
GSD proof (builder lanes): before dispatching a builder WP the orchestrator runs `python scripts/supervision_watch.py --skills <orchestrator-session-id>` (the orchestrator's own session, which exists pre-dispatch) and saves the printed `GSD PROVEN skill=... path=...` line to `evidence/gsd-load-WP-nn.txt` for that WP, optionally suffixed `recorded_by=orchestrator session=<id>`. No GSD PROVEN line = no dispatch. The builder lane still proves its own skill load by name/path before building.
Work packages:
### WP-01: <title>
Milestone: <M1>
Goal: <enduring purpose/state this WP achieves; invariant across attempts, retries and rotation>
Difficulty: <S|M|L>
Depends on: <none or WP-xx>
May touch:
- <path>
Tasks:
1. <task>
2. <optional further task, at most 5>
Gate: <exact command that fails before the work and passes after>
Gate resource: <distinct name per WP meant to run in parallel, e.g. pytest-a; none = derived/shared, serializes>
Checks:
C-01: exact check text from PLAN
Reads:
- docs/DESIGN.md#Interfaces
Paid calls planned: <none, or the paid calls and why>
