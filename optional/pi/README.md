# optional/pi — Pi core text station (default OFF)

Pi is the core text station for ticket splitting: Pi / Step 5 writes the
tickets, instead of the default free-model split. This folder holds prompt
templates only. Nothing in `core/`, `scripts/`, or `adapter/` references it,
and no setup or friend flow reads it — the layer is off by default and stays
inert until a human opts in.

## The locked flow

1. Muse states the goal (one plain paragraph, `templates/SPEC.md`).
2. The architect station writes the locked PLAN directly in the exact format of
   `templates/PLAN.md` (no separate plan-mode prompt file).
3. Pi / Step 5 writes one ticket per package with the ticket-split template
   below, in the exact format of `templates/ticket.md`.
   Right after writing tickets, Pi/splitter runs `python scripts/board.py init runs/<job>` — a Muse Factory core
   script Pi only runs — to deterministically create `runs/<job>/BOARD.md`: init computes Wave and Conflicts
   and lints flags (cycles, missing May touch, frozen overlap, missing Gate); FLAG output goes in the split
   report, and a failed/flagged init is fixed by fixing tickets, not by hand-editing BOARD.md.
4. The orchestrator checks the tickets before any dispatch, mechanically, with
   the check already defined in this repo.
5. Only after the check passes does the orchestrator dispatch builders, and
   the normal flow (`core/flow.md`) runs unchanged.

Pi is a non-builder text lane: it never plans, builds or dispatches; the architect station never writes tickets; the orchestrator checks and dispatches, and rejects a Pi lane whose HEAD or git status changed.

Goal rule: Muse confirms the goal from the owner's verbatim words; agents below Muse must not self-confirm. Pi copies each WP Goal verbatim from the locked PLAN into the ticket Goal field and never invents or rewrites it; retries/rotation carry the same Goal, only state/attempt/correction notes change.

Streaming split (optional, same rules for the default split): as the optional
splitter, Pi splits the next ticket from the locked PLAN plus only the DESIGN
sections listed in that WP's Reads. Split order: the critical path and its
dependents first, with lookahead one wave / N; an interface-dependent ticket
is written only after its predecessor is DONE. A TODO ticket that drifts is
STALE and is re-split/re-linted; RUNNING/VERIFY tickets are never silently
changed, and DONE is never rewritten — changes go in a new WP. Canonical:
`core/flow.md` (Streaming split, Amendment rules); split order also in
`optional/pi/templates/ticket-split-astra.md`.

## Files

| File | Use |
|---|---|
| `optional/pi/templates/ticket-split-astra.md` | Astra-style ticket-split prompt: locked PLAN -> Muse Factory tickets. |

## Sources

- Plan-mode prompt style: Claude Fable 5.1 prompting guide —
  https://promptessor.com/blog/claude-fable-5-1-prompting-guide
- Ticket-split prompt style: GPT-6.3 Astra prompting guide —
  https://promptessor.com/blog/gpt-6-3-astra-prompting-guide

Both templates keep only the source guidance this flow needs (measurable
outcome, scope, autonomy, verification, stop conditions for Fable; objective,
repository context, conventions, authorized operations, constraints,
acceptance criteria for Astra) and shelve everything else.

## The orchestrator check (unchanged, already in the repo)

Before dispatch the orchestrator runs, per `core/flow.md` (Ticket split):

```text
python scripts/ticket_lint.py <PLAN> runs/<job>/tickets/ --allow <plan allowed paths, comma-separated> --frozen <plan frozen paths, comma-separated>
```

PASS is required: milestone, gate and may-touch present, at most 5 tasks, no
frozen or out-of-milestone path, and every plan check covered with identical
text. A failed split is resent with the lint errors (one retry, with a
rotated model); two failures go to the supervisor. This layer adds no new check.

## Default off — how to opt in

1. Copy the folder into the target job's records, or reference it by path.
2. Record in the job STATE that the Pi layer was used for the split.
3. Delete it, or skip it, and the default free-model split with the same lint
   check runs exactly as before.

## Boundaries

- No push, no merge, no rebase, no reset, no default-branch change. Work stays
  on the local work branch, like any builder package.
- `core/`, `scripts/`, `templates/`, `tests/`, `adapter/`, and the setup and
  friend flows are untouched by design; this folder is additive only.
- Job records, Returns and evidence stay under `runs/<job>/` and never enter
  the target project's history.
- After init, Pi/builders never edit BOARD.md; the orchestrator alone transitions rows (reconcile/plan/transition, `core/flow.md`), and the ticket remains the source of truth.