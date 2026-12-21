# CORA-Agentic Architecture

## 1. Unified Memory Management (Apple Silicon)
Running 26B-27B parameter models locally requires ~16 GB of unified memory. Rather than spawning multiple concurrent model instances, CORA runs a single `Agent` session at a time and cleanly tears down and re-initializes `LiteRTAgentConfig` whenever `/model`, `/role`, or `/project` changes. macOS keeps the `.litertlm` weights warm in the OS page cache, making role and project switches fast.

## 2. Dual-Layer Safety Vault (`src/cora/vault.py`)
Before any prompt executes:
1. **Git Object Snapshot**: Runs `git stash create` and tags the commit object under `refs/tags/cora-backup/<timestamp>` without modifying your working tree or index.
2. **Tarball Snapshot**: Archives tracked and untracked files (excluding `node_modules`, `.venv`, `.git`) into `~/.cora-vault/<project>/snapshots/<timestamp>/snapshot.tar.gz`.
3. **Structured Audit Trail**: Appends every tool call and task outcome to `~/.cora-vault/<project>/logs/YYYY-MM-DD.jsonl`.
