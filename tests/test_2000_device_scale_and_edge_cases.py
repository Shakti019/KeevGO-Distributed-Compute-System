"""Automated verification for 2000-device scale, persistent approvals, reconnect jitter, and tab sync."""

import os
from pathlib import Path
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from compute_grid.grid_manager import ComputeGridManager
from vps.tunnel_codec import decode_tunnel_frame, encode_tunnel_batch


class Test2000DeviceScaleAndEdgeCases(unittest.TestCase):
    def test_persistent_relay_state_outside_vps_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["KEEVGO_RELAY_STATE_DIR"] = tmp
            try:
                import importlib
                import vps.relay_server as rs
                importlib.reload(rs)
                self.assertEqual(rs._STATE_FILE.parent, Path(tmp))
                self.assertNotEqual(rs._STATE_FILE.parent, Path(rs.__file__).resolve().parent)

                rs._APPROVED_NODES["user-test"] = {"vps-001": {"node_id": "vps-001", "name": "Node1"}}
                rs._save_relay_state()
                self.assertTrue(rs._STATE_FILE.is_file())

                rs._APPROVED_NODES.clear()
                rs._load_relay_state()
                self.assertIn("vps-001", rs._APPROVED_NODES.get("user-test", {}))
            finally:
                os.environ.pop("KEEVGO_RELAY_STATE_DIR", None)

    def test_reconnect_jitter_bounds_and_tunnel_batch_routing(self):
        from vps.node_runner import compute_reconnect_delay

        delays = [compute_reconnect_delay(a) for a in range(10) for _ in range(20)]
        self.assertTrue(all(1.0 <= d <= 30.0 for d in delays))
        self.assertGreater(len(set(delays)), 10, "Reconnect jitter must spread 2000 devices across time")

        frame = encode_tunnel_batch([
            {"type": "task_request", "node_id": "vps-1999", "task_id": "t-1", "action": "hardware.snapshot"}
        ])
        msgs = decode_tunnel_frame(frame)
        self.assertEqual(len(msgs), 1)
        self.assertEqual(msgs[0]["node_id"], "vps-1999")

    def test_compute_grid_2000_devices_sync_performance(self):
        dispatched = []
        grid = ComputeGridManager(dispatch_fn=lambda nid, act, args: dispatched.append((nid, act)) or "tid")
        nodes = [
            {
                "id": f"vps-{i:04d}",
                "name": f"Node-{i:04d}",
                "addr": "global-relay",
                "capabilities": {"cpu_cores": 8, "ram_gb": 16, "gpu_count": 1, "os": "Windows"},
            }
            for i in range(2000)
        ]
        t0 = time.monotonic()
        grid.sync_active_nodes(nodes)
        elapsed = time.monotonic() - t0
        snap = grid.get_snapshot()
        self.assertEqual(len(snap["nodes"]), 2000)
        self.assertEqual(snap["summary"]["total_cores"], 16000)
        self.assertLess(elapsed, 2.0, f"2000-node sync took too long: {elapsed:.2f}s")

    def test_web_bridge_coalescing_and_app_tsx_persistent_tabs(self):
        wb = (ROOT / "gui_pyqt" / "web_bridge.py").read_text(encoding="utf-8")
        self.assertIn("_state_emit_timer", wb)
        self.assertIn("_schedule_emit_merged_state", wb)
        self.assertIn("len(g_active) <= 10", wb)

        app_tsx = (ROOT / "gui_pyqt" / "web_ui" / "src" / "App.tsx").read_text(encoding="utf-8")
        self.assertIn('activeTab === "grid" ? "h-full w-full" : "hidden"', app_tsx)
        self.assertIn('activeTab === "studio" ? "h-full w-full" : "hidden"', app_tsx)
        self.assertIn('activeTab === "screen" ? "h-full w-full" : "hidden"', app_tsx)

    def test_db_backed_approval_survives_file_wipe_and_daemon_boot_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["KEEVGO_RELAY_STATE_DIR"] = tmp
            try:
                import importlib
                import vps.relay_server as rs
                importlib.reload(rs)

                class FakeGw:
                    class config:
                        has_db_url = True
                    saved = {}
                    def save_approved_node(self, ch, nid, meta):
                        self.saved.setdefault(ch, {})[nid] = meta
                    def remove_approved_node(self, ch, nid):
                        self.saved.get(ch, {}).pop(nid, None)
                    def load_approved_nodes(self):
                        return dict(self.saved)

                fake_gw = FakeGw()
                fake_gw.save_approved_node("user-test", "vps-999", {"node_id": "vps-999", "name": "SurviveNode", "os": "Windows"})
                rs._gw = fake_gw
                rs._APPROVED_NODES.clear()
                if rs._STATE_FILE.is_file():
                    rs._STATE_FILE.unlink()
                rs._load_relay_state()
                self.assertIn("vps-999", rs._APPROVED_NODES.get("user-test", {}))
            finally:
                os.environ.pop("KEEVGO_RELAY_STATE_DIR", None)

        nr = (ROOT / "vps" / "node_runner.py").read_text(encoding="utf-8")
        self.assertIn('"ONSTART", "ONLOGON"', nr)
        self.assertIn("[SUPERVISOR]", nr)
        self.assertIn("collect_hardware_snapshot", nr)

    def test_relay_ws_auto_reapprove_and_targeted_tunnel_batch(self):
        import asyncio
        import json
        import socket
        import threading
        import uvicorn
        import websockets
        import vps.relay_server as rs

        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()

        ch = "user-test-ws"
        rs._APPROVED_NODES.pop(ch, None)
        rs._PENDING_REQUESTS.pop(ch, None)

        cfg = uvicorn.Config(rs.app, host="127.0.0.1", port=port, log_level="error")
        srv = uvicorn.Server(cfg)
        t = threading.Thread(target=srv.run, daemon=True)
        t.start()
        for _ in range(50):
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                    break
            except OSError:
                time.sleep(0.1)

        async def _flow():
            async with websockets.connect(f"ws://127.0.0.1:{port}/ws/master/{ch}") as m_ws:
                async with websockets.connect(f"ws://127.0.0.1:{port}/ws/worker/{ch}?node_id=w1") as w1:
                    await w1.send(json.dumps({"type": "worker_join_request", "node_id": "w1", "name": "W1", "os": "Windows"}))
                    req = json.loads(await asyncio.wait_for(m_ws.recv(), 3))
                    self.assertEqual(req["type"], "worker_join_request")
                    self.assertEqual(req["node_id"], "w1")

                    await m_ws.send(json.dumps({"type": "join_approved", "node_id": "w1"}))
                    ack = json.loads(await asyncio.wait_for(w1.recv(), 3))
                    self.assertEqual(ack["type"], "join_approved")

                # Worker disconnects and reconnects: must auto-approve immediately
                async with websockets.connect(f"ws://127.0.0.1:{port}/ws/worker/{ch}?node_id=w1") as w1_again:
                    await w1_again.send(json.dumps({"type": "worker_join_request", "node_id": "w1", "name": "W1", "os": "Windows"}))
                    auto_ack = json.loads(await asyncio.wait_for(w1_again.recv(), 3))
                    self.assertEqual(auto_ack["type"], "join_approved")

                    async with websockets.connect(f"ws://127.0.0.1:{port}/ws/worker/{ch}?node_id=w2") as w2:
                        await w2.send(json.dumps({"type": "worker_join_request", "node_id": "w2", "name": "W2", "os": "Windows"}))
                        batch = encode_tunnel_batch([{"type": "task_request", "node_id": "w1", "task_id": "t99", "action": "os.telemetry"}])
                        await m_ws.send(batch)
                        got = decode_tunnel_frame(await asyncio.wait_for(w1_again.recv(), 3))
                        self.assertEqual(got[0]["task_id"], "t99")

        try:
            asyncio.run(_flow())
        finally:
            srv.should_exit = True
            t.join(timeout=3)

    def test_no_auto_launch_and_duplicate_window_prevention(self):
        import concurrent.futures
        from unittest.mock import patch
        from gui_pyqt.bridge import SwarmBridge
        from worker.app_deployer import AppBundleReceiver, _LAST_LAUNCH
        from vps.instance_lock import acquire_named_mutex, stop_role

        bridge_src = (ROOT / "gui_pyqt" / "bridge.py").read_text(encoding="utf-8")
        self.assertIn("self.auto_deploy_tab = False", bridge_src)
        self.assertIn("def stop_app(", bridge_src)

        wb_src = (ROOT / "gui_pyqt" / "web_bridge.py").read_text(encoding="utf-8")
        self.assertIn("def set_auto_deploy_tab(", wb_src)
        self.assertIn("def close_device_tab(", wb_src)
        self.assertIn("def close_ai_browser(", wb_src)

        # Named mutex must allow first acquire and block duplicate
        role = f"test_mutex_{os.getpid()}"
        self.assertTrue(acquire_named_mutex(role))
        self.assertFalse(acquire_named_mutex(role))

        # Concurrent launch_app calls for both device_agent and ai_browser must spawn at most 1 each
        with tempfile.TemporaryDirectory() as tmp:
            recv = AppBundleReceiver(apps_root=tmp)
            for app_name, fname in [("device_agent", "device_agent_tab.py"), ("ai_browser", "ai_browser.py")]:
                app_dir = Path(recv._safe_app_dir(app_name))
                (app_dir / fname).write_text("print('ok')\n", encoding="utf-8")
            _LAST_LAUNCH.clear()
            spawned = []

            def fake_spawn(cmd, cwd=None):
                spawned.append(cmd)
                return 900000 + len(spawned)

            with patch("vps.instance_lock.spawn_detached_no_window", side_effect=fake_spawn), \
                 patch("vps.instance_lock.is_role_running", return_value=False):
                with concurrent.futures.ThreadPoolExecutor(max_workers=10) as ex:
                    futs = [ex.submit(recv.launch_app, "device_agent", "device_agent_tab.py") for _ in range(10)]
                    futs += [ex.submit(recv.launch_app, "ai_browser", "ai_browser.py") for _ in range(10)]
                    [f.result() for f in futs]

            self.assertEqual(len(spawned), 2, f"Expected exactly 1 device_agent + 1 ai_browser, got {len(spawned)}")
            stop_role("device_agent")
            stop_role("ai_browser")

    def test_scanner_states_wol_rate_limit_and_2000_devices(self):
        import asyncio
        import json
        import socket
        import threading
        import uvicorn
        import websockets
        import vps.relay_server as rs
        from vps.node_runner import send_wol_magic_packet

        # 1. Verify WoL helper accepts valid MAC and rejects malformed MAC
        self.assertTrue(send_wol_magic_packet("AA:BB:CC:DD:EE:FF"))
        self.assertFalse(send_wol_magic_packet("INVALID"))

        # 2. Verify 2000-device build_scanner_snapshot speed & green/orange/red counts
        ch_2k = "user-scan-2k"
        rs._SCANNER_DEVICES[ch_2k] = {
            f"vps-{i:04d}": {
                "node_id": f"vps-{i:04d}",
                "name": f"PC-{i:04d}",
                "os": "Windows",
                "screen_locked": (i % 5 == 0),
                "last_seen": int(time.time()) if i % 3 != 0 else 100,
            }
            for i in range(2000)
        }
        t0 = time.monotonic()
        snap_2k = rs.build_scanner_snapshot(ch_2k)
        self.assertLess(time.monotonic() - t0, 1.0)
        self.assertEqual(snap_2k["counts"]["total"], 2000)
        rs._SCANNER_DEVICES.pop(ch_2k, None)

        # 3. Live WS scanner_scan -> scanner.ping -> scanner_pong -> scanner_wake -> scanner.wol
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()

        ch = "user-scan-live"
        rs._APPROVED_NODES[ch] = {"w-on": {"node_id": "w-on", "name": "OnlinePC", "os": "Windows"}}
        rs._SCANNER_DEVICES[ch] = {
            "w-off": {"node_id": "w-off", "name": "OfflinePC", "os": "Windows", "mac_addr": "11:22:33:44:55:66", "last_seen": 100}
        }
        rs._LAST_SCAN_AT.pop(ch, None)

        srv = uvicorn.Server(uvicorn.Config(rs.app, host="127.0.0.1", port=port, log_level="error"))
        t = threading.Thread(target=srv.run, daemon=True)
        t.start()
        for _ in range(50):
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                    break
            except OSError:
                time.sleep(0.1)

        async def _scan_flow():
            async with websockets.connect(f"ws://127.0.0.1:{port}/ws/master/{ch}") as m_ws:
                async with websockets.connect(f"ws://127.0.0.1:{port}/ws/worker/{ch}?node_id=w-on") as w_ws:
                    await w_ws.send(json.dumps({"type": "worker_hello", "node_id": "w-on", "name": "OnlinePC", "os": "Windows"}))
                    _ = json.loads(await asyncio.wait_for(w_ws.recv(), 3))  # join_approved
                    _ = json.loads(await asyncio.wait_for(m_ws.recv(), 3))  # worker_hello

                    await m_ws.send(json.dumps({"type": "scanner_scan"}))
                    ping = json.loads(await asyncio.wait_for(w_ws.recv(), 3))
                    self.assertEqual(ping["action"], "scanner.ping")
                    st = json.loads(await asyncio.wait_for(m_ws.recv(), 3))
                    self.assertEqual(st["type"], "scanner_state")
                    self.assertEqual(st["counts"]["online"], 1)
                    self.assertEqual(st["counts"]["offline"], 1)

                    await w_ws.send(json.dumps({"type": "scanner_pong", "node_id": "w-on", "screen_locked": True, "cpu_pct": 22.5}))
                    await m_ws.send(json.dumps({"type": "scanner_wake", "node_id": "w-off"}))
                    wol = json.loads(await asyncio.wait_for(w_ws.recv(), 3))
                    self.assertEqual(wol["action"], "scanner.wol")
                    self.assertEqual(wol["arguments"]["mac_addr"], "11:22:33:44:55:66")

        try:
            asyncio.run(_scan_flow())
        finally:
            srv.should_exit = True
            t.join(timeout=3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
