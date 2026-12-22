# CORA-Agentic Architecture

CORA (Central Orchestration & Role Architecture) is built on a modular, local-first architecture designed for high-performance agentic orchestration on consumer-grade hardware (specifically Apple Silicon and Linux/NVIDIA).

## 🏗 Core Components

### 1. Orchestration Engine (`src/cora/engine.py`)
The heart of CORA, responsible for the lifecycle of sub-agents and the execution of task loops.
*   **Hardware-Aware Runtime:** Dynamically configures inference parameters based on system telemetry.
*   **Role-Based Sub-Agent Graph:** Instantiates specialized agent configurations (YAML-driven) and manages their task context.
*   **Async Execution Loop:** Manages the interaction between the user, the LLM, and the tool-calling layer.

### 2. Command Line Interface (`src/cora/cli.py`)
A high-performance, terminal-based user interface built with `rich` and `prompt_toolkit`.
*   **Command Router:** A custom, robust parser that handles slash-commands, multi-line input (`/draft`), and graceful interruption.
*   **Real-time TUI:** Provides split-pane telemetry, including inference metrics and execution mode indicators.
*   **Adaptive Input System:** Supports both instant numeric selection and flexible inline arguments for high-velocity user interaction.

### 3. Safety & Persistence Vault (`~/.cora-vault/`)
A critical security and recovery layer that ensures no project state is lost and no accidental changes are permanent.
*   **Atomic Snapshots:** Uses Git-level stashing and `.tar.gz` workspace compression before any destructive/write-enabled task.
*   **Session Continuity:** Persists all interactions into Markdown transcripts and JSONL audit logs.
*   **Isolated Storage:** Keeps all backups and logs outside the project repository to prevent Git history pollution.

---

## ⚙️ Deep Dives

### Hardware Optimization & Model Lifecycle
CORA optimizes the limited resource of unified memory through:
*   **Dynamic Speculative Decoding:** Enables speculative decoding only when sufficient RAM headroom (>=16GB) is detected.
*   **Intelligent Backend Selection:** Automatically selects Metal (macOS) or CUDA (Linux) backends.
*   **Smart Model Loading:** Selects the largest possible `.litertlm` model that fits within the detected hardware constraints.

### Session Management & Rebinding
To minimize latency, CORA distinguishes between two types of command execution:
*   **Zero-Reload Commands:** Commands like `/git`, `/branch`, and `/session` execute within the existing `Agent(cfg)` loop, allowing for instantaneous feedback without re-initializing the model.
*   **Rebind Commands:** Commands like `/role` or `/model` trigger a clean asynchronous exit of the current agent graph to release memory/weights before initializing a new configuration.

### The Dual-Layer Safety Mechanism
Every `WRITE + VAULT` mode task follows a strict safety protocol:
1.  **Git Snapshot:** A `git stash` is performed to capture current uncommitted changes.
2.  **Workspace Snapshot:** A full compressed archive of the project state is stored in the vault.
3.  **Rollback Capability:** If a task fails or the user executes `/undo`, CORA can instantly restore the working directory to the exact state captured in the last snapshot.

### Real-time Telemetry & UX
The TUI provides live feedback to maintain user trust:
*   **Inference Metrics:** Live tracking of token throughput (tok/s) and estimated token counts.
*   **Execution Mode Visibility:** Clear indicators showing if the agent is in `READ-ONLY`, `WRITE + VAULT`, or `PROSE DRAFT` mode.
*   **Audit Trace:** Comprehensive metadata including start/end timestamps and tool invocation counts.

## 5. Overnight Batch Queue & Context Isolation (`src/cora/batch.py`)
- **Command (`/queue`):** Accepts multi-task lists with optional per-task role pinning (`[role_key] task`) and live autocomplete.
- **Fault Isolation & Selective Rollback:** Each queued item executes in a fresh isolated context (`Agent` instance) with its own pre-task vault snapshot (`~/.cora-vault/<project>/snapshots/<timestamp>/snapshot.tar.gz`) so individual tasks can be inspected or restored without affecting other completed tasks.
- **Morning Report:** Writes a consolidated Markdown summary (`~/.cora-vault/<project>/reports/queue-<id>-report.md`) detailing completion status, runtime, estimated tokens, and snapshot rollback paths.
