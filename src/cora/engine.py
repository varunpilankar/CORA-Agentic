import glob
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path
import yaml
try:
    from google.antigravity import LiteRTAgentConfig, policy, types
    from google.antigravity.utils import interactive
except ImportError:
    LiteRTAgentConfig = policy = types = interactive = None

ROOT_DIR = Path(__file__).resolve().parents[2]
CONFIG_DIR = ROOT_DIR / "config"
PROFILES_DIR = CONFIG_DIR / "profiles"
VAULT_ARCHIVE = Path.home() / ".cora-vault" / "_archived_configs"

FORMAT_RULES = (
    "\n\n### Strict Output Rules:\n"
    "Always state the active Project, Git branch, Model, and Role Profile. Never dump raw logs.\n"
    "Format EVERY final response strictly as:\n"
    "1. A Markdown summary table:\n"
    "   | Subagent | Branch | Skills Applied | Status | Files Touched | Key Outcome |\n"
    "   | :--- | :--- | :--- | :--- | :--- | :--- |\n"
    "2. Concise bullet points under '### Details' (max 4 bullets)."
)

def get_hardware_specs() -> dict:
    ram_gb = 16
    system_os = platform.system()
    arch = platform.machine().lower()
    chip = f"{system_os} ({arch})"

    if system_os == "Darwin":
        try:
            mem_bytes = int(subprocess.check_output(["sysctl", "-n", "hw.memsize"]).strip())
            ram_gb = round(mem_bytes / (1024 ** 3))
            brand = subprocess.check_output(["sysctl", "-n", "machdep.cpu.brand_string"]).decode().strip()
            if brand:
                chip = brand
        except Exception:
            pass
    elif system_os == "Linux" and os.path.exists("/proc/meminfo"):
        try:
            with open("/proc/meminfo", encoding="utf-8") as f:
                for line in f:
                    if line.startswith("MemTotal:"):
                        ram_gb = round(int(line.split()[1]) / (1024 ** 2))
                        break
        except Exception:
            pass

    has_gpu = (system_os == "Darwin" and "arm" in arch) or bool(shutil.which("nvidia-smi"))
    backend = "gpu" if has_gpu else "cpu"

    if ram_gb >= 64:
        tier = "All models up to 70B Q4/Q8 (64GB+ Unified Memory)"
        max_turns = 6
    elif ram_gb >= 32:
        tier = "24B–35B MoE/Dense 4-bit models (~16–19GB) + fast 4B–12B models"
        max_turns = 4
    elif ram_gb >= 16:
        tier = "7B–12B 4-bit models (~5–8GB footprint)"
        max_turns = 3
    else:
        tier = "2B–4B 4-bit lightweight models (~2–4.5GB footprint)"
        max_turns = 2

    return {
        "chip": chip,
        "ram_gb": ram_gb,
        "backend": backend,
        "max_context_turns": max_turns,
        "recommended_tier": tier,
    }

def pick_best_default_model(models: dict[str, dict], hw: dict) -> str:
    available = [m for m in models.values() if m["available"]]
    if not available:
        return next(iter(models))
    fitting = [m for m in available if m.get("min_ram_gb", 8) <= hw["ram_gb"]]
    pool = fitting if fitting else available
    pool.sort(key=lambda m: m.get("size_gb", 0), reverse=True)
    return pool[0]["key"]

def load_all_profiles() -> dict[str, dict]:
    profiles = {}
    for file_path in sorted(PROFILES_DIR.glob("*.y*ml")):
        data = yaml.safe_load(file_path.read_text(encoding="utf-8"))
        if data and "key" in data:
            profiles[data["key"]] = {**data, "_file": str(file_path)}
    return profiles

def save_new_profile(key: str, name: str, default_repo: str, plugins: list[str], skills: list[str], subagents: list[dict], output_mode: str = "table") -> Path:
    existing = list(PROFILES_DIR.glob("*.yaml"))
    prefix = f"{len(existing) + 1:02d}"
    out_path = PROFILES_DIR / f"{prefix}_{key}.yaml"
    payload = {
        "key": key,
        "name": name,
        "default_repo": default_repo,
        "output_mode": output_mode,
        "plugins": plugins,
        "workspace_skills": skills,
        "subagents": subagents,
    }
    out_path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    return out_path

