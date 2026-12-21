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
| Orchestrator | qwen4 via OpenCode orchestrates (owner 2026-12-21, replacing Ember after usage death; Ember/DeepSeek cooling — no lanes until usage recovers) | `adapter/config.example.yaml` orchestrator line, `cost_policy.yaml` `orchestrator_models` |
| One qwen lane | `single_lane_models: [qwen]`; exactly one qwen builder lane at a time | `cost_policy.yaml`, `scripts/predispatch.py` |
| Max attempts | max 2 attempts per package (1 try + 1 retry); a usage hit is not an attempt | `cost_policy.yaml` `max_attempts`, `core/flow.md` |
| Step-12 | the delivery-test station's old-leftovers cleanup is not approved; step-12 stays untouched | `docs/stations.md` S12 |
| Pi harness | Pi is text/ticket only, never a builder harness | `cost_policy.yaml` `forbidden_builder_harnesses`, `docs/stations.md` S1 |
| GSD | GSD Core is mandatory execution-only in every builder lane; no load is a lane stop with a Failure Card, never GSD-lite | `core/flow.md` Builder, `docs/stations.md` S6 |
| Lock binding | confirm-goal records this file's hash; a lock change without owner words refuses the goal gate | `scripts/board.py` `_recorded_locks_hash`, `tests/test_owner_requests.py` |

## Lock change record (2026-12-21, owner words recorded by Muse in runs/factory-final/GOAL-REQUEST.md)

- Orchestrator: "Owner order: Ember hit usage, Ember and DeepSeek both fell instantly (usage/provider), qwen4 via OpenCode continues as orchestrator."
- Builder model set: "Owner order: use Step 5 or Iceman. Apply now: builder lanes prefer Step 5 Preview max (nvidia/stepfun-ai/step-5-preview via OpenCode) and Iceman Free (opencode/iceman-free), parallel where independent, one lane per provider. You remain qwen orchestrator only, do not take a builder lane yourself. No Ember/DeepSeek lanes while cooling. All other locks unchanged."
- Applied to `cost_policy.yaml` (`free_models` += nvidia/stepfun-ai/step-5-preview, opencode/iceman-free; `orchestrator_models` = nvidia/qwen/qwen4-35b-a3b) and `adapter/config.example.yaml`.