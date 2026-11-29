<div align="center">
  <img src="assets/icon.png" alt="KeevGO Logo" width="92" />
  <h1>KeevGO — Distributed Compute, AI Browser &amp; Multi-Tree Swarm System</h1>
  <p>
    <b>Zero-Install 1-Line Worker Bootstrap • Master-Consented Full OS &amp; HD Remote Control • 3-Tier Hybrid AI Browser • Prompt-Driven Multi-Tree Qwen 2.5 Coder Orchestration</b>
  </p>
  <p>
    <code>Python 3.10–3.14</code> • <code>PyQt6 Pitch-Black Control Plane</code> • <code>Qwen 2.5 Coder 1.5B (GGUF)</code> • <code>SHA-256 Chunked App Transfer</code> • <code>4-Pool DAG Execution</code>
  </p>
</div>

---

## 1. Vision & Core Philosophy

**KeevGO** turns any collection of Windows/Linux laptops, desktops, and edge machines into a **unified, Master-consented distributed compute & automation mesh**—without requiring workers to clone a repository, install dependencies, or keep fragile terminal windows open.

1. **Zero-Friction Onboarding**: Paste a single compressed `python -c "..."` invite (`< 8,191` chars, safe for Windows CMD/PowerShell). Once approved by the Master Gatekeeper, the worker detaches from the terminal, transfers its own control UI, and persists across the session.
2. **Application Transfer Over Raw Shell Hacks**: Instead of relying on brittle one-off commands, KeevGO **chunks, SHA-256 verifies, transfers, and launches full standalone desktop applications** (`worker/device_agent_tab.py`, `worker/ai_browser.py`) directly onto connected devices.
3. **Hybrid Browser + Deep OS Execution**: Automation does not stop at the browser DOM or at the shell—KeevGO unifies **web navigation, search, DOM extraction, download, and multipart upload** with **isolated Python/shell execution, OS telemetry, process/window inspection, and HD screen/input control**.
4. **Authorized, Context-Aware Multi-Tree AI**: Local **Qwen 2.5 Coder 1.5B** operates under KeevGO's explicit **Authorized Execution Policy** (never refusing Gatekeeper-approved OS/browser tasks), receives live per-device telemetry + success/failure history, sizes code budgets dynamically, executes parallel per-device sub-trees, and repairs failing files directly from real runtime `stderr` tracebacks.

---

## 2. Engineering Problems Solved

| Challenge | KeevGO Solution |
| :--- | :--- |
| **Closing worker terminal kills connection** | `bootstrap_generator.py` spawns a detached worker process + auto-deploys `worker/device_agent_tab.py` so control & monitoring move directly onto the standalone desktop tab. |
| **Screen mirror / remote control drops on reconnection** | `network/server.py` enforces a thread-safe session lock, evicts stale duplicate `node_id` sessions cleanly, and uses `heartbeat_interval=10s` / `heartbeat_timeout=35s`. |
| **Windows CMD 8,191-char command limit** | `BootstrapGenerator` compresses the self-contained worker runtime with `LZMA + Base64`, keeping generated invite commands strictly under `8,191` characters. |
| **Missing `psutil` / `Playwright` / `PyQt6` on worker PCs** | Multi-tier fallbacks everywhere: `OSController` falls back to `ctypes`/`wmic`/`tasklist`/`/proc`; `HybridBrowserEngine` falls back `Playwright → Chrome/Edge CDP → Stdlib urllib/HTMLParser`; worker UIs use stdlib `Tkinter`. |
| **PyQt6 vs `llama-cpp-python` ABI/environment split** | `models/runner.py` includes `_SubprocessLlamaBridge`, transparently bridging `.venv` (PyQt6 GUI) to `anaconda3` (`llama-cpp-python 0.3.36`) with a warm persistent GGUF process. |
| **Generic LLM "OS security risk" refusals** | `models/context_memory.py` enforces `AUTHORIZED_EXECUTION_POLICY` + `is_refusal_response()` guards, shifting security to runtime sandbox boundaries (`.shac_workspaces/<task_id>/`, path-traversal checks, HTTP/HTTPS URL validation, SHA-256 verification). |
| **Deployed app launch race & CLI mismatch** | `bridge.py` transfers dependencies *before* entrypoints (`ai_browser.py` last), and `ai_browser.py` parses both `[endpoint, control_state_file]` positional args and `--endpoint`/`--headless` flags. |

