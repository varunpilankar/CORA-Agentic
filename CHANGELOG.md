# Changelog

All notable changes to **CORA-Agentic** are documented in this file.

## [0.5.1] - 2026-12-22
### Changed
- Refactored core modules and overhauled project documentation and configuration.
- `bfebe5a` release: v0.5.3 - Enhanced CLI panel to display live and previously used agent status indi
- `a68a39f` release: v0.5.2 - Sanitize slash-containing branch names in report paths, display resumed
- `f7880cd` release: v0.5.1 - Sanitize slash-containing branch names in save_report()
- `388488b` fix(cli): guard google.antigravity import for headless CI test environments
- `624768a` ci: install prompt_toolkit and package in no-deps mode for clean Ubuntu test runs

## [0.5.0] - 2026-12-22
### Changed
- Add /queue overnight batch orchestrator with per-task snapshots, high-contrast 3-column Mission Control HUD, live tok/s telemetry, and strict context budgeting
- `2f27439` docs: refactor and professionalize project documentation
- `cce5d98` release: v0.4.0 - Added new CLI commands for handoff, release, and status, along with real
- `58dbe78` fix(handoff): resolve circular import and versioning issues
- `580c0e8` release: v0.3.2
- `c0b53ec` release: v0.3.1

## [0.4.0] - 2026-12-22
### Added
- New CLI commands: `/handoff`, `/release`, and `/status`.
- Real-time execution telemetry for enhanced monitoring.

### Fixed
- Resolved circular import and versioning issues in the handoff module (`58dbe78`).

## [0.3.2] - 2026-12-22
### Changed
- Updated CI workflows, `HANDOFF.md` generation, `auditor.py`, and `cli.py`.
- Integrated `/release` SemVer workflow and version-stamped `HANDOFF.md` (`6a86368`).
- Updated documentation and SemVer policy (`922ddfc`).

## [0.3.1] - 2026-12-22
### Added
- Refined `/release` workflow and `HANDOFF.md` versioning.

## [0.3.0] - 2026-12-22
### Added
- Interactive slash-command autocomplete.
- Persistent bottom status toolbar.
- Categorized `/help` guide.
- Stream error recovery.
- AI-suggested conventional commits via `/git` (`d310993`).

## [0.2.1] - 2026-12-22
### Added
- `/release` SemVer automation and version-stamped `HANDOFF.md`.
### Fixed
- Improved command router for exact parsing, `/back`, `/exit`, and `Ctrl+C` safety (`21473cb`).

## [0.2.0] - 2026-12-22
### Added
- **1-Key Numeric Selection**: Instant numeric shortcuts across `/project`, `/role`, `/model`, `/branch`, `/session`, `/undo`, and `/git`.
- **Adaptive Hardware Auto-Tuning**: Automatic Apple Silicon / Linux memory detection and backend selection (`/model`).
- **7 Built-In Startup Role Profiles**: Added `cora_dev` and `founder_comms`.
- **Project-Aware Auto-Handoff**: Automatically generates `<project>/HANDOFF.md` with progress indicators (`/handoff`).
- **AI-Suggested Conventional Commits**: Inspects `git diff` via LLM to pre-fill commit messages (`/git`).
- **Collision-Free Input & Navigation**: Protected slash-command parsing and graceful shutdown.
### Fixed
- Microsecond checkpoint timestamps in `src/cora/vault.py` to prevent collision during `/undo`.
- Lazy `google.antigravity` import for headless CI.

## [0.1.0] - 2026-12-21
### Added
- Initial open-source release with LiteRT local multi-agent orchestration, dual-layer safety vault, and modular YAML profiles.
