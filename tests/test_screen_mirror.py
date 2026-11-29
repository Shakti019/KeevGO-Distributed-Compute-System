"""
Tests for ScreenMirrorManager, one-time permission flow, adaptive JPEG
compression fallback, and SHACServer LimitOverrunError resilience.
"""

import asyncio
import base64
import io
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from bootstrap.pipeline_base import TaskRequest
from bootstrap.runtime_worker import ParallelComputePipeline
from bootstrap.screen_mirror import DEFAULT_MAX_B64_BYTES, ScreenMirrorManager
from network.protocol import MAX_FRAME_SIZE


class TestScreenMirrorPipeline(unittest.TestCase):
    def test_01_one_time_permission_never_loops(self):
        mgr = ScreenMirrorManager()
        calls = {"count": 0}

        def prompt_approve():
            calls["count"] += 1
            return True

        self.assertTrue(mgr.request_permission(prompt_approve))
        self.assertTrue(mgr.request_permission(prompt_approve))
        self.assertTrue(mgr.request_permission(prompt_approve))
        self.assertEqual(calls["count"], 1)

        mgr.stop_session()
        self.assertIsNone(mgr.is_approved)

        def prompt_deny():
            calls["count"] += 1
            return False

        self.assertFalse(mgr.request_permission(prompt_deny))
        self.assertFalse(mgr.request_permission(prompt_deny))
        self.assertEqual(calls["count"], 2)

    def test_02_adaptive_compression_fits_under_max_frame_size(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow not installed")

        # Create a complex 1920x1080 image that would exceed 64 KB if uncompressed
        img = Image.effect_noise((1920, 1080), 80.0).convert("RGB")
        mgr = ScreenMirrorManager(max_b64_bytes=DEFAULT_MAX_B64_BYTES)
        res = mgr.compress_pil_image(img)
        self.assertTrue(res.ok, res.error)
        self.assertLessEqual(len(res.b64_jpeg), DEFAULT_MAX_B64_BYTES)
        self.assertLess(len(res.b64_jpeg), MAX_FRAME_SIZE)

        raw = base64.b64decode(res.b64_jpeg)
        decoded = Image.open(io.BytesIO(raw))
        self.assertEqual(decoded.format, "JPEG")

    def test_03_worker_screen_start_frame_stop_lifecycle(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            worker = ParallelComputePipeline("mirror-node", workspace_root=tmp_dir)
            try:
                # 1. One-time start
                res_start = worker.submit(TaskRequest("t_start", "screen.start")).result(10)
                self.assertEqual(res_start.status, "accepted")

                # 2. Denied session blocks frames immediately without hanging
                worker.screen_mirror.set_permission(False)
                res_denied = worker.submit(TaskRequest("t_denied", "screen.frame")).result(10)
                self.assertEqual(res_denied.status, "rejected")

                # 3. Stop resets permission
                res_stop = worker.submit(TaskRequest("t_stop", "screen.stop")).result(10)
                self.assertEqual(res_stop.status, "accepted")
                self.assertIsNone(worker.screen_mirror.is_approved)
            finally:
                worker.shutdown()

    def test_04_server_survives_oversized_frame_without_crashing(self):
        from network.server import SHACServer

        async def _run():
            server = SHACServer(host="127.0.0.1", port=0)
            await server.start()
            port = server.server.sockets[0].getsockname()[1]
            try:
                reader, writer = await asyncio.open_connection("127.0.0.1", port)
                # Send > 64 KB single line (triggers LimitOverrunError on server)
                oversized = b'{"version":1,"type":"ping","payload":{"pad":"' + (b"A" * 70000) + b'"}}\n'
                writer.write(oversized)
                await writer.drain()

                reply_line = await asyncio.wait_for(reader.readline(), timeout=3.0)
                self.assertIn(b"maximum frame size", reply_line)

                # Verify connection is still alive after oversized frame
                writer.write(b'{"version":1,"type":"ping","request_id":"p1","payload":{}}\n')
                await writer.drain()
                pong_line = await asyncio.wait_for(reader.readline(), timeout=3.0)
                self.assertIn(b"pong", pong_line)

                writer.close()
                await writer.wait_closed()
            finally:
                await server.stop()

        asyncio.run(_run())


if __name__ == "__main__":
    unittest.main(verbosity=2)
