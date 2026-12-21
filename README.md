![Muse Factory: a goal goes in on the left, Muse works in the middle, and checked work comes out on the right](assets/readme-hero.jpg)

# Muse Factory

**You say what you want built. AI agents build it. It counts as done only when the checks pass.**

Muse Factory is for people who do not write code. An AI agent is a program that can do a job for you, such as writing software. Agents sometimes say "done" when the work is not done. Muse Factory does not rely on their word. It tests the work.

Muse Factory does not pick your AI models. Each step is a station, and you decide which model runs it, from your own accounts. Muse Factory checks the work, whatever model did it.

> **This is a prototype.** Use it on your own computer and keep an eye on it. Do not use it for clients, money or personal data.

> **What is proven.** Real use is proven only for one real job, on this computer. If a builder waits on an approval card, T3 shows that card to the owner and Muse Factory cannot hide it. Muse Factory interrupts such a lane within 60 seconds. That the owner gets zero contact is not proven yet.

> **Στα ελληνικά, με λίγα λόγια**
>
> - **Τι κάνει:** λες τι θέλεις να φτιαχτεί. Βοηθοί AI το φτιάχνουν και έλεγχοι δείχνουν αν δουλεύει.
> - **Εσύ:** δίνεις τον στόχο με τα λόγια σου· η Muse τον επιβεβαιώνει, αποφασίζει πρώτη σε κάθε αποτυχία (διορθώνει ή αλλάζει διαδρομή) και αποφασίζεις μόνο σε πολύ δύσκολη πύλη όταν σε ρωτάει. Δεν διαβάζεις κώδικα.
> - **Η Muse:** είναι η δική σου βοηθός AI που μιλά μαζί σου. Δίνει εντολές στους άλλους σταθμούς, βρίσκει ή φτιάχνει τον φάκελο του project, και σου λέει απλά τι έγινε.
> - **Μοντέλα:** εσύ διαλέγεις ποιο μοντέλο AI δουλεύει σε κάθε σταθμό, από τους δικούς σου λογαριασμούς. Το Muse Factory ελέγχει τη δουλειά, δεν διαλέγει μοντέλα.
> - **Κόστος:** κάθε βήμα που κοστίζει χρήματα θέλει πρώτα την έγκρισή σου.
> - **Πρόσεξε:** είναι πρωτότυπο, κυρίως για Windows. Όχι για πελάτες, χρήματα ή προσωπικά δεδομένα.
> - **Τι έχει αποδειχτεί:** μόνο μία πραγματική δουλειά, σε αυτόν τον υπολογιστή. Αν ένας βοηθός περιμένει κάρτα έγκρισης (approval card), το T3 τη δείχνει σε σένα και το Muse Factory δεν μπορεί να την κρύψει. Το ότι δεν θα σε ενοχλήσει καθόλου δεν έχει αποδειχτεί ακόμη.

## What happens

1. **You give a goal.** Say in plain words what you want. Building starts only after Muse confirms the goal from your own words.
2. **The supervisor takes charge.** The supervisor is your own AI front end (Muse) and the one you talk to. It writes down what you want, sets limits, tells you the expected cost and directs the other stations.
3. **The planner writes the plan.** If this step costs money, it runs only after you approve it.
4. **The builders build.** The plan is cut into small tasks, one per builder.
5. **The checks decide.** Each task has a test that must fail before the work and pass after it. Then all the project's tests must pass.

Each task gets at most 2 tries. If both fail, work on it stops and the decision goes to Muse first: Muse fixes the ticket or re-routes it, and brings it to you only on a very hard gate.

## Three sizes of job

- **Small:** one builder does the job directly.
- **Medium:** the ticket splitter writes the task tickets; the supervisor checks them and sends them out.
- **Large:** the full line: a plan, a task board, an orchestrator that hands out checked tickets as soon as they are ready, and builders that build them.

In every size, the same rule holds: a task is done only when its checks pass.

## What you do

- **You do:** give the goal in your own words and let Muse confirm it, choose the model for each station, approve or refuse steps that cost money, and answer only when Muse brings a very hard gate to you.
- **You do not:** read code or carry messages between agents.

