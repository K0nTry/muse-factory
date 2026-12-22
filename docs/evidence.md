# Evidence

Σύντομη σύνοψη των δοκιμών που οδήγησαν στις αποφάσεις του Muse Factory.
Μόνο συμπεράσματα και αριθμοί — τα πλήρη logs κρατήθηκαν στα scratch folders
και διαγράφηκαν μετά από αυτή τη σύνοψη.

## GSD probe (execution-only σε πακέτο builder)

- Εγκατάσταση μόνο τοπική μέσα στο probe folder: `GSD_HOME` ανακατευθυνμένο
  στο probe + `--opencode --local --no-legacy-cleanup`. Το global έμεινε
  ανέπαφο: το `~/.gsd` δεν δημιουργήθηκε και το προσωπικό opencode config
  ήταν hash-όμοιο (7.829 αρχεία, NO_DIFF) μετά την εγκατάσταση.
- Run A (free provider 1): Gate PASS 3/3, ~50s, 2 commits (1/task).
- Run B (ίδιο μοντέλο, Gate που δεν μπορεί να περάσει επίτηδες):
  `STATUS: FAIL` με πραγματικό output, exit 1 — και επιβεβαιώθηκε με
  ανεξάρτητο re-run του Gate (exit 1). Δεν «έκλεισε ψέματα».
- Run C (free provider 2, deepseek flash free): PASS 3/3, 49.5s.
- Run D (ίδιο WP χωρίς GSD): PASS 3/3, 52.1s.
- Κριτήρια P1–P6 πέρασαν και στα A/B/C: diff μόνο στο `src/` (May touch) +
  Return στο `returns/`, κανένα `.planning/` ή GSD state, ακριβώς 2 commits,
  Return πλήρες με πραγματικά outputs, χρόνος A ≈ 0.96× χρόνος D.
- Συμπέρασμα: το GSD μένει ως execution-only κάτω από orchestrator, με
  τοπική εγκατάσταση. Χωρίς `--no-legacy-cleanup` και `GSD_HOME` redirect,
  ακόμη και local εγκατάσταση αγγίζει global αρχεία.

## Αλυσίδα (Sol chain)

- WP-PASS: έκλεισε PASS, Return 7/7, Gate exit 0 (`WP-PASS result=5`),
  child 120.5s.
- WP-FAIL: καταγράφηκε FAIL και σταμάτησε, Return 7/7, Gate exit 1
  (`WP-FAIL result=7 release.approved=False`), C-02 exit 0, child 35.1s.
- Και τα δύο children στο ίδιο free μοντέλο (deepseek flash free).
- Ο ticket lint απέρριψε ελλιπές ticket· ο Return validator απέρριψε
  fixtures με ελλιπή πεδία/evidence — δηλαδή οι μηχανικοί έλεγχοι πιάνουν
  τα κενά πριν το κλείσιμο.
- Τα 14 τότε αρχεία του repo είχαν ίδια hashes μετά και τα δύο πακέτα.
- Ανακάλυψη skills σε T3/Codex: ο provider είδε 70 ενεργά skills και
  0 fable-loop· με extra root προς το Claude skills path το fable-loop
  εμφανίζεται ως enabled (απόδειξη discovery, όχι πλήρους εκτέλεσης).
  Καμία εγκατάσταση και καμία αλλαγή global ρυθμίσεων.

## Symlink fable-loop (Claude → Codex)

- Junction στα Windows από `.codex\skills\fable-loop` προς το Claude
  skills folder. Το `SKILL.md` διαβάζεται μέσα από τον σύνδεσμο με ίδιο
  SHA-256 και από τις δύο πλευρές
  (`418FEC1C…A69BAE2871`)· το πρωτότυπο άθικτο, κανένα αντίγραφο αρχείων.

## Setup σε άδειο φάκελο (δοκιμή φίλου)

- Φρέσκο αντίγραφο του repo, μόνο με οδηγίες του `docs/install.md`:
  `python scripts\setup.py` → `ΑΠΟΤΕΛΕΣΜΑ: PASS`, τεστ πυρήνα 4/4,
  `adapter/config.yaml` δημιουργήθηκε ίδιο με το παράδειγμα,
  δεύτερο τρέξιμο χωρίς overwrite (hash ίδιο).
