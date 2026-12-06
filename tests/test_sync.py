"""scripts/sync.py: stamping templates and moving plugin-ci pins."""

from __future__ import annotations

import importlib.util
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SYNC = REPO / "scripts" / "sync.py"
SHA_A = "a" * 40
SHA_B = "b" * 40

ALL_DESTS = {
    ".github/workflows/ci.yml",
    ".github/workflows/scorecard.yml",
    ".github/dependabot.yml",
    ".pre-commit-config.yaml",
    ".skill-scanner-policy.yaml",
    ".skill_scannerrc.json",
    ".gitleaks.toml",
    "ruff.toml",
    ".editorconfig",
}


def sync(target: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SYNC), str(target), *args],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def stamp(target: Path, sha: str = SHA_A, tag: str = "v0.1.0", *extra: str):
    result = sync(target, "--sha", sha, "--tag", tag, *extra)
    assert result.returncode == 0, result.stdout + result.stderr
    return result


def files_under(root: Path) -> set[str]:
    return {str(p.relative_to(root)) for p in root.rglob("*") if p.is_file() or p.is_symlink()}


@pytest.fixture
def target(tmp_path):
    path = tmp_path / "plugin"
    path.mkdir()
    return path


def test_fresh_stamp_writes_every_file_with_the_pin(target):
    result = stamp(target, SHA_A, "v0.2.0", "--apply")
    assert files_under(target) == ALL_DESTS
    assert "summary: 9 create, 0 update, 0 unchanged, 0 skipped" in result.stdout
    for rel in ALL_DESTS:
        text = (target / rel).read_text(encoding="utf-8")
        assert "__PLUGIN_CI_" not in text, rel
    ci = (target / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    assert f"plugin-test.yml@{SHA_A} # v0.2.0" in ci
    precommit = (target / ".pre-commit-config.yaml").read_text(encoding="utf-8")
    assert f"rev: {SHA_A} # frozen: v0.2.0" in precommit
    assert (
        (target / ".skill_scannerrc.json")
        .read_text(encoding="utf-8")
        .startswith('{"policy": ".skill-scanner-policy.yaml"')
    )


def test_dry_run_is_the_default_and_writes_nothing(target):
    result = stamp(target)
    assert files_under(target) == set()
    assert "would create  .github/workflows/ci.yml" in result.stdout
    assert "dry run: re-run with --apply" in result.stdout
    result = stamp(target, SHA_A, "v0.1.0", "--dry-run")
    assert files_under(target) == set()


def test_existing_files_are_not_overwritten_without_force(target):
    stamp(target, SHA_A, "v0.1.0", "--apply")
    ci = target / ".github/workflows/ci.yml"
    ci.write_text("# mine\n", encoding="utf-8")
    editorconfig = target / ".editorconfig"
    editorconfig.write_text("root = true\n", encoding="utf-8")

    result = stamp(target, SHA_B, "v0.2.0", "--apply")
    assert ci.read_text(encoding="utf-8") == "# mine\n"
    assert "skip    .github/workflows/ci.yml: exists and differs" in result.stdout

    result = stamp(target, SHA_B, "v0.2.0", "--apply", "--force")
    assert SHA_B in ci.read_text(encoding="utf-8")
    # .editorconfig is never overwritten, not even with --force.
    assert editorconfig.read_text(encoding="utf-8") == "root = true\n"
    assert "skip    .editorconfig: exists and is never overwritten" in result.stdout


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("ruff.toml", "line-length = 100\n"),
        (".ruff.toml", "line-length = 100\n"),
        ("pyproject.toml", '[project]\nname = "x"\n\n[tool.ruff]\nline-length = 100\n'),
        ("pyproject.toml", '[project]\nname = "x"\n\n[tool.ruff.lint]\nselect = ["E"]\n'),
    ],
)
def test_ruff_toml_is_skipped_when_ruff_is_configured(target, name, content):
    (target / name).write_text(content, encoding="utf-8")
    result = stamp(target, SHA_A, "v0.2.0", "--apply", "--force")
    assert f"ruff.toml: ruff is already configured in {name}" in result.stdout
    assert (target / name).read_text(encoding="utf-8") == content
    if name != "ruff.toml":
        assert not (target / "ruff.toml").exists()


def test_ruff_toml_is_stamped_when_pyproject_has_no_ruff_section(target):
    (target / "pyproject.toml").write_text(
        '[project]\nname = "x"\n# [tool.ruff] later\n', encoding="utf-8"
    )
    stamp(target, SHA_A, "v0.2.0", "--apply")
    assert (target / "ruff.toml").is_file()


