#!/usr/bin/env python3
"""Stamp plugin-ci templates into a Claude Code plugin repository.

Copies the caller CI workflow, Scorecard workflow, Dependabot config,
pre-commit config, scanner starter configs, a ruff config and an
.editorconfig into a target repo, replacing __PLUGIN_CI_SHA__ and
__PLUGIN_CI_TAG__ with the plugin-ci commit and tag the target should pin.
Prints a unified diff for every file.

Safe by default: without --apply nothing is written (dry run), and an existing
file is never overwritten unless --force is given. `.editorconfig` is never
overwritten, and `ruff.toml` is only written when the target has no ruff
configuration at all.

--update-pins moves an already-stamped repo to another plugin-ci release: it
rewrites only the plugin-ci pins (`alexaiarchitect/plugin-ci/...@<sha> # <tag>`
in .github/workflows/*.yml, the plugin-ci `rev:` line in
.pre-commit-config.yaml and the release named in that file's header comment)
and leaves every other line alone. It then lists the stamped files the repo
does not have, and warns when the repo's ruff config lets `ruff format`
rewrite Markdown.

Standard library only; Python 3.9+.
"""

from __future__ import annotations

import argparse
import difflib
import os
import re
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

try:
    import tomllib  # Python 3.11+
except ImportError:  # Python 3.9 and 3.10: a small fallback parser is used
    tomllib = None

REPO_ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = REPO_ROOT / "templates"

# How an existing destination is treated.
NORMAL = "normal"  # overwritten only with --force
NEVER_OVERWRITE = "never-overwrite"  # created when missing, never replaced
IF_NO_RUFF_CONFIG = "if-no-ruff-config"  # created only when ruff is not configured

# (template file, destination relative to the target repo root, rule)
MAPPING: list[tuple[str, str, str]] = [
    ("caller-ci.yml", ".github/workflows/ci.yml", NORMAL),
    ("scorecard.yml", ".github/workflows/scorecard.yml", NORMAL),
    ("dependabot.yml", ".github/dependabot.yml", NORMAL),
    ("pre-commit-config.yaml", ".pre-commit-config.yaml", NORMAL),
    ("skill-scanner-policy.yaml", ".skill-scanner-policy.yaml", NORMAL),
    ("skill_scannerrc.json", ".skill_scannerrc.json", NORMAL),
    ("gitleaks.toml", ".gitleaks.toml", NORMAL),
    ("ruff.toml", "ruff.toml", IF_NO_RUFF_CONFIG),
    ("editorconfig", ".editorconfig", NEVER_OVERWRITE),
]

SHA_RE = re.compile(r"^[0-9a-f]{40}$")
SHORT_SHA_RE = re.compile(r"^[0-9a-fA-F]{4,39}$")
TAG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")

