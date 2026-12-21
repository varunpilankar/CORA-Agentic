import asyncio
import glob
import os
import subprocess
import time
from google.antigravity import Agent, types
from rich import box
from rich.console import Console, Group
from rich.live import Live
from rich.markdown import Markdown
from rich.panel import Panel
from rich.prompt import Confirm, Prompt
from rich.table import Table
from rich.text import Text

from cora.handoff import generate_handoff_doc
from cora.auditor import build_audit_prompt, build_review_prompt, get_git_status_info, save_report
from cora.engine import (
    auto_cleanup_configs,
    build_cora_config,
    discover_models,
    get_hardware_specs,
    install_trusted_or_custom_model,
    load_all_profiles,
    pick_best_default_model,
    save_new_profile,
)
from cora.vault import (
    SessionManager,
    create_checkpoint,
    list_checkpoints,
    list_sessions,
    log_event,
    rollback_checkpoint,
)

console = Console()
from prompt_toolkit import PromptSession
from prompt_toolkit.key_binding import KeyBindings

_pt_session = PromptSession()

async def smart_prompt_input(prompt_label: str, prose_mode: bool = False) -> str:
    """Reads single-line commands normally, while capturing multi-line pastes in full without premature submit."""
    kb = KeyBindings()

    @kb.add("enter")
    def _(event):
        buf = event.current_buffer
        # In prose mode, allow Option+Enter or Esc+Enter for manual newlines, Enter submits;
        # Bracketed paste automatically inserts newlines without triggering 'enter' key!
        buf.validate_and_handle()

    if prose_mode:
        console.print("[dim]Tip: Paste multi-line drafts directly (Enter to send, or type /draft for manual multi-line mode).[/dim]")
    return (await _pt_session.prompt_async(prompt_label, key_bindings=kb)).strip()

active_live: Live | None = None

KNOWN_COMMANDS = {
    "/project", "/git", "/branch", "/role", "/new-profile",
    "/model", "/draft", "/session", "/logs", "/undo",
    "/cleanup", "/reload", "/handoff", "/back", "/exit", "/quit",
}
BARE_COMMANDS = {"exit", "quit", "audit", "review"}

class NavBack(Exception):
    """Raised when user explicitly enters /back or presses Ctrl+C inside a sub-menu."""

class NavExit(Exception):
    """Raised when user explicitly enters /exit or /quit."""

class NavJump(Exception):
    """Raised when user types another exact KNOWN_COMMAND (e.g., /project) while inside a sub-menu."""
    def __init__(self, target_cmd: str):
        self.target_cmd = target_cmd

def parse_exact_command(raw: str) -> tuple[str | None, str]:
    """Returns (command, arg) ONLY for single-line exact matches against KNOWN_COMMANDS or BARE_COMMANDS.
    Paths (/Users/...), URLs (https://...), branch names (feat/x), and multi-line pastes return (None, raw)."""
    stripped = raw.strip()
    if not stripped or "\n" in stripped:
        return None, stripped
    parts = stripped.split(None, 1)
    head = parts[0].lower()
    arg = parts[1].strip() if len(parts) > 1 else ""
    if head in KNOWN_COMMANDS or (head in BARE_COMMANDS and not arg):
        return head, arg
    return None, stripped

def menu_ask(prompt_text: str, default: str = "") -> str:
    """Collision-safe sub-menu prompt: paths (/Users/...) & URLs pass through; exact /back, /exit, or /<cmd> navigate cleanly."""
    try:
        ans = Prompt.ask(f"{prompt_text} [dim](/back, /exit)[/dim]", default=default).strip() if default != "" else Prompt.ask(f"{prompt_text} [dim](/back, /exit)[/dim]").strip()
    except (KeyboardInterrupt, EOFError):
        raise NavBack()
    cmd, _ = parse_exact_command(ans)
    if cmd == "/back":
        raise NavBack()
    if cmd in ("/exit", "/quit"):
        raise NavExit()
    if cmd in KNOWN_COMMANDS:
        raise NavJump(ans)
    return ans

def resolve_indexed_choice(raw: str, items: list, key_fn=lambda x: x):
    val = raw.strip()
    if val.isdigit():
        idx = int(val)
        if 1 <= idx <= len(items):
            return items[idx - 1]
    for item in items:
        if str(key_fn(item)).lower() == val.lower():
            return item
    return None

def discover_local_projects() -> list[str]:
    git_dirs = {os.path.dirname(p) for p in glob.glob(os.path.expanduser("~/*/.git"))}
    return sorted(git_dirs)

