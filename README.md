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
| `plugin-test.yml` | pytest on ubuntu-latest and macos-latest across the Python versions you list (installs only `pytest`); asserts `/bin/bash` is 3.x on macOS and exports `PLUGIN_CI_BIN_BASH_MAJOR=3`; checks `jq`; installs the Claude Code CLI at an exact version and runs `claude plugin validate <path> --strict` with an empty `HOME` and auto-update off | yes | `contents: read` |
| `lint.yml` | shellcheck + `shfmt -d` on `*.sh`; `ruff check` + `ruff format --check`; actionlint; zizmor (offline audits, fails on findings); `pre-commit run --all-files` when `.pre-commit-config.yaml` exists | yes | `contents: read` |
| `skill-scan.yml` | Cisco skill-scanner (offline analyzers + behavioral) per scan path, SARIF per path; optional NVIDIA SkillSpector `--no-llm` | skill-scanner yes, SkillSpector no | `contents: read`, `security-events: write` |
| `secret-scan.yml` | gitleaks over the full git history, SARIF; Betterleaks as a second opinion | gitleaks yes, Betterleaks no | `contents: read`, `security-events: write` |
| `plugin-eval-live.yml` | `claude plugin eval` against the real API; skipped unless the caller repo sets `ENABLE_LIVE_EVALS=true` | when enabled | `contents: read` |

### `plugin-test.yml` inputs

| Input | Type | Default | Meaning |
|---|---|---|---|
| `plugin-path` | string | `"."` | Plugin root (holds `.claude-plugin/plugin.json`); tests run from here |
| `python-versions` | string (JSON array) | `'["3.9","3.13"]'` | Python versions in the pytest matrix (with the defaults, 3.9 runs on macOS only because the Ubuntu image no longer offers it, and 3.13 runs on Ubuntu only to keep the scarce macOS runners to one job) |
| `claude-code-version` | string | `"2.1.332"` | Exact `@anthropic-ai/claude-code` version (must be `X.Y.Z`) |
| `test-command` | string | `"python3 -m pytest tests -q"` | Test command, run with bash in `plugin-path` |
| `run-macos` | boolean | `true` | Also run on macos-latest (bash 3.2 at `/bin/bash`) |
| `validate` | boolean | `true` | Run `claude plugin validate --strict` |

pytest is `8.4.2` on Python 3.9 (the last release that supports it) and
`9.2.0` on 3.10+. Node for the CLI install is pinned to `24.22.3`.

### `lint.yml` inputs

| Input | Type | Default | Meaning |
|---|---|---|---|
| `shell-paths` | string | `"hooks tests"` | Space-separated paths searched for `*.sh`; missing paths and no files are skipped with a notice |
| `python-paths` | string | `"."` | Space-separated paths for ruff |
| `run-pre-commit` | boolean | `true` | Run pre-commit if `.pre-commit-config.yaml` exists (cache: `~/.cache/pre-commit`) |

Tool versions: shfmt 3.14.1 and actionlint 1.7.12 (release binaries, SHA-256
verified), ruff 0.17.6, zizmor 1.33.1, pre-commit 4.7.0 (pip, exact versions),
shellcheck as preinstalled on ubuntu-latest. actionlint ignores only the
`unexpected key "cache-mode"` finding, because the Scorecard template uses that
new top-level key and actionlint 1.7.12 does not know it yet.

### `skill-scan.yml` inputs

| Input | Type | Default | Meaning |
|---|---|---|---|
| `scan-paths` | string | `"skills hooks"` | Space-separated paths; each one that exists is scanned in its own matrix job |
| `policy-file` | string | `".skill-scanner-policy.yaml"` | skill-scanner policy, used when the file exists |
| `fail-on-severity` | string | `"high"` | Fail at or above `critical`, `high`, `medium`, `low` or `info` |
| `skillspector` | boolean | `false` | Also run NVIDIA SkillSpector (non-blocking) |
| `upload-sarif` | boolean | `true` | Upload SARIF to code scanning |

How each path is scanned by skill-scanner 2.3.2 (`--use-behavioral --lenient`,
never `--use-llm`, `--use-virustotal`, `--use-aidefense` or `--use-osv`):

- a folder that contains any `SKILL.md`: `skill-scanner scan-all <path> --recursive`;
- a plugin `hooks/` folder (no `SKILL.md`, has `hooks.json`):
  `skill-scanner scan <path> --skill-file hooks.json`. Lenient mode needs at
  least one metadata file, so `hooks.json` stands in for `SKILL.md`; the
  scripts beside it are analyzed and the pseudo-skill is named after the
  folder (`hooks`);
- a folder with top-level `*.md` files but no `SKILL.md` (e.g. commands):
  `skill-scanner scan <path>` in lenient mode;
- anything else is skipped with a warning.

The SARIF category is `skill-scanner/<path>`, one per scan path. SkillSpector's
report is kept as a workflow artifact (`skillspector-sarif-<n>`), because its
SARIF holds several runs per file and code scanning rejects that.

SkillSpector 2.13.7 is installed only from the NVIDIA GitHub release wheel,
checked against a hard-coded SHA-256, never by name from PyPI: the PyPI name has
an OSV malicious-package advisory (MAL-2026-6561). Its dependencies still
resolve from PyPI. It only scans paths that contain a `SKILL.md`.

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
stays off, so no found secret is ever sent anywhere. Changes to
`.gitleaks.toml` can hide leaks, so review them like code (CODEOWNERS).

