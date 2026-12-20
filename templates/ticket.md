# WP-000: title
Goal: <copied verbatim from locked PLAN WP Goal; invariant across attempts/retries/rotation; never invent or rewrite it>
Outcome and Checks below are evidence against this Goal; they never replace it.
Milestone: M1
Plan rev: <rev from PLAN>
Difficulty: S
Harness: opencode
Lane: builder
Model: example/builder-model-free
Effort: max
Paid: no
Approval: not-required
Use Paid: no for models ending in -free or :free. All other models require Paid: yes and explicit approval.
Depends on: none
May touch:
- path/to/file
Context: verbatim excerpt from ARCH
Read:
- docs/DESIGN.md#Interfaces
Read only the listed sections. Conflict between this ticket and a listed section: NEEDS-DECISION, stop.
Tasks:
1. first task
Checks:
- C-01: exact check text from PLAN
Gate: exact command, must fail on base and pass after
Gate resource: <same distinct name as PLAN for parallel WPs, else none>
Return: write returns/WP-000.md (do not commit it) and stop. No merge, no next package.
Rules:
Load skills: unlazy (whole) and ponytail at level lite before work.
Builder lanes: load GSD Core execution-only and report it as gsd=core:<loaded GSD skill name>; if it does not load, stop with STATUS: FAIL, gsd=missing and a Failure Card (never GSD-lite). Do Tasks in order, run the Gate after each, one commit per task.
Edit and commit only May touch files. Never use git add -f. Never commit returns/, GATES.md, .unlazy/.
Never push, merge, rebase, reset, switch branch, or touch main.
Run every Check yourself and paste the real command, exit code and output. Anything not run goes under UNCHECKED.
Write the Return exactly in the Return format — exactly one Notes field, last and never repeated — then stop.
