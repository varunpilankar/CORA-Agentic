import datetime
import json
import os
import subprocess
import tarfile
from pathlib import Path

VAULT_ROOT = Path.home() / ".cora-vault"

def create_checkpoint(repo_path: str, reason: str) -> dict:
    repo_path = os.path.abspath(os.path.expanduser(repo_path))
    repo_name = os.path.basename(repo_path)
    ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    snap_dir = VAULT_ROOT / repo_name / "snapshots" / ts
    snap_dir.mkdir(parents=True, exist_ok=True)

    git_ref = None
    branch = "non-git"
    if os.path.isdir(os.path.join(repo_path, ".git")):
        branch = subprocess.run(
            ["git", "branch", "--show-current"], cwd=repo_path, capture_output=True, text=True
        ).stdout.strip() or "detached"
        stash_out = subprocess.run(
            ["git", "stash", "create", f"cora-{ts}"], cwd=repo_path, capture_output=True, text=True
        ).stdout.strip()
        if stash_out:
            git_ref = stash_out
            subprocess.run(["git", "tag", f"cora-backup/{ts}", stash_out], cwd=repo_path, capture_output=True)
        else:
            git_ref = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo_path, capture_output=True, text=True).stdout.strip()

    archive_path = snap_dir / "snapshot.tar.gz"
    excludes = {"node_modules", ".git", ".venv", "__pycache__", ".wrangler"}

    def _filter(tarinfo):
        return None if (set(Path(tarinfo.name).parts) & excludes) else tarinfo

    with tarfile.open(archive_path, "w:gz") as tar:
        tar.add(repo_path, arcname=repo_name, filter=_filter)

    meta = {
        "timestamp": ts,
        "repo_path": repo_path,
        "branch": branch,
        "git_ref": git_ref,
        "archive": str(archive_path),
        "reason": reason,
    }
    (snap_dir / "manifest.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    log_event(repo_path, "CHECKPOINT_CREATED", meta)
    return meta

def log_event(repo_path: str, event_type: str, details: dict):
    repo_name = os.path.basename(os.path.abspath(os.path.expanduser(repo_path)))
    log_dir = VAULT_ROOT / repo_name / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / f"{datetime.date.today().isoformat()}.jsonl"
    entry = {"time": datetime.datetime.now().isoformat(), "event": event_type, "details": details}
    with open(log_file, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")

def list_checkpoints(repo_path: str) -> list[dict]:
    repo_name = os.path.basename(os.path.abspath(os.path.expanduser(repo_path)))
    snaps_dir = VAULT_ROOT / repo_name / "snapshots"
    if not snaps_dir.exists():
        return []
    return [
        json.loads((d / "manifest.json").read_text(encoding="utf-8"))
        for d in sorted(snaps_dir.iterdir(), reverse=True)
        if (d / "manifest.json").exists()
    ]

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