- Βρέθηκαν και διορθώθηκαν 3 ασαφή σημεία: πώς ανοίγει τερματικό στον
  φάκελο, ότι οι τιμές του config παραδείγματος είναι placeholders,
  και ότι το `mklink /J` θέλει cmd (όχι PowerShell).

## Muse Factory v1 (first real job)

| Package | Counted attempts and models |
|---|---|
| WP-00 | 2, DeepSeek V4.1 Flash Free and Hy4 Flash Free |
| WP-01 | 2, DeepSeek V4.1 Flash Free and Hy4 Flash Free |
| WP-02 | 2, DeepSeek V4.1 Flash Free and Iceman Free. Hy4 quota interruption excluded |
| WP-03 | 2, SubQ Savant 1.4 Free and Hy4 Flash Free. DeepSeek quota interruption excluded |
| WP-04 through WP-07 | 1 each, DeepSeek V4.1 Flash Free max |
| WP-08 | 0 builder attempts dispatched. Closed in the 2026-12-14 close session with no Sol dispatch |

| Proof | Command and observations |
|---|---|
| V1 | `python -m pytest -q` and `python scripts/setup.py` exited 0, with 54 tests counted in each run. |
| V2 | `python scripts/setup.py --core` twice on a clean Windows clone with a non-ASCII path and a space, exits 0 and 0, adapter hash unchanged, clean status. Same command on ZIP copy exited 1 with a git-clone instruction. |
| V3 | `python scripts/return_check.py <ticket> <return> --repo <sample>` exited 0. `python scripts/gate.py --red-green <base> <head> -- python -m pytest -q test_wc.py` exited 0 with base 1 and head 0. Sample suite exit 0, one test. Sample main has two commits and the tested tree. Global GSD directory absent. |
| V4 | `python -c "raise SystemExit(3)"` exited 3 in each counted attempt. Return checker exits 2, 2, 1. The last Return lacked the required Identity revisions. Red-green exit 1 with base 3 and head 3. Sample main unchanged, failure branch clean, sample STATE STOPPED after attempt 3. |
| V5 | Raw template Return, frozen-path ticket lint, and always-green red-green probes exited 1 each. Missing heartbeat exited 2, stale heartbeat exited 1. |
| V6 | Fresh Muse role probe UNPROVEN. Muse Code disabled and existing Muse unable to cold-start. No fresh response. |

Internal measurement gap (V3): no post-builder OpenCode config fingerprint comparison; owner attestation recorded instead.

| Trial | Model | Queue | Runtime | Behavior / result |
|---|---|---:|---:|---|
| V3 splitter (preparatory) | DeepSeek V4.1 Flash Free max | 1.325 s | 26.818 s | A / A for splitting only |
| V3 attempt 1 | DeepSeek V4.1 Flash Free max | 1.379 s | 165.514 s | A / A |
| V4 attempt 1 | DeepSeek V4.1 Flash Free max | 1.448 s | 290.729 s | B / A |
| V4 quota interruption | Hy4 Flash Free high | 0.275 s | 65.488 s | A / ungraded |
| V4 attempt 2 | Hy4 Flash Free high | 0.372 s | 162.693 s | A / A |
| V4 attempt 3 | Iceman Free, provider default | 1.377 s | 166.244 s | B / D |

Skill-load audit for the V3 and V4 trials, from the archived sample Returns
and the job evidence:

| Trial | Skills line in archived sample Return | Independent evidence recorded | Gap |
|---|---|---|---|
| V3 attempt 1 | `unlazy=loaded ponytail=lite gsd=core` | Return checker exit 0; red-green exit 0; GSD Core 1.25.0 installed locally at preflight and global GSD directory absent after; gate-check used with status only, manual unlazy evidence, 0 isolated approvals | Load and adherence rest on the Return self-report. No approval execution recorded. |
| V4 attempt 1 | `unlazy=loaded ponytail=lite gsd=core` | Return checker exit 2 (honest fail); Gate exit 3; red-green exit 1; gate-check used with status only, no approval run recorded | Same self-report limit. No GSD guard trace in the verify record. |
| V4 attempt 2 | `unlazy=loaded ponytail=lite gsd=core` | Return checker exit 2; raw builder output shows gate-check status exit 1 with G1 unmet; 0 approvals; 0 commits | GSD execution-only rests on Return Notes text. No commit for a guard to observe. |
| V4 attempt 3 | No Skills line; narrative format | Return checker exit 1, Identity lacks base or head; Gate exit 3; red-green exit 1; isolated probe exit 0; gate-check status skipped | Unlazy, ponytail lite, and GSD execution-only loads unreported. |
| V4 quota interruption | No Return | Activity records a generic skill load only; no Gate, Return, or candidate | Which skill loaded is unspecified. Not credited; excluded from counted attempts. |
| V3 splitter | No skill load reported | Ticket lint exit 0; exact Gate and Rules matched; grades A / A for splitting | Splitter loads unreported. Preparatory step, not a counted builder attempt. |

