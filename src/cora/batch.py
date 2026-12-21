import datetime
import json
import os
import re
from pathlib import Path
from cora.vault import VAULT_ROOT

TASK_LINE_RE = re.compile(r"^(?:\d+[\.\)]\s*|[-*]\s*)?(?:\[([a-zA-Z0-9_-]+)\]\s*)?(.+)$")

def parse_queue_lines(raw_lines: list[str], default_role: str, valid_roles: set[str]) -> list[dict]:
    """Parses lines like '1. [wp_security] Harden headers' or '[cora_dev] Expand tests' into structured queue tasks."""
    tasks = []
    for raw in raw_lines:
        line = raw.strip()
        if not line:
            continue
        m = TASK_LINE_RE.match(line)
        if not m:
            continue
        pinned_role, prompt_txt = m.group(1), m.group(2).strip()
        if not prompt_txt:
            continue
        role_to_use = pinned_role if (pinned_role and pinned_role in valid_roles) else default_role
        tasks.append({"prompt": prompt_txt, "role": role_to_use})
    return tasks

def create_batch_queue(repo_path: str, tasks: list[dict]) -> dict:
    """Persists a structured batch task list under ~/.cora-vault/<project>/queues/."""
    proj = os.path.basename(os.path.abspath(os.path.expanduser(repo_path)))
    qdir = VAULT_ROOT / proj / "queues"
    qdir.mkdir(parents=True, exist_ok=True)
    qid = datetime.datetime.now().strftime("queue-%Y%m%d-%H%M%S")
    payload = {
        "queue_id": qid,
        "repo_path": os.path.abspath(os.path.expanduser(repo_path)),
        "created_at": datetime.datetime.now().isoformat(),
        "items": [
            {
                "index": idx,
                "prompt": t["prompt"],
                "role": t.get("role"),
                "status": "PENDING",
                "snapshot": "-",
                "error_detail": "",
                "elapsed_s": 0.0,
                "tokens": 0,
                "summary": "",
            }
            for idx, t in enumerate(tasks, 1)
        ],
    }
    qfile = qdir / f"{qid}.json"
    qfile.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    payload["_file"] = str(qfile)
    return payload

def save_batch_state(queue_data: dict):
    qfile = queue_data.get("_file")
    if qfile:
        clean = {k: v for k, v in queue_data.items() if k != "_file"}
        Path(qfile).write_text(json.dumps(clean, indent=2), encoding="utf-8")

def write_batch_report(repo_path: str, queue_data: dict) -> Path:
    """Writes a consolidated Morning Report with completion status, failure diagnostics, and selective snapshot restore guide."""
    proj = os.path.basename(os.path.abspath(os.path.expanduser(repo_path)))
    rdir = VAULT_ROOT / proj / "reports"
    rdir.mkdir(parents=True, exist_ok=True)
    rpath = rdir / f"{queue_data['queue_id']}-report.md"

    items = queue_data["items"]
    done_cnt = sum(1 for x in items if x["status"] == "DONE")
    inc_cnt = sum(1 for x in items if x["status"] != "DONE")
    tot_s = sum(x["elapsed_s"] for x in items)
    tot_tok = sum(x["tokens"] for x in items)

    lines = [
        f"# Overnight Batch Execution Report — {proj}",
        f"- **Queue ID:** `{queue_data['queue_id']}`",
        f"- **Workspace:** `{repo_path}`",
        f"- **Summary:** **{done_cnt}/{len(items)} Completed** | **{inc_cnt} Incomplete/Failed** | Total Time: `{tot_s:.1f}s` | Est. Tokens: `~{tot_tok}`",
        "",
        "## Overview & Selective Rollback Tracker",
        "| # | Status | Role | Pre-Task Snapshot | Time | Tokens | Task |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
    ]
    for it in items:
        short_p = it["prompt"].replace("\n", " ")[:60]
        lines.append(
            f"| {it['index']} | **{it['status']}** | `{it['role']}` | `{it['snapshot']}` | {it['elapsed_s']:.1f}s | ~{it['tokens']} | {short_p} |"
        )

    incomplete = [it for it in items if it["status"] != "DONE"]
    if incomplete:
        lines.extend([
            "",
            "## ⚠️ Incomplete / Failed Tasks & Selective Snapshot Restore",
            "> Each task created an isolated snapshot in `~/.cora-vault/" + proj + "/snapshots/<timestamp>/snapshot.tar.gz` before execution.",
            "> To inspect or restore a specific task's pre-run files without overwriting later tasks, extract only the target files from that snapshot tarball (or run `/undo` to revert to a checkpoint):",
        ])
        for it in incomplete:
            lines.extend([
                f"- **Task #{it['index']} (`{it['status']}`):** {it['prompt'][:80]}",
                f"  - **Reason:** {it['error_detail'] or 'Empty or interrupted output'}",
                f"  - **Pre-Task Snapshot:** `{it['snapshot']}` (`~/.cora-vault/{proj}/snapshots/{it['snapshot']}/snapshot.tar.gz`)",
            ])

    lines.extend(["", "## Detailed Task Outputs"])
    for it in items:
        lines.extend([
            f"### Task #{it['index']} — [{it['status']}] (`{it['role']}` • Snapshot `{it['snapshot']}` • {it['elapsed_s']:.1f}s)",
            f"**Prompt:** {it['prompt']}",
            "",
            it["summary"] or "_No output recorded._",
            "",
            "---",
        ])

    rpath.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return rpath
