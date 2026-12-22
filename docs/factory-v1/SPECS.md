# Muse Factory v1 specs

Definitions of done for this job. Order and dependencies are in [ROADMAP.md](ROADMAP.md); the architecture is in [DESIGN.md](DESIGN.md); the live phase is in [STATE.md](STATE.md); per-package attempts are in [TASKS.md](TASKS.md).

## Goal

An owner gives the supervisor one goal in plain words — nothing else; Muse finds or sets up the project folder and everything else — and receives a result that an outside reviewer can judge, without the owner entering any technical gate. The Muse Factory folder supplies the roles, the flow, the mechanical checks and the evidence format that make that possible; the product is finished when the seven criteria below hold on a clean install.

## Product criteria

These are the criteria an external reviewer judges. Each one is PASS or FAIL with a reason and a file and line reference; a criterion counts only if it holds in the delivered tree.

| # | Criterion | What must be observable |
|---|---|---|
| 1 | Installs cleanly at the correct path | A clone on Windows, outside a sync folder, runs the setup check with no manual repair; a zip download and a sync-folder path are refused with a plain instruction |
| 2 | One clear place to look | A single record per job states the phase, the next action, the stop state and the owner-visible result; entry points in the folder lead to it |
| 3 | The supervisor can act as front end and translator | A fresh session in the folder reports the supervisor role and when it speaks to the owner, from the folder alone |
| 4 | Goal in, result out, owner never in technical gates | The flow runs from one owner goal to a result record; gate, verify, retry and delivery stay with agents |
| 5 | Failures stop cleanly and never pass silently | A failing or partial package is rejected by a script and retried inside the attempt limit; a repeated failure escalates to BLOCKED for Muse first, who fixes or re-routes it (only a recorded Muse decision unblocks it; the owner only for cost outside the cost lock, irreversible deletion, publishing, or a goal change), with no false pass |
| 6 | Cost is controlled | Builder routing prefers models shown as free; paid calls are an explicit, approved list; the record shows what was used |
| 7 | Shareable and reviewable, with no secrets or personal data | Published files carry no home paths, names, tokens or credentials; job scratch stays out of published history; the review pack states how to check the work |

## Owner-visible completion

The owner sees four things and nothing else: the goal they gave; a result line in plain language; a review pack that says what to check and how; and decisions only where cost, direction or a failed criterion changes.

Completion looks like one published branch whose history is the baseline and one delivery commit, whose tree equals the tree that was tested, with the review pack describing that commit and both the success and the failure end-to-end runs recorded as raw output.

## Scope

Windows only, matching the current installation document. The Muse Factory folder is a git clone; setup refuses a copy that is not a clone, a path inside a sync folder, and missing prerequisite skills. Python standard library only for product code, with a development-only test runner.

## Verification at close

The package Returns, installer, clean clone, archive refusal, and five CLI failure probes passed. The V3 live trial is DONE: `return_check.py` exited 0 (Return ACCEPT), `gate.py --red-green` exited 0 with base 1 and head 0, and the sample suite exited 0 (one test). Standing gap: no post-builder OpenCode config fingerprint comparison was made; owner attestation only, recorded as such, never a comparison proof. The V4 live trial is DONE as a mechanical STOP: the impossible gate exited 3 (`SystemExit(3)`) in each of 3 counted attempts, the return checker exited 2, 2, and 1 (HONEST_FAIL, HONEST_FAIL, REJECT), red-green exited 1 with base 3 and head 3, sample main was unchanged, and sample STATE was STOPPED after attempt 3. V6 is UNPROVEN by owner decision: Muse Code is disabled, existing Muse unable to cold-start, and no fresh response recorded; this is a standing gap, not a pending trial. [Evidence](../evidence.md) · [Close checkpoint](ROADMAP.md) · [Task dispositions](TASKS.md)

## Boundaries

These are outside the job. Naming them prevents a false expectation in the review.

- No installer, executable or graphical setup, and no marketing front page
- No support for strangers: no contributing guide, continuous integration or issue templates
- No licence choice; that decision belongs to the owner, later
- No third-party or unknown-provenance skills shipped in the folder; they remain prerequisites that setup checks
- No cost-tracking dashboards, and no automatic dispatcher script. Amended 2026-12-16 by Kostas order (finish step 2/4): cost-policy gate code (`cost_policy.yaml` + `scripts/predispatch.py`) is in scope — it records no spend amounts and dispatches nothing by itself, it only refuses dispatch
- No parallel builders in this job, no internal judge at ship time, no other operating systems, no pinned tooling version
- No edits to the owner's personal adapter configuration or to any global configuration