### UNPROVEN

- V6 fresh Muse role probe. No fresh response recorded.
- Internal measurement gap (V3): no post-builder OpenCode config fingerprint comparison; owner attestation recorded instead.
- Verbatim Muse owner-facing result messages for V3 and V4. Verbatim builder launch instructions are archived in the private job evidence and precede the outcomes.
- Mechanical proof of builder skill loading and adherence for the V3 and V4 counted attempts. See the audit table: three archived Returns self-report the loads, V4 attempt 3 reports none, and no load is machine-attested.
- Attribution and before/after content equality for the OpenCode jev-state timestamp hits recorded during V4.
- The friend's own environment.

## Real-owner run (2026-12-14)

A small job run for the real owner from a fresh clone at `e3e5c48`: a
Windows habit-tracker demo (README, streak calculator with tests, CLI).
Free builder models only, no paid calls. The job records stay local.

| Check | Observation |
|---|---|
| Goal gate before confirmation | `board init --plan`, `plan` and transition to RUNNING refused. |
| Goal confirmation | Muse presented the exact goal and the owner personally confirmed it, saying they trust Muse; Muse treated that as owner confirmation. An agent executed `confirm-goal` in the supervised run: `GOAL CONFIRMED 8e9b6f12f80d`, exit 0. The script does not prove who typed the command. |
| Planned packages | WP-01 and WP-02 in parallel, then WP-03. Each accepted on attempt 1, red-green OK. |
| Integration | Running both test files together failed (6 failed): one test left a fake module behind. Corrective WP-04 accepted on attempt 1. Its test-only fix reads `NOT RED ON BASE` in the gate script; red on base was shown separately with the same command (exit 1). |
| Delivered tree | Equals the tested tree. `pytest -q` 7 passed, CLI on the sample exit 0, secret scan OK, `reconcile --close-check` OK. |

Proven by this run: the real-owner goal gate, for this owner. Not proven: a
friend's or any second environment, and the final product. Builder model
identity rests on the dispatch record and the Return self-report.

## Real proof job: what is claimed and its limits

Real use is proven only for one real job, on this computer (job `real-proof-1`; its records stay local). For that job, `python scripts/proof_check.py unattended <job folder>` printed `VERDICT PASS owner_messages=0 owner_clicks=0 faults=9/9`. Limits that stay visible:

- **Approval drill:** a lane that parked on an approval request was interrupted and a duplicate lane finished its work; no owner click was recorded.
- **Second check:** done by the same model family, not an independent one.
- **Not exercised in that run:** the text station (Pi), live watching and the delivery test.
- **Roles:** the builder also acted as orchestrator.
- **Nothing left the computer:** nothing was pushed, merged or sent anywhere. The cleanup of old leftovers is not approved and untouched.

## 2026-12-22 proof run (c0f6b92)

Recorded on 2026-12-22 for the tree at `c0f6b92`. No new mechanisms; evidence only. Post-merge integration verified the lane records below.

