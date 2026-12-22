# Rules

Truth hierarchy: SPEC > ARCH > PLAN > tickets > execution journal.
Conflict opens a Change Request. Nobody corrects alone.

A package closes only with evidence: command output, not descriptions.
The Gate must fail before the work and pass after it.
Silence is not health. Health is a fresh timestamp in STATE.

Hard limits are set before work starts: retries, effort, attempts, timeout.
Full access is execution permission, not freedom of goal.

Hard limits for every package: at most 2 attempts per package (1 try + 1 retry);
a partial Return or partial evidence is a reject; scope drift stops the work and
returns it to the supervisor; one correction at a time before any redesign;
a second failure escalates to BLOCKED for the supervisor (Muse) — only a
recorded Muse decision unblocks it, never straight to the owner; the owner is
asked only for cost outside the cost lock, irreversible deletion, publishing,
or a goal change; main changes only through the single delivery commit.
