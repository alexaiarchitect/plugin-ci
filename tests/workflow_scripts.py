"""Pull the inline script of one workflow step out of a workflow file.

The reusable workflows keep their logic inline (callers only fetch the
workflow file, not the rest of this repository). The tests run that exact
text instead of a copy, so the two cannot drift apart. Standard library only:
the step is found by its `id:` line and its `run: |` block is read by
indentation, which is all these workflows need.
"""

from __future__ import annotations

import re
import subprocess
import sys
import textwrap
from pathlib import Path

WORKFLOWS = Path(__file__).resolve().parent.parent / ".github" / "workflows"


def step_script(workflow: str, step_id: str) -> str:
    """Return the dedented `run: |` block of the step with `id: <step_id>`."""
    lines = (WORKFLOWS / workflow).read_text(encoding="utf-8").splitlines()
    id_re = re.compile(rf"^(\s*)(- )?id: {re.escape(step_id)}\s*$")
    for index, line in enumerate(lines):
        match = id_re.match(line)
        if not match:
            continue
        # Keys of this step share the id line's indentation (after "- ").
        key_indent = len(match.group(1)) + (2 if match.group(2) else 0)
        for j in range(index + 1, len(lines)):
            current = lines[j]
            stripped = current.strip()
            indent = len(current) - len(current.lstrip())
            if stripped and indent < key_indent:
                break
            if stripped.startswith("- ") and indent <= key_indent - 2:
                break
            if indent == key_indent and stripped == "run: |":
                block = []
                for body in lines[j + 1 :]:
                    body_indent = len(body) - len(body.lstrip())
                    if body.strip() and body_indent <= key_indent:
                        break
                    block.append(body)
                return textwrap.dedent("\n".join(block)).strip("\n") + "\n"
        raise LookupError(f"step {step_id!r} in {workflow} has no `run: |` block")
    raise LookupError(f"no step with id {step_id!r} in {workflow}")


def step_shell(workflow: str, step_id: str) -> str | None:
    """Return the step's `shell:` value, or None when it has none."""
    text = (WORKFLOWS / workflow).read_text(encoding="utf-8")
    pattern = rf"id: {re.escape(step_id)}\n(?:(?!\n\s*- ).)*?\n\s*shell: ([^\n]+)\n"
    match = re.search(pattern, text, re.S)
    return match.group(1).strip() if match else None


def run_python_step(
    workflow: str,
    step_id: str,
    env: dict[str, str],
    cwd: Path,
) -> subprocess.CompletedProcess[str]:
    """Run a `shell: python3 -I {0}` step with this interpreter, like Actions does."""
    shell = step_shell(workflow, step_id)
    if shell != "python3 -I {0}":
        raise AssertionError(
            f"{workflow}:{step_id} has shell {shell!r}, expected 'python3 -I {{0}}'"
        )
    script = cwd / f".step-{step_id}.py"
    script.write_text(step_script(workflow, step_id), encoding="utf-8")
    try:
        return subprocess.run(
            [sys.executable, "-I", str(script)],
            cwd=str(cwd),
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
    finally:
        script.unlink()
