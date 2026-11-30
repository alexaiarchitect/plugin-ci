"""Smoke tests for the plugin-ci fixture plugin (stdlib + pytest only)."""

import json
import pathlib
import subprocess

ROOT = pathlib.Path(__file__).resolve().parent.parent


def test_manifest_parses():
    data = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text())
    assert data["name"] == "plugin-ci-fixture"


def test_hook_exits_zero_and_prints_nothing():
    result = subprocess.run(
        ["bash", str(ROOT / "hooks" / "session-start.sh")],
        input='{"hook_event_name": "SessionStart"}',
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert result.returncode == 0
    assert result.stdout == ""
