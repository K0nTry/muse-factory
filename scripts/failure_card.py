#!/usr/bin/env python3
"""Build a Failure Card: three fields, secrets and Windows user paths redacted."""
import argparse
import re
import sys
from pathlib import Path

USAGE = "usage: failure_card.py --title T --failed F --now N --help H [--out FILE]"

# Split literals so this file does not contain the PEM marker secret_scan looks for.
_PEM_BEGIN = "-----BEGIN "
_PEM_END = "-----END "
_PEM_KEY = "PRIVATE KEY-----"
_PEM_HEAD = _PEM_BEGIN + r"[A-Z0-9 ]*" + _PEM_KEY

# One shared list: failure_card redacts with it, secret_scan imports it.
SECRET_PATTERNS = [
    ("private_key", re.compile(_PEM_HEAD)),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("github_token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b|\bgithub_pat_[A-Za-z0-9_]{20,}\b")),
    ("sk_key", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b")),
    ("slack_token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("bearer_token", re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{10,}")),
]

PEM_RE = re.compile(
    _PEM_HEAD + r".*?(?:" + _PEM_END + r"[A-Z0-9 ]*" + _PEM_KEY + r"|\Z)",
    re.S,
)
SECRET_RE = re.compile(
    r"(?i)(?<![A-Za-z0-9])(api[_-]?key|token|password|secret|authorization)"
    r"(?![A-Za-z0-9])(\s*[:=]\s*)[^\n]*"
)
EMAIL_RE = re.compile(r"(?i)\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
POSIX_HOME_RE = re.compile(r"(?i)/(?:home|Users)/[^/\s\"'<>|]+")
WINDOWS_USER_RE = re.compile(r"(?i)\b[A-Za-z]:[\\/]Users[\\/][^\\/\s\"'<>|]+")


def redact(text):
    text = PEM_RE.sub("[redacted]", text)
    text = SECRET_RE.sub(r"\1\2[redacted]", text)
    for _, pattern in SECRET_PATTERNS:
        text = pattern.sub("[redacted]", text)
    text = EMAIL_RE.sub("[redacted]", text)
    text = POSIX_HOME_RE.sub("~", text)
    return WINDOWS_USER_RE.sub("~", text)


def render(title, failed, now, help_text):
    t, f, n, h = (redact(x) for x in (title, failed, now, help_text))
    return (
        f"# Failure Card: {t}\n\n"
        f"## 1. What failed\n{f}\n\n"
        f"## 2. What you do now\n{n}\n\n"
        f"## 3. Copy this if you want help\n```text\n"
        f"Failure Card: {t}\n"
        f"What failed: {f}\n"
        f"What you do now: {n}\n"
        f"Help: {h}\n```\n"
    )


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Build a Failure Card with redacted secrets and paths.",
        usage="failure_card.py --title T --failed F --now N --help H [--out FILE]",
        add_help=False,
    )
    parser.add_argument("--title", required=True)
    parser.add_argument("--failed", required=True)
    parser.add_argument("--now", required=True)
    parser.add_argument("--help", required=True, dest="help_text")
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    for name in ("title", "failed", "now", "help_text"):
        if not getattr(args, name).strip():
            print(USAGE, file=sys.stderr)
            flag = "help" if name == "help_text" else name
            print(f"error: --{flag} must be non-empty", file=sys.stderr)
            return 2
    card = render(args.title, args.failed, args.now, args.help_text)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    print(card, end="")
    if args.out:
        Path(args.out).write_text(card, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