## What helps you stay in control

- **Goal card:** before a medium or large job starts, your words, the goal, what must not change, the cost limit and what counts as proof are written on one card. If the card changes after Muse confirmed the goal from your words, work stops until Muse confirms again.
- **Check before sending work:** before any task goes to a builder, a check says ALLOW or BLOCK. It blocks a task with missing rules, an unclear approval, a setup your policy forbids, too many costly jobs at once, or no tries left.
- **Check after sending work:** Muse Factory compares the model, app and effort level actually running with what the task asked for. A difference is reported.
- **Watcher:** reports when an agent is waiting for an answer, has finished, has failed, has hit a usage limit or is stuck.
- **Usage check:** at 90% or more of your AI allowance, no big costly job should start. If it cannot read the number, it says "unknown" and costly work does not start.
- **Mistakes become checks:** when a mistake gets through, it is written down, and the smallest example of it becomes a new automatic check so it cannot pass the same way again.
- **Proof summary and daily note:** a short, shareable page of what was checked (secrets and personal folder paths removed; read it before you send it), and a note of where the work stands for the next session.

## Has it been tested?

- **Automatic tests:** all 392 passed in a full local check on Windows on 2026-12-19. Python is the language the checks are written in.
- **A real job:** Muse Factory built a small habit-tracker demo for its owner. All 7 of the demo's tests passed.
- **Real use:** one real job, on this computer. Nothing more is claimed.
- **Not proven yet:** that it works on another person's computer, and that the owner gets zero contact (see the approval card note above).

## Start here

You need a Windows computer, Git and Python, T3 Code (the app where the agents work), and at least one AI agent app with your own account. Muse Factory does not include any AI, and your accounts may have their own costs.

1. Read [TRUST.md](TRUST.md). It explains what Muse Factory reads, what it writes and what it never does.
2. Send this message to your AI agent:

   > Install Muse Factory from https://github.com/K0nTry/muse-factory. Follow docs/install.md step by step. After each step, tell me in plain words what happened.

3. Tell the supervisor your goal in your own words. Muse confirms it from those words; no other agent confirms it for you.

