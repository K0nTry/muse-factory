# Locks

Registry of the locked decisions of this factory. A lock changes only with the
owner's own words, recorded by Muse. Anchors name where each lock is recorded
today. `confirm-goal` binds the SHA-256 of this file into STATE's
`Goal confirmed hash:` line (`locks=<sha>`); a change after confirmation
refuses the goal gate unless the owner's own words approve it, recorded by
Muse as `Lock change approved: <verbatim words>` in INTENT.md or
GOAL-REQUEST.md.

No model name is locked for any role: the owner puts whatever model he wants
wherever he wants. There is no locked orchestrator model and no
single-lane model list.

| Lock | Value | Anchor |
|---|---|---|
| Free-only | no paid model anywhere; free/paid is declared per ticket or assignment, never by a locked model name | `core/flow.md` Cost |
| Max attempts | max 2 attempts per package (1 try + 1 retry); a usage hit is not an attempt; a second failure escalates to BLOCKED and only a recorded Muse decision unblocks it | `core/flow.md` Retry |
| Cost lock | the cost lock in the plan/assignment governs parallel paid lanes (default 1 without a lock); one lane per provider pool unless the lock says more; an uncommitted policy change BLOCKs dispatch; file-conflict check on every dispatch | `core/flow.md` Cost |
| Step-12 | the delivery-test station's old-leftovers cleanup is not approved; step-12 stays untouched | `docs/stations.md` S12 |
| Pi harness | Pi is text/ticket only, never a builder harness | `cost_policy.yaml` `forbidden_builder_harnesses`, `docs/stations.md` S1 |
| GSD | GSD Core is mandatory execution-only in every builder lane; no load is a lane stop with a Failure Card, never GSD-lite | `core/flow.md` Builder, `docs/stations.md` S6 |
| Lock binding | confirm-goal records this file's hash; a lock change without owner words refuses the goal gate | `scripts/board.py` `_recorded_locks_hash`, `tests/test_owner_requests.py` |
