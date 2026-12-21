# CORA-Agentic

**CORA (Central Orchestration & Role Architecture)** is a 100% local, open-source multi-agent orchestrator built for early-stage startup founders and lean engineering teams. Powered by **Google Antigravity** and **LiteRT**, CORA runs open-weights models (**Gemma 4 26B**, **Qwen 3.8 27B**, or any `.litertlm` model) locally on Apple Silicon unified memory while dynamically switching projects, Git branches, models, and specialized sub-agent teams.

## Core Capabilities
1. **Hot-Swappable Local Models (`/model`)**: Auto-discovers `.litertlm` weights in `~/.litert-lm/` and switches cleanly between **Gemma 4 26B**, **Qwen 3.8 27B**, or future models without duplicating weights on disk.
2. **Modular Role Profiles (`/role` & `/new-profile`)**: Drop a YAML file into `config/profiles/` (or run `/new-profile` interactively) to switch roles, plugins, workspace skills, and sub-agent rosters on the fly.
3. **Live Workspace & Branch Switching (`/project`, `/branch`)**: Automatically detects local Git repositories, displays live branch and working-tree status (`✓` clean vs `*` uncommitted changes), and switches branches in place.
4. **Permissive Execution + Automatic Rollback (`/undo`)**: Creates a dual-layer checkpoint (`git stash create` ref + compressed `.tar.gz` workspace snapshot + JSONL audit log) before every task so you can revert any change in one command.

## Included Startup Role Profiles
- **`cf_web`**: Full-stack Cloudflare Workers, D1 SQL, Wrangler, and 60fps frontend engineering.
- **`tech_content`**: Technical blog writer, Substack/LinkedIn/Reddit distributor, and code-accuracy editor.
- **`wp_security`**: WordPress security auditor, Cloudflare Edge/WAF re-architect, and remediation ops.
- **`startup_strategy`**: Business model designer, unit economics analyst, SOP & template architect.
- **`growth_marketing`**: Market trend analyst, multi-channel campaign planner, and funnel optimizer.

## Quickstart (macOS / Apple Silicon)

1. **Clone & Install**
   git clone https://github.com<your-username>/CORA-Agentic.git
   cd CORA-Agentic
   python3 -m venv .venv && source .venv/bin/activate
   pip install -e .

2. **Add Local Models**
   Place `.litertlm` model packages inside `~/.litert-lm/models/`:
   - `~/.litert-lm/models/gemma4-26b/model.litertlm`
   - `~/.litert-lm/models/qwen3.8-27b/model.litertlm`

3. **Run CORA**
   cora

## Slash Commands Reference
| Command | Action |
| :--- | :--- |
| `/model` | List and switch between local LiteRT models (`gemma-4-26b`, `qwen-3.8-27b`, etc.) |
| `/role` | Switch between startup role profiles or spin up a temporary custom team |
| `/new-profile` | Interactively create and save a new permanent YAML role profile |
| `/project` | Switch active repository (`~/niaasystems`, `~/terminal-app`, etc.) |
| `/branch` | View, checkout, or create a new Git branch (`new:<branch-name>`) |
| `/undo` | Inspect snapshots and roll back workspace files to a prior checkpoint |
| `/reload` | Hot-reload edited YAML profiles or newly downloaded models |
| `audit` | Run a read-only audit and save a Markdown report to `~/.cora-vault/` |

## Safety Vault & Logs
All backups, daily audit reports, and structured operation logs (`*.jsonl`) are stored outside your project repositories in `~/.cora-vault/<project-name>/` to keep your Git history clean.

## License
MIT
