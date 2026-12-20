# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/). Callers pin a release by its full
commit SHA, with the tag as a comment.

## [0.3.1] - 2026-12-20

Pin updates only; no input, output or behaviour changes.

### Changed

- NVIDIA SkillSpector 2.13.8 → 2.14.0 (`skill-scan.yml`; wheel SHA-256
  `c3e5b68d…419109af`, from the v2.14.0 release asset).
- `github/codeql-action/upload-sarif` v4.39.5 → v4.39.7
  (`536ab0cf61cdc964bbc218ac93b5274e7c297b2c`) in `skill-scan.yml`,
  `secret-scan.yml` (both uploads), `scorecard.yml` and
  `templates/scorecard.yml`.
- `actions/setup-node` v7.1.0 → v7.2.0
  (`8fccf151e3ba8038c300f83b40c8fd1e94f9c5ce`) in `plugin-test.yml` and
  `plugin-eval-live.yml`.
- ruff 0.17.6 → 0.17.8 (`lint.yml`) and `astral-sh/ruff-pre-commit`
  `v0.17.6` → `v0.17.8` (both pre-commit configs).
- shellcheck-py `v0.11.0.1` → `v0.12.0.1` (both pre-commit configs), so the
  pre-commit hook now runs shellcheck 0.12.0, the version `lint.yml` already
  installs. README and template comments no longer describe a version gap.
- Betterleaks stays at 1.10.1. `secret-scan.yml` and the README say why v2
  is not adopted yet: in v2 `-v` turns on validation, which sends found
  credentials to their providers; the SARIF report flags were removed; and
  legacy allowlists fail to load. The migration is planned separately.
- README and `sync.py` examples name `v0.3.1`.

## [0.3.0] - 2026-12-06

Tool updates and follow-ups from the adopters of 0.2.0.

### Added

- `plugin-test.yml`: input `macos-continue-on-error` (boolean, default
  `false`), set as `continue-on-error` on the macOS pytest job only.
- `lint.yml`: installs shellcheck 0.12.0 from the release tarball (SHA-256
  verified) in the shell job and in the actionlint job, instead of using the
  runner image's shellcheck, so the version is pinned.
- `sync.py --update-pins`: also rewrites the release in the
  `.pre-commit-config.yaml` header comment (first five lines only; counted
  separately in the output); lists the stamped files the repo does not have
  under `New in this release, not applied:` with the command that creates
  them; warns (exit code stays 0) when the repo's ruff config has no `*.md`
  exclude, because `ruff format` rewrites code blocks in Markdown.
- Shared hook `plugin-pytest`: reads the interpreter from a one-line
  `.plugin-ci-python` file at the repo root, after `$PLUGIN_CI_PYTHON` and
  before `.venv/bin/python`. A file with more than one line, an empty file,
  or a path that is not an executable file fails the hook with a message.
- Policy template: `PYCACHE_FILES_DETECTED` suppressed for `**/__pycache__`
  (with an expiry).
- README: the `tests/fixtures/` exclude trade-off for ruff, a venv outside the
  checkout for tests that walk the tree, the missing-`python3.13` failure of
  the skill-scanner hook and how to override `language_version`, what
  Dependabot does not update, the CI/pre-commit shellcheck version
  difference, and more rows in the scanner-noise table.
- Tests for the above, and a reminder test that fails when an actionlint pin
  moves past 1.7.12 while the `cache-mode` ignore is still in place.

### Changed

- Cisco skill-scanner 2.3.2 → 2.3.3 (`skill-scan.yml` and the pre-commit
  template). NVIDIA SkillSpector 2.13.7 → 2.13.8 (wheel SHA-256
  `ad3e91a2…5da1332`). shfmt 3.14.1 → 3.15.0 (`lint.yml`) and
  `scop/pre-commit-shfmt` `v3.14.1-1` → `v3.15.0-1` (both pre-commit configs).
  shellcheck-py stays at `v0.11.0.1` until it publishes a 0.12 release.
- Shared hook `plugin-pytest` no longer forces `-q`: it runs
  `-m pytest tests` followed by the hook's `args:`, and says when
  `$PLUGIN_CI_PYTHON` is not executable or not on PATH.
- The template's ruff comment no longer assumes the stamped `ruff.toml`.

### Fixed

- shellcheck 0.12 (SC2337) findings in workflow `run:` scripts: input
  checks in `plugin-test.yml` and `plugin-eval-live.yml` use `[[ =~ ]]`
  instead of `printf | grep -q` under `pipefail`, which also rejects a value
  with a valid first line followed by more lines; `lint.yml`'s
  `shell-exclude` match uses a here-string.
- README and policy template said suppressed findings are left out of
  `--format json`; they are left out of `findings` and listed under
  `suppressed_findings`.

### Upgrading from 0.2.0

- Move the pins: `scripts/sync.py <repo> --update-pins --apply` (now also
  fixes the pre-commit header comment), then follow its
  `New in this release, not applied` list and ruff warning, if any.
- In `.pre-commit-config.yaml`, bump by hand what Dependabot does not:
  `cisco-ai-skill-scanner==2.3.3` (and the hook `name`) in the local
  skill-scanner hook. Dependabot moves the shfmt `rev:`.
- Copy the `PYCACHE_FILES_DETECTED` entry from
  `templates/skill-scanner-policy.yaml` into an existing policy if the local
  hook reports `__pycache__` folders (and the two bytecode entries, if the
  policy predates 0.2.0).
- `plugin-pytest` output gets longer without `-q`; add `args: ["-q"]` to the
  hook to keep the old output.
- CI's shellcheck is now 0.12.0. It can report findings the runner's older
  shellcheck did not, most likely SC2337 (`cmd | grep -q` under `pipefail`).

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
