"""Workflow and template settings that are easy to break by hand.

- plugin-test.yml: `macos-continue-on-error` reaches the macOS pytest job only.
- lint.yml: shellcheck is installed at a pinned version in both jobs that use
  it, with the same script.
- The actionlint `cache-mode` ignore is a workaround for actionlint <= 1.7.12.
- The policy template keeps its bytecode and __pycache__ suppressions scoped.
"""

from __future__ import annotations

import re
from pathlib import Path

from workflow_scripts import WORKFLOWS, step_script

REPO = Path(__file__).resolve().parent.parent


def read(rel: str) -> str:
    return (REPO / rel).read_text(encoding="utf-8")


def job_block(workflow_text: str, job: str) -> str:
    """The text of one job under `jobs:` (up to the next two-space key)."""
    match = re.search(rf"^  {re.escape(job)}:\n(.*?)(?=^  \S|\Z)", workflow_text, re.M | re.S)
    assert match, f"no job {job!r}"
    return match.group(1)


# --- plugin-test.yml: macos-continue-on-error -----------------------------------


def test_macos_continue_on_error_input_is_a_boolean_defaulting_to_false():
    text = (WORKFLOWS / "plugin-test.yml").read_text(encoding="utf-8")
    match = re.search(
        r"^      macos-continue-on-error:\n((?:        .*\n|          .*\n)+)", text, re.M
    )
    assert match, "input macos-continue-on-error is missing"
    block = match.group(1)
    assert "        type: boolean\n" in block
    assert "        default: false\n" in block


def test_macos_continue_on_error_applies_to_the_macos_pytest_job_only():
    text = (WORKFLOWS / "plugin-test.yml").read_text(encoding="utf-8")
    expression = (
        "continue-on-error: ${{ inputs.macos-continue-on-error && matrix.os == 'macos-latest' }}"
    )
    assert f"    {expression}\n" in job_block(text, "pytest")
    # No other job, and no step, may fail softly.
    assert len(re.findall(r"^\s+continue-on-error:", text, re.M)) == 1
    # The resolver names the macOS runner exactly as the expression expects.
    assert '{"os": "macos-latest", ' in step_script("plugin-test.yml", "resolve")


def test_macos_continue_on_error_is_documented_and_exercised():
    readme = read("README.md")
    assert re.search(r"^\| `macos-continue-on-error` \| boolean \| `false` \|", readme, re.M)
    self_test = (WORKFLOWS / "self-test.yml").read_text(encoding="utf-8")
    assert "macos-continue-on-error: true" in job_block(self_test, "plugin-test-explicit")
    assert "macos-continue-on-error" not in job_block(self_test, "plugin-test")


# --- lint.yml: pinned shellcheck --------------------------------------------------


def test_shellcheck_is_installed_pinned_in_both_jobs_that_use_it():
    text = (WORKFLOWS / "lint.yml").read_text(encoding="utf-8")
    assert re.search(r'^  SHELLCHECK_VERSION: "\d+\.\d+\.\d+"$', text, re.M)
    assert re.search(r'^  SHELLCHECK_SHA256: "[0-9a-f]{64}"$', text, re.M)
    shell_job = step_script("lint.yml", "shellcheck-install")
    actions_job = step_script("lint.yml", "shellcheck-install-actionlint")
    assert shell_job == actions_job
    assert "sha256sum --check --strict" in shell_job
    assert "shellcheck-install" in job_block(text, "shell")
    assert "shellcheck-install-actionlint" in job_block(text, "actions")
    # Installed before it is used.
    shell = job_block(text, "shell")
    assert shell.index("id: shellcheck-install") < shell.index("id: shell-lint")
    actions = job_block(text, "actions")
    assert actions.index("id: shellcheck-install-actionlint") < actions.index("run: actionlint")