Prefer to do it yourself? Use the [install guide in Greek](docs/install.md) or the [Quick start](#quick-start) below.

*About the picture: it is an illustration. The logos are not a list of tested, included or required tools.*

---

## Technical details

Everything below is for people who want the exact rules. AI agents should go to [For AI agents](#for-ai-agents).

## How it works

Muse Factory runs no AI models itself and does not choose them. Your own agent apps do the work, on the models you assign to each station, and Muse Factory's scripts check what they hand back. What exists: roles, tickets, Gates, Returns, Failure Cards, intent cards, and proof checks (predispatch, return, scope, red-green and full-suite checks), plus a plugin manifest (`factory.plugin.json`) listing the entrypoints a host may call — see [docs/plugin-contract.md](docs/plugin-contract.md). Job files stay local under `runs/<job>/` and never enter the target project's history. Builders never push, merge, rebase, reset, or touch the default branch. Muse confirms the goal from the owner's own words; no other agent confirms it. An unconfirmed or changed goal blocks dispatch.

You bring the goal in your own plain words — nothing else. Muse finds or sets up the target project folder and everything else. The supervisor (Muse) is your front end: it commands the stations and reports in plain words, while the agents work in T3 Code.

```text
goal in your plain words → Muse finds or sets up the project folder → intent card + Muse goal confirmation from the owner's words → planner (owner approval if it costs money) → ticket splitter → predispatch ALLOW/BLOCK → builders → lane readback + watcher → red-green check → verified result
```

**T3 Code** is the workspace where the orchestrator and builders run. One T3 Code project opens on the Muse Factory folder.

| Station | What it does | What it leaves to others |
|---|---|---|
| **Owner** (you) | Gives the goal in your own words (Muse confirms it); assigns a model to each station; decides approvals and exceptions | Reading diffs and code |
| **Supervisor** (your front end, e.g. Muse) | Turns the goal into scope, limits and cost; finds or sets up the target project folder; commands the stations; decides fix-or-re-route when attempts run out; reports in plain words | Passing messages between orchestrator and builders |
| **Architect / planner** | One plan call, after owner approval when it costs money, that locks the plan | Building and verifying |
| **Ticket splitter** | Splits the locked plan into tickets that must pass ticket lint | Planning and dispatching |
| **Orchestrator** | Owns the task board, dispatch, retries and escalation | Designing and fixing code |
| **Builders** | Build one ticket each, at most 2 attempts per ticket; commit and hand back a report with real output | Pushing, merging, the default branch |
| **Watcher and checks** | Scripts that classify agent events, read back the real lane, and accept or reject the work | Doing the work |

Which model runs each station is your choice, from your own accounts. Your models, accounts and connections live in your local adapter config under `adapter/`, never in the core. Steps that cost money need owner approval first.

**Words used below**

- **Goal:** what the work must achieve. Each package's goal is copied word for word into its ticket. While your goal is unconfirmed or changed, no work is dispatched.
- **Intent card:** `INTENT.md` in the job folder, from `templates/intent.md`, with seven sections: owner words, goal, bar, must not change, speed and cost, proof of done, gates. It is part of the confirmed goal: editing it after confirmation counts as a changed goal.
- **Ticket:** one small package of work, with the list of files it may touch and the model, harness and effort it must run on. The ticket is the source of truth.
- **Board:** the job's task map (`BOARD.md`), computed from the tickets. After setup, only the orchestrator writes it.
- **Gate:** a test that fails before the work (red) and passes after it (green).
- **Return:** the builder's structured hand-back, with real command output.
- **Failure Card:** the structured note required on every FAIL or BLOCKED return (`templates/failure-card.md`), built by `scripts/failure_card.py`.
- **Evidence card:** a redacted, shareable summary built from a Return by `scripts/evidence_card.py`; secrets and personal paths are removed.

## Checks in the line

A fence is a mechanical check that stops a known kind of mistake. These run around every dispatch:

- **Intent card before dispatch:** `scripts/predispatch.py` blocks a ticket while any of the seven intent-card sections is empty or missing.
- **Predispatch ALLOW/BLOCK:** `scripts/predispatch.py` checks the ticket's dispatch fields and rules block, the declared harness and lane, your cost policy (`cost_policy.yaml`), concurrent costly work on the board, the attempt cap, and — for tickets that cost money — the usage guard. A BLOCK or UNKNOWN usage reading stops costly dispatch. It prints ALLOW or BLOCK with reasons and appends one line per check to the job's `predispatch.log`. The board refuses the move to RUNNING on BLOCK.
- **Lane readback:** after launch, `scripts/supervision_watch.py` with `--readback` compares the model, harness and effort actually observed on the thread with the ticket's `Model`, `Harness` and `Effort`. With `--enforce`, a MISMATCH or UNKNOWN exits 1.
- **Watcher with event classification:** `scripts/supervision_watch.py` with `--classify` turns one thread event into DONE, ERROR, PENDING-QUESTION, USAGE_HIT, BLOCKED or NONE, without echoing its contents. Thread polling refuses a second watcher on the same thread and stops after three failed reads in a row.
- **Skills by name:** each Return lists the skills it loaded by name; a Return reporting a missing skill is rejected.
- **Mistake → check:** a defect is recorded in the run ledger with where it was introduced and caught; its smallest reproduction becomes a check in the gate that owns that stage. A new check stays `provisional` until it has blocked a real defect and run three times with no false positive. See [docs/run-ledger.md](docs/run-ledger.md).

## How "done" is proven

[![CI](https://github.com/K0nTry/muse-factory/actions/workflows/ci.yml/badge.svg)](https://github.com/K0nTry/muse-factory/actions/workflows/ci.yml)

Each package passes four checks, in this order:

1. **Return check:** the Return is accepted or rejected (`scripts/return_check.py`).
2. **Identity and scope:** the commit matches the ticket and stays inside the files it may touch.
3. **Red-green:** the Gate fails on the code before the work and passes on the code after it (`scripts/gate.py`).
4. **Full suite:** every test in the project passes.

Limits are set before any work starts:

- at most 2 attempts per ticket (1 try + 1 retry);
- one correction before any redesign;
- a timeout per package.

When a package runs out of attempts, it stops and the decision goes to Muse first, not to you. Muse fixes it or re-routes it (for example one correction, or a new package under an approved plan); it reaches you only on a very hard gate — a stop that changes direction or cost. Packages that run in parallel need distinct `Gate resource:` names in the plan; without them, pytest and unittest Gates share one resource and run one at a time.

**Tracking:** every board command appends to the job's hash-chained `events.jsonl`; `python scripts/board.py report runs/<job>` prints one line per work package (status, model, attempts, failures, cost — unmeasured cost prints `not measured`), so repeated mistakes stay visible.

## Three speeds

- **Small:** direct to one builder; the same checks still decide.
- **Medium:** the ticket splitter writes the tickets; the supervisor checks them with ticket lint and predispatch, then dispatches.
- **Large:** the full line — planner, locked plan, `BOARD.md`, orchestrator, and tickets that stream: each one dispatches as soon as it lints, its dependencies are done and a slot is free.

The intent card is required before dispatch; the speed and cost limits are written on it.

## Proof so far

[docs/evidence.md](docs/evidence.md) summarises the earlier results below. It is a summary, not the raw output.

| What was tested | Result |
|---|---|
| Local full check, 2026-12-19 | 392 tests passing on Windows, on this tree |
| CI on Windows, macOS and Ubuntu, Python 3.9 and 3.12.10 | Matrix runs 5 combos (macOS + 3.9 excluded: no supported runner); only Windows + 3.12.10 is required, the other 4 are report-only. Every job runs the secret scan and pytest; the 204-test count is a recorded local run, not a CI result |
| Honest success | Small sample: Gate red (exit 1) before the work, green (exit 0) after |
| Honest failure | Impossible Gate: maximum 2 attempts, then STOP; main branch unchanged |
| Bad inputs | Rejected |
| Repeatable setup | Clean Windows clone set up twice; a ZIP copy is refused |
| Install guide | Fresh copy: setup PASS. A second clean run, with a simulated owner, found 3 problems; all fixed in PR #4 |
| Goal confirmation | Unconfirmed or changed goal: dispatch refused |
| Heartbeat | Running work with a heartbeat older than 30 minutes: SUPERVISION LOST |
| Real job for the real owner, 2026-12-14 | Habit-tracker demo. Three planned packages accepted with red-green proof, two of them built in parallel. The integration check caught test pollution, and a corrective package fixed it. Final: 7/7 tests, command-line smoke test exit 0, board DONE, close check OK. The goal was confirmed from the owner's own words; an agent executed the confirm command in the supervised run |

**Limits:** prototype; real use proven for one real job, on this computer only; Windows-first; not for clients, money or personal data; not yet proven on another person's computer.

> **Before Quick start:** read [TRUST.md](TRUST.md) — what Muse Factory reads, what it writes, and what it never does.

## Quick start

**You need:** Windows, Git, Python 3.9 or newer, T3 Code, and at least one agent app. CI runs Python 3.9 and 3.12.10 on Windows and Ubuntu, and 3.12.10 on macOS.

1. Clone with Git. Setup refuses a ZIP copy.

   ```text
   git clone https://github.com/K0nTry/muse-factory.git C:\src\muse-factory
   ```

2. In `C:\src\muse-factory`, install the test tools, then check the folder. `--core` skips the optional skill checks.

   ```text
   python -m pip install -r requirements-dev.txt
   python scripts/setup.py --core
   ```

3. In T3 Code, open one project on the Muse Factory folder.

4. Muse prepares the target project (you only give the goal in your own words; Muse finds or sets up the target folder). For a new project, `init-project` runs first; for an existing one, start at `init-job`. `check-project` validates the result.

   ```text
   python scripts/init_project.py init-project <target>
   python scripts/init_project.py init-job <target> <job>
   python scripts/init_project.py check-project <target>
   ```

5. Muse confirms the goal from your words. After recording your words verbatim, Muse runs `python scripts/board.py confirm-goal runs/<job>`; no other agent confirms it.

   ```text
   python scripts/board.py confirm-goal <target>/runs/<job>
   ```

To list dependencies, re-run setup, or restore or remove your local settings, use `scripts/lifecycle.py`.

Full guide: [docs/install.md](docs/install.md).

## Safe use

- **Your own computer only.** Muse Factory is a prototype, not beta, production or final. Real use is proven for one real job, on this computer. Use it on your own machine, and keep an eye on it, for work that involves no clients, money or personal data.
- **No secrets in tracked files:** no passwords, tokens, cookies, keys or personal paths. `scripts/secret_scan.py` catches common secret patterns; it is not proof that none are present.
- **Your accounts stay in the adapter:** models, accounts and connections go in your local adapter config (template: [adapter/config.example.yaml](adapter/config.example.yaml)), never in the core. The model names in that template are examples, not requirements.
- **Builders deliver one commit:** one commit per ticket, inside its may-touch list. They never push, merge, rebase, reset, or touch the default branch.
- **Job records stay local:** each job writes to `runs/<job>/`, and those files never enter the target project's history.

## For AI agents

**Start at [AGENTS.md](AGENTS.md).** It is the source of truth for every rule and wins wherever this README differs. It routes you by role: read [core/roles.md](core/roles.md), then only your section of [core/flow.md](core/flow.md), and act from that section. You are ready when you can name your role and the one section you act from.

- **Installing for an owner:** follow [docs/install.md](docs/install.md) in order. After each command, report its real result to the owner in plain words.
- **Goal confirmation:** Muse confirms the goal from the owner's own words and runs `python scripts/board.py confirm-goal <target>/runs/<job>` after recording them verbatim; no other agent confirms it. An unconfirmed or changed goal blocks dispatch; tell the owner in plain words and wait.
- **Before dispatch:** `scripts/predispatch.py` must print ALLOW. After launch, verify the real lane with `scripts/supervision_watch.py` with `--readback`.
- **Done:** a package closes on evidence only: a Gate red on the base and green on the head, real command output, and a Return that `scripts/return_check.py` accepts. A report is a claim.
- **Talking to the owner:** plain words, outcomes and decisions. The owner does not read diffs. Who reads which file: [docs/reading-map.md](docs/reading-map.md).

## Where things live

| Path | What it holds |
|---|---|
| [AGENTS.md](AGENTS.md) | Rules for every agent; agents start here |
| [core/roles.md](core/roles.md), [core/flow.md](core/flow.md), [core/rules.md](core/rules.md) | The rulebook: who does what, in what order, under which rules |
| `scripts/` | The checks: `setup.py`, `init_project.py`, `board.py`, `predispatch.py`, `gate.py`, `ticket_lint.py`, `return_check.py`, `heartbeat.py`, `secret_scan.py`, `failure_card.py`, `evidence_card.py`, `proof_check.py`, `usage_picture.py`, `supervision_watch.py`, `lifecycle.py` |
| [cost_policy.yaml](cost_policy.yaml) | Dispatch cost and lane policy read by predispatch |
| [factory.plugin.json](factory.plugin.json), [docs/plugin-contract.md](docs/plugin-contract.md) | Plugin manifest and what a host may call |
| [TRUST.md](TRUST.md) | What Muse Factory reads, writes, and never does — read before Quick start |
| [adapter/config.example.yaml](adapter/config.example.yaml) | Template for your personal models, accounts and connections |
| [templates/](templates/) | Templates for plans, tickets, intent cards, Returns, boards and project documents |
| [examples/sample-project/](examples/sample-project/) | A small sample project |
| [docs/install.md](docs/install.md) | Full install guide |
| [docs/evidence.md](docs/evidence.md) | Evidence summary |
| [docs/run-ledger.md](docs/run-ledger.md) | Run ledger: events.jsonl, board report, automatic evidence and Failure Cards |

## Contributing

Muse Factory is developed through its own flow: changes are planned as packages, built on a work branch, verified by the scripts and tests, and delivered as one commit. Before proposing a change, read `AGENTS.md`, run `python -m pip install -r requirements-dev.txt`, then `python -m pytest -q`. Product direction lives in `docs/factory-v1/ROADMAP.md`.

## Licence

No open-source licence is granted yet.
