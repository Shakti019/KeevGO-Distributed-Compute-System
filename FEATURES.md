# KeevGO (SHAC) — Distributed Swarm Compute & AI Engine
## Comprehensive Software Architecture, Capabilities & Feature Specification

---

## 1. Executive Summary & Software Classification

### What Type of Software Is This?

**KeevGO (SHAC — Shared Hybrid Agent Computing)** is an **Enterprise Distributed Compute Platform & AI Swarm Orchestration System**. It combines low-latency machine-to-machine socket networking with on-device open-source Large Language Model (LLM) execution.

### Architectural Domain
- **Distributed Computing & Edge Swarm**: Connects heterogeneous physical hardware (desktops, laptops, micro-servers, edge devices, and mobile terminals) into a unified compute cluster.
- **Edge AI & Local LLM Inference**: Executes quantized GGUF weights directly on edge hardware using CPU/GPU layer offloading without relying on closed cloud APIs.
- **Audited Remote Automation**: Provides an audited, consented remote execution plane where master controllers can dispatch computational, system, shell, and AI tasks to accepted swarm nodes.
- **Zero-Dependency Node Runtime**: Allows remote worker nodes to join the distributed cluster in seconds via compressed self-contained Python one-liners without prior software installation or repo cloning.

---

## 2. High-Level System Architecture

```mermaid
graph TB
    subgraph Master["KeevGO Master Host (Orchestrator & Control Plane)"]
        UI["Fluent Qt GUI Shell (7 Dedicated Views)"]
        Bridge["SwarmBridge (Asyncio <-> Qt Event Loop)"]
        Server["SHAC Asyncio Socket Server (TCP :8765)"]
        Security["Security Plane (.shac-master-token / SHA-256)"]
        
        subgraph AI_Engine["AI Compute Engine (models/)"]
            Cat["Model Catalog & Shared Weights Resolver"]
            Downloader["GGUF Streaming Downloader"]
            Runner["llama-cpp-python High-DPI Runner"]
            FineTune["Fine-Tuning Blueprint & Dataset Preparer"]
        end
    end

    subgraph NetworkTransport["Transport Layer (Raw TCP / Delimited JSON Protocol)"]
        LAN["LAN Mode (Auto Subnet Discovery)"]
        WAN["Internet Mode (Public IP / DNS Relay)"]
    end

    subgraph SwarmNodes["Distributed Multi-Device Swarm"]
        Node1["Node A: High-Spec PC (GTX 1650 4GB)<br/>Tasks: Local GGUF Inference / Qwen 7B"]
        Node2["Node B: Standard Laptop (CPU 4-Core)<br/>Tasks: Lightweight DeepSeek R1 / Automation"]
        Node3["Node C: Terminal / Phone / Edge<br/>Tasks: Telemetry / Remote Offload Requester"]
    end

    UI --> Bridge
    Bridge --> Server
    Bridge --> AI_Engine
    Server --> Security
    Server --> NetworkTransport
    NetworkTransport --> Node1
    NetworkTransport --> Node2
    NetworkTransport --> Node3
    Node1 -- "Stream Results & Pong" --> Server
    Node2 -- "Stream Results & Pong" --> Server
    Node3 -- "Stream Results & Pong" --> Server
```

---

## 3. Detailed Subsystem & Feature Specifications

### Subsystem 1: AI Compute & Model Intelligence Engine (`models/`)

The AI engine executes open-source foundation models locally and dispatches generation tasks across the distributed swarm.

