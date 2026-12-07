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


if __name__ == "__main__":
    unittest.main(verbosity=2)