def test_new_files_get_umask_mode_and_existing_modes_are_kept(target):
    old_umask = os.umask(0o022)
    try:
        stamp(target, SHA_A, "v0.1.0", "--apply")
        for rel in ALL_DESTS:
            assert stat.S_IMODE((target / rel).stat().st_mode) == 0o644, rel
        policy = target / ".skill-scanner-policy.yaml"
        policy.chmod(0o640)
        policy.write_text("# changed\n", encoding="utf-8")
        stamp(target, SHA_B, "v0.2.0", "--apply", "--force")
        assert stat.S_IMODE(policy.stat().st_mode) == 0o640
        assert policy.read_text(encoding="utf-8") != "# changed\n"
    finally:
        os.umask(old_umask)


def test_symlinks_are_refused(target, tmp_path):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (target / ".github").symlink_to(elsewhere, target_is_directory=True)
    outside_file = tmp_path / "outside.toml"
    outside_file.write_text("x = 1\n", encoding="utf-8")
    (target / ".gitleaks.toml").symlink_to(outside_file)

    result = stamp(target, SHA_A, "v0.1.0", "--apply", "--force")
    assert "skip    .github/workflows/ci.yml: .github is a symlink" in result.stdout
    assert "skip    .gitleaks.toml: .gitleaks.toml is a symlink" in result.stdout
    assert list(elsewhere.iterdir()) == []
    assert outside_file.read_text(encoding="utf-8") == "x = 1\n"


def test_short_sha_suggests_git_rev_parse(target):
    result = sync(target, "--sha", "5d936d3", "--tag", "v0.1.0")
    assert result.returncode != 0
    assert "git rev-parse 5d936d3" in result.stderr


def test_plugin_ci_itself_is_refused():
    result = sync(REPO, "--sha", SHA_A, "--tag", "v0.1.0")
    assert result.returncode == 2


def test_update_pins_and_force_are_mutually_exclusive(target):
    result = sync(target, "--sha", SHA_A, "--tag", "v0.1.0", "--update-pins", "--force")
    assert result.returncode == 2
    assert "not allowed with" in result.stderr


# --- --update-pins -------------------------------------------------------------

OTHER_REPO = """
  - repo: https://github.com/example/other-hooks
    rev: cccccccccccccccccccccccccccccccccccccccc # frozen: v9.9.9
    hooks:
      - id: other
"""


def customise(target: Path) -> None:
    """Make the kind of edits adopters make after stamping."""
    ci = target / ".github/workflows/ci.yml"
    text = ci.read_text(encoding="utf-8")
    permissions = "    permissions:\n      contents: read\n"
    with_block = '    with:\n      python-versions: \'["3.10","3.13"]\'\n'
    text = text.replace(permissions, permissions + with_block, 1)
    assert "python-versions: '[" in text
    ci.write_text(text, encoding="utf-8")
    precommit = target / ".pre-commit-config.yaml"
    precommit.write_text(precommit.read_text(encoding="utf-8") + OTHER_REPO, encoding="utf-8")
    policy = target / ".skill-scanner-policy.yaml"
    entry = "  - rule_id: X\n    skills: [a]\n    reason: mine\n    expires: 2027-01-01\n"
    policy.write_text(
        policy.read_text(encoding="utf-8").replace("suppressions:\n", "suppressions:\n" + entry, 1),
        encoding="utf-8",
    )
    (target / ".github/workflows/other.yml").write_text(
        "jobs:\n  x:\n    uses: someone/else/.github/workflows/w.yml@" + "d" * 40 + " # v1.0.0\n",
        encoding="utf-8",
    )


def snapshot(root: Path) -> dict[str, str]:
    return {rel: (root / rel).read_text(encoding="utf-8") for rel in sorted(files_under(root))}


def changed_lines(before: str, after: str) -> list[tuple[str, str]]:
    a, b = before.splitlines(), after.splitlines()
    assert len(a) == len(b)
    return [(x, y) for x, y in zip(a, b) if x != y]


def test_update_pins_rewrites_only_plugin_ci_pin_lines(target):
    stamp(target, SHA_A, "v0.1.0", "--apply")
    customise(target)
    before = snapshot(target)

    result = sync(target, "--sha", SHA_B, "--tag", "v0.2.0", "--update-pins", "--apply")
    assert result.returncode == 0, result.stdout + result.stderr
    after = snapshot(target)
    assert before.keys() == after.keys()

    changed_files = {rel for rel in before if before[rel] != after[rel]}
    assert changed_files == {".github/workflows/ci.yml", ".pre-commit-config.yaml"}

    ci_changes = changed_lines(
        before[".github/workflows/ci.yml"], after[".github/workflows/ci.yml"]
    )
    assert len(ci_changes) == 4
    for old, new in ci_changes:
        assert re.search(rf"alexaiarchitect/plugin-ci/\S+@{SHA_A} # v0\.1\.0$", old)
        assert new == old.replace(SHA_A, SHA_B).replace("v0.1.0", "v0.2.0")
    assert 'python-versions: \'["3.10","3.13"]\'' in after[".github/workflows/ci.yml"]

    pc_changes = changed_lines(before[".pre-commit-config.yaml"], after[".pre-commit-config.yaml"])
    assert pc_changes == [
        (
            "# alexaiarchitect/plugin-ci templates/pre-commit-config.yaml (v0.1.0).",
            "# alexaiarchitect/plugin-ci templates/pre-commit-config.yaml (v0.2.0).",
        ),
        (f"    rev: {SHA_A} # frozen: v0.1.0", f"    rev: {SHA_B} # frozen: v0.2.0"),
    ]
    assert "rev: " + "c" * 40 + " # frozen: v9.9.9" in after[".pre-commit-config.yaml"]
    assert "update  .pre-commit-config.yaml: 1 pin(s), 1 header line" in result.stdout
    assert "summary: 2 file(s) to change, 5 pin(s) found, 1 header line(s) found" in result.stdout


