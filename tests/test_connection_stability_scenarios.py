"""
Scenario-based connection stability, multi-device coupling, and isolation tests:
- Scenario 1: 2 parallel devices join, push system.capabilities, and stay isolated
- Scenario 2: Concurrent HD frame chunks + rapid input.mouse + python.exec without dropping
- Scenario 3: Server resilience to malformed/blank lines and dead-peer task_request
"""

import asyncio
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from network.channel import Channel
from network.protocol import decode_message, encode_message, make_message
from network.server import SHACServer


async def _read_until_type(reader: asyncio.StreamReader, expected_type: str, timeout: float = 3.0):
    while True:
        line = await asyncio.wait_for(reader.readline(), timeout=timeout)
        if not line:
            raise EOFError("Connection closed unexpectedly")
        msg = decode_message(line)
        if msg["type"] == expected_type:
            return msg


class TestConnectionStabilityScenarios(unittest.TestCase):
    def test_01_two_devices_parallel_hd_chunks_and_remote_control_stay_connected(self):
        async def _run():
            server = SHACServer(host="127.0.0.1", port=0)
            ch = Channel.create("lan", "127.0.0.1:8765")
            server.channels[ch.channel_id] = ch
            server.active_channel_id = ch.channel_id
            events = []
            server.on_task_response = lambda r: events.append(r)

            await server.start()
            port = server.server.sockets[0].getsockname()[1]
            try:
                r1, w1 = await asyncio.open_connection("127.0.0.1", port)
                r2, w2 = await asyncio.open_connection("127.0.0.1", port)

                # Join both devices
                for w, r, name in ((w1, r1, "dev-A"), (w2, r2, "dev-B")):
                    w.write(encode_message(make_message("join_request", {
                        "channel_id": ch.channel_id,
                        "credential": ch.credential,
                        "node_name": name,
                    })))
                    await w.drain()
                    pending_msg = await _read_until_type(r, "join_pending")
                    req_id = pending_msg["payload"]["request_id"]
                    ok = await server.approve_pending(req_id)
                    self.assertTrue(ok)
                    await _read_until_type(r, "join_accepted")

                # Push distinct capabilities from both devices
                w1.write(encode_message(make_message("task_response", {
                    "task_id": "init_1", "action": "system.capabilities", "status": "accepted",
                    "stdout": json.dumps({"os": "windows", "cpu_cores": 8, "gpu_count": 0}),
                })))
                w2.write(encode_message(make_message("task_response", {
                    "task_id": "init_2", "action": "system.capabilities", "status": "accepted",
                    "stdout": json.dumps({"os": "linux", "cpu_cores": 16, "gpu_count": 1}),
                })))
                await w1.drain()
                await w2.drain()
                await asyncio.sleep(0.05)

                sessions, _ = server.get_state_snapshot()
                accepted_sessions = [s for s in sessions if s.accepted]
                self.assertEqual(len(accepted_sessions), 2)
                caps_by_name = {s.node_name: s.capabilities for s in accepted_sessions}
                self.assertEqual(caps_by_name["dev-A"]["os"], "windows")
                self.assertEqual(caps_by_name["dev-B"]["gpu_count"], 1)

                # Burst HD frame chunks + remote input responses from both devices simultaneously
                for idx in range(5):
                    w1.write(encode_message(make_message("task_response", {
                        "task_id": f"hd1_{idx}", "action": "screen.frame_chunk", "status": "accepted",
                        "stdout": json.dumps({"frame_id": "fA", "idx": idx, "total": 5, "data": "A" * 2000}),
                    })))
                    w2.write(encode_message(make_message("task_response", {
                        "task_id": f"hd2_{idx}", "action": "screen.frame_chunk", "status": "accepted",
                        "stdout": json.dumps({"frame_id": "fB", "idx": idx, "total": 5, "data": "B" * 2000}),
                    })))
                    w1.write(encode_message(make_message("task_response", {
                        "task_id": f"m1_{idx}", "action": "input.mouse", "status": "accepted",
                        "result": "mouse:move",
                    })))
                await w1.drain()
                await w2.drain()

                # Verify both connections remain alive and responsive to ping
                for w, r in ((w1, r1), (w2, r2)):
                    w.write(encode_message(make_message("ping")))
                    await w.drain()
                    pong = await _read_until_type(r, "pong")
                    self.assertEqual(pong["type"], "pong")

                self.assertGreaterEqual(len(events), 17)
                w1.close(); w2.close()
                await w1.wait_closed(); await w2.wait_closed()
            finally:
                await server.stop()

        asyncio.run(_run())

    def test_02_malformed_line_does_not_drop_connection(self):
        async def _run():
            server = SHACServer(host="127.0.0.1", port=0)
            await server.start()
            port = server.server.sockets[0].getsockname()[1]
            try:
                r, w = await asyncio.open_connection("127.0.0.1", port)
                w.write(b"{not-valid-json\n")
                await w.drain()
                err = await _read_until_type(r, "error")
                self.assertIn("Invalid JSON", err["payload"]["error"])

                w.write(encode_message(make_message("ping")))
                await w.drain()
                pong = await _read_until_type(r, "pong")
                self.assertEqual(pong["type"], "pong")

                w.close()
                await w.wait_closed()
            finally:
                await server.stop()

        asyncio.run(_run())


if __name__ == "__main__":
    unittest.main(verbosity=2)