def handle_git_workflow(repo_path: str, ask_first: bool = False):
    info = get_git_status_info(repo_path)
    proj_name = os.path.basename(repo_path)

    if ask_first:
        if info["is_git"] and not info["dirty"] and info["has_remote"]:
            return
        status_note = (
            "not initialized with Git yet" if not info["is_git"]
            else ("local-only (no GitHub remote)" if not info["has_remote"] else f"uncommitted changes on '{info['branch']}'")
        )
        if not Confirm.ask(f"[bold cyan]Git Sync:[/bold cyan] '{proj_name}' is {status_note}. Manage Git / Push now?", default=False):
            return

    console.print(
        Panel(
            f"[bold white]Directory:[/bold white] {repo_path}\n"
            f"[bold white]Git Initialized:[/bold white] {'[green]Yes[/green]' if info['is_git'] else '[red]No[/red]'}  |  "
            f"[bold white]Branch:[/bold white] {info['branch']}  |  "
            f"[bold white]Remote Origin:[/bold white] {info['remote_url'] or '[yellow]None (Local Only)[/yellow]'}",
            title="[bold cyan]Git Repository & Sync Manager[/bold cyan]",
            border_style="cyan",
        )
    )

    if not info["is_git"]:
        if Confirm.ask("Initialize a local Git repository here (`git init -b main`)?", default=True):
            subprocess.run(["git", "init", "-b", "main"], cwd=repo_path, check=True)
            info = get_git_status_info(repo_path)
        else:
            return

    t = Table(box=box.SIMPLE)
    t.add_column("#", style="cyan", width=4)
    t.add_column("Git Action", style="white")
    t.add_row("1", f"Commit & push to current branch ([green]{info['branch']}[/green])")
    t.add_row("2", "Create a new branch, commit & push")
    t.add_row("3", "Create a new GitHub repository (`gh repo create`) & push")
    t.add_row("4", "Skip / Cancel")
    console.print(t)

    choice = Prompt.ask("Select #", choices=["1", "2", "3", "4"], default="4")
    if choice == "4":
        return

    commit_msg = Prompt.ask("Commit message", default="chore: update via CORA-Agentic").strip()

    if choice == "2":
        new_branch = menu_ask("New branch name")
        if new_branch:
            subprocess.run(["git", "checkout", "-b", new_branch], cwd=repo_path, check=True)
            info = get_git_status_info(repo_path)

    subprocess.run(["git", "add", "."], cwd=repo_path, check=True)
    subprocess.run(["git", "commit", "-m", commit_msg], cwd=repo_path)

    if choice == "3" or not info["has_remote"]:
        if choice != "3":
            console.print("[yellow]No remote 'origin' is configured for this repo.[/yellow]")
        repo_slug = Prompt.ask("New GitHub repository name", default=proj_name).strip()
        vis = Prompt.ask("Visibility [1=Private, 2=Public]", choices=["1", "2"], default="1")
        visibility = "private" if vis == "1" else "public"
        subprocess.run(
            ["gh", "repo", "create", repo_slug, f"--{visibility}", "--source=.", "--remote=origin", "--push"],
            cwd=repo_path,
        )
    else:
        subprocess.run(["git", "push", "-u", "origin", info["branch"]], cwd=repo_path)

def select_or_resume_session(repo_path: str) -> SessionManager:
    existing = list_sessions(repo_path)
    if existing:
        latest = existing[0]
        turns = len(latest.get("turns", []))
        console.print(
            Panel(
                f"[bold cyan]Found previous session for {os.path.basename(repo_path)}:[/bold cyan] "
                f"[white]{latest['session_id']}[/white] ({turns} turns, updated {latest['updated_at'][:16]})\n"
                f"  [cyan]1.[/cyan] Resume last session   [cyan]2.[/cyan] Start fresh session",
                border_style="cyan",
            )
        )
        choice = Prompt.ask("Select #", choices=["1", "2", "r", "f"], default="1").lower()
        if choice in ("1", "r"):
            return SessionManager(repo_path, session_id=latest["session_id"])
    return SessionManager(repo_path)

def render_panel(task_id: str, repo: str, branch: str, model_name: str, role_name: str, log: list[str], text: str, done: bool, elapsed: float) -> Panel:
    blocks = []
    if log:
        blocks.append(Panel(Text.from_markup("\n".join(log[-6:])), title=f"[bold cyan]Live Activity [{os.path.basename(repo)} @ {branch}][/bold cyan]", border_style="cyan", padding=(0, 1)))
    blocks.append(Markdown(text) if text.strip() else Text.from_markup(f"[bold yellow]⏳ {model_name} ({role_name}) running... ({elapsed:.1f}s)[/bold yellow]"))
    border = "green" if done else "yellow"
    status = f"Completed ({elapsed:.1f}s)" if done else f"Working... ({elapsed:.1f}s)"
    return Panel(Group(*blocks), title=f"[bold {border}]{task_id} | {model_name} | {role_name} — {status}[/bold {border}]", border_style=border, padding=(1, 2))

