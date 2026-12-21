# CORA-Agentic — AI Session Handoff & Context Snapshot
*Auto-generated on 2026-12-21 19:54 | Maintainer: NIAA SYSTEMS*

## 1. Quick Resume Prompt (Paste into any new AI chat)
> I am working on **CORA-Agentic** (`https://github.com`), a local multi-agent startup orchestrator built with Python, Rich, Google Antigravity, and LiteRT (`gemma-4-26b` on Apple M4, 32GB RAM). Review the current architecture and state below so we can continue building without repeating prior setup.

## 2. Current Repository & Git State
- **Repo Path:** `/Users/il0g/CORA-Agentic`
- **GitHub Remote:** `https://github.com/varunpilankar/CORA-Agentic.git`
- **Branch & Status:** `main` (dirty: `True`)
- **Recent Commits:**
  - `bfecf8c fix(ci): lazy-load google.antigravity for headless CI and upgrade actions to v6`
  - `fd5514f fix(vault): use microsecond checkpoint timestamps to prevent same-second snapshot collisions`
  - `0d11640 feat: CORA-Agentic v0.1.0 by NIAA SYSTEMS`
  - `1cb8427 feat: add numeric menus, adaptive hardware tuning, trusted model installer & complete docs`
  - `9dec537 Initial commit: CORA-Agentic multi-role startup orchestrator`

## 3. Hardware & Local Models
- **Detected Hardware:** `Apple M4` | `32 GB RAM` | Backend: `gpu`
- **Ready Local Models:** `gemma-4-26b` (Gemma 4 26B A4B (Flagship MoE), 15.5 GB), `gemma4-26b` (gemma4-26b (Local Custom), 15.5 GB)

## 4. Active Role Profiles (`config/profiles/*.yaml`)
- **cf_web**: Cloudflare & Web Engineering (subagents: frontend_dev, worker_db_dev, qa_git_ops)
- **tech_content**: Technical Content & DevRel Engine (subagents: tech_architect_writer, social_distributor, tech_editor)
- **wp_security**: WordPress Hardening & Rearchitecture (subagents: sec_auditor, infra_architect, remediation_ops)
- **startup_strategy**: Startup Strategy, SOPs & Moat (subagents: biz_strategist, ops_architect)
- **growth_marketing**: Growth, Campaigns & Trend Intelligence (subagents: trend_analyst, campaign_planner)
- **cora_dev**: CORA-Agentic Core Maintainer & OSS (subagents: core_architect, cli_ux_engineer, oss_docs_lead)
- **founder_comms**: Founder Comms & Stakeholder Studio (subagents: comms_strategist, editorial_polisher)

## 5. Codebase File Map
- `LICENSE`
- `README.md`
- `config/models.yaml`
- `config/profiles/01_cf_web.yaml`
- `config/profiles/02_tech_content.yaml`
- `config/profiles/03_wp_security.yaml`
- `config/profiles/04_startup_strategy.yaml`
- `config/profiles/05_growth_marketing.yaml`
- `config/profiles/06_cora_maintainer.yaml`
- `config/profiles/07_founder_comms.yaml`
- `docs/ARCHITECTURE.md`
- `pyproject.toml`
- `src/cora/__init__.py`
- `src/cora/auditor.py`
- `src/cora/cli.py`
- `src/cora/engine.py`
- `src/cora/handoff.py`
- `src/cora/vault.py`
- `src/cora_agentic.egg-info/PKG-INFO`
- `src/cora_agentic.egg-info/SOURCES.txt`
- `src/cora_agentic.egg-info/dependency_links.txt`
- `src/cora_agentic.egg-info/entry_points.txt`
- `src/cora_agentic.egg-info/requires.txt`
- `src/cora_agentic.egg-info/top_level.txt`
- `tests/test_cora.py`

## 6. Storage & Safety Vault
- Backups (`git stash create` + `.tar.gz`), session transcripts (`sessions/*.md`), reports (`reports/*.md`), and logs (`logs/*.jsonl`) live in `~/.cora-vault/<project-name>/`.
