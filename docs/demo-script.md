# Demo script (5 minutes)

Presenter script for a live walkthrough on Windows (PowerShell), from the
Muse Factory folder. Every command below was run for real on 2026-12-15; the
`EXPECT` blocks show the verified output shape (timestamps and percentages
vary by machine and time).

## 1. Usage guard picture (~20 s)

**SAY:** "Before dispatching work, Muse Factory shows what the local provider
caches report: used, remaining, reset and how fresh the reading is. No account
ids, no tokens, no session content — and a missing source prints UNKNOWN
instead of inventing a number."

**RUN:**

```powershell
python scripts/usage_picture.py
```

**EXPECT:** exit 0 and one line per window with used, remaining, reset, as_of,
age and FRESH/STALE, for example:

```text
claude five_hour: used 12.6% remaining 87.4% reset 2026-12-15T17:40:00+00:00 as_of <time> age <seconds> FRESH
codex primary_5h: used 1.0% remaining 99.0% reset 2026-12-15T17:55:40+00:00 as_of <time> age <seconds> FRESH
```

A reading older than 15 minutes, or whose reset has passed, prints STALE. A
missing source prints UNKNOWN — no number is invented; exit 2 when no source
can be read. `--json` prints the same picture as JSON; `--guard` prints the
predispatch `ALLOW|BLOCK|UNKNOWN` verdicts from the same picture.

## 2. Dependency check (~10 s)

**SAY:** "Muse Factory needs only Python and git — no pip packages. This checks
the scripts' imports and the toolchain."

**RUN:**

```powershell
python scripts/lifecycle.py deps
```

**EXPECT:** exit 0:

```text
Python: 3.12.10 (<path to python.exe>) - requires Python >= 3.9
Python standard library only; no pip packages required
Third-party imports in scripts/: none detected
git: <path to git.exe>
```

## 3. Init a throwaway project and job (~15 s)

**SAY:** "A new project starts from five starter docs; a job gets its own
local folder under `runs/<job>/`. Nothing is overwritten."

**RUN:**

```powershell
$demo = Join-Path $env:TEMP 'factory-demo'
Remove-Item -Recurse -Force $demo -ErrorAction SilentlyContinue
python scripts/init_project.py init-project "$demo\project"
python scripts/init_project.py init-job "$demo\project" demo
python scripts/init_project.py check-project "$demo\project"
```

**EXPECT:** exit 0 for the two init commands:

```text
created: docs/GOAL.md
created: docs/ROADMAP.md
created: docs/DESIGN.md
created: docs/DECISIONS.md
created: docs/STATE.md
created: runs/demo/PLAN.md
created: runs/demo/STATE.md
created: runs/demo/BOARD.md
```

`check-project` lists the unfilled template placeholders and exits 1, for
example:

```text
placeholder: docs/GOAL.md: <PROJECT_OWNER>
placeholder: docs/DESIGN.md: <MODULE_OR_COMPONENT>
```

## 4. Goal gate refusal + Failure Card (~20 s)

**SAY:** "Before Muse confirms the goal from the owner's own words, the board refuses to start.
When a Gate fails, a Failure Card says what failed, what to do now, and what
to copy for help."

**RUN — board refusal:**

```powershell
python scripts/board.py init --plan "$demo\project\runs\demo\PLAN.md" "$demo\project\runs\demo"
```

**EXPECT:** exit 2 and on stderr:

```text
GOAL GATE: GOAL-REQUEST.md missing
```

**RUN — Failure Card:**

```powershell
python scripts/failure_card.py --title "GATE RED" --failed "gate.py: base exit=1 head exit=1 (NOT GREEN ON HEAD)" --now "Fix impl.VALUE to 2 and rerun the gate" --help "See core/flow.md"
```

**EXPECT:** exit 0:

```text
# Failure Card: GATE RED

## 1. What failed
gate.py: base exit=1 head exit=1 (NOT GREEN ON HEAD)

## 2. What you do now
Fix impl.VALUE to 2 and rerun the gate

## 3. Copy this if you want help
```text
Failure Card: GATE RED
What failed: gate.py: base exit=1 head exit=1 (NOT GREEN ON HEAD)
What you do now: Fix impl.VALUE to 2 and rerun the gate
Help: See core/flow.md
```
```

## 5. Gate red before, green after (~20 s)

**SAY:** "This is the proof rule. The same test runs against the code before
the change and after it: it must fail on the base commit and pass on the
head commit."

**RUN:** (temp git repo: base has `VALUE = 1`, head has `VALUE = 2`; the
`gate.py` path is absolute because the gate runs inside the temp repo)

```powershell
$factory = (Get-Location).Path
$repo = "$demo\repo"
New-Item -ItemType Directory -Path $repo | Out-Null
git -C $repo init -q
Set-Content -Path "$repo\impl.py" -Value 'VALUE = 1'
git -C $repo add impl.py
git -C $repo -c user.name=demo -c user.email=demo@example.invalid commit -q -m base
$base = (git -C $repo rev-parse HEAD).Trim()
Set-Content -Path "$repo\impl.py" -Value 'VALUE = 2'
git -C $repo add impl.py
git -C $repo -c user.name=demo -c user.email=demo@example.invalid commit -q -m head
$head = (git -C $repo rev-parse HEAD).Trim()
Push-Location $repo
python "$factory\scripts\gate.py" --red-green $base $head -- python -c "import impl; assert impl.VALUE == 2"
Pop-Location
```

**EXPECT:** exit 0:

```text
base exit=1
head exit=0
RED-GREEN: OK
```

## 6. Supervision snapshot (~10 s)

**SAY:** "The watcher reads the local OpenCode session database, read-only,
and prints one state line per recent session — so a stalled or unfinished
session is visible."

**RUN:**

```powershell
python scripts/supervision_watch.py --once --limit 3
```

**EXPECT:** exit 0 and up to 3 lines of the form
`EVENT <STATE> <session-id> <short title>`, for example:

```text
EVENT RUNNING ses_<id> <short title>
EVENT FINISH ses_<id> <short title>
```

States: `RUNNING`, `FINISH`, `FAILED`, `INTERRUPTED`, `STALL`,
`PENDING-QUESTION`, `IDLE-UNKNOWN`. A missing database exits 2.

## 7. Redacted evidence card (~20 s)

**SAY:** "To share a result, Muse Factory builds a small evidence card from the
Return and redacts secrets and Windows user paths. Muse Factory itself uploads
nothing — you decide if and where to share it."

**RUN:**

```powershell
@'
# Return WP-01
STATUS: PASS
Attempt: 1 of 2
Identity: branch=main base=0000000 head=1111111
Skills: unlazy=loaded ponytail=lite gsd=lite
Commits:
- 1111111 set impl.VALUE to 2
Gate: python -c "import impl; assert impl.VALUE == 2"
exit=0
Checks:
- C-01: PASS python -c "import impl; assert impl.VALUE == 2" exit=0
Files:
- impl.py
UNCHECKED: none
Notes: red on base, green on head; log in C:\Users\demo\app.log
'@ | Set-Content "$demo\WP-01.md"
python scripts/evidence_card.py "$demo\WP-01.md"
```

**EXPECT:** exit 0; the Windows user path is redacted to `~`:

```text
# Evidence Card - WP-01
Verdict: PASS
Gate: python -c "import impl; assert impl.VALUE == 2" (exit 0)
Checks: 1 passed, 0 failed
Files changed: 1
- impl.py
Attempts: 1 of 2
Notes: red on base, green on head; log in ~\app.log
Redacted for sharing: secrets and personal paths removed. Verify against the original Return/gate output.
```

## Clean up

```powershell
Remove-Item -Recurse -Force $demo
```