def test_update_pins_dry_run_writes_nothing(target):
    stamp(target, SHA_A, "v0.1.0", "--apply")
    before = snapshot(target)
    result = sync(target, "--sha", SHA_B, "--tag", "v0.2.0", "--update-pins")
    assert result.returncode == 0
    assert snapshot(target) == before
    assert "would update  .github/workflows/ci.yml: 4 pin(s)" in result.stdout
    assert "would update  .pre-commit-config.yaml: 1 pin(s)" in result.stdout


def test_update_pins_keeps_file_mode(target):
    stamp(target, SHA_A, "v0.1.0", "--apply")
    ci = target / ".github/workflows/ci.yml"
    ci.chmod(0o664)
    sync(target, "--sha", SHA_B, "--tag", "v0.2.0", "--update-pins", "--apply")
    assert stat.S_IMODE(ci.stat().st_mode) == 0o664
    assert SHA_B in ci.read_text(encoding="utf-8")


def test_update_pins_on_unstamped_repo_says_so(target):
    result = sync(target, "--sha", SHA_B, "--tag", "v0.2.0", "--update-pins", "--apply")
    assert result.returncode == 0
    assert "no plugin-ci pins found" in result.stdout
    assert files_under(target) == set()


def test_update_pins_diff_is_printed(target):
    stamp(target, SHA_A, "v0.1.0", "--apply")
    result = sync(target, "--sha", SHA_B, "--tag", "v0.2.0", "--update-pins")
    diff_lines = [
        line
        for line in result.stdout.splitlines()
        if line.startswith(("-", "+")) and not line.startswith(("---", "+++"))
    ]
    assert len(diff_lines) == 12  # 4 workflow pins + 1 rev + 1 header, old and new
    header = [line for line in diff_lines if "templates/pre-commit-config.yaml (" in line]
    assert header == [
        "-# alexaiarchitect/plugin-ci templates/pre-commit-config.yaml (v0.1.0).",
        "+# alexaiarchitect/plugin-ci templates/pre-commit-config.yaml (v0.2.0).",
    ]
    others = [line for line in diff_lines if line not in header]
    assert all(SHA_A in line or SHA_B in line for line in others)


# --- --update-pins: header comment ---------------------------------------------

HEADER = "# alexaiarchitect/plugin-ci templates/pre-commit-config.yaml ({tag})."


def test_update_pins_header_only_first_five_lines(target):
    stamp(target, SHA_A, "v0.1.0", "--apply")
    precommit = target / ".pre-commit-config.yaml"
    # A quote of the header further down is not a header and stays as it is.
    quoted = "\n" + HEADER.format(tag="v0.0.9") + "\n"
    precommit.write_text(precommit.read_text(encoding="utf-8") + quoted, encoding="utf-8")
    sync(target, "--sha", SHA_B, "--tag", "v0.3.0", "--update-pins", "--apply")
    lines = precommit.read_text(encoding="utf-8").splitlines()
    assert lines[1] == HEADER.format(tag="v0.3.0")
    assert lines[-1] == HEADER.format(tag="v0.0.9")


def test_update_pins_header_without_pins_still_updates(target):
    """Pins already moved (say by Dependabot), header left behind."""
    stamp(target, SHA_A, "v0.1.0", "--apply")
    precommit = target / ".pre-commit-config.yaml"
    text = precommit.read_text(encoding="utf-8")
    precommit.write_text(
        text.replace(f"{SHA_A} # frozen: v0.1.0", f"{SHA_B} # frozen: v0.2.0"), encoding="utf-8"
    )
    result = sync(target, "--sha", SHA_B, "--tag", "v0.2.0", "--update-pins", "--apply")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "update  .pre-commit-config.yaml: 1 pin(s), 1 header line" in result.stdout
    assert precommit.read_text(encoding="utf-8").splitlines()[1] == HEADER.format(tag="v0.2.0")
    # Run again: nothing left to change.
    again = sync(target, "--sha", SHA_B, "--tag", "v0.2.0", "--update-pins", "--apply")
    assert (
        "same    .pre-commit-config.yaml: 1 pin(s), 1 header line already at v0.2.0" in again.stdout
    )
    assert "summary: 0 file(s) to change" in again.stdout


