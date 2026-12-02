# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/). Callers pin a release by its full
commit SHA, with the tag as a comment.

## [0.2.0] - 2026-12-02

Fixes from the first three adopters of 0.1.0 (mcp-server-skills,
claude-agent-sdk-skills, adk-skills).

### Added

- `plugin-test.yml`: input `macos-python` (the one version run on macOS).
  `claude-code-version` also accepts `latest`, resolved with
  `npm view @anthropic-ai/claude-code version` at run time, printed, then
  installed and asserted like an exact version. Same in `plugin-eval-live.yml`.
- `lint.yml`: inputs `shell-exclude`, `run-ruff`, `ruff-format-check` and
  `pre-commit-skip`.
- `skill-scan.yml`: input `sarif-min-level`, and a step that drops
  policy-suppressed results and results below that level from the SARIF
  before it is uploaded to code scanning.
- `sync.py --update-pins`: rewrites only the plugin-ci pins in
  `.github/workflows/*.yml` and the plugin-ci `rev:` in
  `.pre-commit-config.yaml`; `with:` blocks, suppressions and all other lines
  stay as they are.
- New stamped files: `.skill_scannerrc.json` (so the pre-commit scanner hook
  uses the policy file), `ruff.toml` (only when the repo has no ruff
  configuration) and `.editorconfig` (never overwritten).
- Policy template: path-scoped suppressions for `__pycache__/*.pyc`
  (`BYTECODE_ANALYSIS_UNAVAILABLE`, `BYTECODE_SOURCE_MISMATCH`), and commented
  examples for `ALLOWED_TOOLS_BASH_VIOLATION`, `DATA_EXFIL_SOCKET_CONNECT` and
  a `severity:` re-rating.
- `templates/dependabot.yml`: a commented-out `pip` block.
- Tests for plugin-ci itself under `tests/` (sync.py, the Python matrix, the
  shell file selection, the scan-path and SARIF steps, release references),
  run by a new `unit-tests` job in `self-test.yml`.

### Changed

- `plugin-test.yml`: `python-versions` defaults to `auto` (floor from
  `requires-python` in `<plugin-path>/pyproject.toml`, 3.9 when there is none,
  plus 3.13). A first job resolves the matrix and prints it: Ubuntu runs every
  listed version from 3.10 up, macOS runs exactly one. The literal `exclude`
  entries are gone. Default `claude-code-version` is 2.1.334.
- `lint.yml`: `shell-paths` defaults to empty, meaning every tracked `*.sh`
  file minus `shell-exclude` (default `^tests/fixtures/`); shellcheck runs
  with `--external-sources`. The pre-commit job sets `SKIP` from
  `pre-commit-skip` and installs pytest only when `plugin-pytest` is not
  skipped. ruff check and ruff format are separate steps.
- `skill-scan.yml`: the `paths` job checks out the repo and drops scan paths
  that do not exist, with one notice each; when none remain, the scanner jobs
  are skipped. `scan-all` runs without `--recursive` when every `SKILL.md` is
  at `<path>/<skill>/SKILL.md`. The scan fails when Python bytecode is
  committed under a scan path. SkillSpector is one job named
  `SkillSpector (non-blocking)` that scans each path and uploads one
  `skillspector-sarif` artifact.
- Shared hook `plugin-pytest` is a script (`hooks-precommit/plugin-pytest.sh`)
  that runs pytest with the first Python that can import it.
- `templates/pre-commit-config.yaml`: top-level `exclude: ^tests/fixtures/`,
  shellcheck `--external-sources`, and install notes.
- `scripts/sync.py`: stamped files get normal permissions (0666 minus the
  umask; an overwritten file keeps its mode); a short SHA gets a
  `git rev-parse` hint.

### Fixed

- A suppressed skill-scanner finding showed as an open code-scanning alert.
- `templates/skill-scanner-policy.yaml` said suppressed findings appear in
  JSON; skill-scanner 2.3.2 leaves them out of JSON and keeps them in SARIF.
- A skipped SkillSpector job showed `${{ matrix.path }}` as its name.
- README examples pinned a nonexistent `v1.0.0`.

### Upgrading from 0.1.0

Defaults that changed, and what a caller sees after bumping the pin:

- `python-versions`: `'["3.9","3.13"]'` became `auto`. With
  `requires-python >= 3.9` (or none) the matrix is the same as before
  (macOS 3.9, Ubuntu 3.13); with a higher floor it follows the floor.
- `shell-paths`: `"hooks tests"` became empty (every tracked `*.sh` file
  outside `tests/fixtures/`), so more scripts may be checked.
- `pre-commit-skip` (new): CI's pre-commit job skips `plugin-pytest`,
  `plugin-validate` and `skill-scanner`. Pass `""` to run them.
- `sarif-min-level` (new): `note`-level and suppressed results are no longer
  uploaded. Pass `note` to upload everything except suppressed results.
- `claude-code-version`: 2.1.332 became 2.1.334.

A caller that passes explicit inputs (for example
`python-versions: '["3.10","3.13"]'`, `shell-paths: "plugin-evals"`,
`scan-paths: "skills"`, `claude-code-version: "2.1.334"`,
`skillspector: true`) has nothing to change. To move the pins, run
`scripts/sync.py <repo> --update-pins --apply`, or let Dependabot bump
`ci.yml` and the pre-commit `rev:`. To pick up the new files
(`.skill_scannerrc.json`, `ruff.toml`, `.editorconfig`), run `sync.py`
without `--force`: existing files are left alone and only missing ones are
created. Check the new `.editorconfig` before committing it: it tells shfmt
to indent with two spaces, so a repo whose scripts use tabs should delete its
`[*.sh]` block (on a copy of claude-agent-sdk-skills, one of 14 scripts would
otherwise fail `shfmt -d`). The policy template's new `__pycache__` entries
are not added to an existing `.skill-scanner-policy.yaml`; copy them over if
the pre-commit scanner hook trips on `.pyc` files.

## [0.1.0] - 2026-11-30

### Added

- Reusable workflows: `plugin-test.yml`, `lint.yml`, `skill-scan.yml`,
  `secret-scan.yml`, and `plugin-eval-live.yml` (off unless
  `ENABLE_LIVE_EVALS` is `true`).
- `self-test.yml` running the reusable workflows against `tests/fixture-plugin/`.
- Shared pre-commit hooks: `plugin-validate`, `plugin-pytest`, `hook-case-tables`.
- Templates for plugin repos: caller CI, OpenSSF Scorecard, Dependabot,
  pre-commit config, skill-scanner policy, gitleaks config.
- `scripts/sync.py` to stamp the templates into a plugin repo.
