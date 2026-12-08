# KeevGO — Distributed Compute, Global Relay & Bare-Metal Hardware Mesh
## Detailed Engineering & Research Project Report

---

## 1. Abstract

**KeevGO** is a distributed compute, remote orchestration, and hybrid AI automation platform designed to unify heterogeneous consumer and server machines (Windows, Linux, macOS, and bare-metal `x86_64` UEFI nodes) into a single Master-consented compute mesh. Unlike traditional cluster tools that require complex SSH/VPN setup, uniform Linux images, or manual dependency installation, KeevGO provides:
1. **Zero-dependency standalone deployment** (`keevgo.exe` + 1-line `curl`/`irm` bootstrap) with explicit administrator consent and OS boot persistence.
2. **Global WebSocket Relay (`vps/relay_server.py`)** backed by **PostgreSQL (`database/supabase_client.py`)** so approvals and device identities survive server restarts and NAT/firewall boundaries.
3. **2,000-device scale protections** including jittered exponential reconnect backoff (`2s–30s`), targeted `tunnel_batch` routing, 250ms UI state coalescing, and OS-level Named Mutex single-instance locking.
4. **Distributed Compute Grid (`compute_grid/`) & Multi-Tree AI Orchestration (`models/`)** powered by Kahn's topological DAG scheduler and local `Qwen 2.5 Coder 1.5B` (GGUF) with live `stderr` traceback self-repair.
5. **Bare-Metal `x86_64` UEFI Firmware (`firmware/`)** written in `no_std` Rust covering 9 hardware domains, multi-core `MpServices` execution, GOP framebuffer hashing, and `ChaCha20-Poly1305` / `Ed25519` security.

---

## 2. Research Problems & Engineering Challenges Addressed

1. **NAT Traversal & Ephemeral Relay State:** Worker laptops sit behind home/campus NATs and cannot accept inbound TCP connections, while naive in-memory relays lose all device approvals whenever the VPS restarts.
2. **Thundering-Herd Reconnection & Connection Drops at Scale:** When 2,000 workers lose connection during a VPS restart and reconnect simultaneously at `t = 0`, `nginx`/`uvicorn` and the Master GUI freeze under a connection and JSON-serialization storm.
3. **Duplicate UI Windows & Uncontrolled Auto-Popups:** Launching worker companion apps (`device_agent_tab.py`, `ai_browser.py`) without Admin ON/OFF control or OS mutexes creates race conditions that spawn bulk duplicate windows on worker screens.
4. **UI Tab State Loss:** Switching tabs in web-based control planes unmounts active React components, interrupting live monitoring and breaking synchronization with backend workers.
5. **Heterogeneous Device Dependencies & OS Lock-In:** Target machines often lack Python, Git, `psutil`, `Playwright`, or `PyQt6`, and standard high-level runtimes cannot directly inspect or control low-level silicon without a bare-metal layer.
6. **Unreliable LLM Code Generation on Live Nodes:** Single-shot LLM scripts fail on environment mismatches unless paired with live telemetry, sandboxed workspaces, and automated traceback repair.

---

## 3. Six Core Objectives of the Project

1. **Objective 1 — Zero-Friction, Consent-First Global Onboarding & Persistence:**
   Enable any Windows/Linux device to join the compute grid via a single zero-dependency command (`keevgo.exe` / `curl`) with explicit user consent, Windows Task Scheduler (`ONSTART`/`ONLOGON`) + Registry persistence, and an unkillable outer `[SUPERVISOR]` recovery loop.
2. **Objective 2 — Fault-Tolerant Global VPS Relay with Database-Backed Approvals:**
   Maintain persistent Master-Worker WebSocket tunnels (`vps/relay_server.py`) across NATs using PostgreSQL (`public.relay_approved_nodes`) so approved devices auto-reapprove after VPS restarts and pending requests replay immediately when Master opens.
3. **Objective 3 — High-Scale (2,000-Device) Non-Blocking Control Plane:**
   Eliminate GUI freezes and socket floods via 250ms `QTimer` state coalescing (`gui_pyqt/web_bridge.py`), targeted `tunnel_batch` `node_id` routing, randomized reconnect jitter (`2s–30s`), and persistent mounted React tabs (`gui_pyqt/web_ui/src/App.tsx`).