---

## 3. Deep System Architecture

```mermaid
flowchart TB
    subgraph MASTER["Master Control Plane (PyQt6 Pitch-Black GUI / CLI)"]
        GUI["gui_pyqt/views/*<br/>Dashboard • Swarm AI Chat • Multi-Screen Wall • Logs"]
        BRIDGE["gui_pyqt/bridge.py<br/>SwarmBridge (State, Task Dispatch, App Deploy)"]
        NET["network/server.py<br/>TCP + TLS Relay • Gatekeeper • Heartbeat • Session Lock"]
        AI["models/<br/>Qwen 2.5 Coder 1.5B • MultiTreeExecutor • DAGScheduler • ContextMemory"]
        GUI <--> BRIDGE <--> NET
        GUI <--> AI
        AI --> BRIDGE
    end

    subgraph WORKER["Connected Worker Device (Zero-Install Bootstrap)"]
        BOOT["bootstrap/bootstrap_generator.py & runtime_worker.py<br/>4 Execution Pools: cpu_pool | gpu_pool | io_pool | media_pool"]
        HYB["worker/hybrid_executor.py<br/>Sandbox .shac_workspaces/<task_id>/ • file.write/read/list/chunk • python/shell/os"]
        BROW["worker/ai_browser_engine.py<br/>Tier 1: Playwright → Tier 2: Chrome/Edge CDP → Tier 3: Stdlib HTTP/DOM"]
        TAB["worker/device_agent_tab.py<br/>#000000 Borderless UI • Heartbeat Wave • Live Stage & Log Tail"]
        APP["worker/ai_browser.py<br/>Transferable Hybrid AI Browser + OS Executor Window"]
        BOOT --> HYB --> BROW
        BOOT -->|app.deploy_chunk + app.launch| TAB
        BOOT -->|app.deploy_chunk + app.launch| APP
        APP --> HYB
    end

    NET <== "Newline-Delimited Encrypted/Authenticated TCP" ==> BOOT
```

---

## 4. Layer-by-Layer Architecture Breakdown

### A. Control Plane, Security & Networking (`network/`, `security/`, `gui_pyqt/`)
- **Gatekeeper & Master Token**: Owner control-plane authentication via `.shac-master-token` (SHA-256 digest), paired with **1-time Master Gatekeeper approval** for every joining device.
- **Session Lifecycle (`network/server.py`)**: Thread-safe `get_state_snapshot()`, duplicate `node_id` eviction on reconnect, and resilient `10s` heartbeat intervals (`35s` timeout) prevent phantom disconnects during heavy screen-mirroring or remote-input bursts.
- **Master Dashboard (`gui_pyqt/views/dashboard_view.py`)**: Live **Connected Swarm Fleet** table with one-click per-device controls:
  - **CLI**: Dedicated interactive terminal dialog (`node_terminal_dialog.py`).
  - **Mirror**: HD JPEG screen mirroring + remote mouse/keyboard control.
  - **Tab**: Pushes and launches `worker/device_agent_tab.py`.
  - **Web**: Pushes and launches `worker/ai_browser.py` + engine + executor bundle.

### B. Zero-Install Bootstrap & 4-Pool Runtime (`bootstrap/`)
- **`bootstrap/bootstrap_generator.py`**: Generates self-contained `LZMA + Base64` worker invite strings strictly `< 8,191` chars.
- **`bootstrap/pipeline_base.py`**: Routes tasks into 4 dedicated execution pools (`cpu_pool`, `gpu_pool`, `io_pool`, `media_pool`) with isolated `.shac_workspaces/<task_id>/` directories.
- **`bootstrap/screen_mirror.py` & `bootstrap/remote_control.py`**: HD JPEG frame chunking (`screen.frame` / `screen.mirror`) and coordinate-mapped mouse/keyboard events (`input.mouse`, `input.key`) governed by `control_state.json`.
- **`bootstrap/runtime_worker.py`**: Handles `app.deploy_chunk`, `app.launch`, `os.*`, `python.exec`, `shell.exec`, `screen.*`, and `input.*`.