def discover_models() -> dict[str, dict]:
    hw = get_hardware_specs()
    ram_gb = hw["ram_gb"]
    models_file = CONFIG_DIR / "models.yaml"
    cfg = yaml.safe_load(models_file.read_text(encoding="utf-8"))
    registered = cfg.get("models", {})
    search_paths = [os.path.expanduser(p) for p in cfg.get("search_paths", ["~/.litert-lm"])]

    found_files = []
    for sp in search_paths:
        found_files.extend(glob.glob(os.path.join(sp, "**", "*.litertlm"), recursive=True))
    found_files = sorted(set(found_files))

    resolved = {}
    matched_paths = set()

    for key, meta in registered.items():
        min_ram = meta.get("min_ram_gb", 8)
        supported = ram_gb >= min_ram
        pattern = meta.get("match_pattern", "").lower()
        matched_file = None
        for fpath in found_files:
            fname = os.path.basename(fpath).lower()
            parent = os.path.basename(os.path.dirname(fpath)).lower()
            tokens = [t for t in pattern.replace(".litertlm", "").split("*") if t]
            if all(t in fname or t in parent for t in tokens):
                matched_file = fpath
                matched_paths.add(fpath)
                break

        if matched_file:
            size_gb = round(os.path.getsize(matched_file) / (1024 ** 3), 1)
            resolved[key] = {**meta, "key": key, "path": matched_file, "size_gb": size_gb, "available": True, "supported": supported}
        else:
            resolved[key] = {**meta, "key": key, "path": None, "size_gb": meta.get("est_size_gb", 0), "available": False, "supported": supported}

    for fpath in found_files:
        if fpath not in matched_paths:
            parent_name = os.path.basename(os.path.dirname(fpath))
            auto_key = parent_name.lower().replace(" ", "-")
            size_gb = round(os.path.getsize(fpath) / (1024 ** 3), 1)
            resolved[auto_key] = {
                "key": auto_key,
                "display_name": f"{parent_name} (Local Custom)",
                "path": fpath,
                "size_gb": size_gb,
                "min_ram_gb": 8,
                "notes": "Auto-discovered from ~/.litert-lm",
                "available": True,
                "supported": True,
            }
    return resolved

def ensure_download_dependencies() -> str:
    hf_bin = shutil.which("hf") or shutil.which("huggingface-cli")
    if hf_bin:
        return hf_bin
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "huggingface_hub[cli]"], check=True)
    venv_bin = Path(sys.executable).parent
    for candidate in ("hf", "huggingface-cli"):
        if (venv_bin / candidate).exists():
            return str(venv_bin / candidate)
    return shutil.which("hf") or shutil.which("huggingface-cli") or ""

def register_model_in_yaml(key: str, display_name: str, slug: str, hf_repo: str = "", min_ram_gb: int = 16, est_size_gb: float = 10.0):
    models_file = CONFIG_DIR / "models.yaml"
    cfg = yaml.safe_load(models_file.read_text(encoding="utf-8"))
    cfg.setdefault("models", {})[key] = {
        "display_name": display_name,
        "hf_repo": hf_repo,
        "match_pattern": f"*{slug}*.litertlm",
        "min_ram_gb": min_ram_gb,
        "est_size_gb": est_size_gb,
        "notes": "Installed via CORA Model Manager.",
    }
    models_file.write_text(yaml.safe_dump(cfg, sort_keys=False), encoding="utf-8")

