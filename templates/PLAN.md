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
