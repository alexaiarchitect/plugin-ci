"""Which *.sh files lint.yml's shell job checks (the `shell-lint` step).

The step's script is taken from the workflow file and run with bash in a
scratch git repository. shellcheck and shfmt are replaced by stubs that log
their arguments, so the test checks file selection, not the linters.
"""

from __future__ import annotations

import os
import shutil
import subprocess

import pytest
from workflow_scripts import step_script

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="needs git")

STUB = """#!/bin/sh
if [ "$1" = "--version" ]; then echo "stub version"; echo "version: stub"; exit 0; fi
printf '%s\\n' "$*" >>"$STUB_LOG"
"""


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    for rel in (
        "hooks/a.sh",
        "scripts/b.sh",
        "tests/run.sh",
        "tests/fixtures/broken.sh",
        "plugin-evals/x/scaffold.sh",
        "notes.txt",
    ):
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("#!/bin/bash\necho hi\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(root)], check=True, timeout=30)
    subprocess.run(["git", "-C", str(root), "add", "-A"], check=True, timeout=30)
    # Untracked and symlinked scripts are not picked up by the default scope.
    (root / "untracked.sh").write_text("echo\n", encoding="utf-8")
    (root / "link.sh").symlink_to(root / "hooks" / "a.sh")
    stubs = tmp_path / "bin"
    stubs.mkdir()
    for name in ("shellcheck", "shfmt"):
        stub = stubs / name
        stub.write_text(STUB, encoding="utf-8")
        stub.chmod(0o755)
    return root, stubs


def run_step(repo, shell_paths: str, shell_exclude: str):
    root, stubs = repo
    script = root.parent / "shell-lint.sh"
    script.write_text(
        "set -eo pipefail\n" + step_script("lint.yml", "shell-lint"), encoding="utf-8"
    )
    log = root.parent / "stub.log"
    log.write_text("", encoding="utf-8")
    env = {
        "PATH": f"{stubs}{os.pathsep}{os.environ.get('PATH', '')}",
        "SHELL_PATHS": shell_paths,
        "SHELL_EXCLUDE": shell_exclude,
        "STUB_LOG": str(log),
        "HOME": str(root.parent),
    }
    result = subprocess.run(
        ["bash", str(script)],
        cwd=str(root),
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    calls = log.read_text(encoding="utf-8").splitlines()
    shfmt = [c for c in calls if c.startswith("-d ")]
    checked = shfmt[0].split()[1:] if shfmt else []
    return result, checked, calls


def test_default_is_tracked_files_minus_fixtures(repo):
    result, checked, calls = run_step(repo, "", "^tests/fixtures/")
    assert result.returncode == 0, result.stdout + result.stderr
    assert checked == ["hooks/a.sh", "plugin-evals/x/scaffold.sh", "scripts/b.sh", "tests/run.sh"]
    assert any(c.startswith("--external-sources ") for c in calls)
    assert "Left out 1 file(s)" in result.stdout


def test_empty_exclude_keeps_fixtures(repo):
    result, checked, _ = run_step(repo, "", "")
    assert result.returncode == 0
    assert "tests/fixtures/broken.sh" in checked


def test_explicit_paths_behave_as_before_plus_exclude(repo):
    result, checked, _ = run_step(repo, "hooks tests missing", "^tests/fixtures/")
    assert result.returncode == 0
    assert checked == ["hooks/a.sh", "tests/run.sh"]


def test_explicit_dot_strips_prefix_so_exclude_matches(repo):
    result, checked, _ = run_step(repo, ".", "^tests/fixtures/")
    assert result.returncode == 0
    assert "tests/fixtures/broken.sh" not in checked
    assert "untracked.sh" in checked  # find, unlike git ls-files, sees it
    assert "link.sh" not in checked


def test_no_existing_paths_is_a_notice(repo):
    result, checked, _ = run_step(repo, "nope", "")
    assert result.returncode == 0
    assert checked == []
    assert "::notice::None of the shell-paths exist" in result.stdout


def test_nothing_left_is_a_notice(repo):
    result, checked, _ = run_step(repo, "tests/fixtures", "^tests/fixtures/")
    assert result.returncode == 0
    assert checked == []
    assert "::notice::No " in result.stdout


def test_bad_regex_fails(repo):
    result, _, _ = run_step(repo, "", "([")
    assert result.returncode == 1
    assert "::error::shell-exclude is not a valid extended regex" in result.stdout
