"""Starter docs and job skeleton: init-project/init-job/check-project."""
import argparse, re, sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PROJECT_DOCS = ('GOAL.md', 'ROADMAP.md', 'DESIGN.md', 'DECISIONS.md', 'STATE.md')
HEADER = '| WP | Status | Wave | Depends on | Conflicts with | Owner | Attempt | Updated | Note | Ticket |'
SEPARATOR = '| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |'
BOARD_TEXT = '# BOARD\n\n' + HEADER + '\n' + SEPARATOR + '\n'
# Template tokens are uppercase (<PROJECT_NAME>); lowercase <n>/<job> is prose.
TOKEN_RE = re.compile(r'<[A-Z][A-Z0-9_-]*>')
WORD_RE = re.compile(r'\bPLACEHOLDER\b')
HEADING_RE = re.compile(r'^#{1,2}\s+(.+?)\s*$')
JOB_NAME_RE = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]*')


def _copy_never_overwrite(src, dst, label):
    if dst.exists():
        print(f'existing: {label}')
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(src.read_bytes())
    print(f'created: {label}')


def _write_never_overwrite(text, dst, label):
    if dst.exists():
        print(f'existing: {label}')
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(text, encoding='utf-8')
    print(f'created: {label}')


def cmd_init_project(args):
    sources = [REPO / 'templates' / 'project' / name for name in PROJECT_DOCS]
    missing = [p for p in sources if not p.is_file()]
    if missing:
        for p in missing:
            print(f'error: template missing: {p}', file=sys.stderr)
        return 2
    target = Path(args.target)
    for src in sources:
        _copy_never_overwrite(src, target / 'docs' / src.name, f'docs/{src.name}')
    return 0


def _valid_job_name(name):
    """One safe path component: alnum first, then letters/digits/._-
    (no separators, no drive, no '..' component), non-empty."""
    if not name or not JOB_NAME_RE.fullmatch(name):
        return False
    if '..' in name:
        return False
    return True


def cmd_init_job(args):
    job = args.job
    if not _valid_job_name(job):
        print(f'error: invalid job name: {job!r}; expected '
              '[A-Za-z0-9][A-Za-z0-9._-]* with no path separators or ".."',
              file=sys.stderr)
        return 2
    plan_src = REPO / 'templates' / 'PLAN.md'
    state_src = REPO / 'templates' / 'STATE.md'
    missing = [p for p in (plan_src, state_src) if not p.is_file()]
    if missing:
        for p in missing:
            print(f'error: template missing: {p}', file=sys.stderr)
        return 2
    target = Path(args.target)
    job_dir = target / 'runs' / job
    runs_root = (target / 'runs').resolve()
    resolved = job_dir.resolve()
    if resolved == runs_root or not resolved.is_relative_to(runs_root):
        print(f'error: invalid job path: {job!r} (escapes runs/)',
              file=sys.stderr)
        return 2
    job_rel = Path(job).as_posix().strip('/')
    for name in ('tickets', 'returns', 'evidence', 'rejected'):
        (job_dir / name).mkdir(parents=True, exist_ok=True)
    _copy_never_overwrite(plan_src, job_dir / 'PLAN.md', f'runs/{job_rel}/PLAN.md')
    _copy_never_overwrite(state_src, job_dir / 'STATE.md', f'runs/{job_rel}/STATE.md')
    _write_never_overwrite(BOARD_TEXT, job_dir / 'BOARD.md', f'runs/{job_rel}/BOARD.md')
    return 0


def _headings(path):
    out = set()
    for line in path.read_text(encoding='utf-8', errors='replace').splitlines():
        m = HEADING_RE.match(line.strip())
        if m:
            out.add(m.group(1).rstrip('#').strip())
    return out


def _clean_ref(s):
    return s.strip().strip('`').strip('"').strip("'").strip()


def _reads_refs(plan_path):
    refs, in_reads = [], False
    for raw in plan_path.read_text(encoding='utf-8', errors='replace').splitlines():
        stripped = raw.strip()
        if stripped in ('Reads:', 'Read:') or stripped.startswith(('Reads: ', 'Read: ')):
            in_reads = True
            rest = stripped.split(':', 1)[1].strip()
            if rest.startswith('- '):
                refs.append(_clean_ref(rest[2:]))
            continue
        if in_reads:
            if stripped.startswith('- '):
                refs.append(_clean_ref(stripped[2:]))
            elif stripped:
                in_reads = False
    return refs


def cmd_check_project(args):
    target = Path(args.target)
    errors = []
    for name in PROJECT_DOCS:
        label = f'docs/{name}'
        path = target / 'docs' / name
        if not path.is_file():
            errors.append(f'missing: {label}')
            continue
        text = path.read_text(encoding='utf-8', errors='replace')
        for marker in TOKEN_RE.findall(text):
            errors.append(f'placeholder: {label}: {marker}')
        if WORD_RE.search(text):
            errors.append(f'placeholder: {label}: PLACEHOLDER')
    plans = sorted(target.glob('runs/*/PLAN.md')) + sorted(target.glob('runs/*/tickets/*.md'))
    job_plan = target / 'job' / 'PLAN.md'
    if job_plan.is_file():
        plans.append(job_plan)
    for plan in plans:
        try:
            plan_label = plan.relative_to(target).as_posix()
        except ValueError:
            plan_label = str(plan)
        for ref in _reads_refs(plan):
            ref_path, sep, heading = ref.partition('#')
            dest = target / ref_path.strip()
            if not dest.is_file():
                errors.append(f'bad-reads: {plan_label}: {ref} (missing file)')
                continue
            if sep and heading.strip() not in _headings(dest):
                errors.append(f'bad-reads: {plan_label}: {ref} (missing heading)')
    if errors:
        print('\n'.join(errors))
        return 1
    print('OK')
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description='Project starter docs and job skeleton.')
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('init-project')
    p.add_argument('target')
    p = sub.add_parser('init-job')
    p.add_argument('target')
    p.add_argument('job')
    p = sub.add_parser('check-project')
    p.add_argument('target')
    args = parser.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass
    if args.command == 'init-project':
        return cmd_init_project(args)
    if args.command == 'init-job':
        return cmd_init_job(args)
    return cmd_check_project(args)


if __name__ == '__main__':
    sys.exit(main())