# --- --update-pins: stamped files the repo lacks ---------------------------------


def test_update_pins_lists_missing_stamped_files(target):
    stamp(target, SHA_A, "v0.1.0", "--apply")
    for rel in (".skill_scannerrc.json", "ruff.toml", ".editorconfig"):
        (target / rel).unlink()
    result = sync(target, "--sha", SHA_B, "--tag", "v0.3.0", "--update-pins", "--apply")
    assert result.returncode == 0
    out = result.stdout
    assert "New in this release, not applied" in out
    listed = out.split("New in this release, not applied", 1)[1].splitlines()[1:4]
    assert [line.strip() for line in listed] == [
        ".skill_scannerrc.json",
        "ruff.toml",
        ".editorconfig",
    ]
    assert f"--sha {SHA_B} --tag v0.3.0 --apply" in out
    # --update-pins itself never creates them.
    assert not (target / ".skill_scannerrc.json").exists()


def test_update_pins_does_not_list_ruff_toml_when_ruff_is_configured(target):
    stamp(target, SHA_A, "v0.1.0", "--apply")
    (target / "ruff.toml").unlink()
    (target / "pyproject.toml").write_text(
        '[tool.ruff]\nextend-exclude = ["*.md"]\n', encoding="utf-8"
    )
    result = sync(target, "--sha", SHA_B, "--tag", "v0.3.0", "--update-pins")
    assert "New in this release" not in result.stdout


def test_update_pins_lists_nothing_when_complete(target):
    stamp(target, SHA_A, "v0.1.0", "--apply")
    result = sync(target, "--sha", SHA_B, "--tag", "v0.3.0", "--update-pins")
    assert "New in this release" not in result.stdout
    assert "warning:" not in result.stdout


# --- --update-pins: ruff and Markdown ---------------------------------------------


@pytest.mark.parametrize(
    ("pyproject", "warns"),
    [
        ("[tool.ruff]\nline-length = 100\n", True),
        ('[tool.ruff]\nextend-exclude = ["tests/fixtures"]\n', True),
        ('[tool.ruff]\nextend-exclude = ["tests/fixtures", "*.md"]\n', False),
        ('[tool.ruff]\nexclude = [\n  ".venv",\n  "**/*.md",\n]\n', False),
        ('[tool.ruff]\nline-length = 100\n\n[tool.ruff.format]\nexclude = ["*.md"]\n', False),
        ('[tool.ruff.lint]\nselect = ["E"]\n', True),
        ('[project]\nname = "x"\n', False),  # no ruff config: nothing to say
    ],
)
def test_update_pins_warns_when_ruff_formats_markdown(target, pyproject, warns):
    stamp(target, SHA_A, "v0.1.0", "--apply")
    (target / "ruff.toml").unlink()
    (target / "pyproject.toml").write_text(pyproject, encoding="utf-8")
    result = sync(target, "--sha", SHA_B, "--tag", "v0.3.0", "--update-pins")
    assert result.returncode == 0  # a warning, never a failure
    assert (
        "warning: ruff is configured by [tool.ruff] in pyproject.toml" in result.stdout
    ) is warns
    if warns:
        assert 'add exclude = ["*.md"] under [tool.ruff.format]' in result.stdout


def test_stamped_ruff_toml_needs_no_warning(target):
    stamp(target, SHA_A, "v0.1.0", "--apply")
    result = sync(target, "--sha", SHA_B, "--tag", "v0.3.0", "--update-pins")
    assert "warning:" not in result.stdout


def _load_sync():
    spec = importlib.util.spec_from_file_location("plugin_ci_sync", SYNC)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("[tool.ruff]\nextend-exclude = [\"a\", '*.md']\n", ["a", "*.md"]),
        ('[tool.ruff]\nexclude = [\n  "a",  # comment\n  "b",\n]\n', ["a", "b"]),
        ('[tool.ruff.format]\nexclude = ["*.md"]\n', ["*.md"]),
        ('[tool.ruff.lint]\nexclude = ["x"]\n[other]\nexclude = ["y"]\n', []),
    ],
)
def test_toml_fallback_parser_for_python_before_3_11(text, expected):
    sync_module = _load_sync()
    wanted = {"tool.ruff": ("exclude", "extend-exclude"), "tool.ruff.format": ("exclude",)}
    assert sync_module._toml_patterns_fallback(text, wanted) == expected
