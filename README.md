# CORA-Agentic

CORA (Central Orchestration & Role Architecture) is a 100% local, open-source multi-agent orchestrator built for early-stage startup founders and lean engineering teams. Powered by Google Antigravity and LiteRT, CORA runs open-weights models (Gemma 4 26B / 31B / 12B / E4B, Qwen 4 35B-A3B, Qwen 3.5 9B, or any .litertlm model) locally on Apple Silicon unified memory while dynamically switching projects, Git branches, models, and specialized sub-agent teams.

## Key Capabilities
- 1-Key Number Selection Everywhere: Every interactive menu (/model, /role, /project, /branch, /session, /undo, /git) supports instant numeric selection (1, 2, 3...) as well as inline arguments (e.g., /role 2 or /project ~/my-app).
- Adaptive Hardware Auto-Tuning & Trusted Model Installer (/model): Automatically detects your chip and RAM, selects the safest default model and GPU/CPU backend, tunes speculative decoding and context turns to available memory, installs missing CLI dependencies (huggingface_hub), streams download progress, and auto-registers configs.
- Local-First Workspace & Git Lifecycle (/project, /git, /branch): Binds to your active terminal directory (pwd), checks Git initialization & remote origin status, and helps initialize repos, switch branches, or push/publish to GitHub (gh repo create).
- 7 Built-In Startup Role Profiles (/role, /new-profile):
  - cf_web: Cloudflare Workers, D1 SQL, Wrangler & 60fps frontend engineering.
  - tech_content: Technical blogs, Substack articles, LinkedIn posts & Reddit threads.
  - wp_security: WordPress attack hardening, Cloudflare Edge/WAF re-architecture & remediation.
  - startup_strategy: Business models, unit economics, SOPs, templates & competitive moats.
  - growth_marketing: Trend intelligence, ICP positioning & multi-channel campaign planning.
  - cora_dev: Self-improving maintainer team for CORA-Agentic features, CLI UX & docs.
  - founder_comms: Iterative email, client, vendor, partner & banker message refiner (clean copy-paste prose output).
- Session Continuity & Transcripts (/session, /logs): Resume previous project sessions with full turn context or start fresh anytime.
- Permissive Execution + Instant Rollback (/undo): Captures a git stash create object + .tar.gz snapshot + JSONL audit log before every task.
- Config Auto-Cleanup (/cleanup): Archives and prunes missing models, broken repo paths, duplicate skills, and orphaned LiteRT caches.

## Quickstart (macOS / Apple Silicon)

1. Clone & Install:
   git clone https://github.comvarunpilankar/CORA-Agentic.git

   cd CORA-Agentic
   python3 -m venv .venv && source .venv/bin/activate
   pip install --no-build-isolation -e .

2. Launch from Any Project Folder:
   cd ~/your-startup-project
   cora

On first launch (or via /model), pick any hardware-recommended .litertlm model by number (1, 2, 3...)—CORA handles downloading, dependency installation, and configuration automatically.

## Complete Command Reference

| Command | Usage & Behavior |
| :--- | :--- |
| /project | Pick # (0 for current pwd, 1..N for local folders, manual path, or clone) |
| /git | Pick # to git init, push to current/new branch, or create a GitHub repo |
| /branch | Pick # to checkout an existing branch or create a new branch |
| /role | Pick # to switch among the 7 startup profiles or create a custom team |
| /new-profile | Interactively generate and save a new permanent YAML profile |
| /model | View hardware fit, switch ready models by #, or download & auto-configure new ones |
| /draft | Multi-line input mode (end with END) for pasting long emails or specs |
| /session | Pick # to resume a saved project session or start a fresh session |
| /logs | Render the current session's Markdown transcript in the terminal |
| /undo | Pick # to roll back workspace files to any prior checkpoint |
| /cleanup | Archive and clean orphaned configs, missing repo paths, and stale LiteRT caches |
| /reload | Hot-reload edited YAML profiles or newly downloaded models |
| audit | Run a read-only technical/operational audit and save a Markdown report |
| review | Run a read-only pre-commit diff & security review before pushing |
| /handoff | Generate `<project>/HANDOFF.md` & copy takeover context to clipboard |
| /release | Bump SemVer (`patch`/`minor`/`major`), sync docs & tag Git release |
| /help | Display categorized command & shortcut reference table |
| /status | Show full workspace, hardware, sub-agent & session telemetry |

## Architecture & Safety Vault
All snapshots, daily audit/review reports, session transcripts, and structured operation logs (*.jsonl) live outside your project repositories in ~/.cora-vault/<project-name>/ to keep your Git history clean.

## License
MIT

## Maintainers & License
Built and maintained by **NIAA SYSTEMS**. Released under the MIT License.

## Versioning & Release Traceability
- **Current Release:** `v0.4.0` (tracked in `src/cora/__init__.py`, `pyproject.toml`, and `CHANGELOG.md`).
- **Semantic Versioning (`MAJOR.MINOR.PATCH`):**
  - `MAJOR` (`X.0.0`): Breaking CLI or YAML schema changes.
  - `MINOR` (`0.X.0`): New startup role profiles, slash commands, or model integrations.
  - `PATCH` (`0.0.X`): Bug fixes, test expansion, and documentation syncs.
- **Progress Tracking:** Every session auto-updates `<project>/HANDOFF.md` on exit or `/project` switch, while `CHANGELOG.md` records every versioned release.