4. **Objective 4 — Strict Admin Control & Single-Instance Worker Execution:**
   Keep worker UIs (`device_agent_tab.py`, `ai_browser.py`) OFF by default (`auto_deploy_tab = False`), provide explicit Admin ON/OFF (`app.launch` / `app.stop`) controls, and enforce zero duplicates using Windows Named Mutexes (`CreateMutexW`) and a 5-second launch cooldown.
5. **Objective 5 — Unified Compute Grid, 4-Pool Sandbox & Multi-Tree AI Orchestration:**
   Aggregate CPU, RAM, and GPU resources (`ComputeGridManager`), dispatch weighted shards with atomic locking and mid-job failover, and execute parallel multi-device DAGs (`Qwen 2.5 Coder 1.5B`) with 3-tier browser fallbacks (`Playwright → CDP → Stdlib`) and automated `stderr` repair.
6. **Objective 6 — Hardware-Agnostic Bare-Metal UEFI Firmware (`BOOTX64.EFI`):**
   Provide an OS-independent `no_std` Rust UEFI firmware (`firmware/`) covering 9 hardware domains (CPU MSRs, IDT/APIC/HPET, IOMMU, NVMe DMA + A/B OTA, SMBus/EC brand profiles, TPM 2.0 CRB, `Ed25519` + `ChaCha20-Poly1305`, `MpServices`, GOP frame hashing, and `smoltcp` TCP).

---

## 4. Deep System Architecture

```text
+-------------------------------------------------------------------------+
|                    MASTER CONTROL PLANE (gui_pyqt/)                     |
|  - PyQt6 + QWebEngineView (app.py, web_bridge.py, bridge.py)            |
|  - 250ms Coalesced State Emitter | Persistent Mounted Tabs (App.tsx)    |
|  - ComputeGridManager (CPU/RAM/GPU Shard Scheduler + Failover)          |
|  - Local AI Brain: Qwen 2.5 Coder 1.5B + DAGScheduler + MultiTree       |
+-------------------------------+-----------------------------------------+
                                |
          +---------------------+---------------------+
          | (LAN TCP/TLS)                             | (Global WSS/WS)
          v                                           v
+-------------------+                 +-----------------------------------+
|  network/server   |                 |   GLOBAL VPS RELAY (187.55.162.65)|
|  - Gatekeeper     |                 |   - nginx -> FastAPI relay_server |
|  - 10s Heartbeat  |                 |   - /ws/master & /ws/worker       |
|  - Session Lock   |                 |   - tunnel_batch node_id routing  |
+---------+---------+                 |   - PostgreSQL approved_nodes DB  |
          |                           +-----------------+-----------------+
          |                                             |
          +---------------------+-----------------------+
                                |
                                v
+-------------------------------------------------------------------------+
|                  WORKER EXECUTION LAYER (vps/ + worker/ + bootstrap/)   |
|  - keevgo.exe (Task Scheduler ONSTART/ONLOGON + [SUPERVISOR] loop)      |
|  - 2s-30s Jittered Exponential Reconnect + /dl/version.json Updater     |
|  - 4 Execution Pools: cpu_pool | gpu_pool | io_pool | media_pool        |
|  - Single-Instance Mutex + 5s Cooldown + app.stop Admin Controls        |
|  - HybridExecutor (.shac_workspaces/) + 3-Tier AI Browser + OS Control  |
+-------------------------------------------------------------------------+
                                |
                                v (Dedicated Bare-Metal Track)
+-------------------------------------------------------------------------+
|              BARE-METAL UEFI FIRMWARE (firmware/BOOTX64.EFI)            |
|  - 9 HW Domains: Silicon/IDT/HPET, IOMMU, NVMe DMA/OTA, SMBus/EC,       |
|    GPU/WiFi/xHCI/HDA, SMBIOS, RTC, Watchdog, SecureBoot                 |
|  - MpServices Multi-Core Compute + GOP FrameHash + smoltcp TCP          |
+-------------------------------------------------------------------------+
```

---

## 5. Layer-by-Layer Engineering Design

