# plugin-ci

Free, secret-less, reusable GitHub Actions CI for open-source
[Claude Code](https://code.claude.com) plugins: repositories with
`.claude-plugin/plugin.json`, `skills/*/SKILL.md`, bash hooks under `hooks/`,
standard-library Python scripts and pytest tests under `tests/`.

Nothing that runs by default needs a repository secret or a paid service.
Every third-party action is pinned to a full commit SHA, every downloaded
binary is checked against a SHA-256 hard-coded in the workflow, every workflow
starts from `permissions: {}`, and checkouts never keep credentials.

## Workflows

All reusable workflows live in `.github/workflows/` and are `on: workflow_call`
only. Triggers (`push`, `pull_request`, `schedule`, `workflow_dispatch`) and
concurrency belong in the caller. A called workflow can never get more
permissions than the calling job grants, so the caller must grant what is
listed under "Caller permissions".

| Workflow | What it runs | Blocking | Caller permissions |
|---|---|---|---|
| `plugin-test.yml` | pytest on ubuntu-latest and macos-latest for the Python versions resolved from your inputs (installs only `pytest`); asserts `/bin/bash` is 3.x on macOS and exports `PLUGIN_CI_BIN_BASH_MAJOR=3`; checks `jq`; installs the Claude Code CLI at an exact version and runs `claude plugin validate <path> --strict` with an empty `HOME` and auto-update off | yes | `contents: read` |
| `lint.yml` | shellcheck + `shfmt -d` on `*.sh`; `ruff check` + `ruff format --check`; actionlint; zizmor (offline audits, fails on findings); `pre-commit run --all-files` when `.pre-commit-config.yaml` exists | yes | `contents: read` |
| `skill-scan.yml` | Cisco skill-scanner (offline analyzers + behavioral) per scan path, SARIF per path; optional NVIDIA SkillSpector `--no-llm` | skill-scanner yes, SkillSpector no | `contents: read`, `security-events: write` |
| `secret-scan.yml` | gitleaks over the full git history, SARIF; Betterleaks as a second opinion | gitleaks yes, Betterleaks no | `contents: read`, `security-events: write` |
| `plugin-eval-live.yml` | `claude plugin eval` against the real API; skipped unless the caller repo sets `ENABLE_LIVE_EVALS=true` | when enabled | `contents: read` |

### `plugin-test.yml` inputs

| Input | Type | Default | Meaning |
|---|---|---|---|
| `plugin-path` | string | `"."` | Plugin root (holds `.claude-plugin/plugin.json`); tests run from here |
| `python-versions` | string | `"auto"` | `auto`, or a JSON array such as `'["3.10","3.13"]'`; see "How the Python matrix is resolved" |
| `macos-python` | string | `""` | The one Python version run on macOS; empty means the first entry of the resolved list |
| `claude-code-version` | string | `"2.1.334"` | Exact `@anthropic-ai/claude-code` version (`X.Y.Z`), or `latest` |
| `test-command` | string | `"python3 -m pytest tests -q"` | Test command, run with bash in `plugin-path` |
| `run-macos` | boolean | `true` | Also run on macos-latest (bash 3.2 at `/bin/bash`) |
| `macos-continue-on-error` | boolean | `false` | Let the macOS pytest job fail without failing the workflow; Ubuntu jobs still gate |
| `validate` | boolean | `true` | Run `claude plugin validate --strict` |

pytest is `8.4.2` on Python 3.9 (the last release that supports it) and
`9.2.0` on 3.10+. Node for the CLI install is pinned to `24.22.3`.

**`macos-continue-on-error`.** Sets `continue-on-error` on the macOS entry
of the pytest matrix only. The workflow run then passes when only macOS
fails; the macOS job itself still shows as failed, so a branch-protection
rule that requires that job's check by name still blocks. Use it
while you fix a macOS-only failure (bash 3.2, BSD tools, case-insensitive
paths), not as a permanent setting: macOS is where `/bin/bash` 3.2 is tested.
It does not help when GitHub cancels the macOS job because no runner picked
it up ("The job was not acquired by Runner of type hosted"): a cancelled job
still turns the run red. Re-run the failed jobs, or set `run-macos: false`
for that run.

**`claude-code-version`.** `latest` is resolved at run time with
`npm view @anthropic-ai/claude-code version`; the log prints the version it
resolved to, and that exact version is installed and checked against
`claude --version`. Dependabot cannot bump a workflow input, so a caller
either passes `latest` (validation follows the CLI your users get, and a new
CLI release can turn CI red without a commit) or bumps the exact version by
hand. The same input with the same rules exists in `plugin-eval-live.yml`.

#### How the Python matrix is resolved

A small first job (`Resolve Python matrix`) reads the inputs and prints the
matrix it builds:

1. `python-versions: auto` (the default): the floor is read from
   `requires-python` in the `[project]` table of `<plugin-path>/pyproject.toml`.
   `>=3.10`, `>=3.10,<4`, `~=3.10` and `==3.10.*` are understood. With no
   file, no key or another form, the floor is 3.9 and a notice says so. The
   list is `[floor, "3.13"]`, or just `[floor]` when the floor is 3.13 or
   higher.
2. A JSON array is used as given. Each entry must be a quoted version such as
   `"3.12"`; anything else fails the job with an `::error::` line.
3. Ubuntu runs every version in the list from 3.10 up (GitHub's Ubuntu image
   no longer offers older ones). If that leaves Ubuntu with nothing, a notice
   says so.
4. macOS (when `run-macos` is true) runs exactly one version, because macOS
   runners are scarce: `macos-python`, else the first entry of the list.

| Input | Ubuntu | macOS |
|---|---|---|
| `auto`, `requires-python = ">=3.9"` or no `pyproject.toml` | 3.13 | 3.9 |
| `auto`, `requires-python = ">=3.10"` | 3.10, 3.13 | 3.10 |
| `auto`, `requires-python = ">=3.13"` | 3.13 | 3.13 |
| `'["3.10","3.13"]'` | 3.10, 3.13 | 3.10 |
| `'["3.11","3.12"]'`, `macos-python: "3.12"` | 3.11, 3.12 | 3.12 |
| `'["3.9"]'` | none (notice) | 3.9 |

The macOS job uses the Python that `actions/setup-python` installs, not the
system `python3`; `/bin/bash` is still the system bash 3.2.

### `lint.yml` inputs

| Input | Type | Default | Meaning |
|---|---|---|---|
| `shell-paths` | string | `""` | Empty: every `*.sh` file tracked by git. Otherwise space-separated paths searched for `*.sh`; missing paths and no files are skipped with a notice |
| `shell-exclude` | string | `"^tests/fixtures/"` | Extended regex (`grep -E`); `*.sh` paths that match are not checked. Empty excludes nothing |
| `python-paths` | string | `"."` | Space-separated paths for ruff |
| `run-ruff` | boolean | `true` | Run the ruff job |
| `ruff-format-check` | boolean | `true` | Run `ruff format --check` in the ruff job |
| `run-pre-commit` | boolean | `true` | Run pre-commit if `.pre-commit-config.yaml` exists (cache: `~/.cache/pre-commit`) |
| `pre-commit-skip` | string | `"plugin-pytest,plugin-validate,skill-scanner"` | Hook ids passed to pre-commit as `SKIP`, because `plugin-test.yml` and `skill-scan.yml` already run those checks. Empty skips nothing. pytest is installed for the job only when `plugin-pytest` is not skipped |

Tool versions: shellcheck 0.12.0, shfmt 3.15.0 and actionlint 1.7.12 (release
binaries, SHA-256 verified), ruff 0.17.8, zizmor 1.33.1, pre-commit 4.7.0 (pip,
exact versions). shellcheck is installed instead of taken from the runner
image, so its rule set only changes with a plugin-ci release; it runs with
`--external-sources` so a script may `source` a file that is not checked
itself, and actionlint uses the same binary for `run:` scripts.

**shellcheck in CI and in pre-commit.** Both run shellcheck 0.12.0: CI
installs the release binary, and since 0.3.1 the pre-commit template uses
shellcheck-py `v0.12.0.1`. A repo whose hook is still at
`v0.11.0.1` (shellcheck 0.11.0) can pass locally and fail in CI on rules 0.11
does not know, for example SC2337 (`cmd | grep -q` under `pipefail` is racy;
use `grep -q ... <<<"$value"` or `[[ $value =~ $re ]]`); move its hook to
`v0.12.0.1`. A local `actionlint` uses whatever `shellcheck` is on your PATH,
so install shellcheck 0.12.0 locally to see the same findings there.

ruff uses your repository's ruff configuration. Without one, ruff 0.17 applies
its own default rule set, which is much wider than older ruff defaults; see
"First adoption".

actionlint ignores only the `unexpected key "cache-mode"` finding, because the
Scorecard template uses that new top-level key and actionlint 1.7.12 (the
newest release on 2026-12-02) does not know it yet. If you run plain
`actionlint` locally, pass the same flag:
`actionlint -ignore 'unexpected key "cache-mode"'`.

### `skill-scan.yml` inputs

| Input | Type | Default | Meaning |
|---|---|---|---|
| `scan-paths` | string | `"skills hooks"` | Space-separated paths, each scanned in its own matrix job. A path that does not exist is dropped with a notice; if none remain, the scanner jobs are skipped |
| `policy-file` | string | `".skill-scanner-policy.yaml"` | skill-scanner policy, used when the file exists |
| `fail-on-severity` | string | `"high"` | Fail at or above `critical`, `high`, `medium`, `low` or `info` |
| `skillspector` | boolean | `false` | Also run NVIDIA SkillSpector (non-blocking) |
| `upload-sarif` | boolean | `true` | Upload SARIF to code scanning |
| `sarif-min-level` | string | `"warning"` | Lowest SARIF level uploaded: `note` (everything), `warning` or `error` |

How each path is scanned by skill-scanner 2.3.3 (`--use-behavioral --lenient`,
never `--use-llm`, `--use-virustotal`, `--use-aidefense` or `--use-osv`):

- a folder whose skills all sit at `<path>/<skill>/SKILL.md`:
  `skill-scanner scan-all <path>`. Without `--recursive` the scanner finds the
  same skills and findings and does not treat each `references/` folder as a
  skill (which logged three lines per folder);
- a folder with `SKILL.md` deeper down (or at the path itself):
  `skill-scanner scan-all <path> --recursive`;
- a plugin `hooks/` folder (no `SKILL.md`, has `hooks.json`):
  `skill-scanner scan <path> --skill-file hooks.json`. Lenient mode needs at
  least one metadata file, so `hooks.json` stands in for `SKILL.md`; the
  scripts beside it are analyzed and the pseudo-skill is named after the
  folder (`hooks`);
- a folder with top-level `*.md` files but no `SKILL.md` (e.g. commands):
  `skill-scanner scan <path>` in lenient mode;
- anything else is skipped with a warning.

Committed Python bytecode (`__pycache__/` or `*.pyc` tracked by git) under a
scan path fails the scan before the scanner runs; see "Expected scanner noise
on real plugins" for why.

**What reaches the Security tab.** Before upload, a step removes from the
SARIF every result that carries a `suppressions` entry (skill-scanner writes
policy-suppressed findings into SARIF that way, and code scanning would show
them as open alerts) and every result below `sarif-min-level` (the result's
`level`, else its rule's default level, else `warning`). It prints how many
results were kept and dropped. This only shapes the upload: whether the job
fails is decided by the scanner's own exit code and `fail-on-severity`. Pass
`sarif-min-level: note` to upload note-level results too.

The SARIF category is `skill-scanner/<path>`, one per scan path. SkillSpector
runs as one job, `SkillSpector (non-blocking)`, that scans each path holding a
`SKILL.md` and keeps the reports as one workflow artifact
(`skillspector-sarif`), because its SARIF holds several runs per file and code
scanning rejects that.

SkillSpector 2.14.0 is installed only from the NVIDIA GitHub release wheel,
checked against a hard-coded SHA-256, never by name from PyPI: the PyPI name has
an OSV malicious-package advisory (MAL-2026-6561). Its dependencies still
resolve from PyPI.

**Be honest about what this gate is.** Rules-only skill scanning is a hygiene
gate, not a malware verdict. Cisco's own measured figures: rules alone catch
7.7% of malicious skills at HIGH (4.0% false positives); with their LLM judge,
33.7% are blocked at HIGH. This workflow deliberately runs without any LLM so it
needs no key. Pair it with code review.

### `secret-scan.yml` inputs

| Input | Type | Default | Meaning |
|---|---|---|---|
| `gitleaks-config` | string | `".gitleaks.toml"` | Passed with `--config` when the file exists (also to Betterleaks) |
| `betterleaks` | boolean | `true` | Run Betterleaks (non-blocking) |
| `upload-sarif` | boolean | `true` | Upload SARIF to code scanning |

gitleaks 8.30.1 runs `gitleaks git --redact --report-format sarif -v .` on a
full-history checkout. Betterleaks 1.10.1 (by the gitleaks author) runs the
same way with `--redact`; its live validation of findings (`--validation`)
stays off, so no found secret is ever sent anywhere. Betterleaks stays on 1.x
for now: in v2, `-v` turns that validation on (found credentials go to their
providers), the SARIF report flags are gone and legacy allowlists fail to
load; the move to v2 is planned as a separate release. Changes to
`.gitleaks.toml` can hide leaks, so review them like code (CODEOWNERS).

### `plugin-eval-live.yml` inputs (off by default)

| Input | Type | Default |
|---|---|---|
| `plugin-path` | string | `"."` |
| `model` | string | `"claude-opus-5-5"` |
| `judge-model` | string | `"claude-sonnet-5-5"` |
| `max-cost-usd` | string | `"10"` |
| `runs` | string | `"3"` |
| `claude-code-version` | string | `"2.1.334"` (exact `X.Y.Z`, or `latest`) |

Optional secret: `ANTHROPIC_API_KEY`. The job runs
`claude plugin eval <path> --scaffold --allow-tools Bash Write Edit --trust-plugin --runs N --ablation with-without --model M --judge-model J --threshold 0.8 --max-cost-usd C --no-publish --json results.json`
and uploads `results.json` as the `plugin-eval-results` artifact.

To enable live evals later, in the plugin repo:

1. Settings > Secrets and variables > Actions > **Secrets**: add
   `ANTHROPIC_API_KEY` (use a key with a spend limit).
2. Same page, **Variables**: add `ENABLE_LIVE_EVALS` = `true`.
3. Add a job to a `workflow_dispatch` (or release) workflow, never to
   `pull_request`:

   ```yaml
   live-eval:
     uses: alexaiarchitect/plugin-ci/.github/workflows/plugin-eval-live.yml@<sha> # v0.3.1
     permissions:
       contents: read
     secrets:
       ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}
   ```

The cost ceiling is enforced by the CLI (`--max-cost-usd`, exit 2 when hit).

## Using it from a plugin repo

The thin caller (`templates/caller-ci.yml`) pins plugin-ci by full commit SHA
with the tag as a comment; Dependabot (`github-actions` ecosystem) bumps it.
Releases are tagged `vMAJOR.MINOR.PATCH`; this README describes `v0.3.1`.

```yaml
name: ci
on:
  push:
    branches: [main]
  pull_request:
  schedule:
    - cron: "17 6 * * 1"
  workflow_dispatch:
permissions: {}
concurrency:
  group: ${{ github.workflow }}-${{ github.ref }}
  cancel-in-progress: true
jobs:
  plugin-test:
    uses: alexaiarchitect/plugin-ci/.github/workflows/plugin-test.yml@<40-char sha> # v0.3.1
    permissions:
      contents: read
  lint:
    uses: alexaiarchitect/plugin-ci/.github/workflows/lint.yml@<40-char sha> # v0.3.1
    permissions:
      contents: read
  skill-scan:
    uses: alexaiarchitect/plugin-ci/.github/workflows/skill-scan.yml@<40-char sha> # v0.3.1
    permissions:
      contents: read
      security-events: write
    with:
      upload-sarif: ${{ github.event_name != 'pull_request' || github.event.pull_request.head.repo.full_name == github.repository }}
  secret-scan:
    uses: alexaiarchitect/plugin-ci/.github/workflows/secret-scan.yml@<40-char sha> # v0.3.1
    permissions:
      contents: read
      security-events: write
    with:
      upload-sarif: ${{ github.event_name != 'pull_request' || github.event.pull_request.head.repo.full_name == github.repository }}
```

The `upload-sarif` expression turns uploads off for pull requests from forks,
whose token is read-only.

### Stamping the templates with `scripts/sync.py`

Dry run is the default: without `--apply`, `sync.py` only prints what it would
write, as diffs, and writes nothing.

```sh
python3 scripts/sync.py ../my-plugin --sha <plugin-ci commit sha> --tag v0.3.1           # dry run: prints diffs
python3 scripts/sync.py ../my-plugin --sha <plugin-ci commit sha> --tag v0.3.1 --apply   # writes missing files
python3 scripts/sync.py ../my-plugin --sha <sha> --tag v0.3.1 --apply --force            # also overwrites existing files
python3 scripts/sync.py ../my-plugin --sha <sha> --tag v0.3.1 --update-pins --apply      # moves only the plugin-ci pins
```

Without `--sha`/`--tag` it uses this checkout's `HEAD` and its exact tag. A
short SHA is refused; `git rev-parse <short>` in plugin-ci gives the full one.
New files get normal permissions (0666 minus your umask); an overwritten file
keeps its mode. Symlinks in the target are never followed or replaced.
It writes:

| Template | Destination | When it exists |
|---|---|---|
| `templates/caller-ci.yml` | `.github/workflows/ci.yml` | skipped unless `--force` |
| `templates/scorecard.yml` | `.github/workflows/scorecard.yml` | skipped unless `--force` |
| `templates/dependabot.yml` | `.github/dependabot.yml` | skipped unless `--force` |
| `templates/pre-commit-config.yaml` | `.pre-commit-config.yaml` | skipped unless `--force` |
| `templates/skill-scanner-policy.yaml` | `.skill-scanner-policy.yaml` | skipped unless `--force` |
| `templates/skill_scannerrc.json` | `.skill_scannerrc.json` | skipped unless `--force` |
| `templates/gitleaks.toml` | `.gitleaks.toml` | skipped unless `--force` |
| `templates/ruff.toml` | `ruff.toml` | only written when the repo has no ruff config at all (`ruff.toml`, `.ruff.toml`, or `[tool.ruff` in `pyproject.toml`); otherwise `skip ... ruff is already configured in <file>` |
| `templates/editorconfig` | `.editorconfig` | never overwritten, not even with `--force` |

Per repo and not shareable: the caller, Scorecard (its `publish_results` mode
rejects workflows that break its restrictions, so it stays a small standalone
file), and Dependabot. CodeQL comes from GitHub's default setup, so there is no
CodeQL workflow file.

#### Moving to a new release: `--update-pins`

`--force` replaces whole files, which loses your `with:` blocks and policy
suppressions. `--update-pins` changes only the pins and nothing else:

- in every `.github/workflows/*.yml` (and `*.yaml`):
  `alexaiarchitect/plugin-ci/<path>@<40-hex> # <tag>`;
- in `.pre-commit-config.yaml`: the `rev: <40-hex> # frozen: <tag>` line of the
  `repo: https://github.com/alexaiarchitect/plugin-ci` entry (other repos'
  revs are left alone), and the release in the header comment
  `# alexaiarchitect/plugin-ci templates/pre-commit-config.yaml (<tag>).`
  (looked for in the first five lines only). The output counts pins and
  header lines separately.

It is a dry run with a diff unless `--apply` is given, and it cannot be
combined with `--force`. After the pins it prints two kinds of advice and
still exits 0:

- **`New in this release, not applied:`** the stamped files the repo does
  not have (for example `.skill_scannerrc.json`, `.editorconfig`, or
  `ruff.toml` when there is no ruff config at all), with the `sync.py`
  command that creates them. Run it without `--apply` first to see the
  diffs; without `--force` it never touches existing files. A file you
  deleted on purpose is listed too; ignore it.
- **A ruff warning** when the repo's ruff config (`[tool.ruff]` in
  `pyproject.toml`, or its own `ruff.toml`) has no `exclude`,
  `extend-exclude` or `format.exclude` pattern for `*.md`: `ruff format`
  then rewrites Python code blocks in skill pages.

#### What Dependabot does not do

The stamped `dependabot.yml` bumps the plugin-ci `uses:` refs in the caller,
every pre-commit `rev:` and the SHA-pinned actions. It does not:

- refresh the `# frozen: <tag>` comment next to a SHA `rev:` (the SHA moves,
  the comment keeps naming the old tag), nor the template release in the
  pre-commit header comment. `sync.py --update-pins` fixes both;
- bump the `claude-code-version` input of `plugin-test.yml` or
  `plugin-eval-live.yml`, because a workflow input is not a dependency it
  knows. Bump it by hand, or pass `latest`;
- add the files or policy entries a new plugin-ci release brings; see the
  `New in this release` list above and the release's CHANGELOG entry.

The `repo: local` skill-scanner hook has no `rev:` at all, so after a
plugin-ci bump check that its `cisco-ai-skill-scanner==X.Y.Z` (and the hook
`name`) match the version in plugin-ci's `skill-scan.yml`, so the hook and CI
scan with the same scanner.

### First adoption

Most first-run failures on a real plugin come from formatting and tool setup,
not from the plugin. In order:

1. **ruff config.** Commit a ruff configuration before the first push: take
   the `ruff.toml` that `sync.py` stamps (line length 120, `tests/fixtures`
   excluded, rules `E F W I B UP` with `E501` ignored, Markdown not formatted,
   `target-version` taken from `requires-python`), or your own. Then run
   `ruff check --fix .` and `ruff format .` once and review the result. Without
   a config, ruff 0.17's default rule set reported 158 findings on one adopter
   and 506 on another. `ruff format` also formats Python code blocks inside
   Markdown files; the stamped `ruff.toml` leaves `*.md` alone, because skill
   reference pages are product content with their own length limits.
2. **`.editorconfig` for shfmt.** shfmt runs without flags in CI and in the
   pre-commit hook, so it reads `.editorconfig`; with none it expects tabs.
   The stamped `.editorconfig` asks for two-space indentation
   (`indent_size = 2`, `switch_case_indent = true`). If your scripts use tabs,
   delete its `[*.sh]` block before you commit it.
3. **`git add` before the first pre-commit run.** pre-commit only sees
   tracked files, so right after `sync.py --apply` a
   `pre-commit run --all-files` silently skips the stamped files. Stage them
   first.
4. **pre-commit needs on your machine:** a `python3.13` on PATH for the
   skill-scanner hook (or a changed `language_version`, see "No python3.13
   for the skill-scanner hook"), and a Python with pytest for `plugin-pytest`
   (it tries `$PLUGIN_CI_PYTHON`, the path in `.plugin-ci-python`,
   `.venv/bin/python`, `venv/bin/python`, `python3`, then `python3.13` down
   to `python3.10`; see "Which Python runs plugin-pytest").

### CI and pre-commit check the same files

- The stamped `.pre-commit-config.yaml` has a top-level
  `exclude: ^tests/fixtures/`. Fixtures are test inputs (invalid JSON,
  unpinned workflows, odd whitespace, fake keys) that no hook should rewrite
  or reject. `lint.yml`'s shell job leaves out the same folder through
  `shell-exclude`, and the stamped `ruff.toml` through `extend-exclude`.
- **The trade-off of that top-level `exclude`.** It applies to every hook,
  ruff included. If `tests/fixtures/` holds real Python (helpers, conftest
  files, fake servers the tests import) and your ruff config does not exclude
  that folder (your own `[tool.ruff]`, not the stamped `ruff.toml`), CI's
  `ruff check .` and `ruff format --check .` lint those files while the local
  ruff hooks never see them: commits pass locally and CI fails. Pick one:
  add `tests/fixtures` to ruff's `extend-exclude` (CI then skips them too),
  or move the exclude from the top level onto the hooks that must not touch
  fixtures (`end-of-file-fixer`, `trailing-whitespace`, `check-yaml`,
  `check-json`, `shellcheck`, `shfmt`, `actionlint`, `zizmor`, `gitleaks`) so
  the ruff hooks check fixtures as CI does.
- With the default `shell-paths`, CI checks every tracked `*.sh` file, as the
  pre-commit shellcheck and shfmt hooks do. Both run shellcheck 0.12.0 with
  `--external-sources` (see "shellcheck in CI and in pre-commit").
- zizmor in CI runs `zizmor .`, which audits the root `.github/` and not
  workflow files elsewhere in the tree. The pre-commit hook gets every
  matching file, so a workflow fixture outside `tests/fixtures/` would be
  audited there and not in CI; keep such fixtures under `tests/fixtures/`.

### pre-commit

pre-commit has no remote config include, so `templates/pre-commit-config.yaml`
is copied into each plugin repo. It runs shellcheck, shfmt, ruff, actionlint,
zizmor, gitleaks, Cisco skill-scanner, the basic `pre-commit-hooks`, and three
shared hooks from this repo (`.pre-commit-hooks.yaml`):

| Hook id | Does |
|---|---|
| `plugin-validate` | `claude plugin validate . --strict` if `claude` is on PATH, else prints a skip notice and passes |
| `plugin-pytest` | `-m pytest tests` plus the hook's `args:` with the first Python that can import pytest (see below). Prints which one it uses; fails with the fix when none has pytest; passes when there is no `tests/` |
| `hook-case-tables` | runs `tests/run_hook_cases.sh` with `/bin/bash` (3.2 on macOS) if the file exists |

#### Which Python runs plugin-pytest

The hook runs `<python> -m pytest tests`, followed by whatever you put in the
hook's `args:` (since 0.3.0 it no longer adds `-q`; add `args: ["-q"]` to
get it back). It uses the first of these that can import pytest:

1. `$PLUGIN_CI_PYTHON`, a path or a command name. If it cannot run or has no
   pytest, the hook says so and tries the others.
2. `.plugin-ci-python` at the repo root: exactly one line, the path of a
   Python (absolute, `~/...`, or relative to the repo root). A second line,
   an empty file or a path that is not an executable file fails the hook
   with a message, because a broken explicit choice should not silently fall
   back. It is per machine, so keep it out of git (`.gitignore` or
   `.git/info/exclude`).
3. `.venv/bin/python`, then `venv/bin/python`.
4. `python3`, then `python3.13` down to `python3.10` on PATH.

**A venv inside the checkout and tests that walk the tree.** A `.venv/` in
the repo holds thousands of files, among them `*.py` files and scripts from
installed packages. Tests that walk the repo (for example "every `*.sh` is
executable", "no file contains a key-like string", or "every Python file
compiles on 3.9") find them and fail or slow down locally, while CI, which
has no `.venv`, passes. Either make such tests skip `.venv`/`venv` and
gitignored paths, or keep the venv outside the checkout and point the hook
at it:

```sh
python3 -m venv ~/.venvs/my-plugin && ~/.venvs/my-plugin/bin/python -m pip install pytest
echo ~/.venvs/my-plugin/bin/python > .plugin-ci-python   # or: export PLUGIN_CI_PYTHON=...
```

#### The skill-scanner hook

The skill-scanner hook installs the `cisco-ai-skill-scanner==2.3.3` wheel
through a `repo: local` hook, because the git-repo form builds from source and
needs Go 1.27.1+. The wheel needs Python 3.11-3.14, and the hook pins
`python3.13`. Its entry point has no `--policy` flag; it reads
`.skill_scannerrc.json` (stamped), which points it at
`.skill-scanner-policy.yaml`, so the hook and CI apply the same suppressions.

**No python3.13 for the skill-scanner hook.** pre-commit builds the hook's
virtualenv before any hook code runs, so a missing interpreter cannot be
caught by a wrapper. The whole `pre-commit run` (every hook, not just this
one) stops with:

```text
An unexpected error has occurred: CalledProcessError: command: (..., '-mvirtualenv', ..., '-p', 'python3.13')
return code: 1
stdout:
    RuntimeError: failed to find interpreter for Builtin discover of python_spec='python3.13'
```

Change the hook's `language_version` in your `.pre-commit-config.yaml` to a
Python 3.11-3.14 you have, by name or by path:

```yaml
      - id: skill-scanner
        language_version: python3.12                  # or
        language_version: /opt/homebrew/bin/python3.12
```

(one `language_version:` line, not both). A newer default `python3` such as
3.15 does not work: the scanner ships no wheel for it. To commit once without
the hook, `SKIP=skill-scanner git commit ...` also works, because pre-commit
does not build environments for skipped hooks. CI is not affected: its
pre-commit job skips this hook by default and `skill-scan.yml` runs the
scanner on its own Python 3.13.

In CI, `lint.yml` skips `plugin-pytest`, `plugin-validate` and `skill-scanner`
(input `pre-commit-skip`), because the other workflows run those checks with
pinned tools.

### Suppressing findings in test fixtures

Both starter files show path-scoped examples:

- `.skill-scanner-policy.yaml`: `suppressions` entries with `rule_id`,
  `skills` and/or `paths`, a `reason`, and an `expires` date after which the
  entry stops applying. Adding `severity:` re-rates a finding instead of
  hiding it.
- `.gitleaks.toml`: `[[allowlists]]` blocks with `paths` (and optionally
  `targetRules`) on top of the default rules.

skill-scanner 2.3.3 leaves a suppressed finding out of its summary and of
the `findings` list in `--format json` (JSON lists it under
`suppressed_findings`), and keeps it in SARIF with a `suppressions` entry;
`skill-scan.yml` drops those before upload.

### Expected scanner noise on real plugins

What skill-scanner 2.3.2 reported on the first adopters (2.3.3 reported the
same static findings on the trees re-checked for plugin-ci 0.3.0), plus the
notices plugin-ci prints itself; none of it a real problem:

| Rule | Level | Cause | What to do |
|---|---|---|---|
| `MANIFEST_MISSING_LICENSE` | INFO | no `license:` in `SKILL.md` frontmatter, although the repo has a `LICENSE` | add `license:` or ignore (not uploaded by default) |
| `MANIFEST_DESCRIPTION_TOO_LONG` | LOW | description over the Agent Skills spec's 1024 characters; Claude Code accepts it | shorten, or ignore (not uploaded by default) |
| `UNDECLARED_NETWORK_DESTINATION` | LOW | placeholder hosts such as `*.internal` in generated example config | ignore, or suppress for the file |
| `YARA_indirect_prompt_injection_generic` | MEDIUM | a table row in a reference page that describes validation rules | suppress for the file with a reason |
| `SECRET_PASSWORD_VAR` | MEDIUM | code that picks a secret's name (`"ANTHROPIC_API_KEY"`) or a `${{ secrets.X }}` template string | suppress for the file |
| `BEHAVIOR_BASH_TAINT_FLOW` | MEDIUM | a shell snippet inside a reference page | suppress for the file |
| `ALLOWED_TOOLS_NETWORK_USAGE`, `TOOL_ABUSE_UNDECLARED_NETWORK` | MEDIUM | a skill that documents network calls | suppress for the skill with a reason, or re-rate |
| `ALLOWED_TOOLS_BASH_VIOLATION` | HIGH (blocks) | a `Bash(python3 *)` skill whose script uses `subprocess`; the child runs inside the allowed python3 | suppress for the skill (example in the policy template) |
| `DATA_EXFIL_SOCKET_CONNECT` | CRITICAL (blocks) | `socket.create_connection` used as a local port probe | suppress for the file (example in the policy template) |
| `BYTECODE_ANALYSIS_UNAVAILABLE` | HIGH (blocks, locally only) | `__pycache__/*.pyc` from a local test run by a different Python version than the scanner's (the pre-commit hook's `language_version`, 3.13 by default): the scanner cannot read that bytecode format | suppressed for `**/__pycache__/*.pyc` in the stamped policy; copy the entry into a policy stamped before 0.2.0 |
| `BYTECODE_SOURCE_MISMATCH` | CRITICAL (blocks, locally only) | the same caches written by the scanner's own Python version, but before the source was last edited. Which of the two bytecode rules you see depends on which Python ran your tests last, so changing either Python swaps one for the other | same: suppressed for `**/__pycache__/*.pyc` in the stamped policy |
| `PYCACHE_FILES_DETECTED` | LOW (locally only) | one per `__pycache__/` folder left by a local test run | suppressed for `**/__pycache__` in the 0.3.0 policy template (with an expiry); copy the entry into an older policy |
| `LAZY_LOAD_DEEP_NESTING` | MEDIUM, flaky | appears in some scans and not others of the same unchanged tree (seen with 2.3.2) | check the reference chain once; it does not block at `high`, but it would make a `fail-on-severity: medium` gate flaky |
| `::notice::Scan path hooks does not exist; not scanning it.` | notice (plugin-ci) | the default `scan-paths: "skills hooks"` in a plugin without `hooks/` | nothing; or pass `scan-paths: "skills"` to silence it |

Re-rate a true-but-harmless finding with `severity:` rather than hide it, and
give every suppression an `expires` date. The two bytecode entries have no
expiry because they only ever match local caches and would block commits
again the day they expired: the scanner has no setting to skip files, and
`skill-scan.yml` fails when bytecode is committed, so they cannot hide
anything that ships. The `PYCACHE_FILES_DETECTED` entry is LOW and never
blocks at `high`, so it has an expiry like the entries you add.

By default, suppressed results and `note`-level results (most `INFO` and
`LOW` findings) are not uploaded to code scanning; `sarif-min-level: note`
uploads note-level results as well.

### One-time repository settings plugin-ci assumes

- **Code scanning available**: any public repository, or a private one with
  GitHub Code Security. Without it the SARIF upload steps fail (the scans
  still gate); pass `upload-sarif: false` to `skill-scan.yml` and
  `secret-scan.yml`.
- **CodeQL default setup** turned on (Settings > Code security); there is no
  CodeQL workflow file.
- **Dependabot security updates** turned on, next to the stamped
  `dependabot.yml` version updates.
- **Who may open pull requests**: the repository setting
  `pull_request_creation_policy` set to collaborators only, if you want that.
- **Pushing workflow files with a personal access token** needs the
  `workflow` scope (classic token) or "Workflows: write" (fine-grained
  token); otherwise GitHub refuses the push that adds `.github/workflows/`.

### Scorecard and test fixtures

OpenSSF Scorecard has no path exclusions. A fixture such as an unpinned
`Dockerfile` under `tests/fixtures/` lowers the Pinned-Dependencies score and
opens an alert. Either dismiss those alerts in the Security tab with a reason,
or pin the fixture by digest where that does not change what it tests.

### Notes for test suites

Ubuntu runners have folders under `/tmp` that the runner user cannot read
(for example `/tmp/snap-private-tmp`), so code that walks up the directory
tree from a temporary file must tolerate `PermissionError`.

Tests that walk the repository find a local `.venv/` that CI never has; see
"A venv inside the checkout and tests that walk the tree".

## This repo

- `.github/workflows/self-test.yml` runs the four reusable workflows through
  local references against `tests/fixture-plugin/` (a tiny valid plugin with
  one skill, one harmless hook and one pytest file) on every push and pull
  request to `main`. `plugin-test.yml` runs twice, once with
  `python-versions: auto` and once with an explicit list, and one scan path
  does not exist on purpose.
- `tests/` holds plugin-ci's own pytest suite (`python3 -m pytest` at the
  repo root, the `unit-tests` job in `self-test.yml`). The inline scripts of
  the workflows are tested by extracting them from the workflow files, so
  there is one copy of each.
- `.github/workflows/scorecard.yml` and `.github/dependabot.yml` are this
  repo's own copies of the templates.
- `.github/zizmor.yml` ignores `adhoc-packages` for the two workflows that
  `npm install` the Claude Code CLI: the version is validated as exact
  `X.Y.Z` (after resolving `latest`), the package has no dependencies, and its
  optional platform packages are pinned to the same version.

## License

Apache-2.0. See [LICENSE](LICENSE).
