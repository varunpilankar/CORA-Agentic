import datetime
import os
import subprocess
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel

console = Console()

def get_git_status_info(repo_path: str) -> dict:
    is_git = os.path.isdir(os.path.join(repo_path, ".git"))
    if not is_git:
        return {
            "is_git": False,
            "has_remote": False,
            "remote_url": "",
            "branch": "no-git",
            "dirty": False,
            "badge": "[bold red]no-git[/bold red]",
        }
    try:
        branch = subprocess.run(
            ["git", "branch", "--show-current"], cwd=repo_path, capture_output=True, text=True, check=True
        ).stdout.strip() or "main"
        dirty = bool(
            subprocess.run(["git", "status", "--porcelain"], cwd=repo_path, capture_output=True, text=True, check=True).stdout.strip()
        )
        remote_url = subprocess.run(
            ["git", "remote", "get-url", "origin"], cwd=repo_path, capture_output=True, text=True
        ).stdout.strip()
        has_remote = bool(remote_url)
        remote_tag = " [cyan]⇄ origin[/cyan]" if has_remote else " [dim](local-only)[/dim]"
        state_icon = "*" if dirty else "✓"
        color = "yellow" if dirty else "green"
        badge = f"[bold {color}]{branch} {state_icon}[/bold {color}]{remote_tag}"
        return {
            "is_git": True,
            "has_remote": has_remote,
            "remote_url": remote_url,
            "branch": branch,
            "dirty": dirty,
            "badge": badge,
        }
    except Exception:
        return {
            "is_git": True,
            "has_remote": False,
            "remote_url": "",
            "branch": "unknown",
            "dirty": False,
            "badge": "[bold red]git-err[/bold red]",
        }

def get_git_badge(repo_path: str) -> tuple[str, str, bool]:
    info = get_git_status_info(repo_path)
    return info["branch"], info["badge"], info["dirty"]

def build_audit_prompt(repo_path: str, branch: str, role_name: str) -> str:
    return (
        f"Run a READ-ONLY technical & operational audit of '{repo_path}' (branch: '{branch}') under role '{role_name}'.\n"
        "Do NOT modify any files. Inspect the workspace and output a Markdown table:\n"
        "| Audit ID | Area | Severity | Finding | Recommended Fix |\n"
        "| :--- | :--- | :--- | :--- | :--- |\n"
        "Followed by the top 3 immediate action items."
    )

def build_review_prompt(repo_path: str, branch: str, role_name: str) -> str:
    return (
        f"Run a READ-ONLY pre-commit code & security review on branch '{branch}' in '{repo_path}' (Role: {role_name}):\n"
        "1. Run git branch --show-current, git status --short, and git diff --stat (plus git diff on modified files).\n"
        "2. Check changes for security regressions, exposed secrets, or breaking changes.\n"
        "3. Do NOT commit or push yet. Summarize your review strictly as:\n\n"
        f"### Pre-Commit Review (Branch: {branch})\n"
        "| File | Change Type | Security & Quality Check | Risk Level | Notes |\n"
        "| :--- | :--- | :--- | :--- | :--- |\n\n"
        "### Readiness Verdict\n"
        f"- **Branch Verified:** {branch}\n"
        "- **Recommendation:** Ready to commit / Needs fixes first"
    )

def save_report(repo_path: str, branch: str, role_key: str, content: str, kind: str = "audit") -> str:
    today = datetime.date.today().isoformat()
    reports_dir = os.path.join(os.path.expanduser("~/.cora-vault"), os.path.basename(repo_path), "reports")
    os.makedirs(reports_dir, exist_ok=True)
    path = os.path.join(reports_dir, f"{today}-{branch}-{role_key}-{kind}.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"# CORA {kind.title()} Report ({today} | Branch: {branch} | Role: {role_key})\n\n{content.strip()}\n")
    console.print(f"[bold magenta]✓ Saved {kind.title()} Report →[/bold magenta] [cyan]{path}[/cyan]")
    return path

async def suggest_commit_message(bot, repo_path: str) -> str:
    """Uses the active local LLM to draft a Conventional Commit message from git diff."""
    try:
        status = subprocess.run(
            ["git", "status", "--short"], cwd=repo_path, capture_output=True, text=True
        ).stdout.strip()
        diff = subprocess.run(
            ["git", "diff", "--stat"], cwd=repo_path, capture_output=True, text=True
        ).stdout.strip()
        patch = subprocess.run(
            ["git", "diff", "-U2"], cwd=repo_path, capture_output=True, text=True
        ).stdout.strip()[:2500]
        if not status and not diff:
            return "chore: update via CORA-Agentic"

        prompt = (
            "Generate ONE concise Conventional Commit message (e.g., 'feat(cli): add ...' or 'fix(vault): resolve ...') "
            "for these changes. Output ONLY the single-line commit message with no quotes, markdown, or extra text:\n\n"
            f"Status:\n{status}\n\nDiff Summary:\n{diff}\n\nPatch Snippet:\n{patch}"
        )
        suggestion = ""
        stream = await bot.chat(prompt)
        async for item in stream:
            if isinstance(item, str):
                suggestion += item
            else:
                delta = getattr(item, "text", None) or getattr(item, "delta", None)
                if isinstance(delta, str):
                    suggestion += delta
        first_line = suggestion.strip().splitlines()[0].strip("`\"' ")
        return first_line[:90] if first_line else "chore: update via CORA-Agentic"
    except Exception:
        return "chore: update via CORA-Agentic"

async def suggest_release_note(bot, repo_path: str, session_turns: list | None = None) -> str:
    """Builds an accurate release summary from active session tasks, uncommitted file changes, or recent commits."""
    highlights = []
    if session_turns:
        for turn in session_turns[-3:]:
            raw_p = turn.get("prompt", "").strip().splitlines()[0]
            if raw_p and raw_p.lower() not in ("audit", "review"):
                highlights.append(raw_p[:70])

    changed_files = subprocess.run(
        ["git", "status", "--porcelain"], cwd=repo_path, capture_output=True, text=True
    ).stdout.strip().splitlines()
    if changed_files:
        names = [line[3:].strip().split("/")[-1] for line in changed_files[:4]]
        highlights.append(f"Updated {', '.join(names)}")

    if highlights:
        return "; ".join(dict.fromkeys(highlights))[:140]

    commits = subprocess.run(
        ["git", "log", "-n", "3", "--pretty=format:%s"], cwd=repo_path, capture_output=True, text=True
    ).stdout.strip().splitlines()
    clean_msgs = [c.split(":", 1)[-1].strip() for c in commits if not c.startswith("release:")]
    return "; ".join(clean_msgs[:2])[:140] if clean_msgs else "UI/UX polish and documentation sync"
