"""Run one Gate command, report exit code and last lines. Red-before-green is
checked by the orchestrator running this on base (must fail) and head (must pass).

Phase 1 (D6/D7): a missing or empty command is a usage error (exit 2), never a
run; multiple command arguments pass as a list (no shell); a single string stays
a shell string on purpose (npm-style commands need it on Windows); the timeout
is a parameter (--timeout N), not a fixed 60s constant."""
import shutil, subprocess, sys, tempfile
from pathlib import Path

MAX_TAIL = 40


def _tail(out):
    return '\n'.join((out or '').splitlines()[-MAX_TAIL:])


def run_gate(command, cwd='.', timeout=60):
    try:
        proc = subprocess.run(command, shell=isinstance(command, str), cwd=cwd,
                              capture_output=True, text=True, encoding='utf-8',
                              errors='replace', timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        out, err = exc.output or '', exc.stderr or ''
        if isinstance(out, bytes):
            out = out.decode('utf-8', 'replace')
        if isinstance(err, bytes):
            err = err.decode('utf-8', 'replace')
        return 124, f'TIMEOUT after {timeout}s\n' + _tail(out + '\n' + err)
    return proc.returncode, _tail((proc.stdout or '') + '\n' + (proc.stderr or ''))


def _git(repo, *args):
    return subprocess.run(['git', '-C', repo, *args], capture_output=True, text=True,
                          encoding='utf-8', errors='replace')


def _sync_tests(head_wt, base_wt, names):
    for name in names:
        src, dst = Path(head_wt) / name, Path(base_wt) / name
        if src.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(src.read_text(encoding='utf-8'), encoding='utf-8')
        elif dst.exists():
            dst.unlink()


def red_green(base, head, command, repo='.', timeout=60):
    """Prove the Gate fails on base and passes on head, in throwaway worktrees.
    Head's committed test bytes are copied into the base worktree so the new
    tests run against base code; the caller's checkout, branch and index stay
    untouched."""
    repo = str(Path(repo).resolve())
    names = _git(repo, 'diff', '--no-renames', '--name-only', '-z', base, head)
    if names.returncode != 0:
        raise RuntimeError(names.stderr.strip() or 'git diff failed')
    test_files = [name for name in names.stdout.split('\0') if name and Path(name).match('test_*.py')]
    tmp = tempfile.mkdtemp(prefix='gate-red-green-')
    base_wt, head_wt = str(Path(tmp) / 'base'), str(Path(tmp) / 'head')
    try:
        for wt, ref in ((base_wt, base), (head_wt, head)):
            added = _git(repo, 'worktree', 'add', '--detach', wt, ref)
            if added.returncode != 0:
                raise RuntimeError(added.stderr.strip() or 'git worktree add failed')
        _sync_tests(head_wt, base_wt, test_files)
        base_code, _ = run_gate(command, cwd=base_wt, timeout=timeout)
        head_code, _ = run_gate(command, cwd=head_wt, timeout=timeout)
    finally:
        for wt in (base_wt, head_wt):
            _git(repo, 'worktree', 'remove', '--force', wt)
        shutil.rmtree(tmp, ignore_errors=True)
    if base_code == 0:
        verdict = 'NOT RED ON BASE'
    elif head_code != 0:
        verdict = 'NOT GREEN ON HEAD'
    else:
        verdict = 'OK'
    return base_code, head_code, verdict


def _empty_command(command):
    if isinstance(command, str):
        return not command.strip()
    return not command or not all(str(part).strip() for part in command)


if __name__ == '__main__':
    args = sys.argv[1:]
    timeout = 60
    if args[:1] == ['--timeout']:
        if len(args) < 2 or not args[1].isdigit():
            print('usage: gate.py [--timeout N] COMMAND... | --red-green BASE HEAD -- COMMAND...',
                  file=sys.stderr)
            sys.exit(2)
        timeout = int(args[1])
        args = args[2:]
    if args[:1] == ['--red-green']:
        usage = 'usage: gate.py --red-green BASE HEAD -- COMMAND...'
        if '--' not in args:
            print(usage, file=sys.stderr)
            sys.exit(2)
        sep = args.index('--')
        refs, cmd_args = args[1:sep], args[sep + 1:]
        if '--timeout' in refs:
            i = refs.index('--timeout')
            if i + 1 >= len(refs) or not refs[i + 1].isdigit():
                print(usage, file=sys.stderr)
                sys.exit(2)
            timeout = int(refs[i + 1])
            del refs[i:i + 2]
        if len(refs) != 2 or not cmd_args:
            print(usage, file=sys.stderr)
            sys.exit(2)
        command = cmd_args[0] if len(cmd_args) == 1 else cmd_args
        if _empty_command(command):
            # B6b: an empty command is a usage error, never run as a command.
            print(usage, file=sys.stderr)
            sys.exit(2)
        base_code, head_code, verdict = red_green(refs[0], refs[1], command,
                                                  timeout=timeout)
        print(f'base exit={base_code}')
        print(f'head exit={head_code}')
        print(f'RED-GREEN: {verdict}')
        sys.exit(0 if verdict == 'OK' else 1)
    # Bare mode (D6/D7): a missing or empty command is a usage error (exit 2);
    # a single argument stays a shell string, multiple arguments pass as a list.
    if not args:
        print('usage: gate.py [--timeout N] COMMAND... | --red-green BASE HEAD -- COMMAND...',
              file=sys.stderr)
        sys.exit(2)
    command = args[0] if len(args) == 1 else args
    if _empty_command(command):
        print('usage: gate.py [--timeout N] COMMAND... | --red-green BASE HEAD -- COMMAND...',
              file=sys.stderr)
        sys.exit(2)
    code, tail = run_gate(command, timeout=timeout)
    print(tail)
    print(f'exit={code}')
    sys.exit(code)