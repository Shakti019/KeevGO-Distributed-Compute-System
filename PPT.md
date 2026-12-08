# KeevGO — Distributed Compute, Global Relay & Bare-Metal Hardware Mesh
## Presentation Slide Deck (`PPT.md`)

---

## Slide 1 — Title Slide
**KeevGO: Zero-Install Distributed Compute, Global VPS Relay & Bare-Metal Hardware Mesh**
- **Stack:** Python 3.11+ • PyQt6 + React/TypeScript • FastAPI WebSockets • PostgreSQL • Qwen 2.5 Coder 1.5B (GGUF) • `no_std` Rust UEFI
- **Core Idea:** Turn any Windows, Linux, macOS, or bare-metal `x86_64` PC into a consent-driven, self-healing compute node in 1 command.

> **Speaker Notes:** Introduce KeevGO as a unified distributed compute and automation platform that solves both global NAT traversal and bare-metal hardware control.

---

## Slide 2 — Problem Statement
**Why Existing Distributed Compute & Remote Control Tools Fail on Everyday Devices:**
- **Setup Friction:** Clusters (Ray, Kubernetes, SSH/Ansible) require uniform OS images, open ports, and manual dependency installs.
- **NAT & Firewall Barriers:** Laptops behind home/office Wi-Fi cannot accept inbound Master connections.
- **Fragile State & Reconnects:** VPS restarts wipe in-memory approvals; 2,000 devices reconnecting at once create a thundering herd.
- **UI Lag & Duplicate Popups:** Uncontrolled auto-launching spawns duplicate windows; unmounting UI tabs kills active page state.

> **Speaker Notes:** Highlight the real-world gap between data-center clusters and heterogeneous laptops/PCs.

---

## Slide 3 — Research Gaps & Motivation
- **Gap 1:** Can a **single zero-dependency binary** (`keevgo.exe`) onboard any PC with explicit consent and survive reboots + sleep/wake?
- **Gap 2:** How do we maintain **persistent device approvals** across VPS updates and scale to **2,000 concurrent WebSockets** without freezing the Master GUI?
- **Gap 3:** How can local LLMs (`Qwen 2.5 Coder 1.5B`) execute multi-device workflows reliably across machines with missing tools (`Playwright`, `psutil`)?
- **Gap 4:** How do we probe and control deep silicon hardware (CPU MSRs, NVMe DMA, TPM 2.0, GOP) safely across any PC brand?

---

## Slide 4 — Six Core Objectives
1. **Zero-Friction Global Onboarding:** 1-command `keevgo.exe` / `curl` setup with consent, Task Scheduler `ONSTART`/`ONLOGON` persistence, and `[SUPERVISOR]` crash recovery.
2. **Database-Backed Global VPS Relay:** Persistent Master-Worker WebSocket routing (`187.55.162.65`) with PostgreSQL approval storage and offline pending-request replay.
3. **2,000-Device Scale & Non-Blocking UI:** 250ms coalesced state updates, targeted `tunnel_batch` routing, `2s–30s` reconnect jitter, and persistent mounted UI tabs.
4. **Strict Admin Control & Single-Instance Locking:** Default-OFF worker apps (`auto_deploy_tab = False`), remote `app.stop`, Windows Named Mutexes, and 5s launch cooldown.
5. **Compute Grid & Multi-Tree AI Orchestration:** Weighted CPU/RAM/GPU shard scheduling with failover + `Qwen 2.5 Coder 1.5B` DAG execution and `stderr` self-repair.
6. **Hardware-Agnostic Bare-Metal UEFI Firmware:** `no_std` Rust `BOOTX64.EFI` covering 9 hardware domains with hypervisor/brand edge-case fallbacks.

---

## Slide 5 — System Architecture Overview
- **Master Control Plane (`gui_pyqt/`):** PyQt6 + `QWebEngineView` React UI, `WebBridgeAdapter`, `ComputeGridManager`, `MasterRelayClient`.
- **Global Relay (`vps/` + `database/`):** FastAPI WebSocket relay + `nginx` + PostgreSQL (`public.relay_approved_nodes`).
- **Worker Runtime (`vps/node_runner.py`, `bootstrap/`, `worker/`):** 4 execution pools (`cpu`, `gpu`, `io`, `media`), `HybridExecutor`, 3-tier AI Browser, OS & Hardware Inspector.
- **Bare-Metal Track (`firmware/`):** Standalone `x86_64-unknown-uefi` `BOOTX64.EFI`.

---

## Slide 6 — Global VPS Relay & Approval Persistence
- **Outbound Tunneling:** Workers connect outbound to `ws://187.55.162.65/ws/worker/{channel_id}` (no port forwarding needed).
- **Zero-Loss Approvals:** `join_approved` persists to `public.relay_approved_nodes` in PostgreSQL + `data/relay_state.json`.
- **Offline Pending Replay:** Devices connecting while Master is offline are cached and immediately flashed in **Gatekeeper Access Approvals** when Master opens.
- **Targeted `tunnel_batch`:** Relay decodes `node_id` inside compressed batches so tasks never broadcast to unintended nodes.

