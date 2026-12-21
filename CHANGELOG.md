# Changelog

All notable changes to **CORA-Agentic** are documented in this file.
This project adheres to [Semantic Versioning](https://semver.org):
- **MAJOR (`X.0.0`)**: Breaking changes to CLI commands, YAML profile schemas, or vault formats.
- **MINOR (`0.X.0`)**: New role profiles, slash commands, model integrations, or UX enhancements.
- **PATCH (`0.0.X`)**: Bug fixes, test coverage, performance tweaks, and documentation syncs.

## [0.4.0] - 2026-12-22
### Changed
- Added new CLI commands for handoff, release, and status, along with real-time execution telemetry.
- `58dbe78` fix(handoff): resolve circular import and versioning issues
- `580c0e8` release: v0.3.2
- `c0b53ec` release: v0.3.1
- `3fc8189` release: v0.3.0
- `ce32e30` release: v0.2.1

## [0.3.2] - 2026-12-22
### Changed
- Updated ci.yml, HANDOFF.md, auditor.py, cli.py
- `c0b53ec` release: v0.3.1
- `3fc8189` release: v0.3.0
- `ce32e30` release: v0.2.1
- `6a86368` feat(release): add /release SemVer workflow and version-stamped HANDOFF.md
- `922ddfc` docs: release v0.2.0 with SemVer policy, CHANGELOG, and updated docs

## [0.3.1] - 2026-12-22
### Changed
- add /release SemVer workflow and version-stamped HANDOFF.md
- `3fc8189` release: v0.3.0
- `ce32e30` release: v0.2.1
- `6a86368` feat(release): add /release SemVer workflow and version-stamped HANDOFF.md
- `922ddfc` docs: release v0.2.0 with SemVer policy, CHANGELOG, and updated docs
- `c87fa87` chore: sync remaining updates and generated docs

## [0.3.0] - 2026-12-22
### Changed
- Add interactive slash-command autocomplete, persistent bottom status toolbar, categorized /help guide, and stream error recovery
- `ce32e30` release: v0.2.1
- `6a86368` feat(release): add /release SemVer workflow and version-stamped HANDOFF.md
- `922ddfc` docs: release v0.2.0 with SemVer policy, CHANGELOG, and updated docs
- `c87fa87` chore: sync remaining updates and generated docs
- `d310993` feat(git): auto-draft conventional commit messages from git diff via active LLM

## [0.2.1] - 2026-12-22
### Changed
- Add /release SemVer automation and version-stamped HANDOFF.md
- `6a86368` feat(release): add /release SemVer workflow and version-stamped HANDOFF.md
- `922ddfc` docs: release v0.2.0 with SemVer policy, CHANGELOG, and updated docs
- `c87fa87` chore: sync remaining updates and generated docs
- `d310993` feat(git): auto-draft conventional commit messages from git diff via active LLM
- `21473cb` fix(cli): rewrite clean command router with exact parsing, /back, /exit, and Ctrl+C safety

## [0.2.0] - 2026-12-22
### Added
- **1-Key Numeric Selection Everywhere**: Instant numeric shortcuts (`1`, `2`, `3`...) across `/project`, `/role`, `/model`, `/branch`, `/session`, `/undo`, and `/git`.
- **Adaptive Hardware Auto-Tuning & Trusted Model Installer (`/model`)**: Automatic Apple Silicon / Linux memory detection, GPU/CPU backend selection, safe default model matching, and self-healing `huggingface_hub` download progress.
- **7 Built-In Startup Role Profiles**: Added `cora_dev` (self-improving maintainer) and `founder_comms` (clean copy-paste prose output mode) alongside `cf_web`, `tech_content`, `wp_security`, `startup_strategy`, and `growth_marketing`.
- **Project-Aware Auto-Handoff (`/handoff`)**: Automatically generates `<project>/HANDOFF.md` with a progress spinner and workspace notice on `exit` and `/project` switch, plus one-click clipboard copy.
- **AI-Suggested Conventional Commits (`/git`)**: Inspects `git diff` via the active local model to pre-fill descriptive Conventional Commit messages.
- **Collision-Free Input & Navigation**: Exact slash-command parser protecting `/Users/...` paths, URLs, and multi-line pastes, plus `/back`, `/exit`, `/draft`, and double-`Ctrl+C` graceful shutdown.

### Fixed
- Microsecond checkpoint timestamps in `src/cora/vault.py` to prevent same-second snapshot collisions during `/undo`.
- Lazy `google.antigravity` import in `src/cora/engine.py` and Node 24-ready GitHub Actions (`@v6`).
- Single-line confirmation output in `save_report()` to eliminate duplicate terminal panels on `audit` and `review`.

## [0.1.0] - 2026-12-21
### Added
- Initial open-source release by **NIAA SYSTEMS** with LiteRT local multi-agent orchestration, dual-layer safety vault, and modular YAML profiles.

### Full Commit Trace
- `c87fa87` chore: sync remaining updates and generated docs (2026-12-22)
- `d310993` feat(git): auto-draft conventional commit messages from git diff via active LLM (2026-12-22)
- `21473cb` fix(cli): rewrite clean command router with exact parsing, /back, /exit, and Ctrl+C safety (2026-12-22)
- `a1dc04f` fix(cli): handle Ctrl+C gracefully with double-press exit and zero tracebacks (2026-12-22)
- `4ea7c68` fix(cli): use prompt_async inside active asyncio event loop (2026-12-22)
- `08912d2` fix(cli): support full multi-line paste in main prompt and skip git sync prompt in prose mode (2026-12-22)
- `552d68e` feat(handoff): finalize project-aware auto-handoff with progress spinner and notice (2026-12-21)
- `76957f3` feat(cli): add progress spinner and workspace notice during auto-handoff (2026-12-21)
- `c898026` feat: add /handoff command and living docs/HANDOFF.md context snapshot (2026-12-21)
- `bfecf8c` fix(ci): lazy-load google.antigravity for headless CI and upgrade actions to v6 (2026-12-21)
- `fd5514f` fix(vault): use microsecond checkpoint timestamps to prevent same-second snapshot collisions (2026-12-21)
- `0d11640` feat: CORA-Agentic v0.1.0 by NIAA SYSTEMS (2026-12-21)
- `1cb8427` feat: add numeric menus, adaptive hardware tuning, trusted model installer & complete docs (2026-12-21)
- `9dec537` Initial commit: CORA-Agentic multi-role startup orchestrator (2026-12-21)
