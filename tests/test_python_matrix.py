"""The Python matrix resolution in plugin-test.yml (the `resolve` step).

Runs the step's inline script, taken from the workflow file, with the same
environment variables GitHub Actions would set.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from workflow_scripts import run_python_step

UBUNTU = "ubuntu-latest"
MACOS = "macos-latest"


def resolve(tmp_path: Path, versions: str, run_macos: bool = True, macos: str = "", plugin="."):
    output = tmp_path / "github_output"
    output.write_text("", encoding="utf-8")
    env = {
        "PYTHON_VERSIONS": versions,
        "MACOS_PYTHON": macos,
        "RUN_MACOS": "true" if run_macos else "false",
        "PLUGIN_PATH": plugin,
        "GITHUB_OUTPUT": str(output),
    }
    work = tmp_path / "work"
    work.mkdir(exist_ok=True)
    result = run_python_step("plugin-test.yml", "resolve", env, work)
    include = None
    for line in output.read_text(encoding="utf-8").splitlines():
        if line.startswith("include="):
            include = json.loads(line[len("include=") :])
    pairs = None if include is None else sorted((e["os"], e["python"]) for e in include)
    return result, pairs


def plugin_with(tmp_path: Path, pyproject: str | None) -> str:
    plugin = tmp_path / "work" / "plugin"
    plugin.mkdir(parents=True, exist_ok=True)
    if pyproject is not None:
        (plugin / "pyproject.toml").write_text(pyproject, encoding="utf-8")
    return "plugin"


def test_auto_with_requires_python_39_matches_v010_default(tmp_path):
    plugin = plugin_with(tmp_path, '[project]\nname = "x"\nrequires-python = ">=3.9"\n')
    result, pairs = resolve(tmp_path, "auto", plugin=plugin)
    assert result.returncode == 0, result.stdout + result.stderr
    assert pairs == [(MACOS, "3.9"), (UBUNTU, "3.13")]
    assert "Resolved pytest matrix" in result.stdout


def test_explicit_310_313_matches_what_callers_get_today(tmp_path):
    result, pairs = resolve(tmp_path, '["3.10","3.13"]')
    assert result.returncode == 0, result.stdout
    assert pairs == [(MACOS, "3.10"), (UBUNTU, "3.10"), (UBUNTU, "3.13")]


@pytest.mark.parametrize(
    ("spec", "floor"),
    [
        (">=3.10", "3.10"),
        (">=3.10,<4", "3.10"),
        ("<4, >= 3.11", "3.11"),
        ("~=3.12", "3.12"),
        ("==3.11.*", "3.11"),
        (">=3.10.4", "3.10"),
    ],
)
def test_auto_reads_the_floor(tmp_path, spec, floor):
    plugin = plugin_with(tmp_path, f'[project]\nname = "x"\nrequires-python = "{spec}"\n')
    result, pairs = resolve(tmp_path, "auto", plugin=plugin)
    assert result.returncode == 0, result.stdout
    assert pairs == sorted([(UBUNTU, floor), (UBUNTU, "3.13"), (MACOS, floor)])


def test_auto_ignores_requires_python_outside_project_table(tmp_path):
    text = '[project]\nname = "x"\n\n[tool.other]\nrequires-python = ">=3.12"\n'
    plugin = plugin_with(tmp_path, text)
    result, pairs = resolve(tmp_path, "auto", plugin=plugin)
    assert result.returncode == 0
    assert pairs == [(MACOS, "3.9"), (UBUNTU, "3.13")]
    assert "::notice::" in result.stdout


@pytest.mark.parametrize("pyproject", [None, "[project]\nname = 'x'\n", 'requires-python = ">3.9"'])
def test_auto_falls_back_to_39(tmp_path, pyproject):
    plugin = plugin_with(tmp_path, pyproject)
    result, pairs = resolve(tmp_path, "auto", plugin=plugin)
    assert result.returncode == 0
    assert pairs == [(MACOS, "3.9"), (UBUNTU, "3.13")]
    assert "::notice::" in result.stdout


def test_auto_unparsable_specifier_falls_back(tmp_path):
    plugin = plugin_with(tmp_path, '[project]\nrequires-python = ">3.9"\n')
    result, pairs = resolve(tmp_path, "auto", plugin=plugin)
    assert pairs == [(MACOS, "3.9"), (UBUNTU, "3.13")]
    assert "cannot read a floor" in result.stdout


@pytest.mark.parametrize("floor", ["3.13", "3.14"])
def test_auto_floor_at_or_above_313_is_a_single_version(tmp_path, floor):
    plugin = plugin_with(tmp_path, f"[project]\nrequires-python = '>={floor}'\n")
    result, pairs = resolve(tmp_path, "auto", plugin=plugin)
    assert result.returncode == 0
    assert pairs == [(MACOS, floor), (UBUNTU, floor)]


def test_empty_input_means_auto(tmp_path):
    result, pairs = resolve(tmp_path, "")
    assert result.returncode == 0
    assert pairs == [(MACOS, "3.9"), (UBUNTU, "3.13")]


def test_macos_python_overrides_first_entry(tmp_path):
    result, pairs = resolve(tmp_path, '["3.11","3.12"]', macos="3.12")
    assert result.returncode == 0
    assert pairs == [(MACOS, "3.12"), (UBUNTU, "3.11"), (UBUNTU, "3.12")]


def test_run_macos_false(tmp_path):
    result, pairs = resolve(tmp_path, '["3.10","3.13"]', run_macos=False)
    assert result.returncode == 0
    assert pairs == [(UBUNTU, "3.10"), (UBUNTU, "3.13")]


def test_only_old_versions_leaves_ubuntu_empty_with_a_notice(tmp_path):
    result, pairs = resolve(tmp_path, '["3.9"]')
    assert result.returncode == 0
    assert pairs == [(MACOS, "3.9")]
    assert "::notice::No pytest job on Ubuntu" in result.stdout


def test_nothing_left_to_run_fails(tmp_path):
    result, pairs = resolve(tmp_path, '["3.9"]', run_macos=False)
    assert result.returncode == 1
    assert pairs is None
    assert "::error::" in result.stdout


def test_duplicates_are_dropped(tmp_path):
    result, pairs = resolve(tmp_path, '["3.12","3.12","3.13"]', run_macos=False)
    assert pairs == [(UBUNTU, "3.12"), (UBUNTU, "3.13")]


@pytest.mark.parametrize(
    "versions",
    [
        "3.10",
        "[]",
        "[3.10]",
        '["3.10", "py3.13"]',
        '["3.10","3.13\\n"]',
        '["2.7"]',
        '{"a": 1}',
        "[auto",
    ],
)
def test_bad_python_versions_fail_clearly(tmp_path, versions):
    result, pairs = resolve(tmp_path, versions)
    assert result.returncode == 1
    assert pairs is None
    assert result.stdout.startswith("::error::python-versions")


@pytest.mark.parametrize("macos", ["latest", "3", "3.1x", "3.10.1"])
def test_bad_macos_python_fails_clearly(tmp_path, macos):
    result, pairs = resolve(tmp_path, '["3.10"]', macos=macos)
    assert result.returncode == 1
    assert pairs is None
    assert "::error::macos-python" in result.stdout
