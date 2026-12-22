import datetime
import sys
from cora import __version__
import asyncio
import glob
import os
import subprocess
import time
try:
    from google.antigravity import Agent, types
except ImportError:
    Agent = None
    types = None
from prompt_toolkit import PromptSession
from prompt_toolkit.completion import WordCompleter
from prompt_toolkit.formatted_text import HTML
from prompt_toolkit.styles import Style
from prompt_toolkit.key_binding import KeyBindings
from rich import box
from rich.console import Console, Group
from rich.live import Live
from rich.markdown import Markdown
from rich.panel import Panel
from rich.prompt import Confirm, Prompt
from rich.table import Table
from rich.text import Text

from cora.auditor import build_audit_prompt, build_review_prompt, get_git_status_info, save_report, suggest_commit_message, suggest_release_note
from cora.engine import (
    ROOT_DIR,
    auto_cleanup_configs,
    build_cora_config,
    discover_models,
    get_hardware_specs,
    install_trusted_or_custom_model,
    load_all_profiles,
    detect_better_role,
    pick_best_default_model,
    save_new_profile,
)
from cora.batch import create_batch_queue, parse_queue_lines, save_batch_state, write_batch_report
from cora.handoff import bump_semver_release, generate_handoff_doc
from cora.vault import (
    SessionManager,
    create_checkpoint,
    list_checkpoints,
    list_sessions,
    log_event,
    load_project_prefs,
    rollback_checkpoint,
    save_project_prefs,
)

console = Console()
active_live: Live | None = None
_pt_session = PromptSession()

KNOWN_COMMANDS = {
    "/project", "/git", "/branch", "/role", "/new-profile",
    "/model", "/draft", "/queue", "/session", "/logs", "/undo",
    "/cleanup", "/reload", "/handoff", "/release", "/help", "/status", "/back", "/exit", "/quit",
}
BARE_COMMANDS = {"exit", "quit", "audit", "review"}

class NavBack(Exception):
    """Raised when user enters /back or presses Ctrl+C inside a sub-menu."""

class NavExit(Exception):
    """Raised when user enters /exit or /quit."""

class NavJump(Exception):
    """Raised when user types another exact KNOWN_COMMAND while inside a sub-menu."""
    def __init__(self, target_cmd: str):
        self.target_cmd = target_cmd

def parse_exact_command(raw: str) -> tuple[str | None, str]:
    """Matches single-line exact commands only; Unix paths (/Users/...), URLs, and multi-line pastes pass through."""
    stripped = raw.strip()
    if not stripped or "\n" in stripped:
        return None, stripped
    parts = stripped.split(None, 1)
    head = parts[0].lower()
    arg = parts[1].strip() if len(parts) > 1 else ""
    if head in KNOWN_COMMANDS or (head in BARE_COMMANDS and not arg):
        return head, arg
    return None, stripped

_MENU_COMPLETER = WordCompleter(["/back", "/exit", "/help", "/role", "/project", "/model", "/git", "/branch", "/session", "/undo"], ignore_case=True, WORD=True)

async def menu_ask(prompt_text: str, default: str = "") -> str:
    """Collision-safe async sub-menu prompt with live /back & /exit autocomplete."""
    def_hint = f" [default: {default}]" if default != "" else ""
    label = HTML(f"<b><ansibrightcyan>{prompt_text}</ansibrightcyan></b><ansibrightwhite>{def_hint}</ansibrightwhite> <ansiyellow>(/back, /exit)</ansiyellow>: ")
    sys.stdout.flush()
    try:
        ans = (await _pt_session.prompt_async(label, completer=_MENU_COMPLETER, complete_while_typing=True, style=_PT_STYLE)).strip()
    except (KeyboardInterrupt, EOFError):
        raise NavBack()
    if not ans and default != "":
        ans = default
    cmd, _ = parse_exact_command(ans)
    if cmd == "/back":
        raise NavBack()
    if cmd in ("/exit", "/quit"):
        raise NavExit()
    if cmd in KNOWN_COMMANDS:
        raise NavJump(ans)
    return ans

CMD_META = {"/project": "Switch workspace", "/git": "Commit & push", "/branch": "Switch branch", "/role": "Switch role", "/model": "Switch/install model", "/draft": "Multi-line draft", "/queue": "Overnight batch task queue", "/session": "Switch session", "/logs": "View transcript", "/undo": "Rollback files", "/handoff": "Save HANDOFF.md", "/release": "Bump SemVer", "/cleanup": "Prune stale configs", "/reload": "Reload Python & configs", "/new-profile": "Create YAML role", "/help": "Command guide", "/status": "Workspace & hardware info", "/back": "Cancel menu", "/exit": "Quit CORA", "audit": "Read-only audit", "review": "Pre-commit review"}
_completer = WordCompleter(list(CMD_META.keys()), meta_dict=CMD_META, ignore_case=True, WORD=True)

def show_help_table():
    tbl = Table(title="CORA Command Guide", box=box.SIMPLE_HEAVY)
    tbl.add_column("Group", style="cyan")
    tbl.add_column("Command", style="bold white")
    tbl.add_column("Action", style="dim")
    for k, desc in CMD_META.items():
        grp = "Workspace & Git" if k in ("/project", "/git", "/branch", "review", "audit") else ("Roles & Models" if k in ("/role", "/model", "/draft") else "Vault & System")
        tbl.add_row(grp, k, desc)
    console.print(tbl)

