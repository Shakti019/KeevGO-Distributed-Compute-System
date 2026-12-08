<div align="center">
  <img src="assets/icon.png" alt="KeevGO Logo" width="92" />
  <h1>KeevGO — Distributed Compute, Global VPS Relay &amp; Bare-Metal Hardware Mesh</h1>
  <p>
    <b>Zero-Dependency 1-Line <code>keevgo.exe</code> Setup • Database-Backed Global VPS Relay • 2,000-Device Scale Control Plane • 3-Tier Hybrid AI Browser • Multi-Tree Qwen 2.5 Coder • Bare-Metal UEFI Firmware</b>
  </p>
  <p>
    <code>Python 3.11+</code> • <code>PyQt6 + React WebUI</code> • <code>FastAPI WebSockets + PostgreSQL</code> • <code>Qwen 2.5 Coder 1.5B (GGUF)</code> • <code>no_std Rust UEFI (BOOTX64.EFI)</code>
  </p>
</div>

> **Project Documentation:** See [REPORT.md](./REPORT.md) for the full engineering/research report and [PPT.md](./PPT.md) for the complete slide-by-slide presentation deck.

---

## 1. Six Core Objectives

1. **Zero-Friction, Consent-First Global Onboarding & Boot Persistence:** Onboard any Windows/Linux device with a single zero-dependency command (`keevgo.exe` / `curl`), explicit user consent, Windows Task Scheduler (`ONSTART`/`ONLOGON`) + Registry persistence, and an outer `[SUPERVISOR]` crash-recovery loop.
2. **Database-Backed Global VPS Relay Across NATs:** Connect Master and Workers over `vps/relay_server.py` (`187.55.162.65`) with PostgreSQL approval persistence (`public.relay_approved_nodes`) and automatic pending-request replay when Master opens later.
3. **2,000-Device Scale & Non-Blocking Control Plane:** Prevent GUI freezes and socket floods using 250ms `QTimer` state coalescing (`gui_pyqt/web_bridge.py`), targeted `tunnel_batch` `node_id` routing, randomized reconnect jitter (`2s–30s`), and persistent mounted React tabs (`gui_pyqt/web_ui/src/App.tsx`).
4. **Strict Admin Control & Single-Instance Worker Execution:** Keep worker companion UIs (`device_agent_tab.py`, `ai_browser.py`) OFF by default (`auto_deploy_tab = False`), expose explicit Admin ON/OFF (`app.launch` / `app.stop`) controls, and block duplicate windows via Windows Named Mutexes (`CreateMutexW`) + a 5-second launch cooldown.
5. **Distributed Compute Grid & Multi-Tree AI Orchestration:** Aggregate CPU, RAM, and GPU pools (`compute_grid/grid_manager.py`) with atomic locks and mid-job failover, paired with `Qwen 2.5 Coder 1.5B`, Kahn's `DAGScheduler`, 3-tier browser fallbacks (`Playwright → CDP → Stdlib`), and live `stderr` traceback repair.
6. **Hardware-Agnostic Bare-Metal UEFI Firmware (`firmware/`):** Provide a standalone `#![no_std]` Rust `BOOTX64.EFI` covering 9 hardware domains (CPU MSRs, Silicon IDT/APIC/HPET, IOMMU, NVMe DMA + A/B OTA, brand-aware SMBus/EC sensors, GPU/Wi-Fi/xHCI/HDA, TPM 2.0 CRB + pure `Ed25519`, SMBIOS/RTC/Watchdog, `MpServices` multi-core compute, GOP frame hashing, and `smoltcp` TCP).

---

## 2. Core System Architecture

```mermaid
flowchart TB
    subgraph MASTER["Master Control Plane (gui_pyqt/ + compute_grid/ + models/)"]
        UI["React WebUI (App.tsx: Persistent Mounted Tabs)<br/>Fleet • Compute Grid • Agent Studio • Screen Wall • Models"]
        ADAPTER["WebBridgeAdapter (web_bridge.py)<br/>250ms QTimer Coalescing • Feature Gates • SwarmBridge"]
        GRID["ComputeGridManager (grid_manager.py)<br/>CPU/RAM/GPU Shard Scheduler • Atomic Locks • Failover"]
        AI["Local AI Brain (models/)<br/>Qwen 2.5 Coder 1.5B • Kahn DAGScheduler • MultiTreeExecutor"]
        UI <--> ADAPTER
        ADAPTER <--> GRID
        ADAPTER <--> AI
    end

    subgraph RELAY["Global VPS Relay & Persistence (vps/ + database/)"]
        VPS["FastAPI WebSocket Relay (vps/relay_server.py)<br/>/ws/master & /ws/worker • Targeted tunnel_batch Routing<br/>Pending Replay Queue • /dl/keevgo.exe"]
        DB["PostgreSQL / Supabase (database/supabase_client.py)<br/>public.relay_approved_nodes • Join Tokens • Devices"]
        VPS <--> DB
    end

    subgraph WORKER["Worker Devices (vps/node_runner.py + bootstrap/ + worker/)"]
        EXE["keevgo.exe Daemon<br/>Task Scheduler ONSTART/ONLOGON • [SUPERVISOR] Loop<br/>2s-30s Reconnect Jitter • SHA-256 /dl/version.json Updater"]
        POOLS["4-Pool Sandbox (bootstrap/pipeline_base.py)<br/>cpu_pool | gpu_pool | io_pool | media_pool"]
        APPS["Single-Instance Apps (app_deployer.py + instance_lock.py)<br/>Named Mutex + 5s Cooldown • app.stop<br/>device_agent_tab.py • ai_browser.py • hybrid_executor.py"]
        EXE --> POOLS --> APPS
    end

    subgraph FW["Bare-Metal Track (firmware/BOOTX64.EFI)"]
        UEFI["no_std Rust UEFI<br/>9 HW Domains • MpServices • GOP FrameHash • Ed25519 • smoltcp"]
    end

    ADAPTER <== "WSS / WS (tunnel_batch)" ==> VPS
    VPS <== "WSS / WS (2s-30s Jitter)" ==> EXE
```