---

## Slide 7 — Always-Running Worker Daemon (`keevgo.exe`)
- **Zero-Dependency Install:** Downloaded directly from `/dl/keevgo.exe` via standalone `curl` / `irm` (with static white Netlify install page).
- **Boot & Sleep Resilience:**
  - Windows Task Scheduler `KeevGODaemon` (`ONSTART` / `ONLOGON`) + `HKCU\...\Run` backup.
  - Outer `[SUPERVISOR]` crash-guard loop + safe hardware-snapshot fallback after sleep/wake.
  - Auto-updates safely via SHA-256 `/dl/version.json`.

---

## Slide 8 — 2,000-Device Scale & UI Synchronization
- **Reconnect Jitter (`2s–30s`):** Prevents 2,000-node thundering herds after VPS restarts.
- **250ms State Coalescing:** `QTimer` batches fleet updates instead of serializing 2,000 nodes per WebSocket event.
- **On-Demand App Deployment:** Skips automatic tab/snapshot floods above 10 nodes.
- **Persistent Mounted Tabs (`App.tsx`):** CSS `hidden` tab switching keeps `Fleet`, `Grid`, `Studio`, `Screen`, and `Models` live without unmounting.

---

## Slide 9 — Duplicate Prevention & Admin ON/OFF Control
- **Root Cause Solved:** Eliminated automatic `deploy_device_tab()` popups and race conditions that opened multiple tabs/browsers.
- **3-Layer Lock:**
  1. `auto_deploy_tab = False` by default (Admin clicks **Tab**/**Web** or **Close** via `app.stop`).
  2. Thread-locked 5s cooldown + immediate PID write in `AppBundleReceiver.launch_app()`.
  3. OS-level Windows Named Mutex (`CreateMutexW`) inside `device_agent_tab.py` & `ai_browser.py`.

---

## Slide 10 — Distributed Compute Grid & Multi-Tree AI
- **Compute Grid (`compute_grid/grid_manager.py`):** Aggregates CPU cores, RAM, and GPUs; atomic shard locking; automatic mid-job failover.
- **4-Pool Sandbox (`bootstrap/pipeline_base.py`):** Isolates `cpu_pool`, `gpu_pool`, `io_pool`, `media_pool` inside `.shac_workspaces/<task_id>/`.
- **Multi-Tree AI (`models/`):** `Qwen 2.5 Coder 1.5B` + Kahn's `DAGScheduler` + live `stderr` traceback repair + 3-tier Browser (`Playwright → CDP → Stdlib`).

---

## Slide 11 — Bare-Metal UEFI Firmware (`firmware/BOOTX64.EFI`)
- **Pure `#![no_std]` Rust UEFI:** Runs directly on `x86_64` silicon with zero host OS overhead.
- **9 Hardware Domains:** CPU MSRs (with `Hypervisor=true` `#GP` guards), Silicon (`IDT`, `HPET`, `IOAPIC`, `VT-x/SVM`), `IOMMU` (`DMAR`/`IVRS`), NVMe DMA + A/B OTA, Brand-aware SMBus/EC sensors (`Dell`/`HP`/`Lenovo`), GPU/Wi-Fi/xHCI/HDA, TPM 2.0 CRB + pure `Ed25519`, SMBIOS/RTC/Watchdog.
- **Multi-Core & Network:** `MpServices` parallel compute + GOP framebuffer hashing + `smoltcp` bare-metal TCP.

---

## Slide 12 — Verification & Test Results
- **Edge-Case & Scale Suite (`test_2000_device_scale_and_edge_cases.py`):** **7/7 passed (`15.822s`)** — including **2,000-node / 16,000-core** `ComputeGridManager` sync, DB approval persistence, live `uvicorn` WebSocket auto-reapproval, targeted `tunnel_batch`, and 10+10 concurrent duplicate-launch suppression.
- **Codebase Checks:** `compileall` (0 errors), `tsc --noEmit` & `vite build` (0 errors).
- **Live VPS (`187.55.162.65`):** `/health` (`db_connected: true`), `/dl/version.json`, and live pending-approval WebSocket replay (`PENDING_REPLAY_OK`) verified.
- **QEMU/OVMF Boot:** Verified `BOOTX64.EFI` (`Cores=4`, `Ed25519=true`, `AEAD=true`, `DMA_Q=true`, `OTA_AB=true`, live VPS `200 OK`).

---

## Slide 13 — Conclusion & Future Work
- **Summary:** Built and verified a production-ready, consent-first distributed compute mesh with persistent VPS routing, 2,000-device UI/scale hardening, AI multi-tree orchestration, and a bare-metal UEFI hardware foundation.
- **Future Work:** Blue-green zero-downtime `nginx` relay reloads, full `BOOTX64.EFI` WebSocket worker integration, and `aarch64` ARM64 support.