| Component | File Path | Technical Specification |
| :--- | :--- | :--- |
| **Model Catalog** | [`models/catalog.py`](file:///c:/Users/sonuk/OneDrive/Documents/Desktop/model/capestone/KeevGO-Distributed-Compute-System/models/catalog.py) | Maintains metadata for pre-configured models, dynamic custom weights, and physical file resolution. |
| **Model Downloader** | [`models/downloader.py`](file:///c:/Users/sonuk/OneDrive/Documents/Desktop/model/capestone/KeevGO-Distributed-Compute-System/models/downloader.py) | Non-blocking `QThread` streaming weights from Hugging Face with 512 KB chunk buffering, MB/s bandwidth meters, and cancellation safety. |
| **Inference Runner** | [`models/runner.py`](file:///c:/Users/sonuk/OneDrive/Documents/Desktop/model/capestone/KeevGO-Distributed-Compute-System/models/runner.py) | Executes quantized GGUF weights via `llama-cpp-python` with hardware detection (NVIDIA CUDA offload, CPU physical threads), repetition guards, and token streaming. |
| **Fine-Tuning Foundation** | [`models/fine_tune_hook.py`](file:///c:/Users/sonuk/OneDrive/Documents/Desktop/model/capestone/KeevGO-Distributed-Compute-System/models/fine_tune_hook.py) | LoRA/QLoRA hyperparameter blueprints ($r$, $\alpha$, dropout, target modules), Alpaca JSON formatting, and ChatML JSONL conversation formatters. |
| **Prompt Schemas** | [`models/prompts.py`](file:///c:/Users/sonuk/OneDrive/Documents/Desktop/model/capestone/KeevGO-Distributed-Compute-System/models/prompts.py) | Strict prompt engineering schemas for curriculum synthesis, code generators, and multi-language test runners. |

#### Pre-Configured Open-Source Models
1. **Qwen 2.5 Coder 1.5B** (`qwen2.5-coder-1.5b-instruct-q4_k_m.gguf` — 1.04 GB):
   - Optimized for code generation, syntax validation, algorithmic problem solving, and CLI scripts.
2. **DeepSeek R1 Distill 1.5B** (`DeepSeek-R1-Distill-Qwen-1.5B-Q4_K_M.gguf` — 1.04 GB):
   - Reasoning-tuned model trained on step-by-step thinking for mathematical proofs, complexity analysis, and logic verification.
3. **Qwen 2.5 Coder 7B** (`qwen2.5-coder-7b-instruct-q4_k_m.gguf` — 4.36 GB):
   - Flagship enterprise programming model. Recommended for GPU-enabled master nodes with 4GB+ VRAM.
4. **Llama 3.2 1B** (`Llama-3.2-1B-Instruct-Q4_K_M.gguf` — 0.78 GB):
   - Meta's ultra-compact, low-latency architecture for fast interactive queries and mobile edge nodes.
5. **Phi-3.5 Mini 3.8B** (`Phi-3.5-mini-instruct-Q4_K_M.gguf` — 2.19 GB):
   - Microsoft small language model with 128k context support and strict JSON schema generation capabilities.

#### Hardware Tuning & GPU Layer Offload
- **Auto CPU Sizing**: Measures physical cores using `psutil` ($cores - 1$) to ensure the OS and GUI thread never freeze during full-throttle inference.
- **NVIDIA GPU Layer Offloading**:
  - Small models ($\le 1.5\text{B}$): 100% of layers offloaded to VRAM (`n_gpu_layers = -1`).
  - 7B models: 18 layers offloaded to VRAM (`~2.5 GB` VRAM footprint), keeping `~1.5 GB` reserved for context KV-cache on 4GB GPUs (such as NVIDIA GeForce GTX 1650).
- **In-Memory LLM Caching**: Models remain cached in RAM/VRAM between prompts to eliminate reload overhead; unloads and triggers garbage collection when switching models.

---

### Subsystem 2: Distributed Swarm Networking (SHAC Core)

The networking core operates on a custom, lightweight, newline-delimited JSON frame protocol over raw TCP sockets.

```
+-------------------------------------------------------------+
|               SHAC Raw TCP Frame Structure                  |
|  {"version": 1, "type": "<msg_type>", "payload": {...}}\n   |
+-------------------------------------------------------------+
```

| Component | File Path | Functionality |
| :--- | :--- | :--- |
| **Asyncio Server** | [`network/server.py`](file:///c:/Users/sonuk/OneDrive/Documents/Desktop/model/capestone/KeevGO-Distributed-Compute-System/network/server.py) | High-concurrency event-driven server managing client sessions, channels, pending request queues, and audited task dispatching. |
| **Protocol Engine** | [`network/protocol.py`](file:///c:/Users/sonuk/OneDrive/Documents/Desktop/model/capestone/KeevGO-Distributed-Compute-System/network/protocol.py) | Message encoding/decoding, UUID generation, 64KB frame size limits, and standard reply constructors. |
| **Transport Manager** | [`network/lan_transport.py`](file:///c:/Users/sonuk/OneDrive/Documents/Desktop/model/capestone/KeevGO-Distributed-Compute-System/network/lan_transport.py) | Network interface enumeration, LAN IPv4 auto-detection, and public DNS/IP advertisement resolution. |
| **Heartbeat & Liveness** | [`network/server.py`](file:///c:/Users/sonuk/OneDrive/Documents/Desktop/model/capestone/KeevGO-Distributed-Compute-System/network/server.py#L53-L55) | Periodic 15-second `ping` frame broadcast with 45-second timeout disconnection detection recorded in `shac.log`. |

---

### Subsystem 3: Dynamic Zero-Dependency Client Bootstrap

To allow friends, remote devices, and auxiliary machines to join the cluster without friction, KeevGO features a dynamic bootstrap engine:

- **Script Generator** ([`bootstrap/bootstrap_generator.py`](file:///c:/Users/sonuk/OneDrive/Documents/Desktop/model/capestone/KeevGO-Distributed-Compute-System/bootstrap/bootstrap_generator.py)):
  - Compresses an entire standalone Python client script using `zlib` (level 9) and encodes it into URL-safe base64.
  - Produces a single terminal pasteable string:
    ```powershell
    python -c "import base64,zlib;exec(zlib.decompress(base64.b64decode('<PAYLOAD>')))"
    ```
- **Client Capabilities**:
  - Runs on any machine with standard Python 3 (no third-party pip packages required).
  - Prompts node operator for a human-readable node name.
  - Automatically handles connection retry, socket handshake, and heartbeat pong replies.
  - Executes approved remote tasks (`llm.infer`, `shell.exec`, `python.exec`, `file.create`, `browser.search`, `screen.frame`).

---

### Subsystem 4: Security & Access Control Plane

Security operates on an owner-token control plane combined with per-node human consent:

1. **Owner Token (`.shac-master-token`)** ([`security/admin_auth.py`](file:///c:/Users/sonuk/OneDrive/Documents/Desktop/model/capestone/KeevGO-Distributed-Compute-System/security/admin_auth.py)):
   - Generated on first launch using cryptographically secure random bytes (`secrets.token_urlsafe(32)`).
   - Stored on disk as a SHA-256 digest (`hashlib.sha256`).
   - Required for master operations: server startup, channel creation, and remote command issuance.
2. **Channel Credentials**:
   - Each communication channel is assigned a unique `channel_id` (e.g. `SWARM-A1B2`) and random channel credential.
   - Nodes must present both to enter the pending queue.
3. **Explicit Node Consent & Audit**:
   - When a master dispatches a task to a node, the client runtime prompts the operator for approval.
   - All dispatches, node approvals, command executions, and heartbeat disconnects are written to `shac.log`.

---

### Subsystem 5: Enterprise Fluent Qt Desktop GUI

Built using high-DPI Microsoft Fluent White & Pure Dark design patterns with a multi-page stacked view architecture:

```
+------------------------------------------------------------------------------------+
|  SHAC // Enterprise Swarm Intelligence Control            [Server: LAN 10.47.4.81] |
+------------------+-----------------------------------------------------------------+
|  NAVIGATION      |                                                                 |
|  [ Dashboard   ] |   [ACTIVE NODES: 3]  [PENDING: 0]  [TRANSPORT: TCP]             |
|  [ Channels    ] |                                                                 |
|  [ Nodes & App ] |   +----------------------------+-----------------------------+  |
|  [ AI Models   ] |   | Model Catalog & Weights    | Distributed Swarm Studio    |  |
|  [ Skills (200)] |   | - Qwen 2.5 Coder 1.5B (✓)  | Target: [Node-4a2f (Laptop)]|  |
|  [ Dispatcher  ] |   | - DeepSeek R1 1.5B    (✓)  | Model:  [Qwen 2.5 Coder]   |  |
|  [ Audit Logs  ] |   | - Qwen 2.5 Coder 7B   (✓)  | Prompt: [Write binary search|  |
|                  |   | [ Download Weights ]       | [Run Inference (Ctrl+Enter)]|  |
|                  |   +----------------------------+-----------------------------+  |
|  SHAC v0.1.0     |   Streaming Output Canvas:                                      |
|                  |   > def binary_search(arr, target): ...                         |
+------------------+-----------------------------------------------------------------+
```

#### Dedicated Views
1. **System Dashboard** ([`dashboard_view.py`](file:///c:/Users/sonuk/OneDrive/Documents/Desktop/model/capestone/KeevGO-Distributed-Compute-System/gui_pyqt/views/dashboard_view.py)): Real-time stat cards, server start/stop toggles, and live LAN transport status.
2. **Channels Manager** ([`channels_view.py`](file:///c:/Users/sonuk/OneDrive/Documents/Desktop/model/capestone/KeevGO-Distributed-Compute-System/gui_pyqt/views/channels_view.py)): Channel creation, port configuration, and 1-click bootstrap command copy.
3. **Nodes & Terminal** ([`nodes_view.py`](file:///c:/Users/sonuk/OneDrive/Documents/Desktop/model/capestone/KeevGO-Distributed-Compute-System/gui_pyqt/views/nodes_view.py)): Table of pending join requests (Allow/Reject) and active cluster nodes.
4. **AI Compute & Models** ([`models_view.py`](file:///c:/Users/sonuk/OneDrive/Documents/Desktop/model/capestone/KeevGO-Distributed-Compute-System/gui_pyqt/views/models_view.py)): Model weight downloader, custom model importer, LoRA fine-tuning planner, and distributed swarm inference studio.
5. **Skills & Automation (200+)** ([`skills_view.py`](file:///c:/Users/sonuk/OneDrive/Documents/Desktop/model/capestone/KeevGO-Distributed-Compute-System/gui_pyqt/views/skills_view.py)): Browse and trigger pre-configured automations across OS, development, and AI domains.
6. **Swarm Dispatcher** ([`tasks_view.py`](file:///c:/Users/sonuk/OneDrive/Documents/Desktop/model/capestone/KeevGO-Distributed-Compute-System/gui_pyqt/views/tasks_view.py)): Direct task dispatching and parameter configuration.
7. **Audit & Console Logs** ([`logs_view.py`](file:///c:/Users/sonuk/OneDrive/Documents/Desktop/model/capestone/KeevGO-Distributed-Compute-System/gui_pyqt/views/logs_view.py)): Real-time console with color-coded audit events (`INFO`, `SUCCESS`, `WARNING`, `ERROR`, `CHAT`).

---

### Subsystem 6: 200+ Swarm Automation Skills Engine

Managed via [`skills/skills_manager.py`](file:///c:/Users/sonuk/OneDrive/Documents/Desktop/model/capestone/KeevGO-Distributed-Compute-System/skills/skills_manager.py), the skill engine categorizes actions into modular domains:

| Category | Skill Count | Sample Actions | Description |
| :--- | :---: | :--- | :--- |
| **AI & Swarm Model Compute** | 4+ | `llm.infer`, `ai.system_status`, `ai.model_check`, `ai.fine_tune_plan` | Triggers distributed LLM inference and queries node GPU/VRAM hardware availability. |
| **System OS & Health** | 40+ | `system.info`, `system.memory`, `system.cpu_percent`, `system.disk_free` | Gathers hardware telemetry, active processes, and OS diagnostics. |
| **Dev & Git Automation** | 45+ | `git.clone`, `git.status`, `git.pull`, `git.log`, `npm.install`, `pip.list` | Executes developer workflows, version control syncs, and dependency management. |
| **File & Project I/O** | 45+ | `file.create`, `file.read`, `file.write`, `file.delete`, `dir.create`, `file.list` | Safe, sandboxed file manipulation across remote nodes. |
| **Network & Web Testing** | 35+ | `http.fetch`, `port.check`, `dns.lookup`, `ping.host` | Validates endpoints, latency, and socket port accessibility. |
| **Shell & Terminal Execution**| 30+ | `shell.exec`, `powershell.run`, `cmd.run`, `bash.run` | Executes command blocks on remote target terminals with stdout/stderr capture. |

---

## 4. Fine-Tuning Roadmap (Upcoming Phase)

The codebase contains architectural hooks for fine-tuning via [`models/fine_tune_hook.py`](file:///c:/Users/sonuk/OneDrive/Documents/Desktop/model/capestone/KeevGO-Distributed-Compute-System/models/fine_tune_hook.py):

```mermaid
flowchart LR
    Data["Raw Domain Data"] --> Prep["FineTuneManager.prepare_alpaca_dataset()"]
    Prep --> Config["fine_tune_config.json\n(LoRA r=16, alpha=32, QLoRA 4-bit)"]
    Config --> Train["Train on Node GPU (Unsloth / PEFT)"]
    Train --> Merge["Merge LoRA Adapters & Convert to GGUF"]
    Merge --> Reg["+ Register Custom Model in UI"]
    Reg --> Swarm["Available for Distributed Inference"]
```

1. **Dataset Export**: Formats multi-turn chat logs or Q&A pairs into canonical Alpaca JSON (`instruction`, `input`, `output`) or ChatML JSONL (`messages`).
2. **LoRA Parameter Selection**: Pre-configured for standard low-rank adaptation ($r=16, \alpha=32$, dropout $0.05$, targets: `q_proj, k_proj, v_proj, o_proj`).
3. **Custom Model Registration**: In the **AI Compute Models** view, click **"+ Register Custom Model"** to browse for any locally converted `.gguf` file and deploy it immediately across the cluster.

---

## 5. Technology Stack Summary

| Layer | Technologies Used |
| :--- | :--- |
| **Programming Language** | Python 3.10+ (compatible with Python 3.11, 3.12, 3.13, 3.14) |
| **GUI Framework** | PyQt6 & PyQt5 via dynamic compatibility layer ([`gui_pyqt/qt_compat.py`](file:///c:/Users/sonuk/OneDrive/Documents/Desktop/model/capestone/KeevGO-Distributed-Compute-System/gui_pyqt/qt_compat.py)) |
| **Inference Runtime** | `llama-cpp-python` (with CUDA layer offloading and CPU thread allocation) |
| **Model Weights Format** | GGUF (Quantized 4-bit `Q4_K_M`, 8-bit, 16-bit) |
| **Networking & Sockets** | Python standard library `asyncio`, `socket`, `threading` |
| **Compression & Encoding**| `zlib` (level 9 compression), `base64` (URL-safe tokens) |
| **Security & Hashing** | Python `hashlib` (SHA-256 digests), `secrets` (CSPRNG tokens) |
| **System Telemetry** | `psutil`, `platform`, `ctypes` (High-DPI Per-Monitor V2 scaling) |
| **Persistence** | JSON (`.shac-channels.json`, `custom_models.json`) and structured logs (`shac.log`) |

---

## 6. How to Run & Operate

### Master GUI Launch
- **Double-click** [`run.bat`](file:///c:/Users/sonuk/OneDrive/Documents/Desktop/model/run.bat) in the root folder, or
- Run terminal command:
  ```powershell
  cd capestone\KeevGO-Distributed-Compute-System
  .\Open_SHAC_GUI.cmd
  ```

### CLI Headless Mode
```powershell
cd capestone\KeevGO-Distributed-Compute-System
python -m cli.shac s start --lan 8765 10.47.4.81
python -m cli.shac c create 10.47.4.81:8765
```

### Joining a Worker Device to the Swarm
1. Open the **Channels** view in the master GUI and click **Copy Bootstrap Command**.
2. Paste the command into PowerShell or Terminal on any other device:
   ```powershell
   python -c "import base64,zlib;exec(zlib.decompress(base64.b64decode('...')))"
   ```
3. On the master GUI, navigate to **Nodes & Approvals** and click **Accept**. The device is now an active compute node ready to process distributed tasks and AI prompts.