def test_readme_names_the_pinned_tool_versions():
    lint = (WORKFLOWS / "lint.yml").read_text(encoding="utf-8")
    scan = (WORKFLOWS / "skill-scan.yml").read_text(encoding="utf-8")
    readme = read("README.md")

    def env(text: str, name: str) -> str:
        match = re.search(rf'^  {name}: "([^"]+)"$', text, re.M)
        assert match, name
        return match.group(1)

    assert f"shfmt {env(lint, 'SHFMT_VERSION')}" in readme
    assert f"shellcheck {env(lint, 'SHELLCHECK_VERSION')}" in readme
    assert f"skill-scanner {env(scan, 'SKILL_SCANNER_VERSION')}" in readme
    assert f"SkillSpector {env(scan, 'SKILLSPECTOR_VERSION')}" in readme
    template = read("templates/pre-commit-config.yaml")
    version = env(scan, "SKILL_SCANNER_VERSION")
    assert f'additional_dependencies: ["cisco-ai-skill-scanner=={version}"]' in template


# --- actionlint: the cache-mode ignore --------------------------------------------

IGNORE = 'unexpected key "cache-mode"'
NEWEST_WITHOUT_CACHE_MODE = (1, 7, 12)


def test_actionlint_cache_mode_ignore_is_rechecked_when_actionlint_moves():
    """A reminder, not a check of actionlint itself.

    actionlint 1.7.12 does not know the top-level `cache-mode` key, so
    lint.yml and both pre-commit configs pass -ignore for it. When any
    actionlint pin moves past 1.7.12 while the ignore is still there, this
    fails: check whether the new release accepts `cache-mode`. If it does,
    drop the -ignore (lint.yml, templates/pre-commit-config.yaml,
    .pre-commit-config.yaml, README); if not, raise NEWEST_WITHOUT_CACHE_MODE.
    """
    sources = {
        ".github/workflows/lint.yml": r'^  ACTIONLINT_VERSION: "(\d+\.\d+\.\d+)"$',
        "templates/pre-commit-config.yaml": r"rhysd/actionlint\n    rev: v(\d+\.\d+\.\d+)$",
        ".pre-commit-config.yaml": r"rhysd/actionlint\n    rev: v(\d+\.\d+\.\d+)$",
    }
    stale = []
    for rel, pattern in sources.items():
        text = read(rel)
        match = re.search(pattern, text, re.M)
        assert match, f"no actionlint pin found in {rel}"
        version = tuple(int(part) for part in match.group(1).split("."))
        if IGNORE in text and version > NEWEST_WITHOUT_CACHE_MODE:
            stale.append(f"{rel}: actionlint {match.group(1)}")
    assert not stale, (
        "actionlint moved past 1.7.12 while the `cache-mode` ignore is still in place; "
        "check whether the new release accepts the key and drop the ignore if so "
        "(see this test's docstring):\n" + "\n".join(stale)
    )


# --- skill-scanner policy template ----------------------------------------------


def policy_entries() -> list[str]:
    """The uncommented `suppressions:` entries of the policy template, as text."""
    text = read("templates/skill-scanner-policy.yaml")
    body = text.split("\nsuppressions:\n", 1)[1]
    live = "\n".join(line for line in body.splitlines() if not line.lstrip().startswith("#"))
    return [chunk for chunk in re.split(r"^  - ", live, flags=re.M)[1:]]


def test_pycache_folders_are_suppressed_path_scoped_with_expiry():
    entries = [e for e in policy_entries() if e.startswith("rule_id: PYCACHE_FILES_DETECTED\n")]
    assert len(entries) == 1
    entry = entries[0]
    # The finding's path is the folder itself, e.g. scripts/__pycache__.
    assert '    paths: ["**/__pycache__"]\n' in entry
    assert "    skills:" not in entry
    assert re.search(r'^    reason: "[^"]+"$', entry, re.M)
    assert re.search(r"^    expires: \d{4}-\d{2}-\d{2}$", entry, re.M)


def test_only_the_bytecode_entries_go_without_expiry():
    no_expiry = sorted(
        e.split("\n", 1)[0] for e in policy_entries() if not re.search(r"^    expires: ", e, re.M)
    )
    assert no_expiry == [
        "rule_id: BYTECODE_ANALYSIS_UNAVAILABLE",
        "rule_id: BYTECODE_SOURCE_MISMATCH",
    ]
    for entry in policy_entries():
        assert re.search(r"^    paths: \[", entry, re.M), entry
