"""10-Scenario & Anomaly Fallback Test Suite for KeevGO Hybrid AI Browser + OS Executor."""

import base64
import hashlib
import http.server
import json
import os
import shutil
import socketserver
import sys
import tempfile
import threading
import unittest

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from worker.ai_browser_engine import HybridBrowserEngine
from worker.hybrid_executor import HybridExecutor, TaskRequest
from worker.ai_browser import BG_PITCH, HybridBrowserApp, resolve_logo_paths
from models.hybrid_agent import HybridBrowserOSAgent


class _MockPortalHandler(http.server.BaseHTTPRequestHandler):
    uploaded_payloads: list[bytes] = []

    def log_message(self, fmt, *args):
        return

    def do_GET(self):
        if self.path == "/":
            body = (
                b"<html><head><title>KeevGO Portal</title></head>"
                b"<body><h1>Welcome</h1><a href='/data.csv'>Download CSV</a>"
                b"<button id='go'>Run</button></body></html>"
            )
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/data.csv":
            body = b"name,score\nalice,10\nbob,20\n"
            self.send_response(200)
            self.send_header("Content-Type", "text/csv")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/malformed":
            body = b"<html><title>Broken</title><div><span>Unclosed<a href='/ok'>Link"
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b"Not Found")

    def do_POST(self):
        if self.path == "/upload":
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            _MockPortalHandler.uploaded_payloads.append(raw)
            resp = json.dumps({"ok": True, "bytes": len(raw)}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(resp)))
            self.end_headers()
            self.wfile.write(resp)
        else:
            self.send_response(404)
            self.end_headers()


class _ThreadedHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True


