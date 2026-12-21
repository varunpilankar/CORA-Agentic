import datetime
import json
import os
import subprocess
import tarfile
from pathlib import Path

VAULT_ROOT = Path.home() / ".cora-vault"

class SessionManager:
    def __init__(self, repo_path: str, session_id: str | None = None):
        self.repo_path = os.path.abspath(os.path.expanduser(repo_path))
        self.repo_name = os.path.basename(self.repo_path)
        self.sessions_dir = VAULT_ROOT / self.repo_name / "sessions"
        self.sessions_dir.mkdir(parents=True, exist_ok=True)

        if session_id and (self.sessions_dir / f"{session_id}.json").exists():
            self.session_id = session_id
            self.data = json.loads((self.sessions_dir / f"{session_id}.json").read_text(encoding="utf-8"))
        else:
            self.session_id = datetime.datetime.now().strftime("ses-%Y%m%d-%H%M%S")
            self.data = {
                "session_id": self.session_id,
                "repo_path": self.repo_path,
                "created_at": datetime.datetime.now().isoformat(),
                "updated_at": datetime.datetime.now().isoformat(),
                "active_role": None,
                "active_model": None,
                "turns": [],
            }
            self._save()

    def _save(self):
        self.data["updated_at"] = datetime.datetime.now().isoformat()
        json_path = self.sessions_dir / f"{self.session_id}.json"
        md_path = self.sessions_dir / f"{self.session_id}.md"
        json_path.write_text(json.dumps(self.data, indent=2), encoding="utf-8")

        lines = [f"# CORA Session Transcript: {self.session_id} ({self.repo_name})\n"]
        for t in self.data["turns"]:
            lines.append(f"## [{t['time']}] Branch: `{t['branch']}` | Role: `{t['role']}` | Model: `{t['model']}`")
            lines.append(f"**User:** {t['prompt']}\n")
            lines.append(f"**CORA:**\n{t['response']}\n---\n")
        md_path.write_text("\n".join(lines), encoding="utf-8")

    def record_turn(self, branch: str, role: str, model: str, prompt: str, response: str, checkpoint_ts: str):
        self.data["active_role"] = role
        self.data["active_model"] = model
        self.data["turns"].append({
            "time": datetime.datetime.now().strftime("%H:%M:%S"),
            "branch": branch,
            "role": role,
            "model": model,
            "checkpoint": checkpoint_ts,
            "prompt": prompt,
            "response": response,
        })
        self._save()

    def build_resume_context(self, max_turns: int = 4, max_chars: int = 6000) -> str:
        turns = self.data.get("turns", [])[-max_turns:]
        if not turns:
            return ""
        lines = ["[PREVIOUS SESSION CONTEXT — CONDENSED]"]
        used = 0
        for t in turns:
            snippet = t["response"].replace("\n", " ").strip()[:500]
            entry = f"- [{t['time']} | {t['role']} @ {t['branch']}] User: {t['prompt'][:160]} -> Assistant: {snippet}"
            if used + len(entry) > max_chars:
                break
            lines.append(entry)
            used += len(entry)
        return "\n".join(lines) + "\n\n"

def list_sessions(repo_path: str) -> list[dict]:
    repo_name = os.path.basename(os.path.abspath(os.path.expanduser(repo_path)))
    sdir = VAULT_ROOT / repo_name / "sessions"
    if not sdir.exists():
        return []
    sessions = []
    for f in sorted(sdir.glob("ses-*.json"), reverse=True):
        try:
            sessions.append(json.loads(f.read_text(encoding="utf-8")))
        except Exception:
            pass
    return sessions