---

## 3. Repository Structure

```text
KeevGO-Distributed-Compute-System/
├── Run_KeevGO.bat                  # Windows one-click Master Studio launcher
├── Open_SHAC_GUI.cmd               # .venv bootstrap & dependency verifier
├── REPORT.md                       # Full academic & engineering project report
├── PPT.md                          # Complete slide-by-slide presentation deck
├── .github/workflows/
│   └── build-keevgo.yml            # CI: builds keevgo.exe + deploys vps/ & database/
├── gui_pyqt/
│   ├── app.py                      # PyQt6 + QWebEngineView main window
│   ├── bridge.py                   # SwarmBridge (LAN TCP + app.stop + auto_deploy_tab=False)
│   ├── web_bridge.py               # WebBridgeAdapter (250ms coalescing + MasterRelayClient)
│   ├── web_ui/src/App.tsx          # React UI with persistent mounted workspace tabs
│   └── web_dist/                   # Built production Web UI assets
├── vps/
│   ├── relay_server.py             # FastAPI Global Relay + targeted tunnel_batch routing
│   ├── master_relay_client.py      # Desktop Master WebSocket relay client
│   ├── node_runner.py              # keevgo.exe CLI/daemon + Task Scheduler + [SUPERVISOR]
│   ├── instance_lock.py            # Windows Named Mutex + PID locks + stop_role
│   ├── self_updater.py             # SHA-256 /dl/version.json binary auto-updater
│   └── tunnel_codec.py             # Micro-batched compressed WebSocket framing
├── database/
│   ├── supabase_client.py          # PostgreSQL gateway + public.relay_approved_nodes
│   ├── google_auth.py              # Google OAuth PKCE desktop flow
│   └── user_control.py             # Feature flags & usage controls
├── compute_grid/
│   ├── grid_manager.py             # 2000-node pool, weighted sharding & mid-job failover
│   └── task_vcs.py                 # Task/shard version tracking
├── bootstrap/                      # Zero-install invites, 4-pool runtime, mirror & input
├── worker/                         # HybridExecutor, 3-tier AI Browser, OS & HW Inspector, AppDeployer
├── models/                         # Qwen 2.5 Coder 1.5B, DAGScheduler, MultiTreeExecutor
├── network/                        # LAN TCP/TLS server, Gatekeeper, session lock
├── security/                       # Master token SHA-256 auth
├── firmware/                       # Standalone no_std Rust x86_64 UEFI firmware (BOOTX64.EFI)
└── tests/                          # Automated scale, stability, UI, and simulation test suites
```

---

## 4. Quick Start

### Master Control Plane
```powershell
.\Run_KeevGO.bat
```

### Pair Any Windows Device (Zero Dependencies)
```cmd
curl -sL http://187.55.162.65/dl/keevgo.exe -o %TEMP%\keevgo.exe && %TEMP%\keevgo.exe connect --username kshaktisingh111 --relay http://187.55.162.65
```
Or in PowerShell:
```powershell
irm http://187.55.162.65/ps-connect/kshaktisingh111 | iex
```

---

## 5. Verification & Test Suites

```powershell
# 1. Full Python package compile check
.\.venv\Scripts\python.exe -m compileall -q database vps network security compute_grid bootstrap worker gui_pyqt models cli tests

# 2. 2000-Device Scale, Approval Persistence, Reconnect Jitter & Duplicate-Prevention Suite (7 tests)
.\.venv\Scripts\python.exe tests/test_2000_device_scale_and_edge_cases.py

# 3. Web UI TypeScript & Vite production build
cd gui_pyqt\web_ui; npx tsc --noEmit; npm run build
```
