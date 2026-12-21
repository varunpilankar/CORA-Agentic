# CORA-Agentic Architecture

## 1. Adaptive Hardware Auto-Tuning (src/cora/engine.py)
At startup, get_hardware_specs() inspects system architecture and memory (sysctl on macOS, /proc/meminfo on Linux) to configure runtime parameters automatically:
- Backend Selection: Uses Metal/CUDA "gpu" when available and falls back to "cpu" on headless x86 machines.
- Safe Default Model Selection: Picks the highest-capability local .litertlm model that fits within detected system RAM (min_ram_gb <= ram_gb).
- Dynamic Speculative Decoding & Context Scaling: Enables enable_speculative_decoding only when >=16 GB of RAM headroom remains above the active model's weight footprint, and scales session resume turns (2 to 6 turns) to match memory capacity.

## 2. Session Rebinding vs. Zero-Reload Commands
- Zero-Reload Commands (/branch, /git, /session, /undo, audit, review): Execute directly inside the active Agent(cfg) loop with zero model reload latency.
- Rebind Commands (/project, /role, /model, /reload): Cleanly exit async with Agent(cfg) to release the prior sub-agent graph and workspace sandbox before initializing the new LiteRTAgentConfig. When keeping the same model across role/project switches, macOS keeps the .litertlm weights warm in unified memory/OS page cache for ~1-2s switching.

## 3. Dual-Layer Safety Vault (~/.cora-vault/)
Before any task prompt executes:
1. Git Object Snapshot: Executes git stash create and tags the commit under refs/tags/cora-backup/<timestamp> without altering your working tree or staging area.
2. Workspace Tarball: Compresses tracked and untracked files (excluding node_modules, .git, .venv, __pycache__, .wrangler) into ~/.cora-vault/<project>/snapshots/<timestamp>/snapshot.tar.gz.
3. Session & Audit Persistence: Stores per-project session transcripts (sessions/*.md and *.json), read-only reports (reports/*.md), and operation logs (logs/YYYY-MM-DD.jsonl).

## 4. Live Telemetry & Execution Modes (`src/cora/cli.py`)
During active tasks, CORA renders a real-time split-pane telemetry bar showing:
- **Execution Mode:** `READ-ONLY` (`audit`, `review`), `WRITE + VAULT` (engineering/file tasks with pre-task snapshots), or `PROSE DRAFT` (`founder_comms`).
- **Real-Time Inference Metrics:** Live input/output estimated token counters (`~in / ~out`), streaming throughput (`tok/s`), active sub-agent highlight pills, tool call timestamps, and uncommitted Git file counts (`main * (N changed)`).
- **Unified Completion Summary:** Collapses temporary trace panes upon completion into a full-width Markdown output card with a single metadata footer detailing total tokens, throughput, tool invocations, mode, and `HH:MM:SS` start/completion timestamps.