### 5.1 Global VPS Relay & Database Persistence (`vps/`, `database/`)
- **Relay Server (`vps/relay_server.py`):** Exposes REST endpoints (`/health`, `/api/resolve-user/{handle}`, `/api/join-codes`, `/api/devices/register`, `/ps-connect/{username}`, `/ps/{code}`, `/connect/{username}`, `/join/{code}`) and WebSocket endpoints (`/ws/master/{channel_id}`, `/ws/worker/{channel_id}`).
- **Targeted `tunnel_batch` Routing:** Decodes `tunnel_batch`/`tunnel_z` envelopes to extract target `node_id`, routing directly to the target worker instead of broadcasting, with per-socket `try/except` isolation.
- **Database Persistence (`database/supabase_client.py`):** `SupabaseGateway` manages PostgreSQL tables including `public.relay_approved_nodes` (`save_approved_node`, `remove_approved_node`, `load_approved_nodes`) alongside atomic file persistence in `data/relay_state.json`.
- **Pending Replay:** If a worker sends `worker_join_request` while Master is offline, `_PENDING_REQUESTS` caches it and replays it immediately upon Master WebSocket connection.

### 5.2 Standalone Worker Daemon & Boot Persistence (`vps/node_runner.py`, `vps/instance_lock.py`)
- **Zero-Dependency Executable:** Packaged via PyInstaller (`dist_cli/keevgo.exe`) and auto-updated via SHA-256 verification against `/dl/version.json` (`vps/self_updater.py`).
- **Boot Persistence:** Installs to `%LOCALAPPDATA%\KeevGO\keevgo.exe`, registers Windows Task Scheduler `KeevGODaemon` (`ONSTART` as `SYSTEM` when elevated, fallback `ONLOGON`) plus `HKCU\Software\Microsoft\Windows\CurrentVersion\Run\KeevGODaemon`.
- **Crash-Proof Supervisor:** `run_daemon()` wraps `_run_worker_loop()` in an outer `while True` recovery loop, while `collect_hardware_snapshot()` runs inside an isolated thread with a safe CPU/OS fallback so post-sleep WMI hiccups never terminate the daemon.

### 5.3 Master Control Plane & 2,000-Device Optimizations (`gui_pyqt/`, `compute_grid/`)
- **State Coalescing (`gui_pyqt/web_bridge.py`):** Rapid worker join/leave bursts are coalesced through a 250ms single-shot `QTimer` (`_state_emit_timer`), capping UI serialization overhead.
- **On-Demand App Deployment:** `auto_deploy_tab` defaults to `False` and `WebBridgeAdapter` skips bulk `device_agent` / `hardware.snapshot` fan-out above 10 nodes to prevent 2,000-thread storms.
- **Persistent UI Tabs (`gui_pyqt/web_ui/src/App.tsx`):** All 5 workspace views (`FleetView`, `ComputeGridView`, `AgentStudioView`, `ScreenWallView`, `ModelsLogsView`) remain mounted via CSS `hidden` toggling so switching tabs never kills active view state.
- **Compute Grid (`compute_grid/grid_manager.py`):** Aggregates cores, RAM, and GPUs across all online LAN and VPS nodes, manages atomic job locks, and performs automatic mid-job shard failover if a worker disconnects.

### 5.4 Worker Sandbox, Hybrid Execution & Single-Instance Guards (`worker/`, `bootstrap/`)
- **4-Pool Runtime (`bootstrap/pipeline_base.py`):** Routes tasks into `cpu_pool`, `gpu_pool`, `io_pool`, and `media_pool` inside isolated `.shac_workspaces/<task_id>/` directories.
- **Duplicate Window Prevention:** `AppBundleReceiver.launch_app()` (`worker/app_deployer.py`) acquires `_LAUNCH_LOCK`, enforces a 5-second per-app cooldown, checks `is_role_running()` for both `device_agent` and `ai_browser`, and records the spawned PID immediately. Both UI apps also enforce `acquire_named_mutex()` (`Local\KeevGO_<role>`) and `acquire_single_instance(..., replace=False)`.
- **3-Tier Hybrid Browser (`worker/ai_browser_engine.py`):** Automatically falls back from `Playwright` → `Chrome/Edge CDP` → `Stdlib HTTP + HTMLParser` so web automation works even on minimal machines.

