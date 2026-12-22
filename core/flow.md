# Flow

One orchestration thread runs a job. Find your role in `core/roles.md`, then
read your section here; work done without its section is done without permission.

## Owner

Gives the goal in plain words — nothing else. Muse finds or sets up the
target project folder and everything else; the owner never brings or points
out a project folder. Decides only on cost outside the cost lock, irreversible deletion,
publishing, or a goal change — brought by Muse after Muse's own
first decision. Nothing else reaches the owner.
Never in technical gates, never asked to relay, never given a raw diff.
Done when the goal is stated in one plain paragraph.
- Muse records owner words verbatim in GOAL-REQUEST.md + INTENT.md (required) + PLAN goal lines and runs `python scripts/board.py confirm-goal runs/<job> --by <name>` (two hashes: goal = words+INTENT+goal lines, plan = whole file); nobody below Muse runs it; owner never runs machinery.

## Supervisor

Front end and translator for the owner. Sets scope, invariants, success criteria, cost and hard limits before work starts, writes them into STATE. Silent unless exception, decision, or paid call. Confirms the one-line job decision and reads the cost list once.
- Every 15 minutes: `python scripts/heartbeat.py` on the job STATE. STALE once: one ping to the orchestrator thread; STALE twice or MISSING: start a fresh orchestrator thread with "the job STATE, continue from Next" and interrupt the old one.
- Acts on: a STOP, a Change Request, any paid call outside the cost lock, the final result. Approves one closer call after a stop when the limit is the model, not the plan. Attempts exhausted come to Muse first, never straight to the owner: a second failure escalates to BLOCKED and only a recorded Muse decision unblocks it; the owner is brought in only for cost outside the lock, irreversible deletion, publishing, or a goal change. Talks to the owner in at most 3 plain lines, no technical detail (a missing login, cost outside the lock, the final result); never relays between orchestrator and builders — they use STATE and tickets.
- EVERY JOB, at any speed (S/M/L), passes every station in order; skipping any station = NOT DONE. Muse creates the `runs/<job>/` folder first (STATE, BOARD.md, tickets/, returns/, evidence/, rejected/) and writes owner words verbatim in GOAL-REQUEST.md, INTENT.md's seven sections and the PLAN goal lines.
- Muse runs `python scripts/board.py confirm-goal runs/<job> --by <name>` (agents below Muse must not self-confirm; two hashes: goal + plan), board init --plan, then requires ticket lint PASS; predispatch ALLOW before every dispatch (all seven INTENT sections have content, verified by readback MATCH).
- Dispatch to a separate builder lane: Muse never builds itself; small speed = one builder lane, not self-build. Each lane loads GSD Core execution-only and reports gsd=core:<name> or stops with a Failure Card; close-check exit 0 BEFORE reporting done.
Done when STATE says who supervises, which calls are paid, and the limits.

## New project

New project (Muse finds or sets up the target folder): `python scripts/init_project.py init-project <target>`, then
`python scripts/init_project.py init-job <target> <job>`. Existing project:
init-job only.
- A missing project doc starts as a DRAFT stub; the owner confirms it before
  use. The architect invents nothing: never fabricate content to fill a stub.
- Project docs are not edited mid-job; changes wait for job-close promotion
  (below) or a Change Request.
- Who reads what: `docs/reading-map.md`.
Done when the project docs exist and are confirmed, and the job folder stands.

## Architect

One plan-mode call, paid. Input: the supervisor's scope and the target repo.
Output: ARCH and PLAN with packages, dependencies, may-touch lists, checks and
gates. Does not verify, does not build, does not split tickets.
Done when the plan names every package, the invariants, and what is out of scope.

## Orchestrator

