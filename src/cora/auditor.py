import datetime
import os
import subprocess
from pathlib import Path
from rich.console import Console

console = Console()

def get_git_status_info(repo_path: str) -> dict:
    """Returns git initialization, branch, uncommitted file count, remote status, and formatted badge."""
    if not os.path.isdir(os.path.join(repo_path, ".git")):
        res = subprocess.run(["git", "rev-parse", "--is-inside-work-tree"], cwd=repo_path, capture_output=True, text=True)
        if res.returncode != 0:
            return {
                "is_git": False,
                "branch": "no-git",
                "dirty": False,
                "dirty_count": 0,
                "has_remote": False,
                "remote_url": "",
                "badge": "[bold bright_red]no-git[/bold bright_red]",
            }

    branch = subprocess.run(["git", "branch", "--show-current"], cwd=repo_path, capture_output=True, text=True).stdout.strip() or "HEAD"
    status_lines = [
        ln for ln in subprocess.run(["git", "status", "--porcelain"], cwd=repo_path, capture_output=True, text=True).stdout.splitlines()
        if ln.strip()
    ]
    dirty_count = len(status_lines)
    dirty = dirty_count > 0

    remote_url = subprocess.run(["git", "remote", "get-url", "origin"], cwd=repo_path, capture_output=True, text=True).stdout.strip()
    has_remote = bool(remote_url)

    state_txt = f"[bold bright_yellow]* ({dirty_count} changed)[/bold bright_yellow]" if dirty else "[bold bright_green]✓ clean[/bold bright_green]"
    remote_txt = "[bright_cyan]⇄ origin[/bright_cyan]" if has_remote else "[bright_yellow](local-only)[/bright_yellow]"
    badge = f"[bold bright_white]{branch}[/bold bright_white] {state_txt} {remote_txt}"

    return {
        "is_git": True,
        "branch": branch,
        "dirty": dirty,
        "dirty_count": dirty_count,
        "has_remote": has_remote,
        "remote_url": remote_url,
        "badge": badge,
    }

def build_audit_prompt(repo_path: str, branch: str, role_name: str) -> str:
    return (
        f"Run a READ-ONLY technical & operational audit of `{repo_path}` (branch `{branch}`) from the perspective of **{role_name}**.\n"
        "Inspect key files, configs, dependencies, security posture, and docs without modifying any files.\n"
        "Output ONLY a concise Markdown findings table (`Audit ID`, `Area`, `Severity`, `Finding`, `Recommended Fix`) "
        "followed by your Top 3 Immediate Action Items."
    )

def build_review_prompt(repo_path: str, branch: str, role_name: str) -> str:
    return (
        f"Run a READ-ONLY pre-commit code & security review of `{repo_path}` (branch `{branch}`) as **{role_name}**.\n"
        "Run `git status` and `git diff` (do NOT modify files or commit).\n"
        "Output ONLY a concise Markdown review table (`File`, `Risk`, `Check`, `Recommendation`) and a final Ready-to-Push verdict."
    )

def save_report(repo_path: str, branch: str, role: str, content: str, kind: str = "audit") -> Path:
    proj = os.path.basename(os.path.abspath(os.path.expanduser(repo_path)))
    report_dir = Path.home() / ".cora-vault" / proj / "reports"
    report_dir.mkdir(parents=True, exist_ok=True)
    date_str = datetime.date.today().isoformat()
    safe_branch = branch.replace("/", "-")
    fname = f"{date_str}-{safe_branch}-{role}-{kind}.md"
    path = report_dir / fname
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    console.print(f"[bold magenta]✓ Saved {kind.title()} Report →[/bold magenta] [cyan]{path}[/cyan]")
    return path

async def suggest_commit_message(bot, repo_path: str) -> str:
    """Uses the active local LLM to draft a Conventional Commit message from git diff."""
    try:
        status = subprocess.run(["git", "status", "--short"], cwd=repo_path, capture_output=True, text=True).stdout.strip()
        diff = subprocess.run(["git", "diff", "--stat"], cwd=repo_path, capture_output=True, text=True).stdout.strip()
        patch = subprocess.run(["git", "diff", "-U2"], cwd=repo_path, capture_output=True, text=True).stdout.strip()[:2500]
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
    """Generates a concise functional release summary from git diff, recent vault sessions, and commits."""
    diff_stat = subprocess.run(["git", "diff", "--stat"], cwd=repo_path, capture_output=True, text=True).stdout.strip()
    diff_patch = subprocess.run(["git", "diff", "-U1"], cwd=repo_path, capture_output=True, text=True).stdout.strip()[:2500]
    task_notes = []
    if session_turns:
        task_notes = [x.get("prompt", "").strip().splitlines()[0][:80] for x in session_turns[-3:] if x.get("prompt")]
    if not task_notes:
        from cora.vault import list_sessions
        past = list_sessions(repo_path)
        if past and past[0].get("turns"):
            task_notes = [x.get("prompt", "").strip().splitlines()[0][:80] for x in past[0]["turns"][-3:] if x.get("prompt")]

    recent_commits = subprocess.run(["git", "log", "-n", "4", "--pretty=format:%s"], cwd=repo_path, capture_output=True, text=True).stdout.strip()
    added_defs = [
        ln[1:].strip().split("(")[0].replace("def ", "")
        for ln in diff_patch.splitlines()
        if ln.startswith("+def ") or ln.startswith("+async def ")
    ]
    fallback = (
        "; ".join(dict.fromkeys(task_notes))[:140]
        if task_notes
        else (f"Add/update {', '.join(added_defs[:4])}" if added_defs else "UI/UX polish, telemetry improvements, and documentation sync")
    )

    if bot is not None and (diff_stat or diff_patch or task_notes):
        try:
            prompt = (
                "Write ONE clear, human-readable release summary sentence (max 20 words, plain text, no quotes or markdown) "
                "describing WHAT was built or fixed in this release. Do NOT just list filenames:\n\n"
                f"Recent Tasks:\n{chr(10).join(task_notes) or 'None'}\n\n"
                f"Diff Summary:\n{diff_stat}\n\nCode Diff Snippet:\n{diff_patch[:1600]}\n\n"
                f"Recent Commits:\n{recent_commits}"
            )
            out = ""
            stream = await bot.chat(prompt)
            async for item in stream:
                if isinstance(item, str):
                    out += item
                else:
                    delta = getattr(item, "text", None) or getattr(item, "delta", None)
                    if isinstance(delta, str):
                        out += delta
            clean = out.strip().splitlines()[0].strip("`\"' ")
            if len(clean) >= 10:
                return clean[:150]
        except Exception:
            pass
    return fallback