def render_hud_dashboard(repo_path: str, git_info: dict, session: SessionManager, profile: dict, role_key: str, sub_names: list[str], model_info: dict, model_key: str, hw: dict):
    """Renders a high-contrast, non-clipped 3-column Mission Control HUD optimized for dark terminals."""
    snaps = list_checkpoints(repo_path)
    snap_txt = (
        f"[bold bright_green]✓ {len(snaps)} backup(s)[/bold bright_green] [bright_white](#{snaps[0]['timestamp'][-6:]})[/bright_white]"
        if snaps
        else "[bold bright_yellow]● Armed[/bold bright_yellow] [bright_white](auto-backup)[/bright_white]"
    )
    all_skills = profile.get("plugins", []) + profile.get("workspace_skills", [])
    skills_str = ", ".join(all_skills[:2]) + (f" [bright_yellow]+{len(all_skills)-2}[/bright_yellow]" if len(all_skills) > 2 else "")
    agent_str = " ".join(f"[bold black on bright_yellow] {s} [/bold black on bright_yellow]" for s in sub_names)
    out_fmt = profile.get("output_mode", "table").upper()
    mode_badge = "[bold black on bright_magenta] PROSE [/bold black on bright_magenta]" if out_fmt == "PROSE" else "[bold black on bright_green] WRITE+VAULT [/bold black on bright_green]"

    grid = Table(box=box.SIMPLE, show_header=True, header_style="bold bright_white", expand=True, padding=(0, 1), collapse_padding=True)
    grid.add_column("[bold bright_cyan]◈ WORKSPACE & VAULT[/bold bright_cyan]", ratio=10)
    grid.add_column("[bold bright_magenta]◈ ACTIVE ROLE & TEAM[/bold bright_magenta]", ratio=13)
    grid.add_column("[bold bright_green]◈ ENGINE & SKILLS[/bold bright_green]", ratio=11)

    grid.add_row(
        f"[bright_white]Project:[/bright_white] [bold bright_cyan]{os.path.basename(repo_path)}[/bold bright_cyan]",
        f"[bright_white]Role:[/bright_white]    [bold bright_magenta]{role_key}[/bold bright_magenta] [bright_white]({profile['name'][:26]})[/bright_white]",
        f"[bright_white]Model:[/bright_white]   [bold bright_cyan]{model_info['display_name'][:28]}[/bold bright_cyan]",
    )
    grid.add_row(
        f"[bright_white]Git:[/bright_white]     {git_info['badge']}",
        f"[bright_white]Agents:[/bright_white]  {agent_str}",
        f"[bright_white]Compute:[/bright_white] [bold bright_green]{hw['chip']} • {hw['ram_gb']}GB {hw['backend'].upper()}[/bold bright_green]",
    )
    grid.add_row(
        f"[bright_white]Vault:[/bright_white]   {snap_txt}  [bright_white]Turns:[/bright_white] [bold bright_cyan]{len(session.data['turns'])}[/bold bright_cyan]",
        f"[bright_white]Safety:[/bright_white]  {mode_badge} [bright_white](audit=READ-ONLY)[/bright_white]",
        f"[bright_white]Skills:[/bright_white]  [bright_cyan]{skills_str or 'default'}[/bright_cyan]",
    )

    console.print(
        Panel(
            grid,
            title=f"[bold black on bright_cyan] CORA-Agentic v{__version__} [/bold black on bright_cyan] [bold bright_white]• MISSION CONTROL[/bold bright_white]",
            subtitle="[bold bright_cyan]/[/bold bright_cyan][bright_white] autocomplete • [/bright_white][bold bright_yellow]/help[/bold bright_yellow][bright_white] • [/bright_white][bold bright_magenta]/role[/bold bright_magenta][bright_white] • [/bright_white][bold bright_cyan]/project[/bold bright_cyan][bright_white] • [/bright_white][bold bright_green]/git[/bold bright_green][bright_white] • [/bright_white][bold bright_yellow]/release[/bold bright_yellow][bright_white] • [/bright_white][bold bright_red]/exit[/bold bright_red]",
            border_style="bright_cyan",
            padding=(0, 1),
        )
    )

_PT_STYLE = Style.from_dict({
    "bottom-toolbar": "bg:#1e293b #f8fafc",
    "completion-menu.completion": "bg:#1e293b #f8fafc",
    "completion-menu.completion.current": "bg:#38bdf8 #0f172a bold",
    "completion-menu.meta.completion": "bg:#0f172a #cbd5e1",
    "completion-menu.meta.completion.current": "bg:#0284c7 #ffffff bold",
})

async def smart_prompt_input(prompt_label: str, prose_mode: bool = False, toolbar_html: str = "") -> str:
    kb = KeyBindings()
    @kb.add("enter")
    def _(e): e.current_buffer.validate_and_handle()
    if prose_mode:
        console.print("[bold bright_yellow]✎ Prose Mode:[/bold bright_yellow] [dim]Paste multi-line drafts directly (Enter to send) or type /draft.[/dim]")
    tb = HTML(toolbar_html) if toolbar_html else None
    return (await _pt_session.prompt_async(HTML(prompt_label), key_bindings=kb, completer=_completer, complete_while_typing=True, bottom_toolbar=tb, style=_PT_STYLE)).strip()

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

async def handle_git_workflow(repo_path: str, ask_first: bool = False, bot=None):
    info = get_git_status_info(repo_path)
    proj_name = os.path.basename(repo_path)

    if ask_first:
        if info["is_git"] and not info["dirty"] and info["has_remote"]:
            return
        status_note = (
            "not initialized with Git yet" if not info["is_git"]
            else ("local-only (no GitHub remote)" if not info["has_remote"] else f"uncommitted changes on '{info['branch']}'")
        )
        try:
            sync_ok = Confirm.ask(f"[bold cyan]Git Sync:[/bold cyan] '{proj_name}' is {status_note}. Manage Git / Push now?", default=False)
        except (KeyboardInterrupt, EOFError):
            return
        if not sync_ok:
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

    choice = await menu_ask("Select # (1-4)", default="4")
    if choice not in ("1", "2", "3"):
        return

    suggested_msg = "chore: update via CORA-Agentic"
    if bot is not None:
        with console.status("[bold cyan]✨ Drafting commit message from git diff...[/bold cyan]", spinner="dots"):
            suggested_msg = await suggest_commit_message(bot, repo_path)
    commit_msg = await menu_ask("Commit message", default=suggested_msg)

    if choice == "2":
        new_branch = await menu_ask("New branch name")
        if new_branch:
            subprocess.run(["git", "checkout", "-b", new_branch], cwd=repo_path, check=True)
            info = get_git_status_info(repo_path)

    subprocess.run(["git", "add", "."], cwd=repo_path, check=True)
    subprocess.run(["git", "commit", "-m", commit_msg], cwd=repo_path)

    if choice == "3" or not info["has_remote"]:
        if choice != "3":
            console.print("[yellow]No remote 'origin' is configured for this repo.[/yellow]")
        repo_slug = await menu_ask("New GitHub repository name", default=proj_name)
        vis = await menu_ask("Visibility [1=Private, 2=Public]", default="1")
        visibility = "private" if vis == "1" else "public"
        subprocess.run(
            ["gh", "repo", "create", repo_slug, f"--{visibility}", "--source=.", "--remote=origin", "--push"],
            cwd=repo_path,
        )
    else:
        subprocess.run(["git", "push", "-u", "origin", info["branch"]], cwd=repo_path)

