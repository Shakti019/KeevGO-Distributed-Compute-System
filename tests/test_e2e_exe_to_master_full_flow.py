"""High-level E2E test: Worker <-> VPS Relay <-> MasterRelayClient <-> Scanner <-> Restart Recovery."""

import asyncio
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import threading
import time
import unittest
import uvicorn
import websockets

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bootstrap.runtime_worker import ParallelComputePipeline
from vps.master_relay_client import MasterRelayClient
from vps.node_runner import compute_reconnect_delay, send_wol_magic_packet
from vps.tunnel_codec import MicroBatchSender, decode_tunnel_frame
from worker.hardware_inspector import collect_hardware_snapshot
from worker.hybrid_executor import TaskRequest


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def _wait_port(port: int) -> None:
    for _ in range(50):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                return
        except OSError:
            time.sleep(0.1)


class TestE2EExeToMasterFullFlow(unittest.TestCase):
    def test_complete_flow_controls_scanner_and_vps_restart_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["KEEVGO_RELAY_STATE_DIR"] = tmp
            try:
                import importlib
                import vps.relay_server as rs
                importlib.reload(rs)

                port = _free_port()
                ch = "user-e2e-flow"
                rs._APPROVED_NODES.pop(ch, None)
                rs._PENDING_REQUESTS.pop(ch, None)
                rs._SCANNER_DEVICES.pop(ch, None)

                # 1. Start Relay Server #1
                srv1 = uvicorn.Server(uvicorn.Config(rs.app, host="127.0.0.1", port=port, log_level="error"))
                t1 = threading.Thread(target=srv1.run, daemon=True)
                t1.start()
                _wait_port(port)

                task_responses = []
                scanner_states = []
                nodes_changed = threading.Event()

                master = MasterRelayClient(
                    on_nodes_changed=lambda: nodes_changed.set(),
                    on_task_response=lambda resp: task_responses.append(resp),
                    on_log=lambda lvl, msg: None,
                    on_scanner_state=lambda st: scanner_states.append(st),
                )

                ws_dir = str(Path(tmp) / "ws")
                runtime = ParallelComputePipeline(node_name="E2E-PC", workspace_root=ws_dir)
                Path(runtime.control_state_file).parent.mkdir(parents=True, exist_ok=True)
                Path(runtime.control_state_file).write_text(json.dumps({"full_control": True}), encoding="utf-8")

                worker_approved = threading.Event()
                worker_stop = threading.Event()
                worker_reconnects = []

                async def _run_sim_worker():
                    node_id = "vps-e2e001"
                    attempt = 0
                    while not worker_stop.is_set():
                        try:
                            async with websockets.connect(
                                f"ws://127.0.0.1:{port}/ws/worker/{ch}?node_id={node_id}",
                                ping_interval=30,
                                ping_timeout=60,
                            ) as ws:
                                attempt = 0
                                worker_reconnects.append(time.monotonic())
                                lock = asyncio.Lock()
                                sender = MicroBatchSender(ws.send, lock)
                                await ws.send(json.dumps({
                                    "type": "worker_join_request",
                                    "node_id": node_id,
                                    "request_id": f"req-{node_id}",
                                    "name": "E2E-PC",
                                    "os": "Windows",
                                    "mac_addr": "AA:BB:CC:DD:EE:FF",
                                    "screen_locked": False,
                                    "keep_awake": False,
                                    "capabilities": {"os": "Windows", "cpu_cores": 4, "gpu_count": 0},
                                }))
                                while not worker_stop.is_set():
                                    try:
                                        raw = await asyncio.wait_for(ws.recv(), timeout=0.3)
                                    except asyncio.TimeoutError:
                                        continue
                                    for msg in decode_tunnel_frame(raw):
                                        mt = msg.get("type")
                                        if mt == "join_approved":
                                            worker_approved.set()
                                            await ws.send(json.dumps({
                                                "type": "worker_hello",
                                                "node_id": node_id,
                                                "name": "E2E-PC",
                                                "os": "Windows",
                                                "mac_addr": "AA:BB:CC:DD:EE:FF",
                                                "capabilities": {"os": "Windows", "cpu_cores": 4, "gpu_count": 0},
                                            }))
                                        elif mt == "task_request":
                                            act = msg.get("action")
                                            tid = msg.get("task_id", "")
                                            if act == "scanner.ping":
                                                await sender.send({
                                                    "type": "scanner_pong",
                                                    "node_id": node_id,
                                                    "name": "E2E-PC",
                                                    "os": "Windows",
                                                    "mac_addr": "AA:BB:CC:DD:EE:FF",
                                                    "screen_locked": False,
                                                    "keep_awake": True,
                                                    "cpu_pct": 12.5,
                                                    "ram_pct": 40.0,
                                                    "latency_ms": 5,
                                                })
                                            elif act == "hardware.snapshot":
                                                snap = collect_hardware_snapshot(ws_dir)
                                                await sender.send({
                                                    "type": "task_response",
                                                    "node_id": node_id,
                                                    "task_id": tid,
                                                    "action": act,
                                                    "status": "accepted",
                                                    "stdout": json.dumps(snap),
                                                    "stderr": "",
                                                })
                                            elif act == "python.exec":
                                                req = TaskRequest(task_id=tid, action=act, arguments=msg.get("arguments") or {})
                                                res = runtime.execute_task(req)
                                                await sender.send({
                                                    "type": "task_response",
                                                    "node_id": node_id,
                                                    "task_id": tid,
                                                    "action": act,
                                                    "status": res.status,
                                                    "stdout": res.stdout,
                                                    "stderr": res.stderr,
                                                })
                                            elif act == "scanner.wol":
                                                ok = send_wol_magic_packet(str((msg.get("arguments") or {}).get("mac_addr") or ""))
                                                await sender.send({
                                                    "type": "task_response",
                                                    "node_id": node_id,
                                                    "task_id": tid,
                                                    "action": act,
                                                    "status": "accepted" if ok else "rejected",
                                                    "stdout": json.dumps({"wol": ok}),
                                                    "stderr": "",
                                                })
                        except Exception:
                            if worker_stop.is_set():
                                break
                            _ = compute_reconnect_delay(attempt)
                            attempt += 1
                            await asyncio.sleep(0.3)

                wt = threading.Thread(target=lambda: asyncio.run(_run_sim_worker()), daemon=True)
                wt.start()

                # Wait until worker connects while Master is still offline (approval queued!)
                for _ in range(40):
                    if "vps-e2e001" in rs._PENDING_REQUESTS.get(ch, {}):
                        break
                    time.sleep(0.1)
                self.assertIn("vps-e2e001", rs._PENDING_REQUESTS.get(ch, {}))

                # 2. Start Master -> receives pending approval -> approves
                master.start("e2e-flow", f"http://127.0.0.1:{port}")
                for _ in range(40):
                    if master.get_pending_nodes():
                        break
                    time.sleep(0.1)
                self.assertEqual(len(master.get_pending_nodes()), 1)
                self.assertTrue(master.approve_node("vps-e2e001"))
                self.assertTrue(worker_approved.wait(timeout=4))

                # 3. Test hardware.snapshot & python.exec controls
                master.send_task("vps-e2e001", "hardware.snapshot", {"step_id": "hw_snap"})
                master.send_task("vps-e2e001", "python.exec", {"code": "print(21 * 2)"})
                for _ in range(50):
                    if len(task_responses) >= 2:
                        break
                    time.sleep(0.1)
                actions = {r["action"]: r for r in task_responses}
                self.assertIn("hardware.snapshot", actions)
                self.assertIn("cpu", json.loads(actions["hardware.snapshot"]["stdout"]))
                self.assertIn("python.exec", actions)
                self.assertIn("42", actions["python.exec"]["stdout"])

                # 4. Test Scanner broadcast + WoL
                master.request_scanner_scan()
                for _ in range(30):
                    if scanner_states:
                        break
                    time.sleep(0.1)
                self.assertGreaterEqual(len(scanner_states), 1)
                self.assertEqual(scanner_states[-1]["counts"]["online"], 1)

                # 5. Simulate VPS Restart (Relay #1 stops, memory wiped, Relay #2 loads persisted state!)
                worker_approved.clear()
                srv1.should_exit = True
                t1.join(timeout=3)

                rs._APPROVED_NODES.clear()
                rs._PENDING_REQUESTS.clear()
                rs._load_relay_state()
                self.assertIn("vps-e2e001", rs._APPROVED_NODES.get(ch, {}))

                srv2 = uvicorn.Server(uvicorn.Config(rs.app, host="127.0.0.1", port=port, log_level="error"))
                t2 = threading.Thread(target=srv2.run, daemon=True)
                t2.start()
                _wait_port(port)

                # Worker must auto-reconnect & auto-reapprove without manual Approve!
                self.assertTrue(worker_approved.wait(timeout=6), "Worker did not auto-reapprove after VPS restart")

                worker_stop.set()
                master.stop()
                srv2.should_exit = True
                t2.join(timeout=3)
                wt.join(timeout=3)
            finally:
                os.environ.pop("KEEVGO_RELAY_STATE_DIR", None)

    def test_http_polling_fallback_when_websocket_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["KEEVGO_RELAY_STATE_DIR"] = tmp
            os.environ["KEEVGO_BUNDLE_DIR"] = str(Path(tmp) / "bundle")
            try:
                import importlib
                import urllib.request
                import vps.relay_server as rs
                import vps.node_runner as nr
                importlib.reload(rs)

                port = _free_port()
                ch = "user-http-fb"
                rs._APPROVED_NODES.pop(ch, None)
                rs._PENDING_REQUESTS.pop(ch, None)
                rs._SCANNER_DEVICES.pop(ch, None)
                rs._HTTP_WORKERS.pop(ch, None)
                rs._HTTP_OUTBOX.pop(ch, None)

                srv = uvicorn.Server(uvicorn.Config(rs.app, host="127.0.0.1", port=port, log_level="error"))
                t_srv = threading.Thread(target=srv.run, daemon=True)
                t_srv.start()
                _wait_port(port)

                task_responses = []
                scanner_states = []
                master = MasterRelayClient(
                    on_nodes_changed=lambda: None,
                    on_task_response=lambda resp: task_responses.append(resp),
                    on_log=lambda lvl, msg: None,
                    on_scanner_state=lambda st: scanner_states.append(st),
                )
                master.start("http-fb", f"http://127.0.0.1:{port}")

                orig_ws_connect = websockets.connect

                def _blocked_ws_connect(url, *args, **kwargs):
                    if "/ws/worker/" in str(url):
                        raise OSError("Simulated firewall blocking ws://")
                    return orig_ws_connect(url, *args, **kwargs)

                websockets.connect = _blocked_ws_connect
                worker_loop_ref = {}

                def _run_real_worker():
                    loop = asyncio.new_event_loop()
                    asyncio.set_event_loop(loop)
                    worker_loop_ref["loop"] = loop
                    task = loop.create_task(
                        nr._run_worker_loop(
                            f"ws://127.0.0.1:{port}",
                            {"device_id": "vps-http01", "channel_id": ch, "require_approval": True},
                        )
                    )
                    worker_loop_ref["task"] = task
                    try:
                        loop.run_until_complete(task)
                    except asyncio.CancelledError:
                        pass
                    finally:
                        loop.close()

                wt = threading.Thread(target=_run_real_worker, daemon=True)
                wt.start()

                try:
                    # Wait for worker to fall back to HTTP polling and submit join request
                    for _ in range(80):
                        if master.get_pending_nodes():
                            break
                        time.sleep(0.1)
                    pending = master.get_pending_nodes()
                    self.assertEqual(len(pending), 1)
                    self.assertEqual(pending[0]["node_id"], "vps-http01")

                    # Approve over Master -> delivered via HTTP outbox
                    self.assertTrue(master.approve_node("vps-http01"))
                    for _ in range(50):
                        if any((n.get("id") or n.get("node_id")) == "vps-http01" for n in master.get_active_nodes()):
                            break
                        time.sleep(0.1)
                    self.assertTrue(any((n.get("id") or n.get("node_id")) == "vps-http01" for n in master.get_active_nodes()))

                    # Verify /health sees the HTTP-polling worker
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=3) as r:
                        health = json.loads(r.read().decode("utf-8"))
                    self.assertGreaterEqual(health["workers"], 1)

                    # Execute hardware.snapshot & python.exec over HTTP fallback
                    master.send_task("vps-http01", "hardware.snapshot", {"step_id": "hw_snap"})
                    master.send_task("vps-http01", "python.exec", {"code": "print(7 * 6)"})
                    for _ in range(60):
                        if len(task_responses) >= 2:
                            break
                        time.sleep(0.1)
                    actions = {r["action"]: r for r in task_responses}
                    self.assertIn("hardware.snapshot", actions)
                    self.assertIn("cpu", json.loads(actions["hardware.snapshot"]["stdout"]))
                    self.assertIn("python.exec", actions)
                    self.assertIn("42", actions["python.exec"]["stdout"])

                    # Scanner scan over HTTP fallback
                    master.request_scanner_scan()
                    for _ in range(40):
                        if scanner_states and scanner_states[-1]["counts"]["online"] >= 1:
                            break
                        time.sleep(0.1)
                    self.assertGreaterEqual(scanner_states[-1]["counts"]["online"], 1)

                    # Verify universal self-healing bootstrap endpoints & Python bundle zip
                    import io, zipfile
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/dl/keevgo_bundle.zip", timeout=5) as r:
                        zdata = r.read()
                    with zipfile.ZipFile(io.BytesIO(zdata), "r") as zf:
                        names = set(zf.namelist())
                    self.assertIn("vps/node_runner.py", names)
                    self.assertIn("worker/hardware_inspector.py", names)
                    self.assertIn("bootstrap/runtime_worker.py", names)

                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/ps-connect/kshaktisingh111", timeout=5) as r:
                        ps_txt = r.read().decode("utf-8")
                    self.assertIn("Stop-Process -Name keevgo", ps_txt)
                    self.assertIn("/dl/keevgo_bundle.zip", ps_txt)

                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/cmd-connect/kshaktisingh111", timeout=5) as r:
                        cmd_txt = r.read().decode("utf-8")
                    self.assertIn("taskkill /F /IM keevgo.exe", cmd_txt)
                    self.assertIn("/ps-connect/kshaktisingh111", cmd_txt)

                    # Verify reconnected Master immediately sees active HTTP-polling worker in Fleet
                    master2 = MasterRelayClient(
                        on_nodes_changed=lambda: None,
                        on_task_response=lambda resp: None,
                        on_log=lambda lvl, msg: None,
                    )
                    master2.start("http-fb", f"http://127.0.0.1:{port}")
                    try:
                        for _ in range(40):
                            if any((n.get("id") or n.get("node_id")) == "vps-http01" for n in master2.get_active_nodes()):
                                break
                            time.sleep(0.1)
                        self.assertTrue(any((n.get("id") or n.get("node_id")) == "vps-http01" for n in master2.get_active_nodes()))
                    finally:
                        master2.stop()
                finally:
                    websockets.connect = orig_ws_connect
                    if "loop" in worker_loop_ref and "task" in worker_loop_ref:
                        try:
                            worker_loop_ref["loop"].call_soon_threadsafe(worker_loop_ref["task"].cancel)
                        except Exception:
                            pass
                    master.stop()
                    srv.should_exit = True
                    t_srv.join(timeout=3)
                    wt.join(timeout=3)
            finally:
                os.environ.pop("KEEVGO_RELAY_STATE_DIR", None)
                os.environ.pop("KEEVGO_BUNDLE_DIR", None)


if __name__ == "__main__":
    unittest.main(verbosity=2)