def install_trusted_or_custom_model(model_key: str, repo_or_url: str, display_name: str | None = None) -> tuple[bool, str]:
    slug = model_key.lower().replace(" ", "-")
    target_dir = Path.home() / ".litert-lm" / "models" / slug
    target_dir.mkdir(parents=True, exist_ok=True)
    try:
        if repo_or_url.startswith("http"):
            dest = target_dir / "model.litertlm"
            subprocess.run(["curl", "-fL", "--progress-bar", repo_or_url, "-o", str(dest)], check=True)
        else:
            hf_bin = ensure_download_dependencies()
            if not hf_bin:
                return False, "Could not locate or install huggingface_hub CLI."
            subprocess.run([hf_bin, "download", repo_or_url, "--include", "*.litertlm", "--local-dir", str(target_dir)], check=True)

        litert_files = list(target_dir.rglob("*.litertlm"))
        if not litert_files:
            return False, f"No .litertlm file found in {target_dir} after download."

        size_gb = round(litert_files[0].stat().st_size / (1024 ** 3), 1)
        models = discover_models()
        if model_key not in models:
            register_model_in_yaml(slug, display_name or f"{slug} (LiteRT)", slug, "" if repo_or_url.startswith("http") else repo_or_url, est_size_gb=size_gb)
        return True, f"Installed {litert_files[0].name} ({size_gb} GB) into {target_dir}"
    except Exception as e:
        return False, f"Model installation failed: {e}"

def auto_cleanup_configs(dry_run: bool = False) -> list[str]:
    actions = []
    VAULT_ARCHIVE.mkdir(parents=True, exist_ok=True)
    models_file = CONFIG_DIR / "models.yaml"
    mcfg = yaml.safe_load(models_file.read_text(encoding="utf-8"))
    registered = mcfg.get("models", {})
    discovered = discover_models()
    core_keys = {"gemma-4-26b", "gemma-4-31b", "qwen-4-35b", "gemma-4-12b", "gemma-4-e4b", "qwen-3.5-9b"}
    cleaned_models = {k: v for k, v in registered.items() if k in core_keys or discovered.get(k, {}).get("available")}
    if len(cleaned_models) != len(registered):
        actions.append(f"Removed {len(registered) - len(cleaned_models)} missing custom model config(s)")
        if not dry_run:
            shutil.copy2(models_file, VAULT_ARCHIVE / "models.yaml.bak")
            mcfg["models"] = cleaned_models
            models_file.write_text(yaml.safe_dump(mcfg, sort_keys=False), encoding="utf-8")

    fallback_repos = [os.path.dirname(p) for p in sorted(glob.glob(os.path.expanduser("~/*/.git")))]
    default_fallback = fallback_repos[0] if fallback_repos else "~"
    for pfile in sorted(PROFILES_DIR.glob("*.y*ml")):
        pdata = yaml.safe_load(pfile.read_text(encoding="utf-8"))
        if not pdata or not pdata.get("subagents"):
            actions.append(f"Archived empty profile: {pfile.name}")
            if not dry_run:
                shutil.move(str(pfile), str(VAULT_ARCHIVE / pfile.name))
            continue
        modified = False
        repo = os.path.expanduser(pdata.get("default_repo", ""))
        if repo and not os.path.exists(repo):
            pdata["default_repo"] = default_fallback
            actions.append(f"{pfile.name}: Updated missing repo -> '{default_fallback}'")
            modified = True
        for field in ("plugins", "workspace_skills"):
            orig = pdata.get(field, [])
            deduped = list(dict.fromkeys([x.strip() for x in orig if x and str(x).strip()]))
            if deduped != orig:
                pdata[field] = deduped
                actions.append(f"{pfile.name}: Cleaned {field}")
                modified = True
        if modified and not dry_run:
            shutil.copy2(pfile, VAULT_ARCHIVE / f"{pfile.name}.bak")
            pfile.write_text(yaml.safe_dump(pdata, sort_keys=False), encoding="utf-8")

    litert_dir = Path.home() / ".litert-lm"
    if litert_dir.exists():
        for cache_file in litert_dir.rglob("*_cache*"):
            base_model = str(cache_file).split(".litertlm")[0] + ".litertlm"
            if not os.path.exists(base_model):
                actions.append(f"Removed orphaned LiteRT cache: {cache_file.name}")
                if not dry_run:
                    cache_file.unlink(missing_ok=True)
    return actions

