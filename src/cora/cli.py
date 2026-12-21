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

from cora.auditor import build_audit_prompt, get_git_badge, save_report
from cora.engine import build_cora_config, discover_models, load_all_profiles, save_new_profile
from cora.vault import create_checkpoint, list_checkpoints, log_event, rollback_checkpoint

console = Console()
active_live: Live | None = None

def discover_local_repos() -> list[str]:
    return [os.path.dirname(p) for p in sorted(glob.glob(os.path.expanduser("~/*/.git")))]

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
    models = discover_models()
    available_models = {k: v for k, v in models.items() if v["available"]}
    if not available_models:
        console.print("[bold red]No .litertlm models found in ~/.litert-lm/. Download a model first.[/bold red]")
        return

    active_model_key = "gemma-4-26b" if "gemma-4-26b" in available_models else next(iter(available_models))
    profiles = load_all_profiles()
    active_role_key = next(iter(profiles))
    active_repo = os.path.expanduser(profiles[active_role_key].get("default_repo", "~/niaasystems"))
    if not os.path.exists(active_repo):
        repos = discover_local_repos()
        active_repo = repos[0] if repos else os.getcwd()

    custom_subs = None
    task_counter = 0

    while True:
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
        _, badge, _ = get_git_badge(active_repo)
        sub_names = [s.name for s in custom_subs] if custom_subs else [s["name"] for s in profile.get("subagents", [])]

        console.print(
            Panel(
                f"[bold green]Project:[/bold green] {active_repo}  |  [bold green]Branch:[/bold green] {badge}\n"
                f"[bold cyan]Model:[/bold cyan] {model_info['display_name']} ([dim]{active_model_key}[/dim])\n"
                f"[bold magenta]Role:[/bold magenta] {profile['name']} ([cyan]{active_role_key}[/cyan])  |  [bold yellow]Sub-Agents:[/bold yellow] {', '.join(sub_names)}\n"
                f"[bold white]Commands:[/bold white] [cyan]/model[/cyan] • [cyan]/role[/cyan] • [cyan]/new-profile[/cyan] • [cyan]/project[/cyan] • [cyan]/branch[/cyan] • [cyan]/undo[/cyan] • [magenta]audit[/magenta] • [dim]exit[/dim]",
                title="[bold cyan]CORA-Agentic — Local Multi-Agent Startup Orchestrator[/bold cyan]",
                border_style="bright_blue",
            )
        )

        async with Agent(cfg) as bot:
            while True:
                branch, badge, dirty = get_git_badge(active_repo)
                proj = os.path.basename(active_repo)
                cmd = Prompt.ask(f"\n[bold cyan]{proj}[/bold cyan] [{badge}] ([magenta]{active_role_key}[/magenta] | [blue]{active_model_key}[/blue])").strip()

                if not cmd:
                    continue
                if cmd.lower() in ("exit", "quit"):
                    return
                if cmd.lower() == "/reload":
                    break

                if cmd.lower().startswith("/model"):
                    models = discover_models()
                    t = Table(title="Available Local LiteRT Models", box=box.ROUNDED)
                    t.add_column("Key", style="cyan")
                    t.add_column("Name", style="bold white")
                    t.add_column("Status", style="green")
                    t.add_column("Notes", style="dim")
                    for k, m in models.items():
                        status = "Ready" if m["available"] else "Not Downloaded"
                        t.add_row(k, m["display_name"], status, m.get("notes", ""))
                    console.print(t)
                    sel = Prompt.ask("Select model key", default=active_model_key).strip()
                    if sel in models and models[sel]["available"]:
                        active_model_key = sel
                        break
                    console.print("[yellow]Model unavailable or invalid key.[/yellow]")
                    continue

                if cmd.lower().startswith("/new-profile"):
                    pkey = Prompt.ask("Profile key (e.g., fundraising)").strip().lower().replace(" ", "_")
                    pname = Prompt.ask("Display Name (e.g., Fundraising & Investor Ops)").strip()
                    prepo = Prompt.ask("Default Repo Path", default=active_repo).strip()
                    pplug = [x.strip() for x in Prompt.ask("Plugins (comma-separated)", default="financial-modeler, pitch-deck").split(",") if x.strip()]
                    pskill = [x.strip() for x in Prompt.ask("Workspace Skills (comma-separated)", default="investor-memo").split(",") if x.strip()]
                    count = int(Prompt.ask("How many sub-agents?", default="2"))
                    subs_list = []
                    for i in range(count):
                        sn = Prompt.ask(f"Sub-agent #{i+1} name").strip()
                        sd = Prompt.ask(f"Sub-agent #{i+1} short description").strip()
                        si = Prompt.ask(f"Sub-agent #{i+1} instructions").strip()
                        subs_list.append({"name": sn, "description": sd, "instructions": si})
                    saved = save_new_profile(pkey, pname, prepo, pplug, pskill, subs_list)
                    console.print(f"[bold green]✓ Saved new profile to {saved}[/bold green]")
                    active_role_key = pkey
                    custom_subs = None
                    break

                if cmd.lower().startswith("/role"):
                    profiles = load_all_profiles()
                    t = Table(title="Startup Role Profiles (config/profiles/*.yaml)", box=box.ROUNDED)
                    t.add_column("Key", style="cyan")
                    t.add_column("Role", style="bold white")
                    t.add_column("Sub-Agents", style="yellow")
                    for k, p in profiles.items():
                        t.add_row(k, p["name"], ", ".join(s["name"] for s in p.get("subagents", [])))
                    t.add_row("custom", "Temporary Custom Team", "Define N sub-agents for this session")
                    console.print(t)
                    sel = Prompt.ask("Select role key", default=active_role_key).strip()
                    if sel == "custom":
                        n = int(Prompt.ask("Number of sub-agents", default="2"))
                        custom_subs = []
                        for i in range(n):
                            sn = Prompt.ask(f"Sub-agent #{i+1} name")
                            sd = Prompt.ask(f"Sub-agent #{i+1} instructions & skills")
                            custom_subs.append(types.SubagentConfig(name=sn, description=sd, system_instructions=sd))
                        break
                    elif sel in profiles:
                        active_role_key = sel
                        custom_subs = None
                        break
                    continue

                if cmd.lower().startswith("/project"):
                    repos = discover_local_repos()
                    for idx, r in enumerate(repos, 1):
                        b, _, d = get_git_badge(r)
                        console.print(f"  [cyan]{idx}.[/cyan] {r} ({b}{' *' if d else ''})")
                    sel = Prompt.ask("Project number or path").strip()
                    active_repo = repos[int(sel) - 1] if (sel.isdigit() and 1 <= int(sel) <= len(repos)) else os.path.abspath(os.path.expanduser(sel))
                    break

                if cmd.lower().startswith("/branch"):
                    out = subprocess.run(["git", "branch", "-a"], cwd=active_repo, capture_output=True, text=True).stdout
                    console.print(Panel(out or "No branches", title=f"Git Branches ({proj})"))
                    b = Prompt.ask("Checkout branch (use 'new:<name>' to create)").strip()
                    if b.startswith("new:"):
                        subprocess.run(["git", "checkout", "-b", b.split(":", 1)[1].strip()], cwd=active_repo)
                    elif b:
                        subprocess.run(["git", "checkout", b], cwd=active_repo)
                    continue

                if cmd.lower().startswith("/undo"):
                    snaps = list_checkpoints(active_repo)
                    if not snaps:
                        console.print("[yellow]No checkpoints found.[/yellow]")
                        continue
                    for s in snaps[:6]:
                        console.print(f"  [cyan]{s['timestamp']}[/cyan] | branch: [green]{s['branch']}[/green] | {s['reason']}")
                    ts = Prompt.ask("Timestamp to restore", default=snaps[0]["timestamp"])
                    ok, msg = rollback_checkpoint(active_repo, ts)
                    console.print(f"[bold green]✓ {msg}[/bold green]" if ok else f"[bold red]✗ {msg}[/bold red]")
                    continue

                if cmd.lower() == "audit":
                    out = await stream_response(bot, build_audit_prompt(active_repo, branch, profile["name"]), "AUDIT", active_repo, branch, model_info["display_name"], profile["name"], [])
                    save_report(active_repo, branch, active_role_key, out)
                    continue

                snap = create_checkpoint(active_repo, f"Task: {cmd[:60]}")
                console.print(f"[dim]💾 Snapshot {snap['timestamp']} created (/undo to revert)[/dim]")
                task_counter += 1
                tid = f"T-{task_counter:02d}"
                skills = ", ".join(profile.get("plugins", []) + profile.get("workspace_skills", []))
                full_prompt = (
                    f"[WORKSPACE CONTEXT]\nProject: {active_repo} | Branch: {branch} ({'dirty' if dirty else 'clean'})\n"
                    f"Role: {profile['name']} | Skills/Plugins: {skills}\n\nTask:\n{cmd}"
                )
                res = await stream_response(bot, full_prompt, tid, active_repo, branch, model_info["display_name"], profile["name"], [f"[dim]• Snapshot {snap['timestamp']} saved[/dim]"])
                log_event(active_repo, "TASK_DONE", {"task_id": tid, "prompt": cmd, "summary": res[:400]})

def main():
    asyncio.run(run_cli())

if __name__ == "__main__":
    main()
