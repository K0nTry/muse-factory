# Run ledger

The run ledger is `runs/<job>/events.jsonl`: an append-only, hash-chained
event log written by `scripts/board.py` — one JSON event per line, never
edited; a tampered line is refused with its line number. BOARD.md and the
STATE lines are generated views of this log; the log is the only memory of
what happened, and builders never write it.

## Report

`python scripts/board.py report <job>` prints one line per work package,
computed from the log: status, model, attempts, failures (F-codes), duration
and cost. Duration and cost are not measured by the tool, so the line prints
`not measured` instead of guessing; it only claims what the events log
proves.

## Automatic cards

- `board.py accept` that accepts a Return writes the gate proof
  (`evidence/<WP>-gate.txt`) and an evidence card
  (`evidence/<WP>-evidence-card.md`), redacted and shareable.
- A reject, a BLOCKED transition or a STOPPED transition writes a Failure
  Card with its F-code (F0 = unknown failure: stop; Muse records the
  lesson before any fix). Cards follow `templates/failure-card.md`.

## Lane readback and thread events

After launch, `scripts/supervision_watch.py --readback` compares the
observed model, harness and effort against the ticket; with `--enforce`, a
MISMATCH or UNKNOWN exits 1. `--classify` turns one thread event into DONE,
ERROR, PENDING-QUESTION, USAGE_HIT, BLOCKED or NONE without echoing its
contents; Muse is messaged only on those markers, never on NONE.

## Mistake → check

A defect is recorded where it was introduced and who caught it, and its
smallest reproduction becomes a check in the gate that owns that stage. A
new check stays `provisional` until it has blocked a real defect and run
three consecutive times with no false positive, then it is `fenced`.