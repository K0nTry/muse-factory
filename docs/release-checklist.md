# Release checklist

Status: **not ready for public release.** A box is checked only after it was
verified; unchecked items block release. Public release beyond the supervised
local preview waits on the owner licence decision.

## Code

- [x] Full test suite green: run `python -m pytest -q` and require exit 0
  (no hard-coded test count is recorded here).
- [x] Secret scan clean: `python scripts/secret_scan.py` ->
  `OK: scanned 89 files, no secrets found` (tracked files, 2026-12-15).
- [ ] Re-run both checks on the exact release commit.

## Docs

- [x] `README.md` current: prototype warning, TRUST before Quick start,
  licence pending.
- [x] `TRUST.md` current: Licence section says decision pending, no
  open-source licence granted.
- [x] `PRIVACY.md` final v1 wording (no `DRAFT` marker); zero-telemetry and
  no-network claims match `scripts/` imports.
- [x] `SUPPORT.md` final v1 wording (no `DRAFT` marker): GitHub Issues only,
  best-effort, latest version only, no response time promised.
- [x] `ONBOARD.md` current: 5 steps, Windows-first, goal confirmation is
  done by Muse from the owner's own words.
- [ ] Confirm all five documents again on the exact release commit.

## Sharing

- [x] Evidence output is redacted: `scripts/evidence_card.py` verified on a
  sample Return (2026-12-15) — secrets and Windows user paths replaced,
  redaction footer added.
- [ ] Read any card yourself before sharing (redaction is best-effort pattern
  matching, not a guarantee) and share only by owner action; Muse Factory uploads
  nothing.

## Licence decision — PENDING owner/Muse

- [ ] **PENDING owner/Muse:** public release beyond preview requires owner
  licence decision. No open-source licence is granted yet (`README.md`, `TRUST.md`
  Licence). Do not publish `LICENSE` or `NOTICE` or claim Apache/any licence until
  the owner/Muse confirms.

## Cold-owner kit

- [x] `cold-owner-kit/` is parked and inactive: `cold-owner-kit/PARKED.md`
  says do not send yet; inactive until the owner activates it.
- [ ] Activation and sending to foreign setups — owner decision, not done.