def render_resumed_history(session: SessionManager, max_items: int = 5):
    """Displays a visual recap of past turns whenever a session is resumed."""
    turns = session.data.get("turns", [])
    if not turns:
        return
    lines = []
    for idx, turn in enumerate(turns[-max_items:], max(1, len(turns) - max_items + 1)):
        p_short = turn["prompt"].replace("\n", " ").strip()[:85]
        r_short = turn["response"].replace("\n", " ").strip()[:110]
        lines.append(
            f"[bold bright_cyan]T-{idx:02d}[/bold bright_cyan] [bright_white][{turn['time']}][/bright_white] "
            f"[bold bright_magenta]{turn['role']}[/bold bright_magenta] @ [bright_green]{turn['branch']}[/bright_green]\n"
            f"  [bold bright_white]Prompt:[/bold bright_white] {p_short}\n"
            f"  [dim]Result:[/dim] [bright_white]{r_short}...[/bright_white]"
        )
    console.print(
        Panel(
            "\n\n".join(lines),
            title=f"[bold bright_cyan]↺ Resumed Session History ({session.session_id} • {len(turns)} total turn(s))[/bold bright_cyan]",
            subtitle="[dim]Full transcript: /logs • Switch session: /session[/dim]",
            border_style="cyan",
            padding=(0, 1),
        )
    )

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
        try:
            choice = Prompt.ask("Select #", choices=["1", "2", "r", "f"], default="1").lower()
        except (KeyboardInterrupt, EOFError):
            choice = "1"
        if choice in ("1", "r"):
            return SessionManager(repo_path, session_id=latest["session_id"])
    return SessionManager(repo_path)

