#!/usr/bin/env python3
"""Muse Factory lifecycle: deps disclosure, install/update/rollback/uninstall.

Run from anywhere:  python scripts/lifecycle.py [--root DIR] <command>
Root defaults to the repo root (parent of scripts/). Uninstall touches
only adapter/config.yaml, adapter/config.yaml.bak and its dated
config.yaml.bak-* copies — nothing else, ever.
"""
import argparse
import ast
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PARTS = ("adapter", "config.yaml")
BACKUP_PARTS = ("adapter", "config.yaml.bak")
UNINSTALL_TARGETS = (CONFIG_PARTS, BACKUP_PARTS)
DATED_BACKUP_GLOB = "config.yaml.bak-*"


def config_path(root):
    return Path(root).joinpath(*CONFIG_PARTS)


def backup_path(root):
    return Path(root).joinpath(*BACKUP_PARTS)


def dated_backup_path(root):
    """A new adapter/config.yaml.bak-YYYYMMDD-HHMMSS path (UTC), suffixed -1, -2... if taken."""
    adapter = Path(root) / "adapter"
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    path = adapter / f"config.yaml.bak-{stamp}"
    n = 1
    while path.exists():
        path = adapter / f"config.yaml.bak-{stamp}-{n}"
        n += 1
    return path


def backup_config(root):
    """Copy adapter/config.yaml to a dated backup and to .bak (overwrite).

    Return the plain .bak path or None when there is no config.
    """
    config, bak = config_path(root), backup_path(root)
    if not config.exists():
        return None
    shutil.copyfile(config, dated_backup_path(root))
    shutil.copyfile(config, bak)
    return bak


def restore_config(root):
    """Save the current config as a dated copy, then copy .bak over it.

    Return True if a backup existed.
    """
    bak, config = backup_path(root), config_path(root)
    if not bak.exists():
        return False
    if config.exists():
        shutil.copyfile(config, dated_backup_path(root))
    shutil.copyfile(bak, config)
    return True


def uninstall_targets(root):
    root = Path(root)
    targets = [root.joinpath(*parts) for parts in UNINSTALL_TARGETS]
    adapter = root / "adapter"
    if adapter.is_dir():
        targets.extend(sorted(adapter.glob(DATED_BACKUP_GLOB)))
    return targets


def detected_third_party(root):
    """Top-level imports in <root>/scripts that are neither stdlib nor local."""
    scripts = Path(root) / "scripts"
    if not scripts.is_dir():
        return []
    stdlib = getattr(sys, "stdlib_module_names", frozenset(sys.builtin_module_names))
    local = {p.stem for p in scripts.glob("*.py")}
    found = set()
    for path in scripts.glob("*.py"):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module.split(".")[0]]
            for name in names:
                if name not in stdlib and name not in local and name != "__future__":
                    found.add(name)
    return sorted(found)


def cmd_deps(root):
    v = sys.version_info
    print(f"Python: {v.major}.{v.minor}.{v.micro} ({sys.executable}) - requires Python >= 3.9")
    if v < (3, 9):
        print("WARNING: Python is below 3.9 - please upgrade.")
    print("Python standard library only; no pip packages required")
    third = detected_third_party(root)
    print("Third-party imports in scripts/: " + (", ".join(third) if third else "none detected"))
    git = shutil.which("git")
    print(f"git: {git}" if git else "git: not found (required)")
    return 0


def _run_setup(root, core):
    setup = Path(root) / "scripts" / "setup.py"
    if not setup.is_file():
        print(f"error: setup script not found: {setup}", file=sys.stderr)
        return 2
    cmd = [sys.executable, str(setup)] + (["--core"] if core else [])
    return subprocess.run(cmd).returncode


def cmd_install(root, core=False):
    bak = backup_config(root)
    if bak is not None:
        print(f"backed up: {bak}")
    return _run_setup(root, core)


def cmd_update(root, core=False):
    bak = backup_config(root)
    print(f"backed up: {bak}" if bak is not None else "no config to back up")
    return _run_setup(root, core)


def cmd_rollback(root):
    if restore_config(root):
        print(f"rolled back: {config_path(root)}")
        return 0
    print(f"error: no backup to roll back from: {backup_path(root)}", file=sys.stderr)
    return 2


def cmd_uninstall(root, dry_run=False):
    targets = uninstall_targets(root)
    if dry_run:
        for path in targets:
            print(f"would remove {path}")
        return 0
    for path in targets:
        if path.exists():
            path.unlink()
            print(f"removed {path}")
        else:
            print(f"absent {path}")
    print("remaining untouched: repo files outside adapter/config.yaml[.bak[-*]]")
    print("remaining untouched: runs/ job files (not deleted)")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="Muse Factory lifecycle")
    parser.add_argument("--root", default=str(DEFAULT_ROOT), help="repo root (default: parent of scripts/)")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("deps")
    for name in ("install", "update"):
        p = sub.add_parser(name)
        p.add_argument("--core", action="store_true", help="pass --core through to setup.py")
    sub.add_parser("rollback")
    p = sub.add_parser("uninstall")
    p.add_argument("--dry-run", action="store_true", help="print targets, delete nothing")
    args = parser.parse_args(argv)

    root = Path(args.root)
    if args.command == "deps":
        return cmd_deps(root)
    if args.command == "install":
        return cmd_install(root, args.core)
    if args.command == "update":
        return cmd_update(root, args.core)
    if args.command == "rollback":
        return cmd_rollback(root)
    return cmd_uninstall(root, args.dry_run)


if __name__ == "__main__":
    sys.exit(main())
