import datetime
import subprocess
from pathlib import Path
from cora.auditor import get_git_status_info
from cora.engine import ROOT_DIR, discover_models, get_hardware_specs, load_all_profiles

def generate_handoff_doc(active_repo: str | None = None, active_role: str = "cora_dev", active_model: str = "gemma-4-26b") -> tuple[Path, str]:
    hw = get_hardware_specs()
    models = discover_models()
    profiles = load_all_profiles()
    cora_git = get_git_status_info(str(ROOT_DIR))

    recent_commits = subprocess.run(
        ["git", "log", "-n", "5", "--oneline"], cwd=str(ROOT_DIR), capture_output=True, text=True
    ).stdout.strip()

    tree_lines = []
    for p in sorted(ROOT_DIR.rglob("*")):
        rel = p.relative_to(ROOT_DIR)
        if any(part.startswith(".") or part in ("__pycache__", "node_modules") for part in rel.parts):
            continue
        if p.is_file():
            tree_lines.append(f"- `{rel}`")

    ready_models = [f"`{k}` ({m['display_name']}, {m['size_gb']} GB)" for k, m in models.items() if m["available"]]
    profile_lines = [f"- **{k}**: {p['name']} (subagents: {', '.join(s['name'] for s in p.get('subagents', []))})" for k, p in profiles.items()]

    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    lines = [
        "# CORA-Agentic — AI Session Handoff & Context Snapshot",
        f"*Auto-generated on {now} | Maintainer: NIAA SYSTEMS*",
        "",
        "## 1. Quick Resume Prompt (Paste into any new AI chat)",
        f"> I am working on **CORA-Agentic** (`https://github.com`), a local multi-agent startup orchestrator built with Python, Rich, Google Antigravity, and LiteRT (`{active_model}` on {hw['chip']}, {hw['ram_gb']}GB RAM). Review the current architecture and state below so we can continue building without repeating prior setup.",
        "",
        "## 2. Current Repository & Git State",
        f"- **Repo Path:** `{ROOT_DIR}`",
        f"- **GitHub Remote:** `{cora_git['remote_url'] or 'https://github.com'}`",
        f"- **Branch & Status:** `{cora_git['branch']}` (dirty: `{cora_git['dirty']}`)",
        "- **Recent Commits:**",
    ]
    for c in recent_commits.splitlines():
        lines.append(f"  - `{c}`")

    lines.extend([
        "",
        "## 3. Hardware & Local Models",
        f"- **Detected Hardware:** `{hw['chip']}` | `{hw['ram_gb']} GB RAM` | Backend: `{hw['backend']}`",
        f"- **Ready Local Models:** {', '.join(ready_models) if ready_models else 'None downloaded yet'}",
        "",
        "## 4. Active Role Profiles (`config/profiles/*.yaml`)",
        *profile_lines,
        "",
        "## 5. Codebase File Map",
        *tree_lines,
        "",
        "## 6. Storage & Safety Vault",
        "- Backups (`git stash create` + `.tar.gz`), session transcripts (`sessions/*.md`), reports (`reports/*.md`), and logs (`logs/*.jsonl`) live in `~/.cora-vault/<project-name>/`.",
    ])

    content = "\n".join(lines) + "\n"
    out_file = ROOT_DIR / "docs" / "HANDOFF.md"
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(content, encoding="utf-8")

    try:
        subprocess.run(["pbcopy"], input=content.encode("utf-8"), check=True)
    except Exception:
        pass

    return out_file, content