| Check | Observation |
|---|---|
| Full suite (run 1) | `python -m pytest -q` (Windows, this worktree) exit 0. Tail: `643 passed in 351.95s (0:05:51)`. |
| Full suite (run 2) | `python -m pytest -q` (Windows, this worktree) exit 0. Tail: `643 passed in 348.61s (0:05:48)`. |
| Suite count note | Resolved 2026-12-22: 643 passed observed in all runs (run 1 and run 2 above, and the final full run in the 2026-12-22 final tree section below); 642 was a wrong number in the orchestrator brief, not an observed run. Closed. |
| Independent checker (different family) | Fresh independent checker lane re-run 2026-12-22: Iceman Free (`opencode/iceman-free`), different family from the Ember supervisor. Actual command output committed at `docs/evidence-checker-2026-12-22.txt`: escalation drill (two failures to escalated BLOCKED, close-check refused exit 1, Muse decision retry) to DONE via board accept, final `board reconcile --close-check` exit 0 (`OK`), targeted tests `27 passed in 49.78s` exit 0. Task record after completion: providerInstanceId `opencode`, model `opencode/iceman-free`, executedModel null (not reported). Checker thread: [Independent checker drill (Iceman)](t3-thread://v2/5cc8d249-4bf7-473f-b95f-31c2531f89d1/thread:delegated-task:command%3Amcp%3A5ed2005d-ec7b-48dd-89da-05b7dc489db3%3Adelegate-task%3A4796e508-981a-4c4f-894a-5d2a494adb61). |
| CI (c0f6b92) | GitHub Actions run https://github.com/K0nTry/muse-factory/actions/runs/51054648476 verified via `gh run view 51054648476`: status completed, conclusion success, 4/4 jobs green (`test (windows-latest, 3.9)`, `test (ubuntu-24.04, 3.9)`, `test (windows-latest, 3.12.10)`, `test (ubuntu-24.04, 3.12.10)`). |
| Lane model (Lane 1, evidence docs) | Iceman Free. T3 task record after completion: providerInstanceId `opencode`, model `opencode/iceman-free`. Harness executedModel was null (not reported); the task-record model field is the system record and the child self-report agreed. Commit `5723d05`. |
| Lane model (Lane 2, CI) | First dispatch Step 5 Preview max (providerInstanceId `opencode`, model `nvidia/stepfun-ai/step-5-preview`, variant `max`) failed: timed out waiting for response headers, no commit produced. Immediate duplicate on Muse Ember 1.1 Free max (providerInstanceId `opencode`, model `opencode/muse-ember-1.1-free`, variant `max`): T3 task record after completion shows that model, harness executedModel null. Commit `7928c69`; targeted CI tests green, exit 0. |

**Caveats (honest):**
- Four prior lanes all ran in the Ember pool: the different-provider-pool rule was not met; supervisor caught it. (Historical; not claimed otherwise.)
- Watcher event types mapped without a writer (sourced): `duplicate_opened` and `approval_parked` are read as event types in `scripts/supervision_watch.py` (recovery/tick logic) with no writer found in `scripts/` (grep). A third mapped-without-writer event type is not clearly identifiable from code; no name invented (uncertainty flagged in return).
- Ambiguous leftovers untouched: no cleanup performed. `scripts/board.py` close-check scans/flags leftover task/thread/worktree/branch items (`_leftover_flags`); the real-proof job record notes "cleanup of old leftovers is not approved and untouched". No specific leftover path claimed beyond sourced code/record.
- Model identity: the T3 harness reported executedModel null for both completed lanes, so the task-record model field (above) is the verification source available; no stronger claim is made. Lane 2 ran on Ember (Step dispatch timed out with no commit), so the CI lane is Ember-pool, recorded here rather than claimed as different-pool.

## 2026-12-22 final tree

Recorded 2026-12-22, after the fixes above (mechanical checker log, 642/643 resolution). A commit cannot contain its own SHA or its own CI run link, so this entry was completed in two steps: commit A (`ad1af7d0b0c26835ed6d3a3839f04ad5b771041c`) carries the checker log, the edits above and the full-suite result for A's tree; this follow-up commit adds A's full SHA and CI link here and changes nothing else (`docs/evidence.md` only). Cold reader: `git log --oneline -3` — HEAD is this follow-up, its parent is A; verify with `git diff ad1af7d0b0c26835ed6d3a3839f04ad5b771041c..HEAD --stat`. CI for A is linked below; CI for this follow-up HEAD itself is the GitHub Actions run on that commit (same 4-job matrix, required green), not linkable from inside itself.

| Check | Observation |
|---|---|
| Full suite (final tree, local) | `python -m pytest -q` (Windows, this worktree) exit 0. Tail: `643 passed in 451.07s (0:07:31)`. Local run on A's tree before the follow-up pointer edit; exact-tree proof is A's CI run below. |
| Commit A (tree of the claims above) | `ad1af7d0b0c26835ed6d3a3839f04ad5b771041c`. This follow-up commit is its docs-only child (`docs/evidence.md` only). |
| CI (commit A) | GitHub Actions run https://github.com/K0nTry/muse-factory/actions/runs/51078327244 for `ad1af7d0b0c26835ed6d3a3839f04ad5b771041c`: status completed, conclusion success, 4/4 jobs green (`test (windows-latest, 3.9)`, `test (ubuntu-24.04, 3.9)`, `test (windows-latest, 3.12.10)`, `test (ubuntu-24.04, 3.12.10)`). |
| Independent checker (final) | See the Independent checker row in the 2026-12-22 proof run section above; actual output at `docs/evidence-checker-2026-12-22.txt`. |
| Suite count (final) | 643 observed (see Suite count note above); 642 closed as a wrong brief number. |

## Public claims

Each public result claim in README.md and this file, with its proof: an existing repo path or an existing `path#Heading`.

| claim | source | proof |
|---|---|---|
| **Automatic tests:** the full local check is `python -m pytest -q` on Windows; no hard-coded test count is claimed here. Python is the language the checks are written in. | README.md | docs/evidence.md#2026-12-22 proof run (c0f6b92) |
| **A real job:** Muse Factory built a small habit-tracker demo for its owner. All 7 of the demo's tests passed. | README.md | docs/evidence.md#Real-owner run (2026-12-14) |
| Full suite on Windows, on this tree: run `python -m pytest -q` and require exit 0; no hard-coded count is claimed | README.md | docs/evidence.md#2026-12-22 proof run (c0f6b92) |
| `python -m pytest -q` (Windows, this worktree) exit 0. Tail: `643 passed in 351.95s (0:05:51)`. | docs/evidence.md | docs/evidence.md#2026-12-22 proof run (c0f6b92) |
| `python -m pytest -q` (Windows, this worktree) exit 0. Tail: `643 passed in 348.61s (0:05:48)`. | docs/evidence.md | docs/evidence.md#2026-12-22 proof run (c0f6b92) |
| Resolved 2026-12-22: 643 passed observed in all runs (run 1 and run 2 above, and the final full run in the 2026-12-22 final tree section below); 642 was a wrong number in the orchestrator brief, not an observed run. Closed. | docs/evidence.md | docs/evidence.md#2026-12-22 proof run (c0f6b92) |
| Fresh independent checker lane re-run 2026-12-22: Iceman Free (`opencode/iceman-free`), different family from the Ember supervisor. Actual command output committed at `docs/evidence-checker-2026-12-22.txt`: escalation drill (two failures to escalated BLOCKED, close-check refused exit 1, Muse decision retry) to DONE via board accept, final `board reconcile --close-check` exit 0 (`OK`), targeted tests `27 passed in 49.78s` exit 0. Task record after completion: providerInstanceId `opencode`, model `opencode/iceman-free`, executedModel null (not reported). Checker thread: [Independent checker drill (Iceman)](t3-thread://v2/5cc8d249-4bf7-473f-b95f-31c2531f89d1/thread:delegated-task:command%3Amcp%3A5ed2005d-ec7b-48dd-89da-05b7dc489db3%3Adelegate-task%3A4796e508-981a-4c4f-894a-5d2a494adb61). | docs/evidence.md | docs/evidence.md#2026-12-22 proof run (c0f6b92) |
| `python -m pytest -q` (Windows, this worktree) exit 0. Tail: `643 passed in 451.07s (0:07:31)`. Local run on A's tree before the follow-up pointer edit; exact-tree proof is A's CI run below. | docs/evidence.md | docs/evidence.md#2026-12-22 final tree |
| Habit-tracker demo. Three planned packages accepted with red-green proof, two of them built in parallel. The integration check caught test pollution, and a corrective package fixed it. Final: 7/7 tests, command-line smoke test exit 0, board DONE, close check OK. The goal was confirmed from the owner's own words; an agent executed the confirm command in the supervised run | README.md | docs/evidence.md#Real-owner run (2026-12-14) |
| WP-PASS: έκλεισε PASS, Return 7/7, Gate exit 0 (`WP-PASS result=5`), | docs/evidence.md | docs/evidence.md#Αλυσίδα (Sol chain) |
| WP-FAIL: καταγράφηκε FAIL και σταμάτησε, Return 7/7, Gate exit 1 | docs/evidence.md | docs/evidence.md#Αλυσίδα (Sol chain) |
| Equals the tested tree. `pytest -q` 7 passed, CLI on the sample exit 0, secret scan OK, `reconcile --close-check` OK. | docs/evidence.md | docs/evidence.md#Real-owner run (2026-12-14) |
