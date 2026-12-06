"""The inline Python steps of skill-scan.yml: scan-path resolution and the
SARIF filter that runs before upload to code scanning.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from workflow_scripts import run_python_step


def output_value(path: Path, key: str) -> str | None:
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith(key + "="):
            return line[len(key) + 1 :]
    return None


# --- paths job: keep the scan-paths that exist --------------------------------


def resolve_paths(tmp_path: Path, scan_paths: str):
    work = tmp_path / "work"
    (work / "skills" / "hello").mkdir(parents=True, exist_ok=True)
    (work / "hooks").mkdir(exist_ok=True)
    (work / "README.md").write_text("x\n", encoding="utf-8")
    output = tmp_path / "github_output"
    output.write_text("", encoding="utf-8")
    env = {"SCAN_PATHS": scan_paths, "GITHUB_OUTPUT": str(output)}
    result = run_python_step("skill-scan.yml", "split", env, work)
    assert result.returncode == 0, result.stdout + result.stderr
    return result, json.loads(output_value(output, "list"))


def test_existing_paths_are_kept(tmp_path):
    result, kept = resolve_paths(tmp_path, "skills hooks")
    assert kept == ["skills", "hooks"]
    assert "::notice::" not in result.stdout


def test_missing_path_is_dropped_with_one_notice(tmp_path):
    result, kept = resolve_paths(tmp_path, "skills commands")
    assert kept == ["skills"]
    assert result.stdout.count("::notice::") == 1
    assert "Scan path commands does not exist" in result.stdout


def test_file_trailing_slash_and_duplicates(tmp_path):
    result, kept = resolve_paths(tmp_path, "skills/ README.md skills")
    assert kept == ["skills"]
    assert "README.md is not a directory" in result.stdout


@pytest.mark.parametrize("scan_paths", ["", "nope also-nope"])
def test_nothing_left_gives_an_empty_list(tmp_path, scan_paths):
    result, kept = resolve_paths(tmp_path, scan_paths)
    assert kept == []
    assert "scanner jobs are skipped" in result.stdout


# --- SARIF filter --------------------------------------------------------------


def sarif_doc() -> dict:
    rules = [
        {"id": "R_ERROR_DEFAULT", "defaultConfiguration": {"level": "error"}},
        {"id": "R_NOTE_DEFAULT", "defaultConfiguration": {"level": "note"}},
        {"id": "R_NO_DEFAULT"},
    ]
    results = [
        {"ruleId": "R_ERROR_DEFAULT", "level": "error", "message": {"text": "kept error"}},
        {
            "ruleId": "R_ERROR_DEFAULT",
            "level": "error",
            "message": {"text": "suppressed error"},
            # What skill-scanner 2.3.2 and 2.3.3 write for a policy-suppressed finding.
            "suppressions": [{"kind": "external", "justification": "reason"}],
        },
        {"ruleId": "R_ERROR_DEFAULT", "level": "warning", "message": {"text": "warning"}},
        {"ruleId": "R_ERROR_DEFAULT", "level": "note", "message": {"text": "note"}},
        {"ruleId": "R_ERROR_DEFAULT", "level": "none", "message": {"text": "none"}},
        {"ruleId": "R_ERROR_DEFAULT", "message": {"text": "error from rule default"}},
        {"ruleId": "R_NOTE_DEFAULT", "message": {"text": "note from rule default"}},
        {"ruleIndex": 1, "message": {"text": "note from rule index"}},
        {"ruleId": "R_NO_DEFAULT", "message": {"text": "warning by SARIF default"}},
        {"ruleId": "R_UNKNOWN", "message": {"text": "warning, unknown rule"}},
        {
            "ruleId": "R_ERROR_DEFAULT",
            "level": "note",
            "suppressions": [],
            "message": {"text": "empty suppressions"},
        },
    ]
    return {
        "version": "2.1.0",
        "runs": [
            {"tool": {"driver": {"name": "skill-scanner", "rules": rules}}, "results": results}
        ],
    }


def filter_sarif(tmp_path: Path, min_level: str, doc: dict | None = None):
    source = tmp_path / "skill-scanner.sarif"
    source.write_text(json.dumps(doc if doc is not None else sarif_doc()), encoding="utf-8")
    output = tmp_path / "github_output"
    output.write_text("", encoding="utf-8")
    env = {"SARIF_IN": str(source), "SARIF_MIN_LEVEL": min_level, "GITHUB_OUTPUT": str(output)}
    result = run_python_step("skill-scan.yml", "filtered", env, tmp_path)
    target = output_value(output, "sarif")
    texts = None
    if target:
        uploaded = json.loads(Path(target).read_text(encoding="utf-8"))
        texts = [r["message"]["text"] for run in uploaded["runs"] for r in run["results"]]
    return result, texts


def test_default_warning_drops_suppressed_and_notes(tmp_path):
    result, texts = filter_sarif(tmp_path, "warning")
    assert result.returncode == 0, result.stdout + result.stderr
    assert texts == [
        "kept error",
        "warning",
        "error from rule default",
        "warning by SARIF default",
        "warning, unknown rule",
    ]
    assert "5 kept, 1 dropped as suppressed, 5 dropped below warning" in result.stdout


def test_note_keeps_everything_but_suppressed(tmp_path):
    result, texts = filter_sarif(tmp_path, "note")
    assert result.returncode == 0
    assert "suppressed error" not in texts
    assert len(texts) == 10
    assert "none" in texts


def test_error_keeps_only_errors(tmp_path):
    result, texts = filter_sarif(tmp_path, "error")
    assert result.returncode == 0
    assert texts == ["kept error", "error from rule default"]


def test_all_dropped_still_writes_an_upload_file(tmp_path):
    doc = sarif_doc()
    doc["runs"][0]["results"] = doc["runs"][0]["results"][1:2]
    result, texts = filter_sarif(tmp_path, "warning", doc)
    assert result.returncode == 0
    # An empty upload closes alerts that an earlier upload opened.
    assert texts == []


def test_the_source_sarif_is_left_unchanged(tmp_path):
    filter_sarif(tmp_path, "warning")
    source = json.loads((tmp_path / "skill-scanner.sarif").read_text(encoding="utf-8"))
    assert len(source["runs"][0]["results"]) == len(sarif_doc()["runs"][0]["results"])


@pytest.mark.parametrize("min_level", ["", "Warning", "info", "none", "high"])
def test_bad_min_level_fails_clearly(tmp_path, min_level):
    result, texts = filter_sarif(tmp_path, min_level)
    assert result.returncode == 1
    assert texts is None
    assert result.stdout.startswith("::error::sarif-min-level")
