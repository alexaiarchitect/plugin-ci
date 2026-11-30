# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/). Callers pin a release by its full
commit SHA, with the tag as a comment.

## [Unreleased]

### Added

- Reusable workflows: `plugin-test.yml`, `lint.yml`, `skill-scan.yml`,
  `secret-scan.yml`, and `plugin-eval-live.yml` (off unless
  `ENABLE_LIVE_EVALS` is `true`).
- `self-test.yml` running the reusable workflows against `tests/fixture-plugin/`.
- Shared pre-commit hooks: `plugin-validate`, `plugin-pytest`, `hook-case-tables`.
- Templates for plugin repos: caller CI, OpenSSF Scorecard, Dependabot,
  pre-commit config, skill-scanner policy, gitleaks config.
- `scripts/sync.py` to stamp the templates into a plugin repo.
