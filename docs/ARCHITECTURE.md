# 🏗 CORA-Agentic Architecture

CORA (Central Orchestration & Role Architecture) is built on a modular, local-first architecture designed for high-performance agentic orchestration on consumer-grade hardware, specifically optimized for **Apple Silicon** and **Linux/NVIDIA** environments.

---

## 🧱 Core Components

### 1. Orchestration Engine (`src/cora/engine.py`)
The core intelligence of CORA, responsible for the lifecycle of sub-agents and the execution of autonomous task loops.

*   **Hardware-Aware Runtime:** Dynamically configures inference parameters (temperature, top-p, etc.) and backend selection based on real-time system telemetry.
*   **Role-Based Sub-Agent Graph:** Instantiates specialized agent configurations (driven by YAML profiles) and manages their individual task contexts and memory.
*   **Async Execution Loop:** Manages the sophisticated interaction between the user, the LLM, and the tool-calling layer through an asynchronous event loop.

### 2. Command Line Interface (`src/cora/cli.py`)
A high-performance, terminal-based user interface built using `rich` and `prompt_toolkit` for an enhanced CLI experience.

*   **Command Router:** A custom, robust parser capable of handling slash-commands, multi-line input modes (`/draft`), and graceful interruptions.
*   **Real-time TUI:** Provides split-pane telemetry, including live inference metrics and execution mode indicators (e.g., `READ-ONLY` vs `WRITE + VAULT`).
*   **Adaptive Input System:** Supports both high-velocity numeric selection and flexible, expressive inline arguments.

### 3. Safety & Persistence Vault (`~/.cora-vault/`)
A critical security and recovery layer ensuring project integrity and session continuity.

*   **Atomic Snapshots:** Performs `git stash` operations and `.tar.gz` workspace compression before any destructive or write-enabled task.
*   **Session Continuity:** Persists all user interactions into Markdown transcripts and structured JSONL audit logs.
*   **Isolated Storage:** Maintains all backups, logs, and reports outside the active project repository to prevent Git history pollution.

---

## ⚙️ Deep Dives

### Hardware Optimization & Model Lifecycle
CORA maximizes the utility of unified memory and GPU resources through:
*   **Dynamic Speculative Decoding:** Enables speculative decoding only when sufficient RAM headroom (e.g., $\ge 16$ GB) is detected.
*   **Intelligent Backend Selection:** Automatically detects and selects the optimal backend (Metal for macOS, CUDA for Linux).
*   **Smart Model Loading:** Dynamically selects the largest possible `.litertlm` model that fits within the detected hardware constraints.

### Session Management & Rebinding
To minimize latency and maximize responsiveness, CORA utilizes two execution modes:
*   **Zero-Reload Commands:** Commands like `/git`, `/branch`, and `/session` execute within the existing `Agent(cfg)` loop, providing instantaneous feedback without re-initializing the LLM.
*   **Rebind Commands:** Commands like `/role` or `/model` trigger a clean asynchronous teardown of the current agent graph to release memory/weights before initializing a new configuration.

### The Dual-Layer Safety Mechanism
Every `WRITE + VAULT` mode task follows a rigorous safety protocol:
1.  **Git Snapshot:** A `git stash` is performed to capture all uncommitted changes.
2.  **Workspace Snapshot:** A full compressed archive of the project directory is stored in the vault.
3.  **Rollback Capability:** If a task fails or the user invokes `/undo`, CORA restores the working directory to the exact state captured in the last snapshot.

### Real-time Telemetry & UX
The TUI provides continuous feedback to maintain user trust:
*   **Inference Metrics:** Live tracking of token throughput (tok/s) and estimated token counts.
*   **Execution Mode Visibility:** Clear, high-visibility indicators for `READ-ONLY`, `WRITE + VAULT`, or `PROSE DRAFT` modes.
*   **Audit Trace:** Comprehensive metadata including start/end timestamps and tool invocation counts.

---

## 🚀 Batch Orchestration & Context Isolation (`src/cora/batch.py`)

CORA supports advanced batch processing through the `/queue` command:

*   **Command Structure:** Accepts multi-task lists with optional per-task role pinning (e.g., `[role_key] task`).
*   **Fault Isolation:** Each queued item executes in a fresh, isolated `Agent` instance.
*   **Selective Rollback:** Each task creates its own pre-task vault snapshot (`~/.cora-vault/<project>/snapshots/<timestamp>/snapshot.tar.gz`), allowing individual tasks to be inspected or restored without affecting others.
*   **Morning Report:** Generates a consolidated Markdown summary (`~/.cora-vault/<project>/reports/queue-<id>-report.md`) detailing completion status, runtime, token usage, and rollback paths.