One thread. Owns tickets and STATE; assigns work directly; verifies
mechanically; rotates providers; escalates to the supervisor. Never designs and
never fixes code. State, attempts, goal and plan hashes come only from the
append-only events log (`events.jsonl`, hash-chained); BOARD.md is a generated
view and a hand-edited BOARD.md is flagged and rewritten from the log by `reconcile`; `report` prints one line per WP (status, model, attempts, failures, cost — unmeasured cost prints `not measured`).
- Every job, at any speed (S/M/L), runs all stations (see Supervisor): folder, verbatim intent, confirm-goal, board init --plan, ticket lint, predispatch ALLOW, separate builder lane (Muse never builds itself), gsd=core:<name> proof, readback MATCH, close-check exit 0 before reporting done.
1. Preflight: clean `git status --porcelain`, recorded HEAD, Python and pytest present.
2. Job setup in the target: one disposable work branch (default branch
   untouched); job paths in `.git/info/exclude`, never the owner's .gitignore;
   `runs/<job>/` with the plan, STATE, BOARD.md, tickets/, returns/, evidence/, rejected/;
   GSD Core execution-only, installed locally in the worktree before dispatch, home redirected inside the repo, never global:
   `npx -y @opengsd/gsd-core@latest --opencode --local --no-legacy-cleanup`
   with `GSD_HOME` set to the repo's local folder and no `--global`.
3. Before and after that install: `%USERPROFILE%\.gsd` unchanged, a SHA-256
   listing of the personal OpenCode config unchanged, `git status --porcelain`
   empty. Any failure: delete the local GSD folders and stop the lane
   (never GSD-lite); record it in STATE, tell the supervisor, no retry.
4. Record base and model in STATE. Every dispatch counts 1 (from the log); `--attempt` is abolished (unknown option). Order: reconcile -> plan -> transition to RUNNING before dispatch -> verify transitions (accept VERIFY->DONE, reject VERIFY->TODO/BLOCKED). A second failure escalates the package to BLOCKED; only a recorded Muse decision unblocks it, and close-check refuses while an escalation is open. Do not poll; act on the completion notification.
5. Verify each Return as its own stage (see Verify); accept, reject, or stop.
6. Goal gate: `init --plan`, `plan` and transition to RUNNING refuse unconfirmed/drifted goals (two hashes: goal = owner words + INTENT.md required + PLAN goal lines; plan = whole PLAN). Plan-only drift: refused, needs a fresh Muse confirm (owner not asked). Goal drift: refused; a goal change needs the owner's new words, recorded by Muse and re-confirmed. Muse confirms the goal from the owner's verbatim words; agents below Muse must not self-confirm. A self-confirmation is rejected. A tampered log line exits 2 with the line number. Supervision: `reconcile`/`status` print `SUPERVISION LOST` and exit nonzero when RUNNING rows exist and the STATE heartbeat is older than 30 minutes; `reconcile` also frees those rows (no Return) back to TODO.
- Recover from usage or provider failure by rotating models under the cost policy, notify Muse of usage hits, and resume interruptions from STATE's Next.
Done when every package in the plan is accepted or stopped with a reason.

## Ticket split

Free model, its own thread. Input: PLAN and `templates/ticket.md`. Output: one
ticket per package, copying the plan verbatim: title, milestone, difficulty,
depends on, may touch, context, tasks, checks, gate, return, builder rules block.
Invent nothing. Lane text/ticket/delivery-test: non-builder block from `templates/ticket-text.md`; Pi only non-builder; orchestrator rejects a non-builder lane whose HEAD or git status changed.
Orchestrator checks with `python scripts/ticket_lint.py` over the job PLAN and
tickets and compares may-touch and gates to the plan. A failed split is resent
with the lint errors (one retry, with a rotated model); two failures go to the supervisor. The splitter creates the initial TODO rows deterministically with `python scripts/board.py init runs/<job> --plan runs/<job>/PLAN.md` (computed Wave/Conflicts; flags cycles, missing May touch, missing Gate); afterwards the orchestrator alone transitions rows. Streaming init/dispatch:
see Streaming split below.
Done when lint passes and the tickets match the plan.

## Streaming split

