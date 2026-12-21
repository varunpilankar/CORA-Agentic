import datetime
import os
import subprocess
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel

console = Console()

def get_git_badge(repo_path: str) -> tuple[str, str, bool]:
    if not os.path.isdir(os.path.join(repo_path, ".git")):
        return "no-git", "[dim]no-git[/dim]", False
    try:
        branch = subprocess.run(
            ["git", "branch", "--show-current"], cwd=repo_path, capture_output=True, text=True, check=True
        ).stdout.strip() or "detached"
        dirty = bool(
            subprocess.run(["git", "status", "--porcelain"], cwd=repo_path, capture_output=True, text=True, check=True).stdout.strip()
        )
        badge = f"[bold yellow]{branch} *[/bold yellow]" if dirty else f"[bold green]{branch} ✓[/bold green]"
        return branch, badge, dirty
    except Exception:
        return "unknown", "[bold red]unknown[/bold red]", False

def build_audit_prompt(repo_path: str, branch: str, role_name: str) -> str:
    return (
        f"Run a READ-ONLY technical & operational audit of '{repo_path}' (branch: '{branch}') under role '{role_name}'.\n"
        "Do NOT modify any files. Inspect the workspace and output a Markdown table:\n"
        "| Audit ID | Area | Severity | Finding | Recommended Fix |\n"
        "| :--- | :--- | :--- | :--- | :--- |\n"
        "Followed by the top 3 immediate action items."
    )

def save_report(repo_path: str, branch: str, role_key: str, content: str) -> str:
    today = datetime.date.today().isoformat()
    reports_dir = os.path.join(os.path.expanduser("~/.cora-vault"), os.path.basename(repo_path), "reports")
    os.makedirs(reports_dir, exist_ok=True)
    path = os.path.join(reports_dir, f"{today}-{branch}-{role_key}.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"# CORA Audit Report ({today} | Branch: {branch} | Role: {role_key})\n\n{content.strip()}\n")
    console.print(Panel(Markdown(content), title=f"[bold magenta]Saved Report → {path}[/bold magenta]", border_style="magenta"))
    return path