### C. Transferable Worker Apps & Hybrid Executor (`worker/`)
All worker-side runtime modules and transferable UIs live cleanly inside `worker/`:
- **`worker/device_agent_tab.py`**:
  - Seamless **Pure Pitch Black (`#000000`)** borderless Tkinter window with KeevGO branding (`assets/icon.ico`, `assets/icon.png`).
  - Animated real-time **heartbeat wave** (oscillates while connected, freezes and auto-closes tab on disconnect).
  - Live CPU/RAM graph, top processes, and real-time stage/log polling (`worker_status.json` showing `● SYNCED | <stage>:<status>` + `agent_events.log` tailing).
- **`worker/ai_browser_engine.py`**:
  - **Tier 1 (`Playwright`)**: Full Chromium SPA/JS rendering, DOM interaction, downloads, and uploads.
  - **Tier 2 (`Chrome/Edge CDP`)**: Local browser binary & remote-debugging detection.
  - **Tier 3 (`Stdlib HTTP + CookieJar + HTMLParser`)**: Zero-dependency fallback (`_DOMExtractor` with `close()` flushing unclosed tags on malformed HTML, `validate_http_url()` blocking `file://`/`javascript:`, multipart `upload_file()`, atomic `.part` `download_file()`).
- **`worker/hybrid_executor.py`**:
  - Standalone-safe (works both inside the repo and inside deployed `.shac_apps/ai_browser/`).
  - Unified dispatch for `browser.*`, `file.write`, `file.read`, `file.list`, `file.push_chunk`, `file.pull_chunk` (SHA-256 verified + `_safe_workspace_path` path-traversal guard), `os.telemetry`, `os.processes`, `os.windows`, `os.launch`, `python.exec` (supports both inline `code` and workspace `file_path`), and `shell.exec` with full `traceback` code traces.
- **`worker/ai_browser.py`**:
  - Pitch-Black `#000000` transferable desktop browser & OS executor with **Manual Mode** and **AI Mode** (`_default_agent_runner` / `HybridBrowserOSAgent`), URL/Search/AI omnibar, `Browser & DOM` / `OS & Code Executor` / `Transfers & Logs` tabs, plus **Minimize** and **Close** controls.

### D. Autonomous AI Orchestrator, Memory & Multi-Tree Engine (`models/`)
- **`models/context_memory.py`**:
  - `AUTHORIZED_EXECUTION_POLICY` & `is_refusal_response()`.
  - `ExecutionMemoryStore` & `DeviceContextSnapshot`: Live CPU/RAM/disk, tools, and per-node **success & failure history**.
  - `CodeBudgetEstimator`: Allocates `micro`, `module`, or `multi_file_project` token & file budgets before code generation.
- **`models/multi_tree_executor.py`**:
  - **`execute_prompt_multitree()`**: Decomposes user prompts into per-device roles, dynamic `files`, and `verify_steps` (`architect` → `build_files` → `execute_and_verify` → `verify_branch`).
  - **Live Error-Trace Repair (`_repair_branch_with_llm`)**: Captures real runtime `stderr` tracebacks and workspace files, prompts **Qwen 2.5 Coder 1.5B** to patch only the broken file(s) via `file.write`, and re-runs verification without halting healthy branches.
- **`models/dag_scheduler.py` & `models/agent_orchestrator.py`**: Kahn's cycle-free topological sort, per-device CPU/GPU slot leases, `resource_key` mutexes, and `SHAC_UPSTREAM_CONTEXT` chaining.
- **`models/runner.py`**: Loads local GGUF models (`models/weights/qwen2.5-coder-1.5b-instruct-q4_k_m.gguf`) directly via `llama-cpp-python`, or automatically bridges to `anaconda3` via `_SubprocessLlamaBridge` when `.venv` lacks `llama_cpp`.
- **`models/fine_tune_qwen.py`**: Generates LoRA/QLoRA training datasets including multi-node DAG, Hybrid Browser+OS, and policy-compliant execution examples.

---

## 5. Repository Structure

