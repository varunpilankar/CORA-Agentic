# CORA-Agentic

![License](https://img.shields.io/badge/license-MIT-blue.svg)
![Version](https://img.shields.io/badge/version-0.4.0-green.svg)

**CORA (Central Orchestration & Role Architecture)** is a 100% local, open-source multi-agent orchestrator designed for early-stage startup founders and lean engineering teams. 

Powered by **Google Antigravity** and **LiteRT**, CORA enables you to run powerful open-weights models (such as Gemma 4, Qwen, etc.) locally on Apple Silicon unified memory. It intelligently manages project contexts, Git branches, and specialized sub-agent teams to streamline your development workflow.

## 🚀 Key Capabilities

*   **Smart Hardware Auto-Tuning** (`/model`)
    Automatically detects your hardware (Apple Silicon/Linux), selects the optimal model size for your RAM, configures the best backend (GPU/CPU), and handles all dependency installations automatically.
*   **Intelligent Workspace & Git Lifecycle** (`/project`, `/git`, `/branch`)
    Deeply integrated with your local filesystem. Automatically detects Git status, helps initialize repositories, manage branches, and even assists with GitHub repository creation.
*   **7 Specialized Startup Role Profiles** (`/role`)
    Access pre-configured agent teams for specific needs:
    *   `cf_web`: Cloudflare Workers, D1, Wrangler, and frontend engineering.
    *   `tech_content`: Technical blogging, Substack, and social media content.
    *   `wp_security`: WordPress hardening and Cloudflare Edge/WAF remediation.
    *   `startup_strategy`: Business models, unit economics, and SOPs.
    *   `growth_marketing`: Trend intelligence and multi-channel campaign planning.
    *   `cora_dev`: Self-improving maintainer team for CORA-Agentic itself.
    *   `founder_comms`: Iterative, high-quality prose for emails and partner communications.
*   **Adaptive Command Interface**
    All interactive menus support both instant numeric selection (e.g., `1`, `2`, `3`) and inline arguments (e.g., `/role 2`), providing maximum speed for power users.
*   **Safety-First Execution** (`/undo`)
    Every task is protected. CORA creates a Git stash snapshot and a `.tar.gz` workspace backup before execution, allowing instant rollbacks.
*   **Seamless Continuity** (`/session`, `/logs`)
    Resume previous sessions with full context or export Markdown transcripts of your entire workflow.

## 🛠 Quickstart (macOS / Apple Silicon)

### 1. Clone & Install
```bash
git clone https://github.com/varunpilankar/CORA-Agentic.git
cd CORA-Agentic
python3 -m venv .venv && source .venv/bin/activate
pip install --no-build-isolation -e .
```

### 2. Launch from Any Project
```bash
cd ~/your-startup-project
cora
```
*Note: On first launch, use `/model` to let CORA automatically download and configure the best model for your hardware.*

## ⌨️ Command Reference

| Command | Description |
| :--- | :--- |
| `/project` | Switch project context (current `pwd`, folder list, or manual path) |
| `/git` | Initialize Git, push/create branches, or create GitHub repos |
| `/branch` | Checkout or create new Git branches |
| `/role` | Switch between the 7 startup roles or create a custom team |
| `/new-profile` | Interactively generate and save a new YAML profile |
| `/model` | View hardware fit, switch models, or auto-configure new ones |
| `/draft` | Multi-line input mode for long text/specs (end with `END`) |
| `/session` | Resume a saved session or start a fresh one |
| `/logs` | View the current session's Markdown transcript |
| `/undo` | Roll back workspace files to the last checkpoint |
| `/cleanup` | Prune orphaned configs, models, and stale caches |
| `/reload` | Hot-reload edited YAML profiles or models |
| `audit` | Run a technical/operational audit and save a Markdown report |
| `review` | Run a pre-commit diff and security review |
| `/handoff` | Generate `HANDOFF.md` and copy context to clipboard |
| `/release` | Bump SemVer and sync documentation for Git release |
| `/help` | Display categorized command and shortcut guide |
| `/status` | Show workspace, hardware, and telemetry status |

## 🛡 Architecture & Safety Vault

To keep your Git history clean, all snapshots, audit reports, and session logs are stored outside your project repositories in a dedicated vault:
`~/.cora-vault/<project-name>/`

## 📜 License

Distributed under the **MIT License**. See `LICENSE` for more information.

## 🛠 Maintainers

Built and maintained by **NIAA SYSTEMS**.
