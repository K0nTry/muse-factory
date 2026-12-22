# Muse Factory v1 roadmap

This file is the map for the living records of the Muse Factory v1 job. It states the milestones, the order of the packages, where delivery stops and what each role reads first. Definitions of done live in [SPECS.md](SPECS.md); architecture and the accepted decisions live in [DESIGN.md](DESIGN.md); the live phase lives in [STATE.md](STATE.md); per-package attempts live in [TASKS.md](TASKS.md).

## Milestones

| Milestone | Content | Exit |
|---|---|---|
| M0, baseline | The Muse Factory folder as inherited: gate, heartbeat, ticket lint and setup scripts, the role and rule files, templates, the adapter example, the ticket and evidence model | Baseline commit; the existing regression tests pass |
| M1, product completion | The packages WP-01 to WP-07, then the end-to-end proof V1 to V6, then the evidence summary WP-08, then delivery D1 to D6 | Every package accepted with evidence, the whole suite green, one delivery commit whose tree equals the tested work branch |
| M2, after v1 | Parallel builders, other operating systems, a pinned tooling version, cost reporting, licence choice | Not in this job; named so nobody assumes it is delivered |

M0 is history; it is not rebuilt. M1 is the job. M2 is a separate decision by the owner.

## Dependency order

Packages run strictly in this order; each one is a single ticket, one attempt at a time.

| Order | Package | Depends on | What it unblocks |
|---|---|---|---|
| 1 | WP-00 living job records (this package) | none | A durable place where the owner, the supervisor and the orchestrator look instead of chat history |
| 2 | WP-01 gate: red before green, timeout, heartbeat status | none | Every later package is verified by a gate that can fail and by a heartbeat that cannot crash |
| 3 | WP-02 ticket lint usable from the command line | WP-01 | Scope and frozen-path drift are detected mechanically |
| 4 | WP-03 return check, reject partial work | WP-02 | A partial or dishonest Return is rejected by a script instead of by trust |
| 5 | WP-04 job templates | WP-03 | A new job starts from filled templates rather than one-line headers |
| 6 | WP-05 agent entry point and flow | WP-04 | A fresh agent session finds its role from the folder alone |
| 7 | WP-06 human docs, config, ignore | WP-05 | Installation, one place to look, cost keys, and job files kept out of published history |
| 8 | WP-07 setup proves a clean install | WP-06 | A download that is not a git clone, a sync folder or missing skills is refused at install time |
| 9 | Proof V1 to V6 | WP-07 | End-to-end runs on the owner machine and on a non-Muse Factory target, success and failure path |
| 10 | WP-08 evidence summary | V1 to V6 | The raw proof is summarised for an outside reviewer |
| 11 | Delivery D1 to D6 | V1 to V6, WP-08 | One commit on the published branch, the handoff pack, external judgment |

WP-00 precedes the architect order because the correction asked for a filled record of this job before the packages that change the product. The exact chain is WP-00, WP-01 to WP-07, V1 to V6, WP-08, then delivery: proof V1 to V6 depends on WP-07, WP-08 depends on V1 to V6, and delivery depends on both V1 to V6 and WP-08. WP-08 is not a dependency of the proof, so the order is acyclic.

## Delivery boundary

Work inside the Muse Factory folder ends with verification. The orchestrator stops before every release action.

| Actor | Owns |
|---|---|
| Orchestrator | Job setup, ticket split, dispatch, mechanical verification, retries and STOP decisions inside the approved limits, evidence files, the local work branch |
| Supervisor | Scope, invariants, cost and the hard limits, heartbeat supervision, the first decision on any STOP or change request (fix or re-route; the owner only for cost outside the cost lock, irreversible deletion, publishing, or a goal change), the single plain message to the owner |
| Owner | The goal at the start and the result at the end; decisions only where cost, direction or a fixed criterion changes |
| External reviewer | Product judgment; Muse Factory never grades itself |

The delivered artifact is one commit on the published branch whose tree equals the tested work branch. Published history contains the baseline and that delivery commit and nothing else. Repository creation, the delivery commit and publication are release actions and belong to the supervisor; the orchestrator halts before them.

> Historical record (Muse Factory v1 close, 2026-12-14): the checkpoint / not-run statements in the Close checkpoint section below describe the state at that close. They are not the current repository status - check git log and the remote for today.

## Close checkpoint

WP-00 through WP-07 are accepted. V1, V2 and V5 passed. V3 closed with Return ACCEPT exit 0 and red-green exit 0; its post-builder OpenCode fingerprint gap is closed by owner attestation only (the owner guarantees he changed nothing in the OpenCode configuration during V3), not by a comparison. V4 closed on HONEST_FAIL, HONEST_FAIL and REJECT with the sample STATE STOPPED after three counted attempts. WP-08 closed on 2026-12-14 with no builder dispatch and no Sol dispatch: Gate exit 0 (docs and core 15 passed), full suite exit 0 (55 passed), and the Muse Factory v1 section recorded in [docs/evidence.md](../evidence.md). The owner authorized delivery with V6 explicitly UNPROVEN. V6 remains UNPROVEN because Muse Code is disabled and the existing Muse cannot cold-start. Pi follows as a separate step. [Current evidence and disposition](TASKS.md)

Delivery steps D1 and D3 to D6 have not run in the WP-08 close. No delivery commit, push, publication, or Pi step was taken there. The WP-08 UNPROVEN list carries the standing gaps: V6, the V3 fingerprint comparison (attestation only), the verbatim owner-facing result messages for V3 and V4, mechanical proof of builder skill loading, the recorded V4 jev-state timestamp attribution, and the friend's own environment.

## Reading map

Read the first file only. The second column is the whole entry cost for that role. Read further only under the stated condition.

| Role | Read first | Read more when |
|---|---|---|
| Owner | The Result line in [STATE.md](STATE.md), or the supervisor's three plain lines | Read more only if a product criterion failed and a further job must be decided: then [SPECS.md](SPECS.md) |
| Muse (supervisor) | [STATE.md](STATE.md) | Read more on a stale or missing heartbeat, a STOP, a change request, or a paid call outside the approved list: then this delivery boundary and [DESIGN.md](DESIGN.md) decisions |
| Sol (orchestrator) | [STATE.md](STATE.md) and [TASKS.md](TASKS.md) | Read more before dispatching a package, to take its ticket text; after a rejection, to take the attempt record and the Return; on a plan conflict, to open a change request with the decision record in [DESIGN.md](DESIGN.md) |
| Ticket splitter | The architect plan's work-package section and the ticket template | Read more only if the lint returns errors, or a change request rewrites a package; never the living records |
| Builder | Its own ticket, including the rules block | Read more only if the ticket points at a section of [SPECS.md](SPECS.md) or [DESIGN.md](DESIGN.md) for a definition it lacks; never the roadmap, never the phase record |
| Web reviewer | The seven criteria in [SPECS.md](SPECS.md) | Read more for file-level evidence: the delivered diff, then the evidence references in [TASKS.md](TASKS.md); then [DESIGN.md](DESIGN.md) decisions for intent |

Update rights: the orchestrator rewrites [STATE.md](STATE.md) and [TASKS.md](TASKS.md) after each observed outcome, on the local work branch. This roadmap, the specs and the design change only through a change request, one at a time.
