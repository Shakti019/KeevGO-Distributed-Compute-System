"""KeevGO Global Command-Mode CLI & Outbound Relay Worker."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path
import platform
import secrets
import shutil
import sys
import urllib.request
import uuid

DEFAULT_RELAY_URL = "http://187.55.162.65"


def _ensure_installed_in_path() -> None:
    """When running as frozen keevgo.exe on Windows, self-install to %LOCALAPPDATA%\\KeevGO and add to User PATH."""
    if os.name != "nt" or not getattr(sys, "frozen", False):
        return
    try:
        exe_src = Path(sys.executable).resolve()
        install_dir = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "KeevGO"
        install_dir.mkdir(parents=True, exist_ok=True)
        exe_dst = install_dir / "keevgo.exe"
        if exe_src != exe_dst:
            shutil.copy2(exe_src, exe_dst)
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Environment", 0, winreg.KEY_READ | winreg.KEY_SET_VALUE) as k:
            try:
                cur_path, _ = winreg.QueryValueEx(k, "Path")
            except FileNotFoundError:
                cur_path = ""
            parts = [p for p in cur_path.split(";") if p.strip()]
            if str(install_dir).lower() not in [p.lower() for p in parts]:
                new_path = ";".join(parts + [str(install_dir)])
                winreg.SetValueEx(k, "Path", 0, winreg.REG_EXPAND_SZ, new_path)
                try:
                    import ctypes
                    ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, "Environment", 0x0002, 2000, None)
                except Exception:
                    pass
    except Exception:
        pass

from vps.cli_banner import (
    GREEN,
    RED,
    RESET,
    print_command_table,
    print_keevgo_banner,
    print_step,
)
from vps.node_bundle import (
    create_encrypted_bundle,
    default_bundle_dir,
    request_admin_consent,
)
from vps.self_updater import (
    check_and_apply_update,
    cleanup_old_binary,
    derive_relay_http_url,
)


def _fetch_json(url: str, method: str = "GET", body: dict | None = None) -> dict:
    import time
    import urllib.error
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"} if body is not None else {}
    last_exc: Exception | None = None
    for attempt in range(3):
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=12) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            last_exc = exc
            if exc.code in (502, 503, 504) and attempt < 2:
                time.sleep(1.5 * (attempt + 1))
                continue
            raise
        except Exception as exc:
            last_exc = exc
            if attempt < 2:
                time.sleep(1.5 * (attempt + 1))
                continue
            raise
    if last_exc:
        raise last_exc
    return {}


_KEEP_AWAKE_ACTIVE = False


def get_primary_mac() -> str:
    try:
        mac = uuid.getnode()
        if (mac >> 40) & 1:
            return ""
        return ":".join(f"{(mac >> i) & 0xFF:02X}" for i in range(40, -1, -8))
    except Exception:
        return ""


def is_screen_locked() -> bool:
    if os.name != "nt":
        return False
    try:
        import ctypes
        u32 = ctypes.windll.user32
        h = u32.OpenInputDesktop(0, False, 0x0100)
        if not h:
            return True
        u32.CloseDesktop(h)
        return False
    except Exception:
        return False


def set_keep_awake(enabled: bool) -> bool:
    global _KEEP_AWAKE_ACTIVE
    _KEEP_AWAKE_ACTIVE = bool(enabled)
    if os.name != "nt":
        return _KEEP_AWAKE_ACTIVE
    try:
        import ctypes
        ES_CONTINUOUS = 0x80000000
        ES_SYSTEM_REQUIRED = 0x00000001
        flags = (ES_CONTINUOUS | ES_SYSTEM_REQUIRED) if _KEEP_AWAKE_ACTIVE else ES_CONTINUOUS
        ctypes.windll.kernel32.SetThreadExecutionState(flags)
    except Exception:
        pass
    return _KEEP_AWAKE_ACTIVE


def send_wol_magic_packet(mac_addr: str) -> bool:
    import socket
    clean = "".join(c for c in mac_addr if c in "0123456789abcdefABCDEF")
    if len(clean) != 12:
        return False
    pkt = b"\xff" * 6 + bytes.fromhex(clean) * 16
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            s.sendto(pkt, ("255.255.255.255", 9))
            s.sendto(pkt, ("255.255.255.255", 7))
        return True
    except Exception:
        return False


def compute_reconnect_delay(attempt: int) -> float:
    """Exponential backoff with random jitter (2s..30s) to avoid 2000-node thundering herds."""
    import random
    base = min(30.0, 2.0 * (1.5 ** min(attempt, 8)))
    return round(random.uniform(base * 0.5, base), 2)


async def _run_worker_loop(relay_ws_url: str, bundle_meta: dict) -> None:
    try:
        import websockets  # type: ignore
    except ImportError:
        websockets = None  # type: ignore

    from bootstrap.runtime_worker import ParallelComputePipeline
    from worker.hardware_inspector import collect_hardware_snapshot, execute_hardware_control
    from worker.hybrid_executor import TaskRequest

    ws_dir = str(default_bundle_dir() / "workspaces")
    runtime = ParallelComputePipeline(
        node_name=platform.node(),
        workspace_root=ws_dir,
    )
    # Administrator consent was explicitly granted during keevgo connect/join
    Path(runtime.control_state_file).parent.mkdir(parents=True, exist_ok=True)
    Path(runtime.control_state_file).write_text(json.dumps({"full_control": True}), encoding="utf-8")

    node_id = bundle_meta["device_id"]
    approved_flag = default_bundle_dir() / f"approved_{node_id}.flag"
    require_approval = bool(bundle_meta.get("require_approval", False))
    approved = (not require_approval) or approved_flag.is_file()
    if approved:
        require_approval = False
    ws_url = f"{relay_ws_url.rstrip('/')}/ws/worker/{bundle_meta['channel_id']}?node_id={node_id}"
    relay_http_url = derive_relay_http_url(relay_ws_url)

    from vps.tunnel_codec import MicroBatchSender, decode_tunnel_frame, enable_tcp_nodelay

    async def _periodic_update_loop() -> None:
        while True:
            await asyncio.sleep(60)
            await asyncio.to_thread(check_and_apply_update, relay_http_url, None, True)

    update_task = asyncio.create_task(_periodic_update_loop())
    stream_task: asyncio.Task | None = None

    async def _build_hello() -> dict:
        try:
            snap = await asyncio.to_thread(collect_hardware_snapshot, ws_dir)
        except Exception:
            snap = {"gpus": [], "capabilities": {"os": platform.system(), "cpu_cores": os.cpu_count() or 1}}
        return {
            "type": "worker_join_request" if require_approval else "worker_hello",
            "node_id": node_id,
            "request_id": f"req-{node_id}",
            "name": platform.node(),
            "os": platform.system(),
            "arch": platform.machine(),
            "mac_addr": get_primary_mac(),
            "screen_locked": is_screen_locked(),
            "keep_awake": _KEEP_AWAKE_ACTIVE,
            "gpu_count": len(snap.get("gpus") or []),
            "capabilities": {
                **(snap.get("capabilities") or {}),
                "os": platform.system(),
                "gpu_count": len(snap.get("gpus") or []),
            },
            "consent_granted": True,
        }

    async def _screen_stream_loop(fps: float, max_width: int, quality: int, send_fn, can_send_fn=None) -> None:
        interval = 1.0 / max(1.0, min(8.0, fps))
        while True:
            t0 = asyncio.get_running_loop().time()
            if can_send_fn is None or can_send_fn():
                f_res = await asyncio.to_thread(
                    runtime.screen_mirror.capture_hd_frame, max_width, quality
                )
                if f_res.ok and f_res.b64_jpeg:
                    pkt = {
                        "type": "task_response",
                        "node_id": node_id,
                        "task_id": f"stream-{uuid.uuid4().hex[:8]}",
                        "action": "screen.frame",
                        "step_id": "screen_stream",
                        "status": "accepted",
                        "stdout": f_res.b64_jpeg,
                        "stderr": "",
                    }
                    await send_fn(pkt)
            elapsed = asyncio.get_running_loop().time() - t0
            await asyncio.sleep(max(0.02, interval - elapsed))

    async def _handle_task_msg(msg_obj: dict, send_fn, direct_send_fn, can_send_fn=None) -> None:
        nonlocal stream_task
        req = TaskRequest(
            task_id=str(msg_obj.get("task_id") or uuid.uuid4().hex[:8]),
            action=str(msg_obj.get("action") or "python.exec"),
            arguments=dict(msg_obj.get("arguments") or {}),
        )
        if req.action == "screen.start":
            if stream_task is not None and not stream_task.done():
                stream_task.cancel()
            fps = float(req.arguments.get("fps") or 10.0)
            max_w = int(req.arguments.get("max_width") or 1280)
            qual = int(req.arguments.get("quality") or 65)
            stream_task = asyncio.create_task(_screen_stream_loop(fps, max_w, qual, send_fn, can_send_fn))
            res_payload = {
                "type": "task_response",
                "node_id": node_id,
                "task_id": req.task_id,
                "action": req.action,
                "step_id": str(req.arguments.get("step_id") or ""),
                "status": "accepted",
                "stdout": json.dumps({"streaming": True, "fps": fps}),
                "stderr": "",
            }
        elif req.action == "screen.stop":
            if stream_task is not None and not stream_task.done():
                stream_task.cancel()
                stream_task = None
            res_payload = {
                "type": "task_response",
                "node_id": node_id,
                "task_id": req.task_id,
                "action": req.action,
                "step_id": str(req.arguments.get("step_id") or ""),
                "status": "accepted",
                "stdout": json.dumps({"streaming": False}),
                "stderr": "",
            }
        elif req.action == "device.uninstall":
            res_payload = {
                "type": "task_response",
                "node_id": node_id,
                "task_id": req.task_id,
                "action": req.action,
                "step_id": str(req.arguments.get("step_id") or ""),
                "status": "accepted",
                "stdout": json.dumps({"uninstalled": True}),
                "stderr": "",
            }
            await direct_send_fn(res_payload)
            perform_zero_trace_uninstall(exit_after=True)
            return
        elif req.action == "scanner.ping":
            import time as _t
            sent_ts = int(req.arguments.get("ts") or 0)
            now_ms = int(_t.time() * 1000)
            lat = max(0, now_ms - sent_ts) if sent_ts > 0 else 0
            cpu_pct, ram_pct = 0.0, 0.0
            try:
                import psutil  # type: ignore
                cpu_pct = float(psutil.cpu_percent(interval=None))
                ram_pct = float(psutil.virtual_memory().percent)
            except Exception:
                pass
            await send_fn({
                "type": "scanner_pong",
                "node_id": node_id,
                "name": platform.node(),
                "os": platform.system(),
                "mac_addr": get_primary_mac(),
                "screen_locked": is_screen_locked(),
                "keep_awake": _KEEP_AWAKE_ACTIVE,
                "cpu_pct": cpu_pct,
                "ram_pct": ram_pct,
                "latency_ms": lat,
            })
            return
        elif req.action == "scanner.wol":
            ok_wol = await asyncio.to_thread(send_wol_magic_packet, str(req.arguments.get("mac_addr") or ""))
            res_payload = {
                "type": "task_response",
                "node_id": node_id,
                "task_id": req.task_id,
                "action": req.action,
                "status": "accepted" if ok_wol else "rejected",
                "stdout": json.dumps({"wol_sent": ok_wol, "target": req.arguments.get("target_node_id")}),
                "stderr": "",
            }
        elif req.action == "scanner.keep_awake":
            state_ka = set_keep_awake(bool(req.arguments.get("enabled", True)))
            res_payload = {
                "type": "task_response",
                "node_id": node_id,
                "task_id": req.task_id,
                "action": req.action,
                "status": "accepted",
                "stdout": json.dumps({"keep_awake": state_ka}),
                "stderr": "",
            }
        elif req.action == "hardware.snapshot":
            res_obj = await asyncio.to_thread(collect_hardware_snapshot, ws_dir)
            res_payload = {
                "type": "task_response",
                "node_id": node_id,
                "task_id": req.task_id,
                "action": req.action,
                "step_id": "hw_snap",
                "status": "accepted",
                "stdout": json.dumps(res_obj),
                "stderr": "",
            }
        elif req.action == "hardware.control":
            ctrl_res = await asyncio.to_thread(
                execute_hardware_control,
                str(req.arguments.get("command", "")),
                dict(req.arguments.get("params") or {}),
                ws_dir,
            )
            res_payload = {
                "type": "task_response",
                "node_id": node_id,
                "task_id": req.task_id,
                "action": req.action,
                "step_id": "hw_ctrl",
                "status": "accepted" if ctrl_res.get("ok") else "rejected",
                "stdout": json.dumps(ctrl_res),
                "stderr": str(ctrl_res.get("error") or ""),
            }
        else:
            t_res = await asyncio.to_thread(runtime.execute_task, req)
            res_payload = {
                "type": "task_response",
                "node_id": node_id,
                "task_id": req.task_id,
                "action": req.action,
                "step_id": str(req.arguments.get("step_id") or ""),
                "status": t_res.status,
                "stdout": t_res.stdout,
                "stderr": t_res.stderr,
                "result": t_res.result,
            }
        await send_fn(res_payload)

    async def _dispatch_msg(msg: dict, hello: dict, send_fn, direct_send_fn, can_send_fn=None) -> str:
        nonlocal approved, require_approval
        mtype = msg.get("type")
        if mtype == "join_approved":
            approved = True
            require_approval = False
            try:
                approved_flag.parent.mkdir(parents=True, exist_ok=True)
                approved_flag.write_text("1", encoding="utf-8")
            except Exception:
                pass
            print(f"{GREEN}[APPROVED]{RESET} Gateway approved! Full compute & hardware access active.", flush=True)
            print_command_table()
            await direct_send_fn({
                "type": "worker_hello",
                "node_id": node_id,
                "name": platform.node(),
                "os": platform.system(),
                "capabilities": hello.get("capabilities") or {},
            })
            return "ok"
        if mtype == "join_rejected":
            print(f"{RED}[REJECTED]{RESET} Connection removed/rejected by Gateway operator.", flush=True)
            perform_zero_trace_uninstall(exit_after=True)
            return "rejected"
        if not approved:
            if mtype == "task_request":
                await send_fn({
                    "type": "task_response",
                    "node_id": node_id,
                    "task_id": str(msg.get("task_id") or ""),
                    "action": str(msg.get("action") or ""),
                    "status": "rejected",
                    "stdout": "",
                    "stderr": "Device pending Gateway approval.",
                })
            return "ok"
        if mtype == "task_request":
            asyncio.create_task(_handle_task_msg(msg, send_fn, direct_send_fn, can_send_fn))
        return "ok"

    async def _run_http_poll_loop(ws_retry_seconds: float = 3600.0) -> str:
        sync_url = f"{relay_http_url.rstrip('/')}/api/worker/sync/{bundle_meta['channel_id']}/{node_id}"
        hello = await _build_hello()
        outbox: list[dict] = [hello]
        last_activity = asyncio.get_running_loop().time()
        started_at = last_activity

        import http.client
        import threading
        import urllib.parse

        parsed_sync = urllib.parse.urlparse(sync_url)
        conn_lock = threading.Lock()
        conn_holder: list[Any] = [None]

        def _http_sync_post(payload_obj: dict, wait_sec: float = 0.0) -> dict:
            body_bytes = json.dumps(payload_obj).encode("utf-8")
            path = f"{parsed_sync.path}?wait={wait_sec:g}" if wait_sec > 0 else parsed_sync.path
            timeout_s = max(12.0, wait_sec + 8.0)
            headers = {"Content-Type": "application/json", "Connection": "keep-alive"}
            with conn_lock:
                for attempt in range(2):
                    conn = conn_holder[0]
                    if conn is None or getattr(conn, "timeout", None) != timeout_s:
                        if conn is not None:
                            try:
                                conn.close()
                            except Exception:
                                pass
                        cls = http.client.HTTPSConnection if parsed_sync.scheme == "https" else http.client.HTTPConnection
                        conn = cls(parsed_sync.netloc, timeout=timeout_s)
                        conn_holder[0] = conn
                    try:
                        conn.request("POST", path, body=body_bytes, headers=headers)
                        resp_obj = conn.getresponse()
                        raw_body = resp_obj.read().decode("utf-8")
                        if resp_obj.status >= 400:
                            raise RuntimeError(f"HTTP {resp_obj.status}")
                        return json.loads(raw_body) if raw_body else {}
                    except Exception:
                        try:
                            conn.close()
                        except Exception:
                            pass
                        conn_holder[0] = None
                        if attempt == 1:
                            raise
            return {}

        async def _http_enqueue(obj: dict) -> None:
            nonlocal last_activity
            outbox.append(obj)
            last_activity = asyncio.get_running_loop().time()

        async def _http_direct_send(obj: dict) -> None:
            try:
                await asyncio.to_thread(_http_sync_post, {"messages": [obj]}, 0.0)
            except Exception:
                outbox.append(obj)

        def _http_can_send() -> bool:
            return len(outbox) < 2

        announced = False
        while True:
            batch: list[dict] = []
            batch_bytes = 0
            while outbox:
                nxt = outbox[0]
                sz = len(json.dumps(nxt))
                if batch and (batch_bytes + sz) > 350_000:
                    break
                batch.append(outbox.pop(0))
                batch_bytes += sz
            now_t = asyncio.get_running_loop().time()
            use_wait = 0.0 if (batch or (now_t - last_activity) < 3.0) else 12.0
            try:
                resp = await asyncio.to_thread(_http_sync_post, {"messages": batch}, use_wait)
            except Exception:
                keep = [m for m in batch if m.get("action") != "screen.frame"]
                if keep:
                    outbox[:0] = keep
                await asyncio.sleep(2.0)
                if (asyncio.get_running_loop().time() - started_at) >= ws_retry_seconds:
                    return "retry_ws"
                continue

            if not announced:
                announced = True
                if require_approval and not approved:
                    print(f"{GREEN}[WAITING]{RESET} Sent join request via HTTP fallback ({bundle_meta['channel_id']}). Waiting for approval...", flush=True)
                else:
                    print(f"{GREEN}[ONLINE]{RESET} Connected via HTTP fallback to {relay_http_url} as {node_id}", flush=True)
                    print_command_table()

            inbound = resp.get("messages") or []
            if inbound:
                last_activity = asyncio.get_running_loop().time()
                for raw in inbound:
                    for msg in decode_tunnel_frame(raw):
                        st = await _dispatch_msg(msg, hello, _http_enqueue, _http_direct_send, _http_can_send)
                        if st == "rejected":
                            return "rejected"

            now_t = asyncio.get_running_loop().time()
            if (now_t - started_at) >= ws_retry_seconds and not outbox:
                return "retry_ws"
            poll_delay = 0.05 if (outbox or inbound) else (0.15 if (now_t - last_activity) < 3.0 else 0.05)
            await asyncio.sleep(poll_delay)

    reconnect_attempt = 0
    ws_fail_count = 0
    while True:
        if websockets is None:
            print(f"{GREEN}[FALLBACK]{RESET} 'websockets' not installed; using built-in HTTP polling transport...", flush=True)
            status = await _run_http_poll_loop(ws_retry_seconds=3600.0)
            if status == "rejected":
                update_task.cancel()
                return
            continue
        try:
            async with websockets.connect(ws_url, open_timeout=5, ping_interval=30, ping_timeout=60) as ws:
                reconnect_attempt = 0
                ws_fail_count = 0
                enable_tcp_nodelay(ws)
                hello = await _build_hello()
                await ws.send(json.dumps(hello))
                if require_approval and not approved:
                    print(f"{GREEN}[WAITING]{RESET} Sent join request to Gateway ({bundle_meta['channel_id']}). Waiting for approval...", flush=True)
                else:
                    print(f"{GREEN}[ONLINE]{RESET} Connected to Global Relay as {node_id}", flush=True)
                    print_command_table()

                ws_send_lock = asyncio.Lock()
                batch_sender = MicroBatchSender(ws.send, ws_send_lock)

                def _ws_can_send() -> bool:
                    tr = getattr(ws, "transport", None)
                    buf_busy = bool(tr is not None and tr.get_write_buffer_size() > 8192)
                    return not ws_send_lock.locked() and not buf_busy

                async def _ws_direct_send(obj: dict) -> None:
                    async with ws_send_lock:
                        await ws.send(json.dumps(obj))

                async for raw in ws:
                    for msg in decode_tunnel_frame(raw):
                        st = await _dispatch_msg(msg, hello, batch_sender.send, _ws_direct_send, _ws_can_send)
                        if st == "rejected":
                            return
        except KeyboardInterrupt:
            if stream_task is not None and not stream_task.done():
                stream_task.cancel()
            update_task.cancel()
            break
        except Exception as exc:
            if stream_task is not None and not stream_task.done():
                stream_task.cancel()
                stream_task = None
            ws_fail_count += 1
            if ws_fail_count >= 2:
                print(f"{GREEN}[FALLBACK]{RESET} WebSocket unreachable ({exc}); switching to HTTP polling transport...", flush=True)
                status = await _run_http_poll_loop()
                if status == "rejected":
                    update_task.cancel()
                    return
                ws_fail_count = 1
                continue
            delay = compute_reconnect_delay(reconnect_attempt)
            reconnect_attempt += 1
            print(f"{RED}[RECONNECT]{RESET} Relay connection dropped ({exc}); retrying in {delay}s...", flush=True)
            await asyncio.to_thread(check_and_apply_update, relay_http_url, None, True)
            await asyncio.sleep(delay)


def join_with_code(code: str, relay_http_url: str, auto_consent: bool = False) -> int:
    base = relay_http_url.rstrip("/")
    print_keevgo_banner(relay_url=base, mode="GLOBAL VPS COMMAND MODE")

    print_step(1, 5, "Resolving Join Code", code)
    try:
        token_info = _fetch_json(f"{base}/api/join-codes/{code}")
    except Exception as exc:
        print_step(1, 5, "Join Code Resolution Failed", str(exc), status="ERR")
        return 1

    channel_id = str(token_info["channel_id"])
    channel_secret = str(token_info.get("channel_secret") or "")
    owner_uid = str(token_info.get("owner_user_id") or "")
    print_step(1, 5, "Join Code Verified", f"Channel {channel_id}", status="OK")

    print_step(2, 5, "Requesting Administrator Consent")
    granted, permanent = request_admin_consent(auto_consent=auto_consent)
    if not granted:
        return 1

    device_id = f"vps-{uuid.uuid5(uuid.NAMESPACE_DNS, platform.node() + os.getcwd()).hex[:10]}"
    print_step(3, 5, "Writing Encrypted Node Bundle", "~/.keevgo/node_bundle.enc")
    bundle_path = create_encrypted_bundle(
        device_id=device_id,
        channel_id=channel_id,
        relay_url=base,
        channel_secret=channel_secret,
        owner_user_id=owner_uid,
        permanent_access=permanent,
    )
    print_step(3, 5, "Encrypted Bundle Sealed", str(bundle_path), status="OK")

    print_step(4, 5, "Probing Hardware & OS Compute Capabilities")
    from worker.hardware_inspector import collect_hardware_snapshot
    snap = collect_hardware_snapshot(str(default_bundle_dir() / "workspaces"))
    gpu_names = ", ".join(g.get("name", "GPU") for g in (snap.get("gpus") or [])) or "CPU-Only"
    print_step(
        4,
        5,
        "Hardware Probe Complete",
        f"{snap['cpu']['logical_cores']} cores · {snap['memory']['total_gb']} GB RAM · {gpu_names}",
        status="OK",
    )

    try:
        _fetch_json(
            f"{base}/api/devices/register",
            method="POST",
            body={
                "device_id": device_id,
                "owner_user_id": owner_uid,
                "hostname": platform.node(),
                "os": platform.system(),
                "arch": platform.machine(),
                "gpu_summary": gpu_names,
                "device_token_hash": hashlib.sha256(secrets.token_bytes(16)).hexdigest(),
                "permanent_access": permanent,
            },
        )
    except Exception:
        pass

    ws_base = base.replace("https://", "wss://").replace("http://", "ws://")
    print_step(5, 5, "Establishing Outbound Global Relay Tunnel", ws_base, status="OK")
    asyncio.run(
        _run_worker_loop(
            ws_base,
            {
                "device_id": device_id,
                "channel_id": channel_id,
                "permanent_access": permanent,
            },
        )
    )
    return 0


def connect_by_username(
    username: str,
    relay_http_url: str,
    auto_consent: bool = False,
    foreground: bool = False,
) -> int:
    base = relay_http_url.rstrip("/")
    print_keevgo_banner(relay_url=base, mode=f"GATEWAY CONNECT (@{username})")

    print_step(1, 5, "Resolving KeevGO Account", username)
    try:
        info = _fetch_json(f"{base}/api/resolve-user/{username}")
    except Exception as exc:
        print_step(1, 5, "Account Resolution Failed", str(exc), status="ERR")
        return 1

    channel_id = str(info["channel_id"])
    server_token = str(info.get("server_token") or "")
    owner_uid = str(info.get("owner_user_id") or "")
    print_step(1, 5, "Server Token Allocated", f"Channel {channel_id}", status="OK")

    print_step(2, 5, "Requesting Administrator Consent")
    granted, permanent = request_admin_consent(auto_consent=auto_consent)
    if not granted:
        return 1

    device_id = f"vps-{uuid.uuid5(uuid.NAMESPACE_DNS, platform.node() + os.getcwd()).hex[:10]}"
    print_step(3, 5, "Writing Encrypted Node Bundle", "~/.keevgo/node_bundle.enc")
    bundle_path = create_encrypted_bundle(
        device_id=device_id,
        channel_id=channel_id,
        relay_url=base,
        channel_secret=server_token,
        owner_user_id=owner_uid,
        permanent_access=permanent,
    )
    print_step(3, 5, "Encrypted Bundle Sealed", str(bundle_path), status="OK")

    print_step(4, 5, "Probing Hardware & OS Compute Capabilities")
    from worker.hardware_inspector import collect_hardware_snapshot
    snap = collect_hardware_snapshot(str(default_bundle_dir() / "workspaces"))
    gpu_names = ", ".join(g.get("name", "GPU") for g in (snap.get("gpus") or [])) or "CPU-Only"
    print_step(
        4,
        5,
        "Hardware Probe Complete",
        f"{snap['cpu']['logical_cores']} cores · {snap['memory']['total_gb']} GB RAM · {gpu_names}",
        status="OK",
    )

    try:
        _fetch_json(
            f"{base}/api/devices/register",
            method="POST",
            body={
                "device_id": device_id,
                "owner_user_id": owner_uid,
                "hostname": platform.node(),
                "os": platform.system(),
                "arch": platform.machine(),
                "gpu_summary": gpu_names,
                "device_token_hash": hashlib.sha256(secrets.token_bytes(16)).hexdigest(),
                "permanent_access": permanent,
            },
        )
    except Exception:
        pass

    ws_base = base.replace("https://", "wss://").replace("http://", "ws://")
    daemon_cfg = {
        "device_id": device_id,
        "channel_id": channel_id,
        "relay_ws_url": ws_base,
        "permanent_access": permanent,
        "require_approval": True,
    }
    cfg_path = default_bundle_dir() / "daemon_config.json"
    cfg_path.write_text(json.dumps(daemon_cfg, indent=2), encoding="utf-8")

    if foreground:
        print_step(5, 5, "Connecting to Gateway Approval Queue", ws_base, status="OK")
        asyncio.run(_run_worker_loop(ws_base, daemon_cfg))
        return 0

    pid = _spawn_background_daemon(permanent=permanent)
    print_step(
        5,
        5,
        "Queued for Gateway Approval (Persistent Background Daemon)",
        f"PID {pid} · You can approve anytime in KeevGO Desktop!",
        status="OK",
    )
    return 0


def _spawn_background_daemon(permanent: bool = True) -> int:
    import subprocess
    if getattr(sys, "frozen", False):
        install_exe = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "KeevGO" / "keevgo.exe"
        exe = str(install_exe if install_exe.is_file() else Path(sys.executable).resolve())
        cmd = [exe, "daemon"]
    else:
        cmd = [sys.executable, "-m", "vps.node_runner", "daemon"]

    spawn_env = dict(os.environ)
    spawn_env.pop("_MEIPASS2", None)
    spawn_env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    if os.name == "nt":
        CREATE_NO_WINDOW = 0x08000000
        install_dir = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "KeevGO"
        install_dir.mkdir(parents=True, exist_ok=True)

        # 1. Direct detached daemon launch (works even when Windows Script Host / wscript.exe is disabled)
        if getattr(sys, "frozen", False) and permanent:
            direct_cmd = f'"{cmd[0]}" daemon'
            try:
                import winreg
                with winreg.OpenKey(
                    winreg.HKEY_CURRENT_USER,
                    r"Software\Microsoft\Windows\CurrentVersion\Run",
                    0,
                    winreg.KEY_SET_VALUE,
                ) as rk:
                    winreg.SetValueEx(rk, "KeevGODaemon", 0, winreg.REG_SZ, direct_cmd)
            except Exception:
                pass
            try:
                subprocess.run(
                    ["schtasks", "/Create", "/F", "/TN", "KeevGODaemon", "/SC", "ONLOGON", "/TR", direct_cmd],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=CREATE_NO_WINDOW,
                    timeout=5,
                )
            except Exception:
                pass

        # 2. Fallback: Detached + Breakaway from CMD Job Object
        DETACHED_PROCESS = 0x00000008
        CREATE_NEW_PROCESS_GROUP = 0x00000200
        CREATE_BREAKAWAY_FROM_JOB = 0x01000000
        flags = DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW | CREATE_BREAKAWAY_FROM_JOB
        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL,
                creationflags=flags,
                close_fds=True,
                env=spawn_env,
            )
            return proc.pid
        except Exception:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL,
                creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW,
                close_fds=True,
                env=spawn_env,
            )
            return proc.pid

    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        stdin=subprocess.DEVNULL,
        start_new_session=True,
        close_fds=True,
    )
    return proc.pid


def perform_zero_trace_uninstall(exit_after: bool = False) -> None:
    """Completely remove all KeevGO connection traces, bundle, startup key, HUD/Browser, and installed binary."""
    import subprocess
    from vps.instance_lock import _kill_pid

    # 1. Kill Floating Tab & AI Browser child processes
    pids_dir = Path.home() / ".keevgo" / "pids"
    for role in ("device_agent", "ai_browser"):
        pf = pids_dir / f"{role}.pid"
        if pf.is_file():
            try:
                _kill_pid(int(pf.read_text(encoding="utf-8").strip()))
            except Exception:
                pass

    # 2. Remove Windows Startup Run entry and User PATH entry
    if os.name == "nt":
        try:
            import winreg
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Run",
                0,
                winreg.KEY_SET_VALUE,
            ) as rk:
                try:
                    winreg.DeleteValue(rk, "KeevGODaemon")
                except FileNotFoundError:
                    pass
        except Exception:
            pass
        try:
            subprocess.run(
                ["schtasks", "/Delete", "/F", "/TN", "KeevGODaemon"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=0x08000000,
                timeout=5,
            )
        except Exception:
            pass
        install_dir = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "KeevGO"
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Environment", 0, winreg.KEY_READ | winreg.KEY_SET_VALUE) as k:
                cur_path, _ = winreg.QueryValueEx(k, "Path")
                parts = [p for p in cur_path.split(";") if p.strip() and p.strip().lower() != str(install_dir).lower()]
                winreg.SetValueEx(k, "Path", 0, winreg.REG_EXPAND_SZ, ";".join(parts))
                try:
                    import ctypes
                    ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, "Environment", 0x0002, 2000, None)
                except Exception:
                    pass
        except Exception:
            pass

    # 3. Delete ~/.keevgo completely (node_bundle.enc, daemon_config.json, logs, workspaces, pids)
    bundle_dir = default_bundle_dir()
    try:
        shutil.rmtree(bundle_dir, ignore_errors=True)
    except Exception:
        pass

    # 4. Schedule silent deletion of %LOCALAPPDATA%\KeevGO (exe + vbs) after process exits
    if os.name == "nt":
        install_dir = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "KeevGO"
        if install_dir.is_dir():
            try:
                subprocess.Popen(
                    ["cmd.exe", "/c", f'ping 127.0.0.1 -n 2 >nul & rmdir /s /q "{install_dir}"'],
                    creationflags=0x08000000 | 0x00000008,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    close_fds=True,
                )
            except Exception:
                pass

    if exit_after:
        os._exit(0)


def run_daemon() -> int:
    import time
    if os.name == "nt":
        try:
            import ctypes
            hwnd = ctypes.windll.kernel32.GetConsoleWindow()
            if hwnd:
                ctypes.windll.user32.ShowWindow(hwnd, 0)
        except Exception:
            pass
    from vps.instance_lock import acquire_single_instance
    acquire_single_instance("daemon", replace=True)
    log_path = default_bundle_dir() / "daemon.log"
    try:
        log_fh = open(log_path, "a", encoding="utf-8", buffering=1)
        sys.stdout = log_fh  # type: ignore[assignment]
        sys.stderr = log_fh  # type: ignore[assignment]
    except Exception:
        pass
    cfg_path = default_bundle_dir() / "daemon_config.json"
    if not cfg_path.is_file():
        print(f"{RED}No daemon_config.json found. Run 'keevgo connect --username <user>' first.{RESET}", flush=True)
        return 1
    while True:
        try:
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            asyncio.run(_run_worker_loop(cfg["relay_ws_url"], cfg))
        except KeyboardInterrupt:
            break
        except Exception as exc:
            print(f"{RED}[SUPERVISOR]{RESET} Daemon loop crashed ({exc}); restarting in 5s...", flush=True)
            time.sleep(5)
    return 0


def main() -> int:
    import multiprocessing
    multiprocessing.freeze_support()
    cleanup_old_binary()
    _ensure_installed_in_path()
    parser = argparse.ArgumentParser(prog="keevgo", description="KeevGO Global Command-Mode Node CLI")
    sub = parser.add_subparsers(dest="cmd")

    p_conn = sub.add_parser("connect", help="Connect to your KeevGO Gateway using only --username")
    p_conn.add_argument("--username", required=True, help="KeevGO username or Google email")
    p_conn.add_argument("--relay", default=os.getenv("KEEVGO_RELAY_URL", DEFAULT_RELAY_URL))
    p_conn.add_argument("--consent", action="store_true", help="Explicitly confirm administrator consent")
    p_conn.add_argument("--foreground", action="store_true", help="Stay attached in foreground instead of daemonizing")

    p_join = sub.add_parser("join", help="Join a KeevGO Global Compute Grid with a short code")
    p_join.add_argument("code", help="Short Join Code (e.g. KV-8492)")
    p_join.add_argument("--relay", default=os.getenv("KEEVGO_RELAY_URL", DEFAULT_RELAY_URL))
    p_join.add_argument("--consent", action="store_true", help="Explicitly confirm administrator consent non-interactively")

    sub.add_parser("daemon", help="Run persistent background KeevGO node daemon")
    sub.add_parser("uninstall", help="Disconnect and remove all KeevGO files and startup entries")

    p_run_app = sub.add_parser("run-app", help="Launch bundled KeevGO floating tab or AI browser")
    p_run_app.add_argument("app_name", choices=["device_agent", "ai_browser"])
    p_run_app.add_argument("endpoint", nargs="?", default="Global Relay")
    p_run_app.add_argument("state_file", nargs="?", default=None)

    p_run_py = sub.add_parser("run-py", help="Execute a Python compute shard script inside frozen keevgo.exe")
    p_run_py.add_argument("script_path", help="Path to Python script")

    args = parser.parse_args()
    relay_url = getattr(args, "relay", None) or os.getenv("KEEVGO_RELAY_URL", DEFAULT_RELAY_URL)
    if args.cmd in ("connect", "join", "daemon"):
        check_and_apply_update(relay_url, quiet=(args.cmd == "daemon"))
    if args.cmd == "connect":
        return connect_by_username(
            args.username,
            args.relay,
            auto_consent=args.consent,
            foreground=args.foreground,
        )
    if args.cmd == "join":
        return join_with_code(args.code, args.relay, auto_consent=args.consent)
    if args.cmd == "daemon":
        return run_daemon()
    if args.cmd == "uninstall":
        perform_zero_trace_uninstall(exit_after=False)
        print(f"{GREEN}[UNINSTALLED]{RESET} All KeevGO files, encrypted bundle, and startup entries removed.")
        return 0
    if args.cmd == "run-app":
        if args.app_name == "device_agent":
            from worker.device_agent_tab import run_device_tab
            return run_device_tab(args.endpoint, args.state_file)
        from worker.ai_browser import run_ai_browser
        return run_ai_browser(args.endpoint, args.state_file)
    if args.cmd == "run-py":
        import runpy
        runpy.run_path(args.script_path, run_name="__main__")
        return 0
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