### `plugin-eval-live.yml` inputs (off by default)

| Input | Type | Default |
|---|---|---|
| `plugin-path` | string | `"."` |
| `model` | string | `"claude-opus-5-5"` |
| `judge-model` | string | `"claude-sonnet-5-5"` |
| `max-cost-usd` | string | `"10"` |
| `runs` | string | `"3"` |
| `claude-code-version` | string | `"2.1.332"` |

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
     uses: alexaiarchitect/plugin-ci/.github/workflows/plugin-eval-live.yml@<sha> # vX.Y.Z
     permissions:
       contents: read
     secrets:
       ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}
   ```

The cost ceiling is enforced by the CLI (`--max-cost-usd`, exit 2 when hit).

## Using it from a plugin repo

The thin caller (`templates/caller-ci.yml`) pins plugin-ci by full commit SHA
with the tag as a comment; Dependabot (`github-actions` ecosystem) bumps it.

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
    uses: alexaiarchitect/plugin-ci/.github/workflows/plugin-test.yml@<40-char sha> # v1.0.0
    permissions:
      contents: read
  lint:
    uses: alexaiarchitect/plugin-ci/.github/workflows/lint.yml@<40-char sha> # v1.0.0
    permissions:
      contents: read
  skill-scan:
    uses: alexaiarchitect/plugin-ci/.github/workflows/skill-scan.yml@<40-char sha> # v1.0.0
    permissions:
      contents: read
      security-events: write
    with:
      upload-sarif: ${{ github.event_name != 'pull_request' || github.event.pull_request.head.repo.full_name == github.repository }}
  secret-scan:
    uses: alexaiarchitect/plugin-ci/.github/workflows/secret-scan.yml@<40-char sha> # v1.0.0
    permissions:
      contents: read
      security-events: write
    with:
      upload-sarif: ${{ github.event_name != 'pull_request' || github.event.pull_request.head.repo.full_name == github.repository }}
```

The `upload-sarif` expression turns uploads off for pull requests from forks,
whose token is read-only.

### Stamping the templates with `scripts/sync.py`

```sh
python3 scripts/sync.py ../my-plugin --sha <plugin-ci commit sha> --tag v1.0.0           # dry run: prints diffs
python3 scripts/sync.py ../my-plugin --sha <plugin-ci commit sha> --tag v1.0.0 --apply   # writes new files
python3 scripts/sync.py ../my-plugin --sha <sha> --tag v1.0.1 --apply --force            # also overwrites existing files
```

Without `--sha`/`--tag` it uses this checkout's `HEAD` and its exact tag.
It writes:

| Template | Destination |
|---|---|
| `templates/caller-ci.yml` | `.github/workflows/ci.yml` |
| `templates/scorecard.yml` | `.github/workflows/scorecard.yml` |
| `templates/dependabot.yml` | `.github/dependabot.yml` |
| `templates/pre-commit-config.yaml` | `.pre-commit-config.yaml` |
| `templates/skill-scanner-policy.yaml` | `.skill-scanner-policy.yaml` |
| `templates/gitleaks.toml` | `.gitleaks.toml` |

Per repo and not shareable: the caller, Scorecard (its `publish_results` mode
rejects workflows that break its restrictions, so it stays a small standalone
file), and Dependabot. CodeQL comes from GitHub's default setup, so there is no
CodeQL workflow file.

### pre-commit

pre-commit has no remote config include, so `templates/pre-commit-config.yaml`
is copied into each plugin repo. It runs shellcheck, shfmt, ruff, actionlint,
zizmor, gitleaks, Cisco skill-scanner, the basic `pre-commit-hooks`, and three
shared hooks from this repo (`.pre-commit-hooks.yaml`):

| Hook id | Does |
|---|---|
| `plugin-validate` | `claude plugin validate . --strict` if `claude` is on PATH, else prints a skip notice and passes |
| `plugin-pytest` | `python3 -m pytest tests -q` (needs pytest in the system Python) |
| `hook-case-tables` | runs `tests/run_hook_cases.sh` with `/bin/bash` (3.2 on macOS) if the file exists |

The skill-scanner hook installs the `cisco-ai-skill-scanner==2.3.2` wheel
through a `repo: local` hook, because the git-repo form builds from source and
needs Go 1.27.1+. The wheel needs Python 3.11+.

### Suppressing findings in test fixtures

Both starter files show path-scoped examples:

- `.skill-scanner-policy.yaml`: `suppressions` entries with `rule_id`,
  `skills` and/or `paths`, a `reason`, and an `expires` date after which the
  entry stops applying.
- `.gitleaks.toml`: `[[allowlists]]` blocks with `paths` (and optionally
  `targetRules`) on top of the default rules.

## This repo

- `.github/workflows/self-test.yml` runs the four reusable workflows through
  local references against `tests/fixture-plugin/` (a tiny valid plugin with
  one skill, one harmless hook and one pytest file) on every push and pull
  request to `main`.
- `.github/workflows/scorecard.yml` and `.github/dependabot.yml` are this
  repo's own copies of the templates.
- `.github/zizmor.yml` ignores `adhoc-packages` for the two workflows that
  `npm install` the Claude Code CLI: the version is validated as exact
  `X.Y.Z`, the package has no dependencies, and its optional platform packages
  are pinned to the same version.

## License

Apache-2.0. See [LICENSE](LICENSE).