Splitting streams; the board is complete before the tickets are.
- `python scripts/board.py init runs/<job> --plan <PLAN.md>` from the locked
  PLAN creates every WP TODO row immediately. Ticket is derived
  (MISSING/LINTED/STALE), script-computed, never hand-set.
- Dispatch READY tickets as they arrive: TODO + deps DONE + Ticket LINTED + no file conflict + cost-lock capacity (one lane per provider pool unless the lock says more).
  Before RUNNING, predispatch requires each of the seven sections from
  `templates/intent.md` to have content in `INTENT.md`. After launch, verify the actual harness by readback.
- Parallel WPs need distinct `Gate resource:` names in the PLAN, copied
  verbatim into tickets; no explicit resource + pytest/unittest gate derives
  shared `test-suite`, so they serialize by design.
- Goal is the assignment identity: the locked PLAN Goal verbatim in every
  ticket for the WP, identical across retries and provider/model rotation
  (only state/attempt/correction note changes). Missing Goal fails PLAN
  lint; missing/drifted Goal makes the ticket STALE and undispatchable.
  The Return reports outcome/evidence against the Goal.
- Split-pending is an error flag in reconcile only when deps are DONE and
  the ticket is not LINTED.
- Split order: critical-path and their dependents first; lookahead one
  wave / N; an interface-dependent ticket is written only after its
  predecessor is DONE.
Done when every WP has a board row and the first wave has LINTED tickets.

## Amendment rules

- A TODO ticket that drifts from the locked PLAN rev is STALE: re-split and
  re-lint it before dispatch.
- RUNNING and VERIFY tickets are never silently changed: stop and raise
  NEEDS-DECISION, or return the WP to TODO via a board transition under the
  attempt rules.
- DONE is never rewritten: changes go in a new WP.
Done when no in-flight ticket diverges from the locked PLAN rev.

## Builder

Free models, small context, one package per attempt, its own thread. Load the
skills, then do the ticket as written. Builders receive their ticket incl. its rules block and work mechanically from it; instruction-following is checked by lint, Return checker and Gate, not assumed.
- GSD Core execution-only, installed locally in the worktree before dispatch; builder reports gsd=core:<name>.
  No load = lane stop + Failure Card (never GSD-lite): do the tasks in order, Gate after each, one commit per task, Return.
- Read only the ticket's Read: sections plus its May-touch files. A conflict
  between the ticket and a listed section is NEEDS-DECISION: stop.
- Edit and commit only may-touch files. No `git add -f`; never commit job files,
  `GATES.md`, or tool state.
- Never push, merge, rebase, reset, switch branches, or touch the default branch.
- Run every check yourself and paste the real command, exit code and output.
  Anything not run goes under UNCHECKED.
- Report in the Return format: status, attempt, identity, skills, commits, gate,
  checks, files, unchecked, notes — exactly one Notes field, last and never
  repeated; continuation lines never start with `Notes:`. Then stop.
Done when the Return is written from real output and the work is committed.

## Verify

Orchestrator, mechanical; any failure rejects the package.
1. Copy the Return into the job's returns folder before judging it.
2. `python scripts/return_check.py` on the ticket and Return, with `--repo .`,
   must print ACCEPT.
3. Identity: branch and base match STATE; the default branch did not move.
4. `python scripts/gate.py` with `--red-green BASE HEAD -- GATE` must print
   RED-GREEN: OK.
5. The whole test suite exits 0.
6. Accept: record the package in STATE VERIFIED with evidence paths, copy local
   tool state into the job folder and remove it, update the timestamp, dispatch
   the next package. Accept auto-writes an evidence card; a reject, BLOCKED or
   STOPPED auto-writes a Failure Card with its F-code.
Done when STATE shows the package accepted with its evidence.
Proof modes (ticket header before `May touch:`, one mode line at most): `Work range: <base>..<tip>` = work already committed, base is the range base, tip is an ancestor of head; `Records: yes` = untracked job records, Gate red at dispatch and green now. Other or repeated mode lines are rejected.