async def stream_response(bot: Agent, prompt: str, task_id: str, repo: str, branch: str, model_name: str, role_name: str, log: list[str]) -> str:
    global active_live
    full_text = ""
    start = time.monotonic()
    stop_hb = asyncio.Event()

    with Live(render_panel(task_id, repo, branch, model_name, role_name, log, "", False, 0.0), console=console, refresh_per_second=8) as live:
        active_live = live

        async def heartbeat():
            while not stop_hb.is_set():
                live.update(render_panel(task_id, repo, branch, model_name, role_name, log, full_text, False, time.monotonic() - start))
                await asyncio.sleep(0.5)

        hb = asyncio.create_task(heartbeat())
        try:
            stream = await bot.chat(prompt)
            async for item in stream:
                elapsed = time.monotonic() - start
                if isinstance(item, str):
                    full_text += item
                else:
                    delta = getattr(item, "text", None) or getattr(item, "delta", None)
                    if isinstance(delta, str) and delta:
                        full_text += delta
                    else:
                        data = getattr(item, "data", item)
                        tname = getattr(data, "tool_name", None) or getattr(item, "tool_name", None)
                        if tname:
                            args = getattr(data, "args", None) or getattr(item, "args", {}) or {}
                            log_event(repo, "TOOL_CALL", {"tool": tname, "args": str(args)[:200]})
                            line = f"[bold yellow]⚡ {tname}[/bold yellow] → [cyan]{str(args)[:65]}[/cyan]"
                            if not log or log[-1] != line:
                                log.append(line)
                live.update(render_panel(task_id, repo, branch, model_name, role_name, log, full_text, False, elapsed))
        finally:
            stop_hb.set()
            await hb
            active_live = None
        live.update(render_panel(task_id, repo, branch, model_name, role_name, log, full_text, True, time.monotonic() - start))
    return full_text

