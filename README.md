# 🪐 CORA-Agentic

[![License](https://img.shields.io/github/license/varunpilankar/CORA-Agentic?style=flat-square&color=blue)](https://github.com/varunpilankar/CORA-Agentic/blob/main/LICENSE)
[![Version](https://img.shields.io/github/v/release/varunpilankar/CORA-Agentic?style=flat-square&color=green)](https://github.com/varunpilankar/CORA-Agentic/releases)
[![Python Version](https://img.shields.io/badge/python-3.10%2B-blue?style=flat-square)](https://www.python.org/)
[![Built With](https://img.shields.io/badge/Built%20With-Google%20Antigravity%20%26%20LiteRT-orange?style=flat-square)](https://deepmind.google/)

**CORA (Central Orchestration & Role Architecture)** is a sophisticated, 100% local, open-source multi-agent orchestrator. Engineered specifically for early-stage startup founders and lean engineering teams, CORA brings high-level agentic autonomy to your local machine.

Powered by **Google Antigravity** and **LiteRT**, CORA enables you to run powerful open-weights models (such as **Gemma 4**, Qwen, etc.) locally on Apple Silicon unified memory. It intelligently manages project contexts, Git lifecycles, and specialized sub-agent teams to streamline your entire development workflow.

---

## ✨ Key Capabilities

### 🛠 Hardware-Aware Intelligence
*   **Smart Auto-Tuning (`/model`):** Automatically detects your hardware environment (Apple Silicon/Linux), selects the optimal model size based on available RAM, and configures the most efficient backend (GPU/CPU) without manual intervention.

### 📂 Workspace & Git Orchestration
*   **Lifecycle Management (`/project`, `/git`, `/branch`):** Deeply integrated with your local filesystem. CORA automatically detects Git status, assists with repository initialization, branch management, and even automates GitHub repository creation.

### 🤖 Specialized Role Profiles
*   **Startup-Centric Teams (`/role`):** Access 7+ pre-configured agent teams tailored for modern startup needs:
    *   `cf_web`: Cloudflare Workers, D1, Wrangler, and frontend engineering.
    *   `tech_content`: Technical blogging, Substack, and social media content.
    *   `wp_security`: WordPress hardening and Cloudflare Edge/WAF remediation.
    *   `startup_strategy`: Business models, unit economics, and SOPs.
    *   `growth_marketing`: Trend intelligence and multi-channel campaign planning.
    *   `cora_dev`: The self-improving maintainer team for CORA-Agentic.
    *   `founder_comms`: Iterative, high-quality prose for professional communication.

### ⚡ High-Velocity UX
*   **Adaptive Interface:** Supports both instant numeric selection (e.g., `1`, `2`, `3`) and flexible inline arguments (e.g., `/role 2`) for power-user efficiency.
*   **Safety-First Execution (`/undo`):** Every task is protected by an automated safety protocol. CORA creates a Git stash snapshot and a `.tar.gz` workspace backup before execution, allowing for instant rollbacks.
*   **Seamless Continuity (`/session`, `/logs`):** Resume previous sessions with full context or export high-fidelity Markdown transcripts of your entire workflow.

---

## 🚀 Quickstart

### 1. Installation

Clone the repository and set up your virtual environment:

```bash
# Clone the repository
git clone https://github.com/varunpilankar/CORA-Agentic.git
cd CORA-Agentic

# Set up virtual environment
python3 -m venv .venv
source .venv/bin/activate

# Install dependencies in editable mode
pip install --no-build-isolation -e .
```

### 2. Launching CORA

Navigate to any development project and launch the orchestrator:

```bash
cd ~/path/to/your/startup-project
cora
```

> [!TIP]
> **Pro Tip:** On your first launch, use the `/model` command. CORA will automatically download and configure the most appropriate model for your specific hardware profile.

---

## ⌨️ Command Reference

| Command | Description |
| :--- | :--- |
| `/project` | Switch project context (current `pwd`, folder list, or manual path) |
| `/git` | Initialize Git, push/create branches, or create GitHub repos |
| `/branch` | Checkout or create new Git branches |
| `/role` | Switch between specialized roles or create a custom agent team |
| `/new-profile` | Interactively generate and save a new YAML role profile |
| `/model` | View hardware fit, switch models, or auto-configure new ones |
| `/draft` | Enter multi-line input mode for long-form text/specs (use `END` to finish) |
| `/session` | Resume a saved session or initialize a new one |
| `/logs` | View the current session's Markdown transcript |
| `/undo` | Roll back workspace files to the last captured checkpoint |
| `/cleanup` | Prune orphaned configurations, models, and stale caches |
| `/reload` | Hot-reload edited YAML profiles or model configurations |
| `audit` | Execute a technical/operational audit and generate a Markdown report |
| `review` | Run a pre-commit diff and security review |
| `/handoff` | Generate `HANDOFF.md` and copy context to your clipboard |
| `/release` | Automate SemVer bumping and documentation sync for releases |
| `/help` | Display a categorized guide of all commands and shortcuts |
| `/status` | Show comprehensive workspace, hardware, and telemetry status |

---

## 🛡 Architecture & Safety Vault

To preserve your project's Git integrity, all snapshots, audit reports, and session logs are stored in a dedicated, isolated vault located outside your project repositories:

`~/.cora-vault/<project-name>/`

For a detailed breakdown of the orchestration engine and safety protocols, please refer to the [Architecture Documentation](file:///Users/il0g/CORA-Agentic/docs/ARCHITECTURE.md).

---

## 📜 License

Distributed under the **MIT License**. See `LICENSE` for more details.

## 🤝 Maintainers

Built and maintained with excellence by **[NIAA SYSTEMS](https://github.com/varunpilankar)**.
