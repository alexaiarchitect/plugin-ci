"""Docs and templates name only the newest plugin-ci release.

Every `vX.Y.Z` on a line of README.md or templates/* that is about plugin-ci
itself (a plugin-ci pin, a sync.py command, a `--tag`, a `frozen:` rev) must
be the newest release in CHANGELOG.md. This catches examples left at an old
or invented tag, such as the `v1.0.0` that v0.1.0's README showed.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TAG_RE = re.compile(r"\bv\d+\.\d+\.\d+\b")
ABOUT_PLUGIN_CI = re.compile(r"plugin-ci|sync\.py|--tag|frozen:")


def newest_release() -> str:
    changelog = (REPO / "CHANGELOG.md").read_text(encoding="utf-8")
    match = re.search(r"^## \[(\d+\.\d+\.\d+)\]", changelog, re.M)
    assert match, "CHANGELOG.md has no released version heading such as '## [0.2.0] - <date>'"
    return "v" + match.group(1)


def test_changelog_newest_entry_is_first_and_dated():
    changelog = (REPO / "CHANGELOG.md").read_text(encoding="utf-8")
    headings = re.findall(r"^## \[([^\]]+)\](.*)$", changelog, re.M)
    released = [(v, rest) for v, rest in headings if v != "Unreleased"]
    assert released
    assert re.match(r" - \d{4}-\d{2}-\d{2}$", released[0][1])
    versions = [tuple(int(x) for x in v.split(".")) for v, _ in released]
    assert versions == sorted(versions, reverse=True)


def test_docs_and_templates_name_only_the_newest_release():
    newest = newest_release()
    templates = sorted(p for p in (REPO / "templates").iterdir() if p.is_file())
    files = [REPO / "README.md", *templates]
    stale = []
    for path in files:
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not ABOUT_PLUGIN_CI.search(line):
                continue
            for tag in TAG_RE.findall(line):
                if tag != newest:
                    stale.append(f"{path.relative_to(REPO)}:{number}: {tag} ({line.strip()})")
    assert not stale, f"expected only {newest}:\n" + "\n".join(stale)
