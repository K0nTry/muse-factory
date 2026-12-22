# Roles

- Owner: gives the goal in plain words, nothing else; Muse finds or sets up the
  target project folder and everything else. Decides only on cost outside the
  cost lock, irreversible deletion, publishing, or a goal change, brought by
  Muse after Muse's own decision. Chooses whatever model he wants for any role.
- Supervisor: front end and translator. Silent unless exception, decision, or paid
  call. Sets scope, invariants, success criteria, cost and hard limits. Heartbeat
  checks. Never courier between orchestrator and builders.
  Muse confirms the goal from the owner's verbatim words; agents below Muse must not self-confirm.
  Muse records owner words verbatim in GOAL-REQUEST.md + INTENT.md + PLAN goal lines and runs `python scripts/board.py confirm-goal runs/<job>`; nobody below Muse runs it; owner never runs machinery.
- Designer web chats: research and design, in priority order from adapter config.
- Architect: one plan-mode call. Produces ARCH and PLAN. Does not verify.
- Orchestrator: one, with fable-loop. Owns tickets and STATE, assigns directly,
  verifies mechanically, rotates providers, escalates.
- Builders: free models, small context per package, unlazy, ponytail lite.
  GSD Core execution-only, installed locally in the worktree before dispatch, reported as gsd=core:<name>; no load = lane stop + Failure Card, never GSD-lite.
- Judge: different model family from the builder; only on a suspicious done or an exception the supervisor flags. Final product judgment is external (designer web chats), never Muse Factory itself.
- Closers: strong models for shipping, debugging, and hard work after failures.

Paid brain only where a decision is difficult or a mistake is expensive.
Splitting a locked plan into tickets is mechanical: free model drafts,
orchestrator checks with ticket lint.