## Retry and stop

- Reject, not scope: save the diff to the rejected folder, reset the work branch
  to base, clean untracked files, then retry with another free model (every dispatch counts 1 in the log). F9 (provider limit) and F15 (wrong lane) allow up to 2 attempts, always visible; BLOCKED only when a decision is needed. A retry of the same ticket with the same model after a failure is refused: predispatch BLOCKs it and the failure routes F0 to Muse.
- Scope drift or a moved default branch: reset the same way, then stop at once
  and hand to the supervisor. The supervisor decides retry or Change Request.
- 2 attempts failed: escalate to BLOCKED for the supervisor (Muse) first —
  never straight to the owner — with the package, the two reasons, and a
  one-line hypothesis. Only a recorded Muse decision unblocks it (one
  correction, a re-route, or a redesign); close-check refuses while the
  escalation is open. Further work requires an approved plan and a new package.
- Change Request: whenever the plan proves wrong, write the problem and the
  proposed change in STATE, pause that package, and let the supervisor decide.
  One Change Request in flight at a time.
- Default branch moved: save the stray commits under a rescue ref, restore the
  recorded baseline, stop to the supervisor.
Done when the package is accepted or the stop is recorded with its reason.

## Job close promotion

Before close, promote confirmed outcomes into the project docs; chat and job
records are not the project memory.
- ROADMAP: milestone status updated to what was verified.
- DESIGN: structure/interfaces/frozen changes from verified work.
- DECISIONS: append the decisions taken; never rewrite history.
- Project STATE (not job STATE): last verified, next step, current milestone.
Partial coverage blocks close — `python scripts/board.py reconcile
runs/<job> --close-check` must pass, and it refuses while an escalation is
open — but never blocks dispatch.
Done when the checklist is complete and the close check passes.

## Delivery

Delivery bar: a project counts as delivered only when every claim about it is proven mechanically (gate/test/log output committed or linked), a cold external audit finds no claim-vs-reality gap, and anything unproven is written honestly as a caveat. Supervisor attestation is not proof. Partial is stated as a fraction, never as the whole.

1. On the work head: whole suite, setup, clean-install repeat, return_check
   ACCEPT on every final Return, STATE VERIFIED complete.
2. Privacy scan of tracked files: no user names, home paths, emails, keys,
   tokens, passwords. Only the example adapter config is tracked.
3. One delivery commit: squash the work branch onto the default branch with the
   baseline identity, one job-named message. Proof: delivered tree = tested tree
   and the default branch gains exactly one commit.
4. Cleanup: delete the work branch after the tree check, remove local tool
   folders; one branch, one worktree, empty status.
5. Publish only when the locked scope authorizes it; clone from the remote and
   run setup once more as evidence. A failure there is a finding, not a third commit.
6. Write the review handoff from `templates/review.md` with the repo link,
   delivery SHA, how to re-run the checks, the UNPROVEN list, and the product
   criteria. Never committed.
Done when the tested tree is the delivered tree and the handoff exists.

## External judgment

Designer web chats, different model families, at least two. They receive the
review handoff and judge the product criteria, each PASS or FAIL with a reason
and a file:line. Muse Factory never judges its own product; no internal paid
judge. Findings never become commits here; they seed the next job.
Done when the verdicts are recorded and the owner has the plain summary.

## Cost

Paid only where a decision is hard or a mistake is expensive: the plan call, the orchestration thread, supervision, a closer after a stop, a redesign.
Free: ticket split, builders, web-chat judgment. Parallel paid lanes run only under the cost lock recorded in the plan/assignment (default 1 without a lock); one lane per provider pool unless the lock says more; an uncommitted policy change BLOCKs dispatch; file-conflict check on every dispatch; no model name is forced anywhere — the owner chooses the model for every role.
Rotate builders cheapest-capable first; a retry uses a different model.
Done when every call is listed as paid in STATE or was free.
