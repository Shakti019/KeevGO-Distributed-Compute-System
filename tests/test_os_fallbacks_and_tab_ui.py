"""
Tests for OSController multi-tier fallbacks (without psutil), deep window controls,
and DeviceAgentTabApp (pure black theme, logo, 3 sub-tabs, live graph, logs).
"""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from worker.device_agent_tab import BG_BLACK, DeviceAgentTabApp, read_control_state
from worker.os_controller import OSController


class TestOSFallbacksAndTabUI(unittest.TestCase):
    def test_01_telemetry_fallback_without_psutil(self):
        ctrl = OSController()
        tel = ctrl.get_telemetry(use_psutil=False)
        self.assertGreaterEqual(tel["cpu_cores"], 1)
        if os.name == "nt":
            self.assertGreater(tel["ram_total_gb"], 0.0)
            self.assertGreater(tel["ram_percent"], 0.0)
        self.assertGreater(tel["disk_total_gb"], 0.0)

    def test_02_process_list_fallback_without_psutil(self):
        ctrl = OSController()
        procs = ctrl.list_processes(limit=10, use_psutil=False)
        self.assertIsInstance(procs, list)
        self.assertGreater(len(procs), 0)
        self.assertIn("pid", procs[0])
        self.assertIn("name", procs[0])

    def test_03_window_enumeration(self):
        import tkinter as tk

        ctrl = OSController()
        probe = tk.Tk()
        probe.title("KeevGO_Probe_Window")
        probe.update()
        try:
            wins = ctrl.list_windows(limit=50)
            self.assertIsInstance(wins, list)
            if os.name == "nt":
                self.assertTrue(any("KeevGO_Probe_Window" in w["title"] for w in wins))
        finally:
            probe.destroy()

    def test_04_device_agent_tab_black_theme_logo_subtabs_and_graph(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            state_file = os.path.join(tmp_dir, "control_state.json")
            app = DeviceAgentTabApp(
                node_name="test-node",
                endpoint="192.168.1.10:8765",
                state_file=state_file,
            )
            try:
                self.assertEqual(app.root.cget("bg"), BG_BLACK)
                self.assertEqual(app.tab_control.cget("bg"), BG_BLACK)
                self.assertEqual(app.wave_canvas.cget("bg"), BG_BLACK)
                self.assertIsNotNone(app._find_asset("icon.ico"))
                self.assertIsNotNone(app._find_asset("icon.png"))

                # Verify 3 separate sub-tabs: Control, Monitor & Graph, Logs
                tabs = [app.notebook.tab(t, "text") for t in app.notebook.tabs()]
                self.assertEqual(tabs, ["Control", "Monitor & Graph", "Logs"])

                # Verify animated heartbeat wave advances while connected
                phase_before = app._wave_phase
                app._animate_heartbeat()
                self.assertGreater(app._wave_phase, phase_before)
                self.assertGreater(len(app.wave_canvas.find_all()), 0)

                # Verify connection drop stops wave and schedules tab auto-close
                import json
                with open(app.status_file, "w", encoding="utf-8") as sf:
                    json.dump({"connected": False, "last_action": "dropped"}, sf)
                app._poll_worker_status()
                self.assertFalse(app.is_connected)
                self.assertTrue(app._closing_scheduled)

                # Verify Grant Full OS Control toggles state_file
                app._toggle_full_control()
                self.assertTrue(read_control_state(state_file)["full_control"])

                # Verify graph & logs update without error
                app.cpu_history.append(55.0)
                app.ram_history.append(62.0)
                app._draw_graph()
                self.assertGreater(len(app.graph_canvas.find_all()), 0)

                app._append_log("Smoke test log entry")
                log_text = app.txt_logs.get("1.0", "end")
                self.assertIn("Smoke test log entry", log_text)
            finally:
                app.root.destroy()


if __name__ == "__main__":
    unittest.main(verbosity=2)
