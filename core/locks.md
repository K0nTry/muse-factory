# Locks

Registry of the locked decisions of this factory. A lock changes only with the
owner's own words, recorded by Muse. Anchors name where each lock is recorded
today. `confirm-goal` binds the SHA-256 of this file into STATE's
`Goal confirmed hash:` line (`locks=<sha>`); a change after confirmation
refuses the goal gate unless the owner's own words approve it, recorded by
Muse as `Lock change approved: <verbatim words>` in INTENT.md or
GOAL-REQUEST.md.

| Lock | Value | Anchor |
|---|---|---|
| Free-only | no paid model anywhere; builders and the orchestrator run only on the free models `cost_policy.yaml` lists | `cost_policy.yaml` `free_models`, `scripts/predispatch.py` |
| Orchestrator | Ember only; a non-Ember orchestrator is never dispatched | `adapter/config.example.yaml` orchestrator line |
| One qwen lane | `single_lane_models: [qwen]`; exactly one qwen builder lane at a time | `cost_policy.yaml`, `scripts/predispatch.py` |
| Max attempts | max 2 attempts per package (1 try + 1 retry); a usage hit is not an attempt | `cost_policy.yaml` `max_attempts`, `core/flow.md` |
| Step-12 | the delivery-test station's old-leftovers cleanup is not approved; step-12 stays untouched | `docs/stations.md` S12 |
| Pi harness | Pi is text/ticket only, never a builder harness | `cost_policy.yaml` `forbidden_builder_harnesses`, `docs/stations.md` S1 |
| GSD | GSD Core is mandatory execution-only in every builder lane; no load is a lane stop with a Failure Card, never GSD-lite | `core/flow.md` Builder, `docs/stations.md` S6 |
| Lock binding | confirm-goal records this file's hash; a lock change without owner words refuses the goal gate | `scripts/board.py` `_recorded_locks_hash`, `tests/test_owner_requests.py` |