def create_checkpoint(repo_path: str, reason: str) -> dict:
    repo_path = os.path.abspath(os.path.expanduser(repo_path))
    repo_name = os.path.basename(repo_path)
    ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    snap_dir = VAULT_ROOT / repo_name / "snapshots" / ts
    snap_dir.mkdir(parents=True, exist_ok=True)

    git_ref = None
    branch = "non-git"
    if os.path.isdir(os.path.join(repo_path, ".git")):
        branch = subprocess.run(["git", "branch", "--show-current"], cwd=repo_path, capture_output=True, text=True).stdout.strip() or "detached"
        stash_out = subprocess.run(["git", "stash", "create", f"cora-{ts}"], cwd=repo_path, capture_output=True, text=True).stdout.strip()
        if stash_out:
            git_ref = stash_out
            subprocess.run(["git", "tag", f"cora-backup/{ts}", stash_out], cwd=repo_path, capture_output=True)
        else:
            git_ref = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo_path, capture_output=True, text=True).stdout.strip()

    archive_path = snap_dir / "snapshot.tar.gz"
    excludes = {"node_modules", ".git", ".venv", "__pycache__", ".wrangler"}
    with tarfile.open(archive_path, "w:gz") as tar:
        tar.add(repo_path, arcname=repo_name, filter=lambda ti: None if (set(Path(ti.name).parts) & excludes) else ti)

    meta = {"timestamp": ts, "repo_path": repo_path, "branch": branch, "git_ref": git_ref, "archive": str(archive_path), "reason": reason}
    (snap_dir / "manifest.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    log_event(repo_path, "CHECKPOINT_CREATED", meta)
    return meta

def log_event(repo_path: str, event_type: str, details: dict):
    repo_name = os.path.basename(os.path.abspath(os.path.expanduser(repo_path)))
    log_dir = VAULT_ROOT / repo_name / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / f"{datetime.date.today().isoformat()}.jsonl"
    with open(log_file, "a", encoding="utf-8") as f:
        f.write(json.dumps({"time": datetime.datetime.now().isoformat(), "event": event_type, "details": details}) + "\n")

def list_checkpoints(repo_path: str) -> list[dict]:
    repo_name = os.path.basename(os.path.abspath(os.path.expanduser(repo_path)))
    snaps_dir = VAULT_ROOT / repo_name / "snapshots"
    if not snaps_dir.exists():
        return []
    return [json.loads((d / "manifest.json").read_text(encoding="utf-8")) for d in sorted(snaps_dir.iterdir(), reverse=True) if (d / "manifest.json").exists()]

def rollback_checkpoint(repo_path: str, timestamp: str | None = None) -> tuple[bool, str]:
    checkpoints = list_checkpoints(repo_path)
    if not checkpoints:
        return False, "No checkpoints found for this project."
    target = next((c for c in checkpoints if c["timestamp"] == timestamp), checkpoints[0])
    archive = Path(target["archive"])
    if not archive.exists():
        return False, f"Backup archive missing: {archive}"
    create_checkpoint(repo_path, f"pre-rollback-safety-{target['timestamp']}")
    with tarfile.open(archive, "r:gz") as tar:
        tar.extractall(path=Path(repo_path).parent)
    log_event(repo_path, "ROLLBACK_EXECUTED", target)
    return True, f"Restored {repo_path} to {target['timestamp']} ({target['reason']})"

def save_project_prefs(repo_path: str, role_key: str, model_key: str):
    repo_name = os.path.basename(os.path.abspath(os.path.expanduser(repo_path)))
    pdir = VAULT_ROOT / repo_name
    pdir.mkdir(parents=True, exist_ok=True)
    (pdir / "project_prefs.json").write_text(
        json.dumps({"role": role_key, "model": model_key, "updated_at": datetime.datetime.now().isoformat()}, indent=2),
        encoding="utf-8",
    )

def load_project_prefs(repo_path: str) -> dict:
    repo_name = os.path.basename(os.path.abspath(os.path.expanduser(repo_path)))
    pfile = VAULT_ROOT / repo_name / "project_prefs.json"
    if pfile.exists():
        try:
            return json.loads(pfile.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}
