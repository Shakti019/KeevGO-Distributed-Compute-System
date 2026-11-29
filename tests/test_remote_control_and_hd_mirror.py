"""
Tests for HD chunked screen mirroring, RemoteInputController, and
BootstrapGenerator Windows CMD 8191-char command length limit.
"""

import ast
import base64
import io
import json
import lzma
import os
import sys
import tempfile
from types import SimpleNamespace
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from bootstrap.bootstrap_generator import BootstrapGenerator
from bootstrap.pipeline_base import TaskRequest
from bootstrap.remote_control import RemoteInputController
from bootstrap.runtime_worker import ParallelComputePipeline
from bootstrap.screen_mirror import FrameCaptureResult, ScreenMirrorManager


class _LocalFrameAssembler:
    """Headless mirror of FrameAssembler logic for testing without PyQt6."""

    def __init__(self):
        self._buffers = {}

    def add_chunk(self, chunk_json: str):
        payload = json.loads(chunk_json)
        fid = str(payload["frame_id"])
        idx = int(payload["idx"])
        total = int(payload["total"])
        entry = self._buffers.setdefault(fid, {"total": total, "parts": {}})
        entry["parts"][idx] = payload["data"]
        if len(entry["parts"]) >= total:
            ordered = [entry["parts"][i] for i in range(total)]
            del self._buffers[fid]
            return "".join(ordered)
        return None


class TestRemoteControlAndHDMirror(unittest.TestCase):
    def test_01_remote_input_one_time_permission_and_coord_mapping(self):
        ctrl = RemoteInputController()
        calls = {"n": 0}

        def ask_yes():
            calls["n"] += 1
            return True

        self.assertTrue(ctrl.request_permission(ask_yes))
        self.assertTrue(ctrl.request_permission(ask_yes))
        self.assertEqual(calls["n"], 1)

        ctrl.stop_control()
        self.assertIsNone(ctrl.is_approved)

        px, py = ctrl.normalized_to_screen(0.5, 0.25, 1920, 1080)
        self.assertEqual(px, 960)
        self.assertEqual(py, 270)
        self.assertEqual(ctrl.normalized_to_screen(-1.0, 2.0, 1920, 1080), (0, 1079))

    def test_02_hd_frame_chunking_and_out_of_order_reassembly(self):
        # Create a 110 KB synthetic Base64 payload -> splits into 4 chunks <= 36 KB
        raw_b64 = base64.b64encode(os.urandom(82_000)).decode("ascii")
        frame = FrameCaptureResult(ok=True, b64_jpeg=raw_b64, width=1280, height=720, method="pil_hd_q78")
        chunks = ScreenMirrorManager.split_frame_chunks(frame, chunk_size=36_000)
        self.assertGreaterEqual(len(chunks), 3)
        for ch in chunks:
            self.assertLessEqual(len(ch["data"]), 36_000)

        assembler = _LocalFrameAssembler()
        # Feed chunks out of order
        for ch in reversed(chunks[1:]):
            self.assertIsNone(assembler.add_chunk(json.dumps(ch)))
        assembled = assembler.add_chunk(json.dumps(chunks[0]))
        self.assertEqual(assembled, raw_b64)

    def test_03_worker_input_start_stop_and_denied(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            worker = ParallelComputePipeline("ctrl-node", workspace_root=tmp_dir)
            try:
                r1 = worker.submit(TaskRequest("i1", "input.start")).result(10)
                self.assertEqual(r1.status, "accepted")

                worker.remote_input.set_permission(False)
                r2 = worker.submit(TaskRequest("i2", "input.mouse", {"event": "move", "nx": 0.5, "ny": 0.5})).result(10)
                self.assertEqual(r2.status, "rejected")

                r3 = worker.submit(TaskRequest("i3", "input.stop")).result(10)
                self.assertEqual(r3.status, "accepted")
                self.assertIsNone(worker.remote_input.is_approved)
            finally:
                worker.shutdown()

    def test_04_bootstrap_command_under_windows_cmd_limit(self):
        from network.channel import Channel

        ch = Channel.create("lan", "192.168.100.200:8765")
        cmd = BootstrapGenerator(ch, tls_enabled=True).generate()
        self.assertLess(len(cmd), 8191, f"Command too long for Windows CMD: {len(cmd)}")
        tok = cmd.split("'")[1]
        src = lzma.decompress(base64.b64decode(tok)).decode("utf-8")
        ast.parse(src)


if __name__ == "__main__":
    unittest.main(verbosity=2)
