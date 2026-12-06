"""hooks-precommit/plugin-pytest.sh: which Python runs pytest, and with what.

Every Python here is a stub shell script that answers `-c 'import pytest'`
as told and logs how it was finally run. PATH holds only the stubs and the
few tools the hook needs, so no real interpreter on the machine is found.
The hook runs under /bin/bash when present (bash 3.2 on macOS), as
pre-commit would run it there.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
HOOK = REPO / "hooks-precommit" / "plugin-pytest.sh"
BASH = "/bin/bash" if os.path.exists("/bin/bash") else shutil.which("bash")

STUB = """#!/bin/sh
if [ "$1" = "-c" ]; then
  case "$2" in
    "import pytest") exit {import_rc} ;;
    *) echo "3.99.0 with pytest 0.0"; exit 0 ;;
  esac
fi
printf '%s\\n' "$0" "$@" >"$STUB_LOG"
"""


def make_python(path: Path, has_pytest: bool = True) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(STUB.format(import_rc=0 if has_pytest else 1), encoding="utf-8")
    path.chmod(0o755)
    return path


@pytest.fixture
def env(tmp_path):
    """A repo with tests/, an empty PATH bin and the tools the hook uses."""
    repo = tmp_path / "repo"
    (repo / "tests").mkdir(parents=True)
    tools = tmp_path / "tools"
    tools.mkdir()
    for tool in ("cat", "wc", "tr"):
        found = shutil.which(tool)
        assert found, tool
        (tools / tool).symlink_to(found)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    home = tmp_path / "home"
    home.mkdir()
    return {"repo": repo, "bin": bindir, "tools": tools, "home": home, "log": tmp_path / "log"}


def run_hook(env, *args: str, extra_env: dict[str, str] | None = None):
    environ = {
        "PATH": f"{env['bin']}{os.pathsep}{env['tools']}",
        "HOME": str(env["home"]),
        "STUB_LOG": str(env["log"]),
    }
    environ.update(extra_env or {})
    result = subprocess.run(
        [BASH, str(HOOK), *args],
        cwd=str(env["repo"]),
        env=environ,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    ran = env["log"].read_text(encoding="utf-8").splitlines() if env["log"].exists() else None
    return result, ran


def test_no_tests_dir_passes(env):
    (env["repo"] / "tests").rmdir()
    result, ran = run_hook(env)
    assert result.returncode == 0
    assert "no tests/ directory" in result.stdout
    assert ran is None


def test_default_runs_pytest_tests_without_q(env):
    python3 = make_python(env["bin"] / "python3")
    result, ran = run_hook(env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert ran == [str(python3), "-m", "pytest", "tests"]
    assert "plugin-pytest: using python3 (Python 3.99.0 with pytest 0.0)" in result.stdout


def test_hook_args_are_passed_through(env):
    python3 = make_python(env["bin"] / "python3")
    result, ran = run_hook(env, "-q", "-x", "-k", "not slow")
    assert result.returncode == 0
    assert ran == [str(python3), "-m", "pytest", "tests", "-q", "-x", "-k", "not slow"]


def test_order_env_then_file_then_venv_then_path(env):
    make_python(env["bin"] / "python3")
    venv = make_python(env["repo"] / ".venv" / "bin" / "python")
    from_file = make_python(env["home"] / "py" / "from-file")
    from_env = make_python(env["home"] / "py" / "from-env")

    _, ran = run_hook(env)
    assert ran[0].endswith("/repo/.venv/bin/python")

    (env["repo"] / ".plugin-ci-python").write_text(f"{from_file}\n", encoding="utf-8")
    _, ran = run_hook(env)
    assert ran[0] == str(from_file)

    _, ran = run_hook(env, extra_env={"PLUGIN_CI_PYTHON": str(from_env)})
    assert ran[0] == str(from_env)
    assert venv.exists()


def test_file_without_trailing_newline_and_home_relative_path(env):
    make_python(env["home"] / "venvs" / "p" / "bin" / "python")
    (env["repo"] / ".plugin-ci-python").write_text("~/venvs/p/bin/python", encoding="utf-8")
    result, ran = run_hook(env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert ran[0] == str(env["home"] / "venvs" / "p" / "bin" / "python")


def test_file_with_relative_path_is_relative_to_repo_root(env):
    make_python(env["repo"] / "tools" / "py")
    (env["repo"] / ".plugin-ci-python").write_text("tools/py\n", encoding="utf-8")
    _, ran = run_hook(env)
    assert ran[0].endswith("/repo/tools/py")


@pytest.mark.parametrize(
    "content",
    [
        "{py}\n{py}\n",  # two lines
        "{py}\n\n",  # a second (empty) line
        "",  # empty
        "\n",  # only a newline
    ],
)
def test_file_must_be_exactly_one_line(env, content):
    py = make_python(env["home"] / "py")
    make_python(env["bin"] / "python3")
    (env["repo"] / ".plugin-ci-python").write_text(content.format(py=py), encoding="utf-8")
    result, ran = run_hook(env)
    assert result.returncode == 1
    assert ".plugin-ci-python must hold exactly one line" in result.stderr
    assert ran is None


def test_file_naming_a_non_executable_is_rejected(env):
    target = env["home"] / "not-exec"
    target.write_text("x", encoding="utf-8")
    target.chmod(0o644)
    make_python(env["bin"] / "python3")
    (env["repo"] / ".plugin-ci-python").write_text(f"{target}\n", encoding="utf-8")
    result, ran = run_hook(env)
    assert result.returncode == 1
    assert f"names {target}, which is not an executable file" in result.stderr
    assert ran is None


def test_file_naming_a_missing_path_or_a_directory_is_rejected(env):
    make_python(env["bin"] / "python3")
    for named in (env["home"] / "missing", env["home"]):
        (env["repo"] / ".plugin-ci-python").write_text(f"{named}\n", encoding="utf-8")
        result, ran = run_hook(env)
        assert result.returncode == 1
        assert "not an executable file" in result.stderr
        assert ran is None


def test_file_python_without_pytest_falls_through(env):
    no_pytest = make_python(env["home"] / "bare", has_pytest=False)
    python3 = make_python(env["bin"] / "python3")
    (env["repo"] / ".plugin-ci-python").write_text(f"{no_pytest}\n", encoding="utf-8")
    result, ran = run_hook(env)
    assert result.returncode == 0
    assert f"{no_pytest} (from .plugin-ci-python) cannot import pytest" in result.stdout
    assert ran[0] == str(python3)


def test_env_python_problems_fall_through_with_a_message(env):
    python3 = make_python(env["bin"] / "python3")
    bare = make_python(env["home"] / "bare", has_pytest=False)
    for value, message in (
        (str(bare), "cannot import pytest"),
        (str(env["home"] / "missing"), "is not executable"),
        ("python3.42", "is not on PATH"),
    ):
        result, ran = run_hook(env, extra_env={"PLUGIN_CI_PYTHON": value})
        assert result.returncode == 0
        assert f"PLUGIN_CI_PYTHON={value} {message}; trying the others." in result.stdout
        assert ran[0] == str(python3)


def test_nothing_found_names_every_option(env):
    make_python(env["bin"] / "python3", has_pytest=False)
    result, ran = run_hook(env)
    assert result.returncode == 1
    assert ran is None
    for option in (
        "PLUGIN_CI_PYTHON",
        ".plugin-ci-python",
        ".venv/bin/python",
        "SKIP=plugin-pytest",
    ):
        assert option in result.stderr
