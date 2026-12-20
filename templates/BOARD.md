# BOARD

`runs/<job>/BOARD.md` — computed map/cache of the PLAN and tickets. The
ticket is the source of truth; the board never overrules a ticket.
Streaming split: `board init --plan <PLAN.md>` creates every TODO row at
once (tickets need not exist yet); tickets then dispatch as they are split
and linted. Afterwards the orchestrator is the sole writer. Builders never
edit the board.

| WP | Status | Wave | Depends on | Conflicts with | Owner | Attempt | Updated | Note | Ticket |
|---|---|---|---|---|---|---|---|---|---|
| WP-001 | DONE | 1 | - | - | model-a | 1 | 2026-12-14T09:00:00Z | accepted | LINTED |
| WP-002 | RUNNING | 2 | WP-001 | WP-003 | model-b | 1 | 2026-12-14T09:05:00Z | - | LINTED |
| WP-003 | TODO | 2 | WP-001 | WP-002 | - | 0 | 2026-12-14T09:00:00Z | - | MISSING |

`-` means none / not assigned yet. `Updated` is UTC ISO-8601.
Statuses only: TODO, RUNNING, VERIFY, DONE, BLOCKED, STOPPED. READY is
computed, never stored. REJECTED is an event (rejected/, Attempt+1, back to
TODO or BLOCKED at cap 2), not a status.
Ticket is derived by the script from the filesystem + PLAN, never hand-set:
MISSING (no `tickets/<WP>.md`), LINTED (ticket matches its PLAN WP on
Depends on, May touch, Gate resource, Check ids, Reads when present on
either side, and Plan rev when both present), otherwise STALE. Without a
PLAN, a ticket with non-empty May touch + Gate counts as LINTED.
Wave = 1 + max dependency wave. Conflicts are computed (May-touch overlap
with directory/prefix awareness + shared Gate resource).
RUNNING and VERIFY rows hold locks (May-touch paths + Gate resource).
Pytest/unittest gates with no explicit `Gate resource:` all derive `test-suite`
and serialize; parallel WPs need distinct resource names set in PLAN and copied
to tickets.
READY: Status TODO, all dependencies DONE, Ticket LINTED (computed fresh,
not the stored cell), Attempt < 2, no lock collision, a free slot, and
verify capacity. WAIT reasons include `split-pending (Ticket MISSING/STALE)`,
`waiting dependency`, `lock conflict`, `no free slot`,
`verify capacity full`, `attempt cap`, and `blocked`. Partial PLAN coverage
does not block a LINTED ready ticket.
Reconcile recomputes Ticket/Wave/Depends/Conflicts and adds PLAN rows not
yet ticketed. Split-pending is an error flag only once all dependencies are
DONE; before that the WP simply waits. `--close-check` additionally exits 1
while any row is not DONE, any split-pending/stale-TODO/extra ticket remains.

```text
python scripts/board.py init <jobdir> --plan <PLAN.md> [--frozen PATHS]
python scripts/board.py reconcile <jobdir> [--stale-minutes N] [--frozen PATHS] [--close-check]
python scripts/board.py plan <jobdir> --slots N [--verify-slots N] [--separate-worktrees]
python scripts/board.py transition <jobdir> <WP> <STATUS> [--owner X] [--attempt N] [--note TEXT]
```

Classic `init <jobdir>` (no `--plan`) still requires a tickets directory
with tickets; if `<jobdir>/PLAN.md` exists it is preferred for derivation.