### 5.5 Local AI Orchestrator (`models/`)
- **Multi-Tree & DAG Execution (`models/multi_tree_executor.py`, `models/dag_scheduler.py`):** Decomposes natural-language goals into per-device sub-trees scheduled by Kahn's topological sort, streaming `SHAC_UPSTREAM_CONTEXT` and repairing runtime errors using real `stderr` tracebacks via `Qwen 2.5 Coder 1.5B`.

### 5.6 Bare-Metal `x86_64` UEFI Firmware (`firmware/`)
- Built in `#![no_std]` Rust targeting `x86_64-unknown-uefi` (`BOOTX64.EFI`).
- **9 Hardware Domains:** CPU thermal/power/clock MSRs (CPUID + hypervisor `#GP` guards), Silicon (`sidt`, HPET, IOAPIC, TSC, VT-x/AMD-V), Memory/IOMMU (`CR3`, `DMAR`, `IVRS`, `SRAT`), Storage (NVMe DMA rings + `ChaCha20-Poly1305` block check + A/B OTA staging + AHCI/VMD/GPT), Sensors (SMBus/I2C, brand-aware Dell/HP/Lenovo EC profiles, Super I/O), Peripherals (GPU MMIO, Wi-Fi, xHCI, HDA), Security (`RDRAND`, TPM 2.0 CRB, pure `no_std` RFC 8032 `Ed25519`), System (SMBIOS, RTC, Watchdog, SecureBoot), and `MpServices` multi-core compute + GOP framebuffer hashing + `smoltcp` TCP.

---

## 6. Verification & Observed Test Results

- **2,000-Device Scale & Edge-Case Suite (`tests/test_2000_device_scale_and_edge_cases.py`):**
  - `7/7` tests passed (`OK` in `15.822s` via `.venv\Scripts\python.exe`):
    - `test_compute_grid_2000_devices_sync_performance` (2,000 nodes / 16,000 cores synced)
    - `test_db_backed_approval_survives_file_wipe_and_daemon_boot_guard`
    - `test_persistent_relay_state_outside_vps_dir`
    - `test_reconnect_jitter_bounds_and_tunnel_batch_routing`
    - `test_relay_ws_auto_reapprove_and_targeted_tunnel_batch` (live `uvicorn` + `websockets`)
    - `test_web_bridge_coalescing_and_app_tsx_persistent_tabs`
    - `test_no_auto_launch_and_duplicate_window_prevention` (10+10 concurrent threads → 1 `device_agent` + 1 `ai_browser` + Named Mutex check)
- **Full Codebase Compile & Type Checks:**
  - `python -m compileall -q database vps network security compute_grid bootstrap worker gui_pyqt models cli tests` → **0 errors**
  - `npx tsc --noEmit` & `npm run build` in `gui_pyqt/web_ui` → **0 errors** (built `web_dist/`)
- **Live VPS (`187.55.162.65`) Verification:**
  - `/health` → `{"ok":true,"masters":0,"workers":0,"db_connected":true}`
  - WebSocket pending-approval replay verified end-to-end (`PENDING_REPLAY_OK: worker_join_request edge-w1`).
- **Bare-Metal QEMU/OVMF Verification (`firmware/`):**
  - `BOOTX64.EFI` booted on OVMF (`QEMU q35`, 4 cores, 1 GB RAM, NVMe, `e1000e`), verified `Cores=4 (MP=true)`, `Ed25519=true`, `AEAD=true`, `DMA_Q=true`, `EncBlockOK=true`, `OTA_AB=true`, and live `HTTP/1.1 200 OK` from `187.55.162.65`.

---

## 7. Conclusion & Future Scope

KeevGO demonstrates that heterogeneous consumer PCs and bare-metal nodes can be unified into a single, fault-tolerant distributed compute mesh without manual environment setup or fragile persistent terminals. Future work includes:
1. Blue-green `nginx` upstream rolling reloads on the VPS for zero-second socket handoff during relay upgrades.
2. Wiring `firmware/` (`BOOTX64.EFI`) into the live `/ws/worker/{channel_id}` compute loop with `Ed25519`-signed OTA flashing.
3. Extending bare-metal UEFI support to `aarch64-uefi` for ARM64 compute nodes.
