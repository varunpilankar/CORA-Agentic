import glob
import os
from pathlib import Path
import yaml
from google.antigravity import LiteRTAgentConfig, policy, types
from google.antigravity.utils import interactive

ROOT_DIR = Path(__file__).resolve().parents[2]
CONFIG_DIR = ROOT_DIR / "config"
PROFILES_DIR = CONFIG_DIR / "profiles"

FORMAT_RULES = (
    "\n\n### Strict Output Rules:\n"
    "Always state the active Project, Git branch, Model, and Role Profile. Never dump raw logs.\n"
    "Format EVERY final response strictly as:\n"
    "1. A Markdown summary table:\n"
    "   | Subagent | Branch | Skills Applied | Status | Files Touched | Key Outcome |\n"
    "   | :--- | :--- | :--- | :--- | :--- | :--- |\n"
    "2. Concise bullet points under '### Details' (max 4 bullets)."
)

def load_all_profiles() -> dict[str, dict]:
    profiles = {}
    for file_path in sorted(PROFILES_DIR.glob("*.y*ml")):
        data = yaml.safe_load(file_path.read_text(encoding="utf-8"))
        if data and "key" in data:
            profiles[data["key"]] = data
    return profiles

def save_new_profile(key: str, name: str, default_repo: str, plugins: list[str], skills: list[str], subagents: list[dict]) -> Path:
    existing = list(PROFILES_DIR.glob("*.yaml"))
    prefix = f"{len(existing) + 1:02d}"
    out_path = PROFILES_DIR / f"{prefix}_{key}.yaml"
    payload = {
        "key": key,
        "name": name,
        "default_repo": default_repo,
        "plugins": plugins,
        "workspace_skills": skills,
        "subagents": subagents,
    }
    out_path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    return out_path

def discover_models() -> dict[str, dict]:
    cfg = yaml.safe_load((CONFIG_DIR / "models.yaml").read_text(encoding="utf-8"))
    registered = cfg.get("models", {})
    search_paths = [os.path.expanduser(p) for p in cfg.get("search_paths", ["~/.litert-lm"])]

    found_files = []
    for sp in search_paths:
        found_files.extend(glob.glob(os.path.join(sp, "**", "*.litertlm"), recursive=True))
    found_files = sorted(set(found_files))

    resolved = {}
    matched_paths = set()

    for key, meta in registered.items():
        pattern = meta.get("match_pattern", "").lower()
        for fpath in found_files:
            fname = os.path.basename(fpath).lower()
            tokens = [t for t in pattern.replace(".litertlm", "").split("*") if t]
            if all(t in fname for t in tokens):
                resolved[key] = {**meta, "key": key, "path": fpath, "available": True}
                matched_paths.add(fpath)
                break
        if key not in resolved:
            resolved[key] = {**meta, "key": key, "path": None, "available": False}

    for fpath in found_files:
        if fpath not in matched_paths:
            parent_name = os.path.basename(os.path.dirname(fpath))
            auto_key = parent_name.lower().replace(" ", "-")
            resolved[auto_key] = {
                "key": auto_key,
                "display_name": f"{parent_name} (Auto-Detected)",
                "path": fpath,
                "backend": "gpu",
                "enable_speculative_decoding": False,
                "available": True,
                "notes": "Auto-discovered from ~/.litert-lm",
            }
    return resolved

def is_catastrophic(args: dict) -> bool:
    cmd = str(args.get("command", "")).lower()
    return any(p in cmd for p in ["rm -rf /", "rm -rf ~", "mkfs", "dd if=", ":(){ :|:& };:"])

def needs_approval(args: dict) -> bool:
    cmd = str(args.get("command", "")).lower()
    return any(p in cmd for p in ["git push --force", "git push -f", "wrangler deploy", "rm -rf"])

def build_cora_config(
    model_info: dict,
    repo_path: str,
    profile: dict,
    guardrail_handler,
    custom_subs: list[types.SubagentConfig] | None = None,
) -> LiteRTAgentConfig:
    subs = custom_subs or [
        types.SubagentConfig(
            name=s["name"],
            description=s["description"],
            system_instructions=s["instructions"] + FORMAT_RULES,
        )
        for s in profile.get("subagents", [])
    ]

    policies = [
        policy.allow_all(),
        *policy.workspace_only([repo_path, os.path.expanduser("~/.cora-vault")]),
        policy.deny(
            types.BuiltinTools.RUN_COMMAND.value,
            when=is_catastrophic,
            reason="Blocked system-level destructive command.",
            name="block-catastrophic",
        ),
        policy.ask_user(
            types.BuiltinTools.RUN_COMMAND.value,
            when=needs_approval,
            handler=guardrail_handler,
            name="approve-deploy-force",
        ),
    ]

    return LiteRTAgentConfig(
        model_path=model_info["path"],
        backend=model_info.get("backend", "gpu"),
        enable_speculative_decoding=model_info.get("enable_speculative_decoding", False),
        subagents=subs,
        workspaces=[repo_path],
        policies=policies,
        hooks=[interactive.AskQuestionHook()],
    ).lightweight()