async def run_cli():
    hw = get_hardware_specs()
    cleanup_notes = auto_cleanup_configs(dry_run=False)
    if cleanup_notes:
        console.print(f"[dim]🧹 Auto-cleanup synced {len(cleanup_notes)} config item(s).[/dim]")

    models = discover_models()
    available_models = {k: v for k, v in models.items() if v["available"]}
    if not available_models:
        console.print("[bold yellow]No local .litertlm models found yet. Opening Model Manager...[/bold yellow]")
        model_list = list(models.values())
        for idx, m in enumerate(model_list, 1):
            console.print(f"  [cyan]{idx}.[/cyan] {m['display_name']} ({m.get('est_size_gb', '?')} GB) — {m['notes']}")
        pick = resolve_indexed_choice(Prompt.ask("Select model # to download", default="1"), model_list, lambda x: x["key"])
        if pick:
            ok, msg = install_trusted_or_custom_model(pick["key"], pick["hf_repo"], pick["display_name"])
            console.print(f"[bold green]✓ {msg}[/bold green]" if ok else f"[bold red]✗ {msg}[/bold red]")
        models = discover_models()
        available_models = {k: v for k, v in models.items() if v["available"]}
        if not available_models:
            return

    active_model_key = pick_best_default_model(models, hw)
    profiles = load_all_profiles()
    active_role_key = next(iter(profiles))

    launch_cwd = os.path.abspath(os.getcwd())
    home_dir = os.path.abspath(os.path.expanduser("~"))
    if launch_cwd != home_dir:
        active_repo = launch_cwd
    else:
        default_cfg_repo = os.path.expanduser(profiles[active_role_key].get("default_repo", "~/niaasystems"))
        active_repo = default_cfg_repo if os.path.exists(default_cfg_repo) else launch_cwd

    os.chdir(active_repo)
    session = select_or_resume_session(active_repo)
    custom_subs = None
    task_counter = len(session.data["turns"])

    while True:
        os.chdir(active_repo)
        models = discover_models()
        profiles = load_all_profiles()
        model_info = models[active_model_key]
        profile = profiles[active_role_key]

        async def guardrail_handler(tool_name: str, args: dict) -> bool:
            global active_live
            if active_live:
                active_live.stop()
            console.print(Panel(f"[yellow]Tool:[/yellow] {tool_name}\n[cyan]{args}[/cyan]", title="[bold red]Approval Required[/bold red]", border_style="red"))
            ok = await asyncio.to_thread(Confirm.ask, "Approve execution?", default=False)
            if active_live:
                active_live.start()
            return ok

        cfg = build_cora_config(model_info, active_repo, profile, guardrail_handler, custom_subs)
        git_info = get_git_status_info(active_repo)
        sub_names = [s.name for s in custom_subs] if custom_subs else [s["name"] for s in profile.get("subagents", [])]

        console.print(
            Panel(
                f"[bold green]Local Project:[/bold green] {active_repo}  |  [bold green]Git:[/bold green] {git_info['badge']}  |  [bold white]Session:[/bold white] [cyan]{session.session_id}[/cyan]\n"
                f"[bold cyan]Model:[/bold cyan] {model_info['display_name']} ([dim]{active_model_key}[/dim])  |  [bold dim]Hardware:[/bold dim] {hw['chip']} ({hw['ram_gb']}GB • {hw['backend'].upper()})\n"
                f"[bold magenta]Role:[/bold magenta] {profile['name']} ([cyan]{active_role_key}[/cyan])  |  [bold yellow]Sub-Agents:[/bold yellow] {', '.join(sub_names)}\n"
                f"[bold white]Commands:[/bold white] [cyan]/project[/cyan] • [cyan]/git[/cyan] • [cyan]/branch[/cyan] • [cyan]/role[/cyan] • [cyan]/model[/cyan] • [cyan]/draft[/cyan] • [cyan]/session[/cyan] • [cyan]/logs[/cyan] • [cyan]/undo[/cyan] • [cyan]/handoff[/cyan] • [magenta]audit[/magenta] • [yellow]review[/yellow] • [dim]exit[/dim]",
                title="[bold cyan]CORA-Agentic — Local Multi-Agent Startup Orchestrator[/bold cyan]",
                border_style="bright_blue",
            )
        )

        async with Agent(cfg) as bot:
            while True:
                git_info = get_git_status_info(active_repo)
                branch, badge, dirty = git_info["branch"], git_info["badge"], git_info["dirty"]
                proj = os.path.basename(active_repo)
                is_prose = profile.get("output_mode") == "prose"
                console.print(f"\n[bold cyan]{proj}[/bold cyan] [{badge}] ([magenta]{active_role_key}[/magenta] | [blue]{active_model_key}[/blue])")
                try:
                    cmd = await smart_prompt_input("❯ ", prose_mode=is_prose)
                except (KeyboardInterrupt, EOFError):
                    now_ts = time.monotonic()
                    if now_ts - getattr(run_cli, "_last_sigint", 0.0) < 2.0:
                        if session.data["turns"]:
                            generate_handoff_doc(active_repo, active_role_key, active_model_key, copy_to_clipboard=False)
                        console.print("\n[dim]Gracefully closed CORA-Agentic.[/dim]")
                        return
                    run_cli._last_sigint = now_ts
                    console.print("[dim]Press Ctrl+C again within 2s to exit, or type /exit.[/dim]")
                    continue

                if not cmd:
                    continue
                if cmd.lower() in ("exit", "quit"):
                    if session.data["turns"]:
                        with console.status(f"[bold yellow]⏳ Generating progress handoff doc for '{proj}'...[/bold yellow]", spinner="dots"):
                            h_path, _ = generate_handoff_doc(active_repo, active_role_key, active_model_key, copy_to_clipboard=False)
                        console.print(
                            Panel(
                                f"[bold yellow]⚠ Workspace Updated:[/bold yellow] Auto-generated [cyan]{h_path}[/cyan]\n"
                                f"[dim]• Vault copy archived in ~/.cora-vault/{proj}/handoffs/\n"
                                f"• Remember to commit HANDOFF.md if sharing progress with your team.[/dim]",
                                title="[bold yellow]Auto-Handoff Complete[/bold yellow]",
                                border_style="yellow",
                            )
                        )
                    console.print(f"[dim]Session saved to ~/.cora-vault/{proj}/sessions/{session.session_id}.md[/dim]")
                    return
                if cmd.lower() == "/reload":
                    break

                if cmd.lower() == "/project" or cmd.lower().startswith("/project "):
                    prev_repo = active_repo
                    inline_arg = cmd[8:].strip()
                    repos = discover_local_projects()
                    current_pwd = os.path.abspath(os.getcwd())

                    if inline_arg:
                        sel = inline_arg
                    else:
                        t = Table(title="Switch Local Project Workspace", box=box.ROUNDED)
                        t.add_column("#", style="cyan", width=4)
                        t.add_column("Local Path", style="bold white")
                        t.add_column("Git & Remote Status", style="green")

                        pwd_info = get_git_status_info(current_pwd)
                        t.add_row("0", f"{current_pwd} [dim](current active directory)[/dim]", pwd_info["badge"])
                        for idx, r in enumerate(repos, 1):
                            r_info = get_git_status_info(r)
                            t.add_row(str(idx), r, r_info["badge"])
                        clone_idx = len(repos) + 1
                        t.add_row(str(clone_idx), "[dim]Clone a remote Git repository locally...[/dim]", "[dim]Optional[/dim]")
                        console.print(t)
                        console.print("[dim]Enter a # key above, or paste ANY manual local folder path.[/dim]")
                        sel = menu_ask("Select # or local path", default="0")

                    if sel.lower() == "clone" or (not inline_arg and sel == str(len(repos) + 1)):
                        repo_url = menu_ask("Git repository URL to clone")
                        dest_dir = os.path.abspath(os.path.expanduser(Prompt.ask("Clone into local path", default=f"~/{os.path.basename(repo_url).removesuffix('.git')}")))
                        subprocess.run(["git", "clone", repo_url, dest_dir], check=True)
                        active_repo = dest_dir
                    elif sel == "0":
                        active_repo = current_pwd
                    elif sel.isdigit() and 1 <= int(sel) <= len(repos):
                        active_repo = repos[int(sel) - 1]
                    else:
                        manual_path = os.path.abspath(os.path.expanduser(sel))
                        if not os.path.exists(manual_path):
                            if Confirm.ask(f"Directory '{manual_path}' does not exist. Create it locally?", default=True):
                                os.makedirs(manual_path, exist_ok=True)
                            else:
                                continue
                        active_repo = manual_path

                    if session.data["turns"] and prev_repo != active_repo:
                        prev_name = os.path.basename(prev_repo)
                        with console.status(f"[bold yellow]⏳ Saving progress handoff doc for '{prev_name}' before switching...[/bold yellow]", spinner="dots"):
                            h_path, _ = generate_handoff_doc(prev_repo, active_role_key, active_model_key, copy_to_clipboard=False)
                        console.print(
                            Panel(
                                f"[bold yellow]⚠ Previous Workspace Updated:[/bold yellow] Saved [cyan]{h_path}[/cyan]\n"
                                f"[dim]• Archived in ~/.cora-vault/{prev_name}/handoffs/ so you can resume anytime.[/dim]",
                                title=f"[bold yellow]Auto-Handoff Saved ({prev_name})[/bold yellow]",
                                border_style="yellow",
                            )
                        )
                    os.chdir(active_repo)
                    new_git = get_git_status_info(active_repo)
                    if not new_git["is_git"]:
                        if Confirm.ask(f"[yellow]'{os.path.basename(active_repo)}' is not a Git repository yet. Initialize Git now?[/yellow]", default=True):
                            subprocess.run(["git", "init", "-b", "main"], cwd=active_repo, check=True)

                    console.print(f"[bold green]✓ Switched local project to: {active_repo}[/bold green]")
                    session = select_or_resume_session(active_repo)
                    task_counter = len(session.data["turns"])
                    break

                if cmd.lower().startswith("/git"):
                    handle_git_workflow(active_repo, ask_first=False)
                    continue

                if cmd.lower() == "/branch" or cmd.lower().startswith("/branch "):
                    if not git_info["is_git"]:
                        console.print("[yellow]Not a Git repository yet. Run /git to initialize.[/yellow]")
                        continue
                    b_arg = cmd[7:].strip()
                    if not b_arg:
                        raw_branches = subprocess.run(["git", "branch", "--format=%(refname:short)"], cwd=active_repo, capture_output=True, text=True).stdout.splitlines()
                        branches = [b.strip() for b in raw_branches if b.strip()]
                        t = Table(title=f"Git Branches ({proj})", box=box.ROUNDED)
                        t.add_column("#", style="cyan", width=4)
                        t.add_column("Branch", style="bold white")
                        t.add_column("State", style="green")
                        for idx, br in enumerate(branches, 1):
                            t.add_row(str(idx), br, "Active" if br == branch else "")
                        new_idx = len(branches) + 1
                        t.add_row(str(new_idx), "[cyan]+ Create new branch...[/cyan]", "")
                        console.print(t)
                        sel = Prompt.ask("Select # or branch name", default="1").strip()
                        if sel == str(new_idx):
                            b_arg = "new:" + menu_ask("New branch name")
                        else:
                            picked = resolve_indexed_choice(sel, branches)
                            b_arg = picked if picked else sel

                    if b_arg.startswith("new:"):
                        subprocess.run(["git", "checkout", "-b", b_arg.split(":", 1)[1].strip()], cwd=active_repo)
                    elif b_arg:
                        subprocess.run(["git", "checkout", b_arg], cwd=active_repo)
                    continue

                if cmd.lower() == "/model" or cmd.lower().startswith("/model "):
                    models = discover_models()
                    model_list = list(models.values())
                    inline_m = cmd[6:].strip()
                    picked_model = resolve_indexed_choice(inline_m, model_list, lambda x: x["key"]) if inline_m else None

                    if not picked_model:
                        console.print(f"[bold cyan]Detected Hardware:[/bold cyan] {hw['chip']} ({hw['ram_gb']} GB Unified Memory • Backend: {hw['backend'].upper()})")
                        console.print(f"[bold green]Recommended Tier:[/bold green] {hw['recommended_tier']}\n")
                        t = Table(title="Trusted & Local LiteRT Models", box=box.ROUNDED)
                        t.add_column("#", style="cyan", width=4)
                        t.add_column("Model Name", style="bold white")
                        t.add_column("Size", style="yellow", width=8)
                        t.add_column("Hardware Fit", style="magenta", width=16)
                        t.add_column("Status", style="green", width=22)
                        t.add_column("Notes", style="dim")

                        for idx, m in enumerate(model_list, 1):
                            fit = f"✓ Optimal ({m.get('min_ram_gb', 8)}G+)" if m["supported"] else f"⚠ Needs {m.get('min_ram_gb')}G+"
                            if m["key"] == active_model_key:
                                status = "[bold green]● Active & Ready[/bold green]"
                            elif m["available"]:
                                status = "[green]✓ Ready to Use[/green]"
                            else:
                                status = "[cyan]⬇ Download & Install[/cyan]"
                            sz = f"{m['size_gb']} GB" if m.get("size_gb") else "-"
                            t.add_row(str(idx), m["display_name"], sz, fit, status, m.get("notes", ""))

                        custom_idx = len(model_list) + 1
                        t.add_row(str(custom_idx), "[cyan]+ Install Custom Hugging Face / URL Model...[/cyan]", "-", "-", "[cyan]Custom[/cyan]", "Add any .litertlm model")
                        console.print(t)

                        sel = Prompt.ask("Select #", default="1").strip()
                        if sel == str(custom_idx):
                            slug = Prompt.ask("Local model key/folder (e.g., gemma-4-custom)").strip()
                            dname = Prompt.ask("Display Name", default=slug).strip()
                            src = Prompt.ask("Hugging Face repo ID or direct .litertlm URL").strip()
                            ok, msg = install_trusted_or_custom_model(slug, src, dname)
                            console.print(f"[bold green]✓ {msg}[/bold green]" if ok else f"[bold red]✗ {msg}[/bold red]")
                            if ok:
                                active_model_key = slug
                                break
                            continue
                        picked_model = resolve_indexed_choice(sel, model_list, lambda x: x["key"])

                    if picked_model:
                        if picked_model["available"]:
                            active_model_key = picked_model["key"]
                            console.print(f"[bold green]✓ Switching to {picked_model['display_name']}...[/bold green]")
                            break
                        else:
                            if not picked_model["supported"]:
                                console.print(f"[bold yellow]Warning:[/bold yellow] {picked_model['display_name']} recommends {picked_model['min_ram_gb']}GB+ RAM (you have {hw['ram_gb']}GB).")
                            if Confirm.ask(f"Download & configure [bold]{picked_model['display_name']}[/bold] (~{picked_model['est_size_gb']} GB) now?", default=True):
                                ok, msg = install_trusted_or_custom_model(picked_model["key"], picked_model["hf_repo"], picked_model["display_name"])
                                console.print(f"[bold green]✓ {msg}[/bold green]" if ok else f"[bold red]✗ {msg}[/bold red]")
                                if ok:
                                    active_model_key = picked_model["key"]
                                    break
                    else:
                        console.print("[yellow]Invalid selection.[/yellow]")
                    continue

                if cmd.lower() == "/role" or cmd.lower().startswith("/role "):
                    profiles = load_all_profiles()
                    profile_list = list(profiles.values())
                    inline_r = cmd[5:].strip()
                    picked_role = resolve_indexed_choice(inline_r, profile_list, lambda x: x["key"]) if inline_r else None

                    if not picked_role:
                        t = Table(title="Startup Role Profiles (config/profiles/*.yaml)", box=box.ROUNDED)
                        t.add_column("#", style="cyan", width=4)
                        t.add_column("Key", style="dim", width=18)
                        t.add_column("Role", style="bold white")
                        t.add_column("Sub-Agents", style="yellow")
                        for idx, p in enumerate(profile_list, 1):
                            active_mark = " [green]●[/green]" if p["key"] == active_role_key else ""
                            t.add_row(str(idx), p["key"], p["name"] + active_mark, ", ".join(s["name"] for s in p.get("subagents", [])))
                        custom_idx = len(profile_list) + 1
                        t.add_row(str(custom_idx), "custom", "[cyan]+ Temporary Custom Team...[/cyan]", "Define N sub-agents on the fly")
                        console.print(t)

                        sel = Prompt.ask("Select #", default="1").strip()
                        if sel.lower() == "custom" or sel == str(custom_idx):
                            n = int(Prompt.ask("Number of sub-agents", default="2"))
                            custom_subs = []
                            for i in range(n):
                                sn = Prompt.ask(f"Sub-agent #{i+1} name")
                                sd = Prompt.ask(f"Sub-agent #{i+1} instructions & skills")
                                custom_subs.append(types.SubagentConfig(name=sn, description=sd, system_instructions=sd))
                            break
                        picked_role = resolve_indexed_choice(sel, profile_list, lambda x: x["key"])

                    if picked_role:
                        active_role_key = picked_role["key"]
                        custom_subs = None
                        console.print(f"[bold green]✓ Switched role to {picked_role['name']}[/bold green]")
                        break
                    continue

                if cmd.lower().startswith("/new-profile"):
                    pkey = Prompt.ask("Profile key (e.g., fundraising)").strip().lower().replace(" ", "_")
                    pname = Prompt.ask("Display Name (e.g., Fundraising & Investor Ops)").strip()
                    prepo = Prompt.ask("Default Repo Path", default=active_repo).strip()
                    mode_choice = Prompt.ask("Output style [1=Engineering Table, 2=Clean Copy-Paste Prose]", choices=["1", "2"], default="1")
                    omode = "prose" if mode_choice == "2" else "table"
                    pplug = [x.strip() for x in Prompt.ask("Plugins (comma-separated)", default="financial-modeler, pitch-deck").split(",") if x.strip()]
                    pskill = [x.strip() for x in Prompt.ask("Workspace Skills (comma-separated)", default="investor-memo").split(",") if x.strip()]
                    count = int(Prompt.ask("How many sub-agents?", default="2"))
                    subs_list = []
                    for i in range(count):
                        sn = Prompt.ask(f"Sub-agent #{i+1} name").strip()
                        sd = Prompt.ask(f"Sub-agent #{i+1} short description").strip()
                        si = Prompt.ask(f"Sub-agent #{i+1} instructions").strip()
                        subs_list.append({"name": sn, "description": sd, "instructions": si})
                    saved = save_new_profile(pkey, pname, prepo, pplug, pskill, subs_list, output_mode=omode)
                    console.print(f"[bold green]✓ Saved new profile to {saved}[/bold green]")
                    active_role_key = pkey
                    custom_subs = None
                    break

                if cmd.lower().startswith("/session"):
                    sessions = list_sessions(active_repo)[:8]
                    t = Table(title=f"Sessions for {proj}", box=box.ROUNDED)
                    t.add_column("#", style="cyan", width=4)
                    t.add_column("Session ID", style="bold white")
                    t.add_column("Turns", style="yellow")
                    t.add_column("Last Updated", style="dim")
                    t.add_row("0", "[green]+ Start New Fresh Session[/green]", "0", "Now")
                    for idx, s in enumerate(sessions, 1):
                        t.add_row(str(idx), s["session_id"], str(len(s.get("turns", []))), s["updated_at"][:19])
                    console.print(t)
                    sel = Prompt.ask("Select #", default="0").strip()
                    if sel == "0" or sel.lower() == "new":
                        session = SessionManager(active_repo)
                    else:
                        picked_s = resolve_indexed_choice(sel, sessions, lambda x: x["session_id"])
                        session = SessionManager(active_repo, session_id=picked_s["session_id"]) if picked_s else SessionManager(active_repo)
                    task_counter = len(session.data["turns"])
                    console.print(f"[bold green]✓ Active session: {session.session_id}[/bold green]")
                    continue

                if cmd.lower().startswith("/logs"):
                    md_path = os.path.expanduser(f"~/.cora-vault/{proj}/sessions/{session.session_id}.md")
                    if os.path.exists(md_path):
                        console.print(Panel(Markdown(open(md_path, encoding="utf-8").read()[-3500:]), title=f"Session Transcript ({session.session_id})"))
                    else:
                        console.print("[dim]No turns recorded in this session yet.[/dim]")
                    continue

                if cmd.lower().startswith("/cleanup"):
                    changes = auto_cleanup_configs(dry_run=False)
                    for c in changes:
                        console.print(f"  [green]✓[/green] {c}")
                    if not changes:
                        console.print("[dim]All configs, models, and caches are clean.[/dim]")
                    break

                if cmd.lower().startswith("/undo"):
                    snaps = list_checkpoints(active_repo)[:8]
                    if not snaps:
                        console.print("[yellow]No checkpoints found.[/yellow]")
                        continue
                    t = Table(title=f"Backup Checkpoints ({proj})", box=box.ROUNDED)
                    t.add_column("#", style="cyan", width=4)
                    t.add_column("Timestamp", style="bold white")
                    t.add_column("Branch", style="green")
                    t.add_column("Reason", style="dim")
                    for idx, s in enumerate(snaps, 1):
                        t.add_row(str(idx), s["timestamp"], s["branch"], s["reason"])
                    console.print(t)
                    sel = Prompt.ask("Select # to restore", default="1").strip()
                    picked_snap = resolve_indexed_choice(sel, snaps, lambda x: x["timestamp"])
                    if picked_snap:
                        ok, msg = rollback_checkpoint(active_repo, picked_snap["timestamp"])
                        console.print(f"[bold green]✓ {msg}[/bold green]" if ok else f"[bold red]✗ {msg}[/bold red]")
                    continue

                if cmd.lower().startswith("/handoff"):
                    out_file, _ = generate_handoff_doc(active_repo, active_role_key, active_model_key)
                    console.print(f"[bold green]✓ Saved {out_file} and copied AI handoff context to clipboard![/bold green]")
                    continue

                if parsed_cmd == "/draft":
                    console.print("[bold cyan]Multi-line Draft Mode: Paste or type freely. Enter [white]/end[/white] (or [white]END[/white]) to submit, or [white]/cancel[/white] to abort:[/bold cyan]")
                    lines = []
                    try:
                        while True:
                            line = input()
                            if line.strip() in ("/end", "END"):
                                break
                            if line.strip() == "/cancel":
                                raise NavBack()
                            lines.append(line)
                    except (KeyboardInterrupt, EOFError):
                        raise NavBack()
                    cmd = "\n".join(lines).strip()
                    if not cmd:
                        continue
                    parsed_cmd, parsed_arg = None, cmd

                if cmd.lower() == "audit":
                    out = await stream_response(bot, build_audit_prompt(active_repo, branch, profile["name"]), "AUDIT", active_repo, branch, model_info["display_name"], profile["name"], [])
                    save_report(active_repo, branch, active_role_key, out, kind="audit")
                    session.record_turn(branch, active_role_key, active_model_key, "audit", out, "read-only")
                    continue

                if cmd.lower() == "review":
                    out = await stream_response(bot, build_review_prompt(active_repo, branch, profile["name"]), "REVIEW", active_repo, branch, model_info["display_name"], profile["name"], [])
                    save_report(active_repo, branch, active_role_key, out, kind="review")
                    session.record_turn(branch, active_role_key, active_model_key, "review", out, "read-only")
                    continue

                snap = create_checkpoint(active_repo, f"Task: {cmd[:60]}")
                console.print(f"[dim]💾 Snapshot {snap['timestamp']} created (/undo to revert)[/dim]")
                task_counter += 1
                tid = f"T-{task_counter:02d}"
                skills = ", ".join(profile.get("plugins", []) + profile.get("workspace_skills", []))
                resume_ctx = session.build_resume_context(max_turns=hw["max_context_turns"])
                full_prompt = (
                    f"{resume_ctx}"
                    f"[WORKSPACE CONTEXT]\nProject: {active_repo} | Branch: {branch} ({'dirty' if dirty else 'clean'})\n"
                    f"Role: {profile['name']} | Skills/Plugins: {skills}\n\nTask:\n{cmd}"
                )
                res = await stream_response(bot, full_prompt, tid, active_repo, branch, model_info["display_name"], profile["name"], [f"[dim]• Snapshot {snap['timestamp']} saved[/dim]"])
                session.record_turn(branch, active_role_key, active_model_key, cmd, res, snap["timestamp"])
                log_event(active_repo, "TASK_DONE", {"task_id": tid, "session_id": session.session_id, "prompt": cmd})

                if profile.get("output_mode") != "prose":
                    handle_git_workflow(active_repo, ask_first=True)

def main():
    try:
        asyncio.run(run_cli())
    except KeyboardInterrupt:
        console.print("\n[dim]CORA-Agentic terminated cleanly.[/dim]")

if __name__ == "__main__":
    main()
