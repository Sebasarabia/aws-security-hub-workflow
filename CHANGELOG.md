# Changelog

Notable changes to this project. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/).

## [Unreleased]

### Fixed

- The Lambda package is identical no matter which folder it is built in.

## [0.2.0] - 2026-12-26

### Added

- `workflow_enabled` keeps the stack deployed while EventBridge routing is off.
- `create_alarm_topic` creates an encrypted topic that alarms can publish to, and
  `alarm_action_arns` sends them to existing targets.
- A processing-failures queue retains events that exhaust their Lambda retries, with alarms
  for retained events and for events that could not be saved.
- `verify_deployment.py` checks the new queue and supports disabled workflows.

### Changed

- Python dependencies are locked with hashes in `uv.lock`; `uv` replaces `pip` and the
  requirements files for setup and packaging.
- Follow the [upgrade steps](docs/deployment.md#upgrading-from-v010) for v0.1.0 stacks.
- `verify_deployment.py` requires `--failure-queue-url`.
- The metric `service` dimension is now the function name, so deployments no longer share
  a failure metric. Update dashboards that filter on `finding-processor`.
- `environment` accepts any short lowercase name, and the `Project` tag follows
  `project_name`.

### Fixed

- Severe OCSF findings marked `In Progress`, `Unknown`, or `Other` are escalated instead of
  silently ignored.
- OCSF `Fatal` findings identified only by `severity_id` are escalated.
- Out-of-range severity scores and invalid characters no longer crash processing.
- A finding whose triage decision changes is no longer suppressed as a duplicate.
- Contradictory OCSF severity values use the more severe one.
- `verify_deployment.py` works in `dual` mode and no longer reports a package check that it
  did not run.

## [0.1.0] - 2026-08-29

Initial release. See the [release notes](docs/release-notes-v0.1.0.md).

[Unreleased]: https://github.com/Sebasarabia/aws-security-hub-workflow/compare/v0.2.0...main
[0.2.0]: https://github.com/Sebasarabia/aws-security-hub-workflow/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/Sebasarabia/aws-security-hub-workflow/releases/tag/v0.1.0