```text
KeevGO-Distributed-Compute-System/
├── Run_KeevGO.bat                 # Primary Windows one-click launcher
├── Open_SHAC_GUI.cmd              # Environment selector (.venv / anaconda3 / Python) -> gui_pyqt/app.py
├── assets/                        # KeevGO logos (icon.ico, icon.png)
├── bootstrap/                     # Zero-install worker invite generator & 4-pool runtime
│   ├── bootstrap_generator.py     # <8,191 char LZMA+Base64 command generator
│   ├── pipeline_base.py           # cpu_pool, gpu_pool, io_pool, media_pool
│   ├── remote_control.py          # Remote mouse/keyboard input controller
│   ├── runtime_worker.py          # Worker execution loop & app launcher
│   └── screen_mirror.py           # HD JPEG chunked screen capture
├── cli/                           # Terminal CLI (python -m cli.shac)
├── gui_pyqt/                      # PyQt6 Pitch-Black Master Control Plane
│   ├── app.py                     # Main GUI entrypoint
│   ├── bridge.py                  # SwarmBridge (tasks, deploy_device_tab, deploy_ai_browser)
│   └── views/                     # Dashboard, Swarm AI Chat, Multi-Screen Wall, Logs
├── models/                        # Local AI Brain & Multi-Tree Orchestration
│   ├── agent_orchestrator.py      # AutonomousSwarmOrchestrator (DAG + Qwen 2.5 Coder)
│   ├── context_memory.py          # Authorized Policy, ExecutionMemoryStore, CodeBudgetEstimator
│   ├── dag_scheduler.py           # Deadlock-free Kahn DAGScheduler + NodeCapability
│   ├── fine_tune_qwen.py          # Qwen 2.5 Coder dataset generator & LoRA hooks
│   ├── hybrid_agent.py            # HybridBrowserOSAgent (Browser + OS + self-healing)
│   ├── multi_tree_executor.py     # Parallel multi-device sub-trees & traceback repair
│   ├── runner.py                  # GGUF loader + _SubprocessLlamaBridge
│   └── weights/                   # Local GGUF weights (qwen2.5-coder-1.5b-instruct-q4_k_m.gguf)
├── network/                       # TCP/TLS relay server, Gatekeeper & session management
├── security/                      # Master SHA-256 tokens & crypto helpers
├── worker/                        # Dedicated worker modules & transferable desktop apps
│   ├── ai_browser.py              # Transferable Pitch-Black Hybrid AI Browser & OS UI
│   ├── ai_browser_engine.py       # 3-Tier Browser Engine (Playwright -> CDP -> Stdlib)
│   ├── app_deployer.py            # SHA-256 chunked app bundler & receiver
│   ├── device_agent_tab.py        # Pitch-Black Worker Control Tab + Heartbeat Wave
│   ├── hybrid_executor.py         # Unified Browser + OS + File + Code executor
│   └── os_controller.py           # Cross-platform OS telemetry, processes & windows
└── tests/                         # Automated scenario, fallback & simulation test suites
```

---

## 6. Quick Start

### Launch Master Control Plane (GUI)
Double-click **`Run_KeevGO.bat`** or run from PowerShell:
```powershell
.\Run_KeevGO.bat
```
1. Click **Generate New Invite** and **Copy Worker Invite to Clipboard**.
2. Paste and run the invite command on any target PC (or another local terminal).
3. Approve the device in **Gatekeeper Access Approvals**.
4. In **Connected Swarm Fleet**, click **CLI**, **Mirror**, **Tab**, or **Web**, or open **Swarm AI Chat** to run prompts across selected nodes using **Qwen 2.5 Coder 1.5B**.

### Launch via CLI
```powershell
python -m cli.shac s start --lan 8765 192.168.0.102
python -m cli.shac c create 192.168.0.102:8765
```

---

## 7. Verification & Test Suites

Run the automated test suites to verify browser fallbacks, OS telemetry, worker UIs, app deployment, multi-tree orchestration, and live Qwen 2.5 Coder 1.5B inference:

```powershell
# 1. Compile check across all packages
C:\Users\sonuk\anaconda3\python.exe -m compileall -q worker bootstrap network gui_pyqt models tests

# 2. 10-Scenario Hybrid AI Browser + Deep OS & Anomaly Fallback Suite (10 tests)
C:\Users\sonuk\anaconda3\python.exe tests/test_hybrid_browser_os_10_scenarios.py

# 3. 4-Device Parallel Multi-Tree, File Handles, Traces & Live Qwen Repair Suite (7 tests)
C:\Users\sonuk\anaconda3\python.exe tests/test_multitree_4device_simulation.py

# 4. OS Fallbacks & Pitch-Black Worker Tab UI Suite (4 tests)
C:\Users\sonuk\anaconda3\python.exe tests/test_os_fallbacks_and_tab_ui.py
```