def render_panel(
    task_id: str,
    repo: str,
    branch: str,
    model_name: str,
    role_name: str,
    sub_names: list[str],
    active_sub: str,
    used_subs: set[str] | None,
    tool_count: int,
    log: list[str],
    text: str,
    done: bool,
    elapsed: float,
    started_at: str = "",
    finished_at: str = "",
    exec_mode: str = "WRITE + VAULT",
    in_tokens: int = 0,
    tool_tokens: int = 0,
    task_preview: str = "",
) -> Panel:
    snaps = list_checkpoints(repo)
    latest_snap = f"#{snaps[0]['timestamp'][-6:]}" if snaps else "armed"
    git_now = get_git_status_info(repo)
    out_tokens = (max(1, len(text) // 4) if text.strip() else 0) + tool_tokens
    total_tokens = in_tokens + out_tokens
    tok_per_sec = (out_tokens / elapsed) if (elapsed > 0.15 and out_tokens > 0) else 0.0

    mode_badge = (
        "[bold black on bright_cyan] 🔒 READ-ONLY [/bold black on bright_cyan]"
        if "READ" in exec_mode
        else (
            "[bold black on bright_magenta] ✎ PROSE DRAFT [/bold black on bright_magenta]"
            if "PROSE" in exec_mode
            else "[bold black on bright_yellow] ✍ WRITE + VAULT [/bold black on bright_yellow]"
        )
    )
    prompt_banner = f"[bold bright_cyan]Task Prompt:[/bold bright_cyan] [bright_white]{task_preview}[/bright_white]\n" if task_preview else ""

    if done:
        out_block = Markdown(text) if text.strip() else Text.from_markup("[dim]No text output returned.[/dim]")
        time_span = f"{started_at} → {finished_at}" if started_at and finished_at else f"{elapsed:.1f}s"
        footer = (
            f"[bold bright_green]✓ {task_id}[/bold bright_green] • [bold]{exec_mode}[/bold] • "
            f"[bright_white]{time_span} ({elapsed:.1f}s)[/bright_white] • "
            f"[bright_cyan]~{in_tokens} in + ~{out_tokens} gen = ~{total_tokens} tok[/bright_cyan] ([bright_green]{tok_per_sec:.1f} tok/s[/bright_green]) • "
            f"[bright_magenta]Agents: {', '.join(sorted(used_subs)) if used_subs else role_name}[/bright_magenta] • [bright_yellow]{tool_count} tool(s)[/bright_yellow] • [bright_white]Vault {latest_snap}[/bright_white]"
        )
        body_items = [Text.from_markup(prompt_banner.rstrip()), out_block] if prompt_banner else [out_block]
        return Panel(
            Group(*body_items),
            title=f"[bold bright_green]✓ {task_id} • {os.path.basename(repo)} ({git_now['badge']}) • {role_name}[/bold bright_green] [bright_white][{finished_at}][/bright_white]",
            subtitle=footer,
            border_style="green",
            padding=(1, 2),
        )

    top_split = Table.grid(expand=True, padding=(0, 1))
    top_split.add_column(ratio=3)
    top_split.add_column(ratio=2)

    seen = used_subs or set()
    pills = []
    for s in sub_names:
        if s == active_sub:
            pills.append(f"[bold black on bright_green] ⚡ {s} (LIVE) [/bold black on bright_green]")
        elif s in seen:
            pills.append(f"[bold bright_cyan]✓ {s}[/bold bright_cyan]")
        else:
            pills.append(f"[dim]• {s}[/dim]")
    roster_line = "  ".join(pills) if pills else f"[cyan]{role_name}[/cyan]"

    trace_lines = [f"[bold]Roster:[/bold] {roster_line}   [bold]Mode:[/bold] {mode_badge}", ""]
    trace_lines.extend(log[-5:] if log else ["[bright_white]• Dispatching task & monitoring tool calls...[/bright_white]"])
    trace_panel = Panel(
        Text.from_markup("\n".join(trace_lines)),
        title="[bold bright_cyan]⚡ Live Agent & Tool Pipeline[/bold bright_cyan]",
        border_style="cyan",
        padding=(0, 1),
    )

    telemetry_panel = Panel(
        Text.from_markup(
            f"[bold]Workspace:[/bold] {os.path.basename(repo)} ({git_now['badge']})\n"
            f"[bold]Vault:[/bold]     [bright_green]{latest_snap}[/bright_green]  |  [bold]Tools:[/bold] [bold bright_yellow]{tool_count}[/bold bright_yellow]\n"
            f"[bold]Tokens:[/bold]    [bright_cyan]~{in_tokens} in / ~{out_tokens} gen[/bright_cyan] ([bold bright_green]{tok_per_sec:.1f} tok/s[/bold bright_green])\n"
            f"[bold]Started:[/bold]   [bright_white]{started_at}[/bright_white]  |  [bold]Elapsed:[/bold] {elapsed:.1f}s"
        ),
        title="[bold bright_magenta]🛡 Live Telemetry & Vault[/bold bright_magenta]",
        border_style="magenta",
        padding=(0, 1),
    )
    top_split.add_row(trace_panel, telemetry_panel)

    spin = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"[int(elapsed * 8) % 10]
    out_block = Markdown(text) if text.strip() else Text.from_markup(f"[bold bright_yellow]{spin} {model_name} ({role_name}) working in {exec_mode} mode... ({elapsed:.1f}s)[/bold bright_yellow]")
    live_items = [top_split, Text.from_markup(prompt_banner.rstrip()), out_block] if prompt_banner else [top_split, out_block]
    return Panel(
        Group(*live_items),
        title=f"[bold bright_yellow]{spin} {task_id} • {role_name} • {exec_mode} • Started {started_at} — LIVE ({elapsed:.1f}s)[/bold bright_yellow]",
        border_style="yellow",
        padding=(0, 1),
    )

async def stream_response(
    bot: Agent,
    prompt: str,
    task_id: str,
    repo: str,
    branch: str,
    model_name: str,
    role_name: str,
    log: list[str],
    sub_names: list[str] | None = None,
    exec_mode: str = "WRITE + VAULT",
    user_task: str = "",
) -> str:
    global active_live
    subs = sub_names or []
    active_sub = subs[0] if subs else ""
    used_subs: set[str] = {active_sub} if active_sub else set()
    tool_count = 0
    tool_tokens = 0
    full_text = ""
    in_tokens = max(1, len(prompt) // 4)
    raw_preview = (user_task or prompt.split("Task:\n")[-1]).strip().replace("\n", " ")
    task_preview = raw_preview[:130] + ("..." if len(raw_preview) > 130 else "")
    start = time.monotonic()
    started_at = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    stop_hb = asyncio.Event()

    with Live(
        render_panel(task_id, repo, branch, model_name, role_name, subs, active_sub, used_subs, tool_count, log, "", False, 0.0, started_at, "", exec_mode, in_tokens, tool_tokens, task_preview),
        console=console,
        refresh_per_second=10,
    ) as live:
        active_live = live

        async def heartbeat():
            while not stop_hb.is_set():
                live.update(render_panel(task_id, repo, branch, model_name, role_name, subs, active_sub, used_subs, tool_count, log, full_text, False, time.monotonic() - start, started_at, "", exec_mode, in_tokens, tool_tokens, task_preview))
                await asyncio.sleep(0.12)

        hb = asyncio.create_task(heartbeat())
        try:
            stream = await bot.chat(prompt)
            async for item in stream:
                elapsed = time.monotonic() - start
                if isinstance(item, str):
                    full_text += item
                    for s in subs:
                        if s in item and s != active_sub:
                            active_sub = s
                            used_subs.add(s)
                            t_stamp = datetime.datetime.now().strftime("%H:%M:%S")
                            log.append(f"[bright_white][{t_stamp}][/bright_white] [bold bright_magenta]↳ Delegated to {s}[/bold bright_magenta]")
                else:
                    cls_name = type(item).__name__
                    delta = getattr(item, "text", None) or getattr(item, "delta", None)
                    if isinstance(delta, str) and delta and cls_name not in ("ToolCall", "ToolResult"):
                        full_text += delta
                        for s in subs:
                            if s in delta:
                                active_sub = s
                    else:
                        data = getattr(item, "data", item)
                        tname = (
                            getattr(data, "tool_name", None)
                            or getattr(item, "tool_name", None)
                            or (getattr(item, "name", None) if "Tool" in cls_name else None)
                        )
                        if tname:
                            tool_count += 1
                            args = getattr(data, "args", None) or getattr(item, "args", None) or getattr(item, "arguments", {}) or {}
                            tool_tokens += max(8, (len(str(tname)) + len(str(args))) // 4)
                            for s in subs:
                                if s in str(args) or s in str(tname):
                                    active_sub = s
                                    used_subs.add(s)
                            log_event(repo, "TOOL_CALL", {"tool": tname, "args": str(args)[:200]})
                            t_stamp = datetime.datetime.now().strftime("%H:%M:%S")
                            line = f"[bright_white][{t_stamp}][/bright_white] [bold bright_yellow]⚡ {tname}[/bold bright_yellow] → [bright_cyan]{str(args)[:55]}[/bright_cyan]"
                            if not log or log[-1] != line:
                                log.append(line)
                live.update(render_panel(task_id, repo, branch, model_name, role_name, subs, active_sub, used_subs, tool_count, log, full_text, False, elapsed, started_at, "", exec_mode, in_tokens, tool_tokens, task_preview))
        except (KeyboardInterrupt, asyncio.CancelledError):
            full_text += "\n\n*[Interrupted]*"
        except Exception as err:
            full_text += f"\n\n> **⚠️ Stream Error:** `{err}` (Use `/undo` if needed)"
        finally:
            stop_hb.set()
            await hb
            active_live = None
        total_elapsed = time.monotonic() - start
        finished_at = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        live.update(render_panel(task_id, repo, branch, model_name, role_name, subs, active_sub, used_subs, tool_count, log, full_text, True, total_elapsed, started_at, finished_at, exec_mode, in_tokens, tool_tokens, task_preview))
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

    profiles = load_all_profiles()
    active_model_key = pick_best_default_model(models, hw)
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
    prefs = load_project_prefs(active_repo)
    if session.data.get("active_role") in profiles:
        active_role_key = session.data["active_role"]
    elif prefs.get("role") in profiles:
        active_role_key = prefs["role"]
    elif os.path.basename(active_repo) == "CORA-Agentic" and "cora_dev" in profiles:
        active_role_key = "cora_dev"
    if session.data.get("active_model") in available_models:
        active_model_key = session.data["active_model"]
    elif prefs.get("model") in available_models:
        active_model_key = prefs["model"]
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

        console.clear()
        render_hud_dashboard(active_repo, git_info, session, profile, active_role_key, sub_names, model_info, active_model_key, hw)
        if session.data.get("turns") and task_counter == len(session.data["turns"]):
            render_resumed_history(session)

        async with Agent(cfg) as bot:
            while True:
                git_info = get_git_status_info(active_repo)
                branch, badge, dirty = git_info["branch"], git_info["badge"], git_info["dirty"]
                proj = os.path.basename(active_repo)
                is_prose = profile.get("output_mode") == "prose"

                try:
                    tb_html = (
                        f" <b><ansibrightcyan>{proj}</ansibrightcyan></b> (<ansibrightyellow>{branch} *{git_info.get('dirty_count', 0)}</ansibrightyellow>) " if dirty else f" <b><ansibrightcyan>{proj}</ansibrightcyan></b> (<ansibrightgreen>{branch} ✓</ansibrightgreen>) "
                        f"| Role: <b><ansibrightmagenta>{active_role_key}</ansibrightmagenta></b> "
                        f"| Model: <b><ansibrightcyan>{active_model_key}</ansibrightcyan></b> "
                        f"| <ansibrightyellow>/help</ansibrightyellow> • /role • /project • /release • /exit "
                    )
                    now_hms = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    p_html = f"\n<ansibrightwhite>[{now_hms}]</ansibrightwhite> <b><ansibrightcyan>{proj}</ansibrightcyan></b> [<ansibrightmagenta>{active_role_key}</ansibrightmagenta>] <b><ansibrightgreen>❯</ansibrightgreen></b> "
                    raw_cmd = await smart_prompt_input(p_html, prose_mode=is_prose, toolbar_html=tb_html)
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

                if not raw_cmd:
                    continue

                pending_cmd = raw_cmd
                reload_agent = False

                while pending_cmd is not None:
                    cmd = pending_cmd
                    pending_cmd = None
                    parsed_cmd, parsed_arg = parse_exact_command(cmd)

                    try:
                        if parsed_cmd in ("exit", "quit", "/exit", "/quit"):
                            raise NavExit()

                        if parsed_cmd == "/help":
                            show_help_table()
                            break
                        if parsed_cmd == "/status":
                            console.print(Panel(
                                f"[bold]Project:[/bold] {active_repo} ({git_info['badge']})\n"
                                f"[bold]Session:[/bold] {session.session_id} ({len(session.data['turns'])} turns)\n"
                                f"[bold]Role:[/bold] {profile['name']} ({active_role_key}) → {', '.join(sub_names)}\n"
                                f"[bold]Model:[/bold] {model_info['display_name']} | {hw['chip']} ({hw['ram_gb']}GB • {hw['backend'].upper()})",
                                title=f"CORA v{__version__} Status", border_style="cyan"
                            ))
                            break
                        if parsed_cmd == "/back":
                            console.print("[dim]Already at main prompt.[/dim]")
                            break

                        if parsed_cmd == "/reload":
                            console.print("[bold cyan]↻ Reloading CORA Python runtime & YAML configs...[/bold cyan]")
                            os.execv(sys.executable, [sys.executable, "-m", "cora.cli"])

                        # 1. Local-First Project Switcher
                        if parsed_cmd == "/project":
                            prev_repo = active_repo
                            repos = discover_local_projects()
                            current_pwd = os.path.abspath(os.getcwd())

                            if parsed_arg:
                                sel = parsed_arg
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
                                console.print("[dim]Enter #, paste ANY local path (/Users/...), or type /back to return.[/dim]")
                                sel = await menu_ask("Select # or local path", default="0")

                            if sel.lower() == "clone" or (not parsed_arg and sel == str(len(repos) + 1)):
                                repo_url = await menu_ask("Git repository URL to clone")
                                dest_dir = os.path.abspath(os.path.expanduser(await menu_ask("Clone into local path", default=f"~/{os.path.basename(repo_url).removesuffix('.git')}")))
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
                            prefs = load_project_prefs(active_repo)
                            if session.data.get("active_role") in profiles:
                                active_role_key = session.data["active_role"]
                            elif prefs.get("role") in profiles:
                                active_role_key = prefs["role"]
                            if session.data.get("active_model") in models and models[session.data["active_model"]]["available"]:
                                active_model_key = session.data["active_model"]
                            elif prefs.get("model") in models and models[prefs["model"]]["available"]:
                                active_model_key = prefs["model"]
                            task_counter = len(session.data["turns"])
                            reload_agent = True
                            break

                        # 2. Git Manager
                        if parsed_cmd == "/git":
                            await handle_git_workflow(active_repo, ask_first=False, bot=bot)
                            continue

                        # 3. Branch Switcher
                        if parsed_cmd == "/branch":
                            if not git_info["is_git"]:
                                console.print("[yellow]Not a Git repository yet. Run /git to initialize.[/yellow]")
                                continue
                            b_arg = parsed_arg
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
                                sel = await menu_ask("Select # or branch name", default="1")
                                if sel == str(new_idx):
                                    b_arg = "new:" + await menu_ask("New branch name")
                                else:
                                    picked = resolve_indexed_choice(sel, branches)
                                    b_arg = picked if picked else sel

                            if b_arg.startswith("new:"):
                                subprocess.run(["git", "checkout", "-b", b_arg.split(":", 1)[1].strip()], cwd=active_repo)
                            elif b_arg:
                                subprocess.run(["git", "checkout", b_arg], cwd=active_repo)
                            continue

                        # 4. Model Manager
                        if parsed_cmd == "/model":
                            models = discover_models()
                            model_list = list(models.values())
                            picked_model = resolve_indexed_choice(parsed_arg, model_list, lambda x: x["key"]) if parsed_arg else None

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

                                sel = await menu_ask("Select #", default="1")
                                if sel == str(custom_idx):
                                    slug = await menu_ask("Local model key/folder (e.g., gemma-4-custom)")
                                    dname = await menu_ask("Display Name", default=slug)
                                    src = await menu_ask("Hugging Face repo ID or direct .litertlm URL")
                                    ok, msg = install_trusted_or_custom_model(slug, src, dname)
                                    console.print(f"[bold green]✓ {msg}[/bold green]" if ok else f"[bold red]✗ {msg}[/bold red]")
                                    if ok:
                                        active_model_key = slug
                                        reload_agent = True
                                        break
                                    continue
                                picked_model = resolve_indexed_choice(sel, model_list, lambda x: x["key"])

                            if picked_model:
                                if picked_model["available"]:
                                    active_model_key = picked_model["key"]
                                    save_project_prefs(active_repo, active_role_key, active_model_key)
                                    console.print(f"[bold green]✓ Switching to {picked_model['display_name']}...[/bold green]")
                                    reload_agent = True
                                    break
                                else:
                                    if not picked_model["supported"]:
                                        console.print(f"[bold yellow]Warning:[/bold yellow] {picked_model['display_name']} recommends {picked_model['min_ram_gb']}GB+ RAM (you have {hw['ram_gb']}GB).")
                                    if Confirm.ask(f"Download & configure [bold]{picked_model['display_name']}[/bold] (~{picked_model['est_size_gb']} GB) now?", default=True):
                                        ok, msg = install_trusted_or_custom_model(picked_model["key"], picked_model["hf_repo"], picked_model["display_name"])
                                        console.print(f"[bold green]✓ {msg}[/bold green]" if ok else f"[bold red]✗ {msg}[/bold red]")
                                        if ok:
                                            active_model_key = picked_model["key"]
                                            reload_agent = True
                                            break
                            else:
                                console.print("[yellow]Invalid selection.[/yellow]")
                            continue

                        # 5. Role Switcher
                        if parsed_cmd == "/role":
                            profiles = load_all_profiles()
                            profile_list = list(profiles.values())
                            picked_role = resolve_indexed_choice(parsed_arg, profile_list, lambda x: x["key"]) if parsed_arg else None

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

                                sel = await menu_ask("Select #", default="1")
                                if sel.lower() == "custom" or sel == str(custom_idx):
                                    n = int(await menu_ask("Number of sub-agents", default="2"))
                                    custom_subs = []
                                    for i in range(n):
                                        sn = await menu_ask(f"Sub-agent #{i+1} name")
                                        sd = await menu_ask(f"Sub-agent #{i+1} instructions & skills")
                                        custom_subs.append(types.SubagentConfig(name=sn, description=sd, system_instructions=sd))
                                    reload_agent = True
                                    break
                                picked_role = resolve_indexed_choice(sel, profile_list, lambda x: x["key"])

                            if picked_role:
                                active_role_key = picked_role["key"]
                                custom_subs = None
                                save_project_prefs(active_repo, active_role_key, active_model_key)
                                console.print(f"[bold green]✓ Switched role to {picked_role['name']}[/bold green]")
                                reload_agent = True
                                break
                            continue

                        # 6. Create New Profile
                        if parsed_cmd == "/new-profile":
                            pkey = await menu_ask("Profile key (e.g., fundraising)").lower().replace(" ", "_")
                            pname = await menu_ask("Display Name (e.g., Fundraising & Investor Ops)")
                            prepo = await menu_ask("Default Repo Path", default=active_repo)
                            mode_choice = await menu_ask("Output style [1=Engineering Table, 2=Clean Copy-Paste Prose]", default="1")
                            omode = "prose" if mode_choice == "2" else "table"
                            pplug = [x.strip() for x in await menu_ask("Plugins (comma-separated)", default="financial-modeler, pitch-deck").split(",") if x.strip()]
                            pskill = [x.strip() for x in await menu_ask("Workspace Skills (comma-separated)", default="investor-memo").split(",") if x.strip()]
                            count = int(await menu_ask("How many sub-agents?", default="2"))
                            subs_list = []
                            for i in range(count):
                                sn = await menu_ask(f"Sub-agent #{i+1} name")
                                sd = await menu_ask(f"Sub-agent #{i+1} short description")
                                si = await menu_ask(f"Sub-agent #{i+1} instructions")
                                subs_list.append({"name": sn, "description": sd, "instructions": si})
                            saved = save_new_profile(pkey, pname, prepo, pplug, pskill, subs_list, output_mode=omode)
                            console.print(f"[bold green]✓ Saved new profile to {saved}[/bold green]")
                            active_role_key = pkey
                            custom_subs = None
                            reload_agent = True
                            break

                        # 7. Session Switcher
                        if parsed_cmd == "/session":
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
                            sel = await menu_ask("Select #", default="0")
                            if sel == "0" or sel.lower() == "new":
                                session = SessionManager(active_repo)
                            else:
                                picked_s = resolve_indexed_choice(sel, sessions, lambda x: x["session_id"])
                                session = SessionManager(active_repo, session_id=picked_s["session_id"]) if picked_s else SessionManager(active_repo)
                            task_counter = len(session.data["turns"])
                            console.print(f"[bold green]✓ Active session: {session.session_id}[/bold green]")
                            render_resumed_history(session)
                            continue

                        # 8. View Session Transcript
                        if parsed_cmd == "/logs":
                            md_path = os.path.expanduser(f"~/.cora-vault/{proj}/sessions/{session.session_id}.md")
                            if os.path.exists(md_path):
                                console.print(Panel(Markdown(open(md_path, encoding="utf-8").read()[-3500:]), title=f"Session Transcript ({session.session_id})"))
                            else:
                                console.print("[dim]No turns recorded in this session yet.[/dim]")
                            continue

                        # 9. Auto-Cleanup
                        if parsed_cmd == "/cleanup":
                            changes = auto_cleanup_configs(dry_run=False)
                            for c in changes:
                                console.print(f"  [green]✓[/green] {c}")
                            if not changes:
                                console.print("[dim]All configs, models, and caches are clean.[/dim]")
                            reload_agent = True
                            break

                        # 10. Undo / Rollback
                        if parsed_cmd == "/undo":
                            snaps = list_checkpoints(active_repo)[:10]
                            vault_snap_dir = os.path.expanduser(f"~/.cora-vault/{proj}/snapshots")
                            if not snaps:
                                console.print(f"[bold bright_yellow]No backup snapshots found yet in {vault_snap_dir}.[/bold bright_yellow]")
                                console.print("[bright_white]Snapshots are created automatically whenever you run a code/file task (audit & review are read-only).[/bright_white]")
                                continue
                            tbl = Table(
                                title=f"[bold bright_cyan]🛡 Backup Snapshots ({proj})[/bold bright_cyan]",
                                caption=f"[bright_white]Vault Location: {vault_snap_dir}[/bright_white]",
                                box=box.ROUNDED,
                                border_style="bright_cyan",
                            )
                            tbl.add_column("#", style="bold bright_cyan", width=4)
                            tbl.add_column("Snapshot ID / Timestamp", style="bold bright_white")
                            tbl.add_column("Branch", style="bold bright_green")
                            tbl.add_column("Archive", style="bold bright_yellow")
                            tbl.add_column("Task / Reason", style="bright_white")
                            for idx, s in enumerate(snaps, 1):
                                ts_id = s.get("timestamp", "unknown")
                                tar_p = os.path.join(vault_snap_dir, ts_id, "snapshot.tar.gz")
                                sz_kb = f"{os.path.getsize(tar_p) / 1024:.1f} KB" if os.path.exists(tar_p) else "git-only"
                                tbl.add_row(str(idx), ts_id, s.get("branch", "-"), sz_kb, s.get("reason", "-"))
                            console.print(tbl)
                            sys.stdout.flush()
                            sel = parsed_arg if parsed_arg else await menu_ask("Select # to restore", default="1")
                            picked_snap = resolve_indexed_choice(sel, snaps, lambda x: x["timestamp"])
                            if picked_snap:
                                ok, msg = rollback_checkpoint(active_repo, picked_snap["timestamp"])
                                console.print(f"[bold green]✓ {msg}[/bold green]" if ok else f"[bold red]✗ {msg}[/bold red]")
                            continue

                        # 11. Handoff Generator
                        if parsed_cmd == "/handoff":
                            out_file, _ = generate_handoff_doc(active_repo, active_role_key, active_model_key, copy_to_clipboard=True)
                            console.print(f"[bold green]✓ Saved {out_file} and copied AI handoff context to clipboard![/bold green]")
                            continue

                        # 11B. SemVer Release Bumper & Doc Sync (/release [patch|minor|major|1|2|3] [optional note])
                        if parsed_cmd == "/release":
                            arg_parts = parsed_arg.split(None, 1) if parsed_arg else []
                            raw_lvl = arg_parts[0].lower() if arg_parts else ""
                            inline_note = arg_parts[1].strip() if len(arg_parts) > 1 else ""
                            lvl_map = {"1": "patch", "patch": "patch", "2": "minor", "minor": "minor", "3": "major", "major": "major"}
                            level = lvl_map.get(raw_lvl, "")

                            if not level:
                                t_rel = Table(title=f"SemVer Release Manager (Current: v{__version__})", box=box.ROUNDED)
                                t_rel.add_column("#", style="cyan", width=4)
                                t_rel.add_column("Bump Type", style="bold white")
                                t_rel.add_column("When to Use", style="dim")
                                t_rel.add_row("1", "patch (0.0.X)", "Bug fixes, test coverage, and documentation syncs")
                                t_rel.add_row("2", "minor (0.X.0)", "New role profiles, slash commands, or model support")
                                t_rel.add_row("3", "major (X.0.0)", "Breaking CLI or YAML profile schema changes")
                                console.print(t_rel)
                                pick = await menu_ask("Select # or type (patch/minor/major)", default="1").lower()
                                level = lvl_map.get(pick, "")

                            if not level:
                                console.print("[yellow]Invalid bump level. Use 1/patch, 2/minor, or 3/major.[/yellow]")
                                continue

                            if inline_note:
                                note = inline_note
                            else:
                                auto_note = ""
                                with console.status("[bold cyan]✨ Drafting release summary from recent changes...[/bold cyan]", spinner="dots"):
                                    auto_note = await suggest_release_note(bot, str(ROOT_DIR), session.data.get("turns", []))
                                note = await menu_ask("Release summary note", default=auto_note)

                            new_ver, files = bump_semver_release(level=level, summary_note=note)
                            console.print(
                                Panel(
                                    f"[bold bright_green]✓ Bumped CORA-Agentic to v{new_ver}[/bold bright_green]\n"
                                    f"[bold]Summary:[/bold] {note}\n"
                                    f"[dim]Synced files: {', '.join(files)}[/dim]",
                                    title="[bold bright_cyan]SemVer Release Synced[/bold bright_cyan]",
                                    border_style="green",
                                )
                            )
                            if Confirm.ask(f"Commit, tag [bold]v{new_ver}[/bold], and push to origin/main now?", default=True):
                                subprocess.run(["git", "add", "."], cwd=str(ROOT_DIR), check=True)
                                subprocess.run(["git", "commit", "-m", f"release: v{new_ver} - {note[:72]}"], cwd=str(ROOT_DIR))
                                subprocess.run(["git", "tag", "-a", f"v{new_ver}", "-m", f"Release v{new_ver}: {note}"], cwd=str(ROOT_DIR))
                                subprocess.run(["git", "push", "origin", "main", "--tags"], cwd=str(ROOT_DIR))
                            reload_agent = True
                            break

                        # 12. Multi-Line Raw Draft Mode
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

                        # 12B. Overnight Batch Task Queue (/queue)
                        if parsed_cmd == "/queue":
                            role_tags = [f"[{rk}]" for rk in profiles.keys()]
                            q_meta = {f"[{rk}]": profiles[rk]["name"] for rk in profiles.keys()}
                            q_meta["/run"] = "Execute queued tasks now"
                            q_meta["/cancel"] = "Abort queue setup"
                            q_completer = WordCompleter(list(q_meta.keys()), meta_dict=q_meta, ignore_case=True, WORD=True)

                            console.print(
                                Panel(
                                    f"[bold bright_white]Enter or paste multiple tasks below (one per line). Pin any role using [bright_yellow][role_key][/bright_yellow] (type [bright_cyan][[/bright_cyan] for role autocomplete).[/bold bright_white]\n"
                                    f"[bold bright_cyan]Format Examples:[/bold bright_cyan]\n"
                                    f"  [bright_green]1. [wp_security] Audit nginx headers and disable xmlrpc.php[/bright_green]\n"
                                    f"  [bright_green]2. [cf_web] Add D1 index for user lookup latency[/bright_green]\n"
                                    f"  [bright_green]3. Write unit tests for the new auth helper[/bright_green] [dim](uses active role: {active_role_key})[/dim]\n\n"
                                    f"[dim]Available Role Tags: {', '.join(role_tags)}[/dim]\n"
                                    f"[bold bright_yellow]Type /run on a new line to start batch execution, or /cancel to abort.[/bold bright_yellow]",
                                    title="[bold black on bright_cyan] /queue • OVERNIGHT BATCH ORCHESTRATOR [/bold black on bright_cyan]",
                                    border_style="bright_cyan",
                                    padding=(0, 1),
                                )
                            )

                            raw_lines = []
                            try:
                                while True:
                                    idx_lbl = f"Task #{len(raw_lines) + 1}"
                                    line = (
                                        await _pt_session.prompt_async(
                                            HTML(f"<b><ansibrightcyan>{idx_lbl}</ansibrightcyan></b> <ansibrightwhite>([role] task or /run):</ansibrightwhite> "),
                                            completer=q_completer,
                                            complete_while_typing=True,
                                            style=_PT_STYLE,
                                        )
                                    ).strip()
                                    if line.lower() in ("/run", "run", "/end", "end"):
                                        break
                                    if line.lower() == "/cancel":
                                        raise NavBack()
                                    if line:
                                        raw_lines.append(line)
                            except (KeyboardInterrupt, EOFError):
                                raise NavBack()

                            parsed_tasks = parse_queue_lines(raw_lines, active_role_key, set(profiles.keys()))
                            if not parsed_tasks:
                                console.print("[yellow]No valid tasks entered. Queue cancelled.[/yellow]")
                                continue

                            qdata = create_batch_queue(active_repo, parsed_tasks)

                            def render_queue_tracker():
                                qt = Table(title=f"Batch Queue Tracker ({qdata['queue_id']})", box=box.ROUNDED, expand=True)
                                qt.add_column("#", style="cyan", width=4)
                                qt.add_column("Status", width=13)
                                qt.add_column("Role", style="magenta", width=18)
                                qt.add_column("Snapshot", style="green", width=12)
                                qt.add_column("Time", style="yellow", width=8)
                                qt.add_column("Task", style="white")
                                for it in qdata["items"]:
                                    st = it["status"]
                                    st_fmt = (
                                        "[bold bright_green]✓ DONE[/bold bright_green]" if st == "DONE"
                                        else ("[bold bright_yellow]⚡ RUNNING[/bold bright_yellow]" if st == "RUNNING"
                                              else ("[bold bright_red]✗ FAILED[/bold bright_red]" if st in ("FAILED", "INCOMPLETE") else "[dim]• PENDING[/dim]"))
                                    )
                                    qt.add_row(str(it["index"]), st_fmt, it["role"], it["snapshot"], f"{it['elapsed_s']:.1f}s", it["prompt"][:65])
                                console.print(qt)

                            for it in qdata["items"]:
                                it["status"] = "RUNNING"
                                save_batch_state(qdata)
                                render_queue_tracker()

                                t_role_key = it["role"]
                                t_prof = profiles[t_role_key]
                                t_subs = [s["name"] for s in t_prof.get("subagents", [])]
                                t_skills = ", ".join(t_prof.get("plugins", []) + t_prof.get("workspace_skills", []))
                                t_snap = create_checkpoint(active_repo, f"Queue {qdata['queue_id']} #{it['index']}: {it['prompt'][:45]}")
                                it["snapshot"] = t_snap["timestamp"]

                                isolated_prompt = (
                                    f"[WORKSPACE CONTEXT — BATCH TASK #{it['index']}/{len(qdata['items'])}]\n"
                                    f"Project: {active_repo} | Branch: {get_git_status_info(active_repo)['branch']}\n"
                                    f"Role: {t_prof['name']} | Skills/Plugins: {t_skills}\n"
                                    f"Requirement: Complete this task thoroughly and verify your work.\n\nTask:\n{it['prompt']}"
                                )
                                t0 = time.monotonic()
                                try:
                                    t_cfg = build_cora_config(model_info, active_repo, t_prof, guardrail_handler)
                                    async with Agent(t_cfg) as q_bot:
                                        res_txt = await stream_response(
                                            q_bot,
                                            isolated_prompt,
                                            f"Q-{it['index']:02d}",
                                            active_repo,
                                            get_git_status_info(active_repo)["branch"],
                                            model_info["display_name"],
                                            t_prof["name"],
                                            [f"[dim]• Pre-task Snapshot #{t_snap['timestamp'][-6:]} saved[/dim]"],
                                            t_subs,
                                            exec_mode=("PROSE DRAFT" if t_prof.get("output_mode") == "prose" else "WRITE + VAULT"),
                                        )
                                    it["elapsed_s"] = time.monotonic() - t0
                                    it["tokens"] = max(1, (len(isolated_prompt) + len(res_txt)) // 4)
                                    it["summary"] = res_txt
                                    if "Stream Error:" in res_txt or not res_txt.strip():
                                        it["status"] = "INCOMPLETE"
                                        it["error_detail"] = "Empty output or runtime stream interruption."
                                    else:
                                        it["status"] = "DONE"
                                    session.record_turn(get_git_status_info(active_repo)["branch"], t_role_key, active_model_key, f"[Queue #{it['index']}] {it['prompt']}", res_txt, t_snap["timestamp"])
                                except Exception as q_err:
                                    it["elapsed_s"] = time.monotonic() - t0
                                    it["status"] = "FAILED"
                                    it["error_detail"] = str(q_err)
                                    it["summary"] = f"Task failed with error: {q_err}"
                                save_batch_state(qdata)

                            render_queue_tracker()
                            rep_path = write_batch_report(active_repo, qdata)
                            done_c = sum(1 for x in qdata["items"] if x["status"] == "DONE")
                            console.print(
                                Panel(
                                    f"[bold bright_green]✓ Overnight Batch Finished: {done_c}/{len(qdata['items'])} tasks completed[/bold bright_green]\n"
                                    f"[bold]Morning Report:[/bold] [bright_cyan]{rep_path}[/bright_cyan]\n"
                                    f"[dim]• Selective Restore: Each task saved its own snapshot in ~/.cora-vault/{proj}/snapshots/<timestamp>/snapshot.tar.gz[/dim]",
                                    title="[bold bright_cyan]Batch Execution Overview[/bold bright_cyan]",
                                    border_style="green",
                                )
                            )
                            continue

                        # 13. Read-Only Audit
                        if parsed_cmd == "audit":
                            out = await stream_response(bot, build_audit_prompt(active_repo, branch, profile["name"]), "AUDIT", active_repo, branch, model_info["display_name"], profile["name"], [], sub_names, exec_mode="READ-ONLY")
                            session.record_turn(branch, active_role_key, active_model_key, "audit", out, "read-only")
                            save_report(active_repo, branch, active_role_key, out, kind="audit")
                            continue

                        # 14. Read-Only Pre-Commit Review
                        if parsed_cmd == "review":
                            out = await stream_response(bot, build_review_prompt(active_repo, branch, profile["name"]), "REVIEW", active_repo, branch, model_info["display_name"], profile["name"], [], sub_names, exec_mode="READ-ONLY")
                            session.record_turn(branch, active_role_key, active_model_key, "review", out, "read-only")
                            save_report(active_repo, branch, active_role_key, out, kind="review")
                            continue

                        # 15. General Task Execution (with smart role-mismatch check)
                        suggested_role = detect_better_role(cmd, active_role_key, profiles)
                        if suggested_role and not custom_subs:
                            s_name = profiles[suggested_role]["name"]
                            if Confirm.ask(f"[bold yellow]💡 Role Tip:[/bold yellow] This task fits [bold]{s_name}[/bold] (`{suggested_role}`). Switch role now?", default=True):
                                active_role_key = suggested_role
                                save_project_prefs(active_repo, active_role_key, active_model_key)
                                pending_cmd = cmd
                                reload_agent = True
                                break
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
                        res = await stream_response(bot, full_prompt, tid, active_repo, branch, model_info["display_name"], profile["name"], [f"[dim]• Snapshot {snap['timestamp']} saved[/dim]"], sub_names, exec_mode=("PROSE DRAFT" if is_prose else "WRITE + VAULT"), user_task=cmd)
                        session.record_turn(branch, active_role_key, active_model_key, cmd, res, snap["timestamp"])
                        log_event(active_repo, "TASK_DONE", {"task_id": tid, "session_id": session.session_id, "prompt": cmd})

                        if profile.get("output_mode") != "prose":
                            await handle_git_workflow(active_repo, ask_first=True, bot=bot)
                        snaps_now = list_checkpoints(active_repo)
                        snap_tag = f"#{snaps_now[0]['timestamp'][-6:]} ({len(snaps_now)} saved)" if snaps_now else "armed"
                        done_hms = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                        console.rule(f"[dim][{done_hms}] Vault {snap_tag} • Session {session.session_id[-6:]} ({len(session.data['turns'])} turns) • Git {get_git_status_info(active_repo)['badge']}[/dim]")

                    except NavJump as jump:
                        pending_cmd = jump.target_cmd
                        continue
                    except NavBack:
                        console.print("[dim]↩ Returned to main prompt (no changes made).[/dim]")
                        break
                    except NavExit:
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

                if reload_agent:
                    break

def main():
    try:
        asyncio.run(run_cli())
    except KeyboardInterrupt:
        console.print("\n[dim]CORA-Agentic terminated cleanly.[/dim]")

if __name__ == "__main__":
    main()