def is_catastrophic(args: dict) -> bool:
    cmd = str(args.get("command", "")).lower()
    return any(p in cmd for p in ["rm -rf /", "rm -rf ~", "mkfs", "dd if=", ":(){ :|:& };:"])

def needs_approval(args: dict) -> bool:
    cmd = str(args.get("command", "")).lower()
    return any(p in cmd for p in ["git push --force", "git push -f", "wrangler deploy", "rm -rf"])

def build_cora_config(model_info: dict, repo_path: str, profile: dict, guardrail_handler, custom_subs=None) -> LiteRTAgentConfig:
    hw = get_hardware_specs()
    size_gb = model_info.get("size_gb", 16.0)
    # Auto-tune speculative decoding: enable only when model fits with >=16GB RAM headroom
    auto_spec = False  # Disabled on Metal GPU to prevent MTP draft command buffer errors

    prose_rules = (
        "\n\n### Strict Output Rules (Communication Mode):\n"
        "1. Deliver the **Polished, Ready-to-Send Draft** first inside a clean blockquote or fenced text block so the user can copy-paste it immediately.\n"
        "2. If helpful, provide one brief alternative (e.g., 'Shorter / More Direct' or 'Warmer / Relationship-First').\n"
        "3. End with '### Key Improvements Made' (max 3 concise bullets). Never output engineering tables."
    )
    rules_suffix = prose_rules if profile.get("output_mode") == "prose" else FORMAT_RULES

    subs = custom_subs or [
        types.SubagentConfig(
            name=s["name"],
            description=s["description"],
            system_instructions=s["instructions"] + rules_suffix,
        )
        for s in profile.get("subagents", [])
    ]
    policies = [
        policy.allow_all(),
        *policy.workspace_only([repo_path, os.path.expanduser("~/.cora-vault")]),
        policy.deny(types.BuiltinTools.RUN_COMMAND.value, when=is_catastrophic, reason="Blocked system-level destructive command.", name="block-catastrophic"),
        policy.ask_user(types.BuiltinTools.RUN_COMMAND.value, when=needs_approval, handler=guardrail_handler, name="approve-deploy-force"),
    ]
    return LiteRTAgentConfig(
        model_path=model_info["path"],
        backend=hw["backend"],
        enable_speculative_decoding=auto_spec,
        subagents=subs,
        workspaces=[repo_path],
        policies=policies,
        hooks=[interactive.AskQuestionHook()],
    ).lightweight()

ROLE_HINTS = {
    "founder_comms": ["email", "draft", "client", "vendor", "banker", "proposal", "follow-up", "follow up", "reply", "message", "letter"],
    "wp_security": ["wordpress", "wp-", "xmlrpc", "waf", "malware", "hack", "php", "nginx", "hardening"],
    "tech_content": ["blog", "substack", "linkedin", "reddit", "article", "tutorial", "devrel", "carousel"],
    "startup_strategy": ["pricing", "moat", "unit economics", "ltv", "cac", "sop", "business model", "canvas"],
    "growth_marketing": ["campaign", "funnel", "icp", "launch", "gtm", "conversion", "seo", "trend"],
    "cf_web": ["cloudflare", "wrangler", "worker", "d1", "turnstile", "html", "css", "frontend"],
}

def detect_better_role(prompt: str, current_role: str, profiles: dict) -> str | None:
    """Returns a suggested role key if prompt strongly matches another profile, else None."""
    low = prompt.lower()
    if len(low) < 12:
        return None
    best_role, best_hits = None, 0
    for rkey, kws in ROLE_HINTS.items():
        if rkey not in profiles:
            continue
        hits = sum(1 for kw in kws if kw in low)
        if hits > best_hits:
            best_role, best_hits = rkey, hits
    if best_role and best_role != current_role and best_hits >= 2:
        return best_role
    return None
