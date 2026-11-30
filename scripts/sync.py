#!/usr/bin/env python3
"""Stamp plugin-ci templates into a Claude Code plugin repository.

Copies the caller CI workflow, Scorecard workflow, Dependabot config,
pre-commit config and scanner starter configs into a target repo, replacing
__PLUGIN_CI_SHA__ and __PLUGIN_CI_TAG__ with the plugin-ci commit and tag the
target should pin. Prints a unified diff for every file.

Safe by default: without --apply nothing is written (dry run), and an existing
file is never overwritten unless --force is given.

Standard library only; Python 3.9+.
"""

from __future__ import annotations

import argparse
import difflib
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = REPO_ROOT / "templates"

# (template file, destination relative to the target repo root)
MAPPING: list[tuple[str, str]] = [
    ("caller-ci.yml", ".github/workflows/ci.yml"),
    ("scorecard.yml", ".github/workflows/scorecard.yml"),
    ("dependabot.yml", ".github/dependabot.yml"),
    ("pre-commit-config.yaml", ".pre-commit-config.yaml"),
    ("skill-scanner-policy.yaml", ".skill-scanner-policy.yaml"),
    ("gitleaks.toml", ".gitleaks.toml"),
]

SHA_RE = re.compile(r"^[0-9a-f]{40}$")
TAG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


def _git(*args: str) -> str | None:
    try:
        out = subprocess.run(
            ["git", "-C", str(REPO_ROOT), *args],
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() or None


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="sync.py",
        description=(
            "Stamp plugin-ci templates into a plugin repo. Dry run by default; "
            "prints a unified diff per file."
        ),
        epilog=(
            "Files: "
            + ", ".join(dest for _, dest in MAPPING)
            + ". Example: scripts/sync.py ../secret-guard --sha <40-hex> --tag v1.0.0"
        ),
    )
    parser.add_argument("target", type=Path, help="path to the plugin repository root")
    parser.add_argument(
        "--sha",
        help="plugin-ci commit SHA to pin (default: HEAD of this checkout)",
    )
    parser.add_argument(
        "--tag",
        help="plugin-ci tag for the pin comment (default: exact tag on HEAD)",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--dry-run",
        dest="apply",
        action="store_false",
        help="show what would change without writing (default)",
    )
    mode.add_argument("--apply", dest="apply", action="store_true", help="write the files")
    parser.add_argument(
        "--force",
        action="store_true",
        help="overwrite files that already exist in the target",
    )
    parser.set_defaults(apply=False)
    return parser.parse_args(argv)


def resolve_pin(sha: str | None, tag: str | None) -> tuple[str, str]:
    sha = sha or _git("rev-parse", "HEAD")
    tag = tag or _git("describe", "--tags", "--exact-match", "HEAD")
    if not sha or not SHA_RE.match(sha):
        raise SystemExit(
            "error: need a full 40-character lowercase plugin-ci commit SHA "
            "(pass --sha, or run from a plugin-ci checkout with commits)"
        )
    if not tag or not TAG_RE.match(tag):
        raise SystemExit(
            "error: need a plugin-ci tag such as v1.0.0 (pass --tag, or check out a tagged commit)"
        )
    return sha, tag


def render(template: Path, sha: str, tag: str) -> str:
    text = template.read_text(encoding="utf-8")
    return text.replace("__PLUGIN_CI_SHA__", sha).replace("__PLUGIN_CI_TAG__", tag)


def write_atomic(dest: Path, content: str) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".sync-", dir=str(dest.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(content)
        os.replace(tmp, dest)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    target = args.target.resolve()
    if not target.is_dir():
        print(f"error: target {args.target} is not a directory", file=sys.stderr)
        return 2
    if target == REPO_ROOT:
        print("error: target is plugin-ci itself", file=sys.stderr)
        return 2
    sha, tag = resolve_pin(args.sha, args.tag)

    print(f"plugin-ci pin: {sha} ({tag})")
    print(f"target: {target}")
    print("mode: " + ("apply" if args.apply else "dry run (nothing is written)"))
    print()

    counts = {"create": 0, "update": 0, "unchanged": 0, "skipped": 0}
    for template_name, rel_dest in MAPPING:
        new = render(TEMPLATES / template_name, sha, tag)
        dest = target / rel_dest
        if dest.is_symlink():
            print(f"skip    {rel_dest}: is a symlink, refusing to touch it")
            counts["skipped"] += 1
            continue
        old = dest.read_text(encoding="utf-8") if dest.exists() else None
        if old == new:
            print(f"same    {rel_dest}")
            counts["unchanged"] += 1
            continue

        diff = difflib.unified_diff(
            [] if old is None else old.splitlines(keepends=True),
            new.splitlines(keepends=True),
            fromfile="/dev/null" if old is None else f"a/{rel_dest}",
            tofile=f"b/{rel_dest}",
        )
        if old is not None and not args.force:
            print(f"skip    {rel_dest}: exists and differs (use --force to overwrite)")
            counts["skipped"] += 1
        else:
            action = "create" if old is None else "update"
            verb = action if args.apply else f"would {action}"
            print(f"{verb}  {rel_dest}")
            counts[action] += 1
            if args.apply:
                write_atomic(dest, new)
        sys.stdout.writelines(diff)
        print()

    print(
        "summary: {create} create, {update} update, {unchanged} unchanged, "
        "{skipped} skipped".format(**counts)
    )
    if not args.apply and (counts["create"] or counts["update"]):
        print("dry run: re-run with --apply to write these files")
    return 0


if __name__ == "__main__":
    sys.exit(main())