class TestHybridBrowserOS10Scenarios(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp_root = tempfile.mkdtemp(prefix="keevgo_hybrid_test_")
        cls.server = _ThreadedHTTPServer(("127.0.0.1", 0), _MockPortalHandler)
        cls.port = cls.server.server_address[1]
        cls.base_url = f"http://127.0.0.1:{cls.port}"
        cls.srv_thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.srv_thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        shutil.rmtree(cls.tmp_root, ignore_errors=True)

    def _new_executor(self, prefer_tier="stdlib"):
        return HybridExecutor(
            workspace_root=os.path.join(self.tmp_root, "ws"),
            apps_root=os.path.join(self.tmp_root, "apps"),
            prefer_browser_tier=prefer_tier,
        )

    def test_01_navigate_and_extract_dom(self):
        ex = self._new_executor()
        try:
            nav = ex.execute(TaskRequest("t1", "browser.navigate", {"url": f"{self.base_url}/"}))
            self.assertEqual(nav.status, "accepted")
            data = json.loads(nav.stdout)
            self.assertEqual(data["title"], "KeevGO Portal")
            hrefs = [lnk.get("href", "") for lnk in data["links"]]
            self.assertTrue(any(h.endswith("/data.csv") for h in hrefs))

            ext = ex.execute(TaskRequest("t1b", "browser.extract", {"url": f"{self.base_url}/"}))
            self.assertEqual(ext.status, "accepted")
            self.assertIn("Welcome", ext.stdout)
        finally:
            ex.close()

    def test_02_download_python_transform_and_upload(self):
        ex = self._new_executor()
        _MockPortalHandler.uploaded_payloads.clear()
        try:
            dl = ex.execute(
                TaskRequest(
                    "t2a",
                    "browser.download",
                    {"url": f"{self.base_url}/data.csv", "filename": "downloaded.csv"},
                )
            )
            self.assertEqual(dl.status, "accepted")
            dl_info = json.loads(dl.stdout)
            dl_path = dl_info["path"]
            self.assertTrue(os.path.isfile(dl_path))

            summary_path = os.path.join(self.tmp_root, "summary.json")
            py = ex.execute(
                TaskRequest(
                    "t2b",
                    "python.exec",
                    {
                        "code": (
                            f"import csv, json\n"
                            f"rows = list(csv.DictReader(open(r'{dl_path}')))\n"
                            f"total = sum(int(r['score']) for r in rows)\n"
                            f"open(r'{summary_path}', 'w').write(json.dumps({{'total': total}}))\n"
                            f"print(total)\n"
                        )
                    },
                )
            )
            self.assertEqual(py.status, "accepted")
            self.assertEqual(py.stdout.strip(), "30")

            up = ex.execute(
                TaskRequest(
                    "t2c",
                    "browser.upload",
                    {"url": f"{self.base_url}/upload", "file_path": summary_path},
                )
            )
            self.assertEqual(up.status, "accepted")
            self.assertTrue(len(_MockPortalHandler.uploaded_payloads) >= 1)
            self.assertIn(b'"total": 30', _MockPortalHandler.uploaded_payloads[-1])
        finally:
            ex.close()

    def test_03_three_tier_browser_fallback(self):
        engine = HybridBrowserEngine(prefer_tier="auto")
        try:
            self.assertIn(engine.active_tier, ("playwright", "stdlib_with_cdp_ready", "stdlib_http"))
            stdlib_eng = HybridBrowserEngine(prefer_tier="stdlib")
            self.assertEqual(stdlib_eng.active_tier, "stdlib_http")
            res = stdlib_eng.navigate(f"{self.base_url}/")
            self.assertTrue(res["ok"])
            stdlib_eng.close()
        finally:
            engine.close()

    def test_04_invalid_url_scheme_and_404_anomaly(self):
        with self.assertRaises(ValueError):
            HybridBrowserEngine.validate_http_url("file:///etc/passwd")
        with self.assertRaises(ValueError):
            HybridBrowserEngine.validate_http_url("javascript:alert(1)")
        ex = self._new_executor()
        try:
            bad = ex.execute(TaskRequest("t4a", "browser.navigate", {"url": "file:///C:/Windows/win.ini"}))
            self.assertEqual(bad.status, "rejected")

            not_found = ex.execute(TaskRequest("t4b", "browser.navigate", {"url": f"{self.base_url}/missing"}))
            self.assertEqual(not_found.status, "rejected")
            self.assertIn("404", not_found.stderr)
        finally:
            ex.close()

    def test_05_malformed_html_dom_anomaly(self):
        ex = self._new_executor()
        try:
            res = ex.execute(TaskRequest("t5", "browser.navigate", {"url": f"{self.base_url}/malformed"}))
            self.assertEqual(res.status, "accepted")
            parsed = json.loads(res.stdout)
            hrefs = [lnk.get("href", "") for lnk in parsed["links"]]
            self.assertTrue(any(h.endswith("/ok") for h in hrefs))
        finally:
            ex.close()

    def test_06_missing_upload_and_path_traversal_anomaly(self):
        ex = self._new_executor()
        try:
            missing = ex.execute(
                TaskRequest(
                    "t6a",
                    "browser.upload",
                    {"url": f"{self.base_url}/upload", "file_path": os.path.join(self.tmp_root, "nope.txt")},
                )
            )
            self.assertEqual(missing.status, "rejected")

            traversal = ex.execute(
                TaskRequest(
                    "t6b",
                    "file.pull_chunk",
                    {"path": "../../evil.txt"},
                )
            )
            self.assertEqual(traversal.status, "rejected")
            self.assertIn("traversal", traversal.stderr.lower())
        finally:
            ex.close()

    def test_07_hybrid_os_and_browser_execution(self):
        ex = self._new_executor()
        try:
            tel = ex.execute(TaskRequest("t7a", "os.telemetry", {"use_psutil": True}))
            self.assertEqual(tel.status, "accepted")
            self.assertIn("cpu_percent", json.loads(tel.stdout))

            sh = ex.execute(TaskRequest("t7b", "shell.exec", {"command": "echo KEEVGO_HYBRID_OK"}))
            self.assertEqual(sh.status, "accepted")
            self.assertIn("KEEVGO_HYBRID_OK", sh.stdout)

            nav = ex.execute(TaskRequest("t7c", "browser.navigate", {"url": f"{self.base_url}/"}))
            self.assertEqual(nav.status, "accepted")
        finally:
            ex.close()

    def test_08_chunked_file_transfer_and_sha256_tamper_rejection(self):
        ex = self._new_executor()
        try:
            payload = b"keevgo-binary-payload-12345"
            digest = hashlib.sha256(payload).hexdigest()
            b64 = base64.b64encode(payload).decode("ascii")

            push = ex.execute(
                TaskRequest(
                    "t8",
                    "file.push_chunk",
                    {
                        "transfer_id": "tx_ok",
                        "filename": "test.bin",
                        "data": b64,
                        "idx": 0,
                        "total": 1,
                        "sha256": digest,
                    },
                )
            )
            self.assertEqual(push.status, "accepted")
            push_info = json.loads(push.stdout)
            self.assertEqual(push_info["sha256"], digest)

            pull = ex.execute(TaskRequest("t8", "file.pull_chunk", {"path": "test.bin"}))
            self.assertEqual(pull.status, "accepted")
            pull_info = json.loads(pull.stdout)
            self.assertEqual(pull_info["sha256"], digest)

            tampered = ex.execute(
                TaskRequest(
                    "t8",
                    "file.push_chunk",
                    {
                        "transfer_id": "tx_bad",
                        "filename": "bad.bin",
                        "data": b64,
                        "idx": 0,
                        "total": 1,
                        "sha256": "0" * 64,
                    },
                )
            )
            self.assertEqual(tampered.status, "rejected")
            self.assertIn("SHA-256", tampered.stderr)
        finally:
            ex.close()

    def test_09_hybrid_agent_self_healing_loop(self):
        ex = self._new_executor()
        agent = HybridBrowserOSAgent()
        try:
            bad_then_good_steps = [
                {"id": "s1", "action": "browser.navigate", "arguments": {"url": f"{self.base_url}/missing"}},
                {"id": "s2", "action": "os.telemetry", "arguments": {"use_psutil": True}},
            ]

            def healer(step, failed_res, attempt):
                return {"action": "browser.navigate", "arguments": {"url": f"{self.base_url}/"}}

            report = agent.execute_goal(
                goal="Visit portal then check OS telemetry",
                executor=ex,
                steps=bad_then_good_steps,
                max_retries=2,
                self_heal_fn=healer,
            )
            self.assertEqual(report["status"], "success")
            self.assertEqual(report["healed_steps"], 1)
            self.assertEqual(report["steps_executed"], 2)
        finally:
            ex.close()

    def test_10_ai_browser_ui_theme_logo_and_headless_mode(self):
        self.assertEqual(BG_PITCH, "#000000")
        ico, png = resolve_logo_paths()
        self.assertTrue(os.path.isfile(ico) or os.path.isfile(png))

        app = HybridBrowserApp(endpoint="127.0.0.1:8765", executor=self._new_executor(), headless=True)
        try:
            self.assertEqual(app.mode, "manual")
            self.assertEqual(app.toggle_mode(), "ai")
            res = app.execute_action("browser.navigate", {"url": f"{self.base_url}/"})
            self.assertEqual(res.status, "accepted")
            self.assertEqual(len(app.history), 1)
        finally:
            app.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
