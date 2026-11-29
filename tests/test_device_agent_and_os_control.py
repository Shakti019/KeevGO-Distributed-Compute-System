"""
Tests for worker/ package:
- OSController telemetry, process listing, and full-control grant/revoke
- AppDeployer + AppBundleReceiver SHA-256 chunked transfer & tamper rejection
- DeviceAgentTab control_state.json integration with ParallelComputePipeline
"""

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from bootstrap.pipeline_base import TaskRequest
from bootstrap.runtime_worker import ParallelComputePipeline
from worker.app_deployer import AppBundleReceiver, AppDeployer
from worker.device_agent_tab import read_control_state, write_control_state
from worker.os_controller import OSController


class TestDeviceAgentAndOSControl(unittest.TestCase):
    def test_01_os_controller_telemetry_and_full_control(self):
        ctrl = OSController()
        self.assertFalse(ctrl.full_control_granted)
        ctrl.grant_full_control()
        self.assertTrue(ctrl.full_control_granted)

        tel = ctrl.get_telemetry()
        self.assertTrue(tel["full_control"])
        self.assertGreaterEqual(tel["cpu_cores"], 1)
        self.assertTrue(tel["hostname"])

        procs = ctrl.list_processes(limit=5)
        self.assertIsInstance(procs, list)

        ctrl.revoke_full_control()
        self.assertFalse(ctrl.full_control_granted)

    def test_02_app_deployer_chunked_transfer_and_sha256_verification(self):
        tab_path = os.path.abspath(
            os.path.join(os.path.dirname(__file__), "..", "worker", "device_agent_tab.py")
        )
        self.assertTrue(os.path.isfile(tab_path))

        with tempfile.TemporaryDirectory() as tmp_dir:
            deployer = AppDeployer(chunk_size=2_000)
            receiver = AppBundleReceiver(apps_root=tmp_dir)
            chunks = deployer.build_deploy_chunks("device_agent", "device_agent_tab.py", tab_path)
            self.assertGreaterEqual(len(chunks), 2)

            final = None
            for ch in chunks:
                final = receiver.receive_chunk(ch)
            self.assertIsNotNone(final)
            self.assertTrue(final["complete"])
            self.assertTrue(os.path.isfile(final["path"]))

            # Tampered chunk must fail SHA-256 check
            bad_chunks = deployer.build_deploy_chunks("bad_app", "bad.py", tab_path)
            bad_chunks[0]["sha256"] = "0" * 64
            with self.assertRaises(ValueError):
                for ch in bad_chunks:
                    receiver.receive_chunk(ch)

    def test_03_worker_full_control_bypasses_prompts_and_deploys_app(self):
        tab_path = os.path.abspath(
            os.path.join(os.path.dirname(__file__), "..", "worker", "device_agent_tab.py")
        )
        with tempfile.TemporaryDirectory() as tmp_root:
            ws_root = os.path.join(tmp_root, "ws")
            worker = ParallelComputePipeline("agent-node", workspace_root=ws_root)
            try:
                # Deny per-session first, then grant Full Control via control_state.json
                worker.screen_mirror.set_permission(False)
                worker.remote_input.set_permission(False)

                write_control_state(worker.control_state_file, True, "agent-node")
                self.assertTrue(read_control_state(worker.control_state_file)["full_control"])

                res_screen = worker.submit(TaskRequest("s1", "screen.start")).result(10)
                res_input = worker.submit(TaskRequest("i1", "input.start")).result(10)
                self.assertEqual(res_screen.status, "accepted")
                self.assertEqual(res_input.status, "accepted")

                # Deploy device_agent_tab.py over worker task_request
                chunks = AppDeployer(chunk_size=12_000).build_deploy_chunks(
                    "device_agent", "device_agent_tab.py", tab_path
                )
                for idx, ch in enumerate(chunks):
                    r = worker.submit(TaskRequest(f"dep_{idx}", "app.deploy_chunk", ch)).result(10)
                    self.assertEqual(r.status, "accepted", r.stderr)

                deployed_file = os.path.join(worker.app_receiver.apps_root, "device_agent", "device_agent_tab.py")
                self.assertTrue(os.path.isfile(deployed_file))

                res_tel = worker.submit(TaskRequest("tel_1", "os.telemetry")).result(10)
                self.assertEqual(res_tel.status, "accepted")
                self.assertTrue(json.loads(res_tel.stdout)["full_control"])
            finally:
                worker.shutdown()


if __name__ == "__main__":
    unittest.main(verbosity=2)