# `uses: alexaiarchitect/plugin-ci/<path>@<40-hex> # <tag>` in a workflow.
WORKFLOW_PIN_RE = re.compile(
    r"(?P<head>alexaiarchitect/plugin-ci/[^\s@]+@)(?P<sha>[0-9a-f]{40})"
    r"(?P<sep>[ \t]+#[ \t]*)(?P<tag>\S+)"
)
# `- repo: https://github.com/alexaiarchitect/plugin-ci` in .pre-commit-config.yaml.
PRECOMMIT_REPO_RE = re.compile(
    r"^\s*-?\s*repo:\s*['\"]?https://github\.com/alexaiarchitect/plugin-ci(?:\.git)?/?['\"]?"
    r"\s*(?:#.*)?$"
)
ANY_REPO_RE = re.compile(r"^\s*-?\s*repo:\s")
# `rev: <40-hex> # frozen: <tag>`; the comment may be missing.
PRECOMMIT_REV_RE = re.compile(
    r"^(?P<head>\s*rev:\s*)['\"]?(?P<sha>[0-9a-f]{40})['\"]?"
    r"(?:[ \t]+#[ \t]*frozen:[ \t]*\S+)?[ \t]*$"
)
# The stamped header names the template release it came from:
# `# alexaiarchitect/plugin-ci templates/pre-commit-config.yaml (v0.2.0).`
PRECOMMIT_HEADER_RE = re.compile(
    r"^(?P<head>#[ \t]*alexaiarchitect/plugin-ci templates/pre-commit-config\.yaml[ \t]*\()"
    r"(?P<tag>[^()\s]+)(?P<tail>\).*)$"
)
HEADER_LINES = 5  # the header comment is searched for in this many lines only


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
            "Stamp plugin-ci templates into a plugin repo, or with --update-pins "
            "move its plugin-ci pins to another release. Dry run by default "
            "(nothing is written without --apply); prints a unified diff per file."
        ),
        epilog=(
            "Files: "
            + ", ".join(dest for _, dest, _ in MAPPING)
            + ". Example: scripts/sync.py ../secret-guard --sha <40-hex> --tag v0.3.0"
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
    kind = parser.add_mutually_exclusive_group()
    kind.add_argument(
        "--force",
        action="store_true",
        help="overwrite stamped files that already exist (never .editorconfig or ruff.toml)",
    )
    kind.add_argument(
        "--update-pins",
        action="store_true",
        help=(
            "only rewrite the plugin-ci pins in .github/workflows/*.yml, and the "
            "plugin-ci rev and header release in .pre-commit-config.yaml; every "
            "other line stays"
        ),
    )
    parser.set_defaults(apply=False)
    return parser.parse_args(argv)


def resolve_pin(sha: str | None, tag: str | None) -> tuple[str, str]:
    sha = sha or _git("rev-parse", "HEAD")
    tag = tag or _git("describe", "--tags", "--exact-match", "HEAD")
    if not sha or not SHA_RE.match(sha):
        hint = ""
        if sha and SHORT_SHA_RE.match(sha):
            hint = (
                f"; {sha} looks like a short SHA, get the full one with "
                f"`git rev-parse {sha}` in plugin-ci"
            )
        raise SystemExit(
            "error: need a full 40-character lowercase plugin-ci commit SHA "
            "(pass --sha, or run from a plugin-ci checkout with commits)" + hint
        )
    if not tag or not TAG_RE.match(tag):
        raise SystemExit(
            "error: need a plugin-ci tag such as v0.3.0 (pass --tag, or check out a tagged commit)"
        )
    return sha, tag


def render(template: Path, sha: str, tag: str) -> str:
    text = template.read_text(encoding="utf-8")
    return text.replace("__PLUGIN_CI_SHA__", sha).replace("__PLUGIN_CI_TAG__", tag)


def _new_file_mode() -> int:
    """0666 minus the process umask: the mode `open()` gives a new file."""
    umask = os.umask(0)
    os.umask(umask)
    return 0o666 & ~umask


def write_atomic(dest: Path, content: str) -> None:
    """Replace dest atomically; keep its mode, or use the umask for a new file.

    mkstemp creates 0600 files and os.replace keeps that mode, so the mode is
    set explicitly before the rename.
    """
    mode = (dest.stat().st_mode & 0o7777) if dest.exists() else _new_file_mode()
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".sync-", dir=str(dest.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(content)
        os.chmod(tmp, mode)
        os.replace(tmp, dest)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def symlink_in_path(target: Path, rel: str) -> str | None:
    """Return the first symlink among target/rel and its parents below target."""
    current = target
    for part in Path(rel).parts:
        current = current / part
        if current.is_symlink():
            return str(current.relative_to(target))
    return None


def ruff_config_file(target: Path) -> str | None:
    """Name the file that already configures ruff in target, if any."""
    for name in ("ruff.toml", ".ruff.toml"):
        if (target / name).exists() or (target / name).is_symlink():
            return name
    pyproject = target / "pyproject.toml"
    if pyproject.is_file():
        text = pyproject.read_text(encoding="utf-8", errors="replace")
        if re.search(r"^\s*\[\s*tool\.ruff\s*[\].]", text, re.M):
            return "pyproject.toml"
    return None


def print_diff(old: str | None, new: str, rel: str) -> None:
    diff = difflib.unified_diff(
        [] if old is None else old.splitlines(keepends=True),
        new.splitlines(keepends=True),
        fromfile="/dev/null" if old is None else f"a/{rel}",
        tofile=f"b/{rel}",
    )
    sys.stdout.writelines(diff)
    print()


def stamp(target: Path, sha: str, tag: str, apply: bool, force: bool) -> int:
    counts = {"create": 0, "update": 0, "unchanged": 0, "skipped": 0}
    for template_name, rel_dest, rule in MAPPING:
        dest = target / rel_dest
        link = symlink_in_path(target, rel_dest)
        if link:
            print(f"skip    {rel_dest}: {link} is a symlink, refusing to touch it")
            counts["skipped"] += 1
            continue
        new = render(TEMPLATES / template_name, sha, tag)
        old = dest.read_text(encoding="utf-8") if dest.exists() else None
        if old == new:
            print(f"same    {rel_dest}")
            counts["unchanged"] += 1
            continue
        if rule == IF_NO_RUFF_CONFIG:
            configured = ruff_config_file(target)
            if configured:
                print(f"skip    {rel_dest}: ruff is already configured in {configured}")
                counts["skipped"] += 1
                continue
        if old is not None and rule == NEVER_OVERWRITE:
            print(f"skip    {rel_dest}: exists and is never overwritten (merge by hand if needed)")
            counts["skipped"] += 1
            continue
        if old is not None and not force:
            print(f"skip    {rel_dest}: exists and differs (use --force to overwrite)")
            counts["skipped"] += 1
        else:
            action = "create" if old is None else "update"
            verb = action if apply else f"would {action}"
            print(f"{verb}  {rel_dest}")
            counts[action] += 1
            if apply:
                write_atomic(dest, new)
        print_diff(old, new, rel_dest)

    print(
        "summary: {create} create, {update} update, {unchanged} unchanged, "
        "{skipped} skipped".format(**counts)
    )
    if not apply and (counts["create"] or counts["update"]):
        print("dry run: re-run with --apply to write these files")
    return 0


def rewrite_workflow_pins(text: str, sha: str, tag: str) -> tuple[str, int]:
    """Rewrite every plugin-ci `@<sha> # <tag>` reference; return (text, count)."""
    count = 0

    def repl(match: re.Match[str]) -> str:
        nonlocal count
        count += 1
        return f"{match.group('head')}{sha}{match.group('sep')}{tag}"

    return WORKFLOW_PIN_RE.sub(repl, text), count


def rewrite_precommit_rev(text: str, sha: str, tag: str) -> tuple[str, int]:
    """Rewrite the rev line of the plugin-ci repo entry only; return (text, count)."""
    lines = text.splitlines(keepends=True)
    count = 0
    in_plugin_ci = False
    for index, line in enumerate(lines):
        body = line.rstrip("\r\n")
        if ANY_REPO_RE.match(body):
            in_plugin_ci = bool(PRECOMMIT_REPO_RE.match(body))
            continue
        if not in_plugin_ci:
            continue
        match = PRECOMMIT_REV_RE.match(body)
        if match:
            ending = line[len(body) :]
            lines[index] = f"{match.group('head')}{sha} # frozen: {tag}{ending}"
            count += 1
            in_plugin_ci = False
    return "".join(lines), count


def rewrite_precommit_header(text: str, tag: str) -> tuple[str, int]:
    """Rewrite the template tag in the stamped header comment; return (text, count).

    Only the first HEADER_LINES lines are searched, so a comment further down
    that quotes the same words is never touched.
    """
    lines = text.splitlines(keepends=True)
    for index, line in enumerate(lines[:HEADER_LINES]):
        body = line.rstrip("\r\n")
        match = PRECOMMIT_HEADER_RE.match(body)
        if match:
            ending = line[len(body) :]
            lines[index] = f"{match.group('head')}{tag}{match.group('tail')}{ending}"
            return "".join(lines), 1
    return text, 0


def missing_stamped_files(target: Path) -> list[str]:
    """Stamped destinations the target does not have (ruff.toml only when ruff is unconfigured)."""
    missing = []
    for _, rel, rule in MAPPING:
        path = target / rel
        if path.exists() or path.is_symlink():
            continue
        if rule == IF_NO_RUFF_CONFIG and ruff_config_file(target):
            continue
        missing.append(rel)
    return missing


def _toml_patterns_fallback(text: str, wanted: dict[str, tuple[str, ...]]) -> list[str]:
    """Collect string values of `wanted[table]` keys without tomllib (Python < 3.11).

    Good enough for exclude lists: tracks `[table]` headers, then gathers a
    `key = [...]` value until its brackets balance.
    """
    patterns: list[str] = []
    table = ""
    collecting = False
    value = ""
    for line in text.splitlines():
        stripped = line.split("#", 1)[0].strip()  # exclude globs never hold "#"
        if collecting:
            value += " " + stripped
        else:
            header = re.match(r"^\[\s*([A-Za-z0-9_.\-\s]+?)\s*\]$", stripped)
            if header:
                table = re.sub(r"\s+", "", header.group(1))
                continue
            key = re.match(r"^([A-Za-z0-9_\-]+)\s*=\s*(.*)$", stripped)
            if not key or key.group(1) not in wanted.get(table, ()):
                continue
            value = key.group(2)
        collecting = value.count("[") > value.count("]")
        if not collecting:
            patterns += [a or b for a, b in re.findall(r"\"([^\"]*)\"|'([^']*)'", value)]
            value = ""
    return patterns


def ruff_markdown_excluded(text: str, prefix: str) -> bool | None:
    """Whether a ruff config keeps *.md files out of ruff (and so out of `ruff format`).

    prefix is "tool.ruff" for pyproject.toml and "" for ruff.toml. Looks at
    exclude and extend-exclude, and at format.exclude. None when the file
    cannot be parsed.
    """
    fmt = f"{prefix}.format" if prefix else "format"
    wanted = {prefix: ("exclude", "extend-exclude"), fmt: ("exclude",)}
    if tomllib is None:
        patterns = _toml_patterns_fallback(text, wanted)
    else:
        try:
            data = tomllib.loads(text)
        except tomllib.TOMLDecodeError:
            return None
        patterns = []
        for table, keys in wanted.items():
            node = data
            for part in table.split(".") if table else []:
                node = node.get(part) if isinstance(node, dict) else None
            if not isinstance(node, dict):
                continue
            for key in keys:
                value = node.get(key)
                if isinstance(value, list):
                    patterns += [p for p in value if isinstance(p, str)]
    return any(p.rstrip("/").endswith("*.md") for p in patterns)


def ruff_markdown_warning(target: Path) -> str | None:
    """A warning when the repo's ruff config would let `ruff format` rewrite Markdown."""
    configured = ruff_config_file(target)
    if configured is None or (target / configured).is_symlink():
        return None
    text = (target / configured).read_text(encoding="utf-8", errors="replace")
    prefix = "tool.ruff" if configured == "pyproject.toml" else ""
    if ruff_markdown_excluded(text, prefix) is not False:
        return None
    table = "[tool.ruff.format]" if prefix else "[format]"
    where = "[tool.ruff] in pyproject.toml" if prefix else configured
    return (
        f"warning: ruff is configured by {where}, and none of its exclude, "
        "extend-exclude or format exclude lists leaves out *.md. ruff format also formats Python "
        "code blocks inside Markdown (skill pages and references). To keep "
        f'them as written, add exclude = ["*.md"] under {table}.'
    )


def update_pins(
    target: Path, sha: str, tag: str, apply: bool, shown_target: str | None = None
) -> int:
    candidates: list[str] = []
    workflows = target / ".github" / "workflows"
    if workflows.is_dir():
        candidates += sorted(
            str(p.relative_to(target)) for p in workflows.iterdir() if p.suffix in (".yml", ".yaml")
        )
    if (target / ".pre-commit-config.yaml").exists():
        candidates.append(".pre-commit-config.yaml")

    changed = pins = headers = 0
    for rel in candidates:
        path = target / rel
        link = symlink_in_path(target, rel)
        if link:
            print(f"skip    {rel}: {link} is a symlink, refusing to touch it")
            continue
        if not path.is_file():
            continue
        old = path.read_text(encoding="utf-8")
        header_count = 0
        if rel == ".pre-commit-config.yaml":
            new, count = rewrite_precommit_rev(old, sha, tag)
            new, header_count = rewrite_precommit_header(new, tag)
        else:
            new, count = rewrite_workflow_pins(old, sha, tag)
        if not count and not header_count:
            continue
        pins += count
        headers += header_count
        what = f"{count} pin(s)" + (f", {header_count} header line" if header_count else "")
        if new == old:
            print(f"same    {rel}: {what} already at {tag}")
            continue
        changed += 1
        verb = "update" if apply else "would update"
        print(f"{verb}  {rel}: {what}")
        if apply:
            write_atomic(path, new)
        print_diff(old, new, rel)

    if not pins:
        print("no plugin-ci pins found (is this repo stamped? run without --update-pins first)")
    print(
        f"summary: {changed} file(s) to change, {pins} pin(s) found, {headers} header line(s) found"
    )
    if not apply and changed:
        print("dry run: re-run with --apply to write these files")
    print_upgrade_advice(target, sha, tag, shown_target or str(target))
    return 0


def print_upgrade_advice(target: Path, sha: str, tag: str, shown_target: str) -> None:
    """After --update-pins: stamped files the repo lacks, and the ruff/Markdown warning."""
    missing = missing_stamped_files(target)
    if missing:
        print()
        print("New in this release, not applied (stamped files this repo does not have):")
        for rel in missing:
            print(f"  {rel}")
        script = os.path.relpath(Path(__file__).resolve())
        command = " ".join(
            shlex.quote(part)
            for part in ("python3", script, shown_target, "--sha", sha, "--tag", tag)
        )
        print("To see them as diffs, then create them (existing files are left alone):")
        print(f"  {command}")
        print(f"  {command} --apply")

    warning = ruff_markdown_warning(target)
    if warning:
        print()
        print(warning)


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
    mode = "update pins only" if args.update_pins else "stamp templates"
    print(f"mode: {mode}, " + ("apply" if args.apply else "dry run (nothing is written)"))
    print()
    if args.update_pins:
        return update_pins(target, sha, tag, args.apply, str(args.target))
    return stamp(target, sha, tag, args.apply, args.force)


if __name__ == "__main__":
    sys.exit(main())
