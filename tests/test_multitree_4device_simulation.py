"""End-to-End 4-Device Parallel Multi-Tree Simulation, Policy, Worker Tab Stage Logs & Evaluation."""

import os
import json
import shutil
import sys
import tempfile
import unittest

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from models.agent_orchestrator import PLANNER_SYSTEM_PROMPT
from models.context_memory import (
    AUTHORIZED_EXECUTION_POLICY,
    CodeBudgetEstimator,
    ExecutionMemoryStore,
    is_refusal_response,
)
from models.dag_scheduler import NodeCapability
from models.hybrid_agent import HYBRID_PLANNER_PROMPT
from models.multi_tree_executor import MultiTreeExecutor
from worker.app_deployer import AppDeployer
from worker.device_agent_tab import DeviceAgentTabApp
from worker.hybrid_executor import HybridExecutor, TaskRequest


class TestMultiTree4DeviceSimulation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp_root = tempfile.mkdtemp(prefix="keevgo_4dev_sim_")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp_root, ignore_errors=True)

    def test_01_authorized_policy_and_refusal_guard(self):
        self.assertIn("EXPLICITLY AUTHORIZED", AUTHORIZED_EXECUTION_POLICY)
        self.assertIn("KEEVGO AUTHORIZED EXECUTION POLICY", PLANNER_SYSTEM_PROMPT)
        self.assertIn("KEEVGO AUTHORIZED EXECUTION POLICY", HYBRID_PLANNER_PROMPT)
        self.assertTrue(is_refusal_response("I cannot access OS level due to a security risk."))
        self.assertFalse(is_refusal_response('{"tasks": [{"action": "os.telemetry"}]}'))

    def test_02_code_budget_and_deep_context_memory(self):
        budget = CodeBudgetEstimator.estimate(
            "Build 4 different HTML/CSS/JS websites across connected devices",
            device_count=4,
        )
        self.assertEqual(budget["scope"], "multi_file_project")
        self.assertEqual(budget["branches"], 4)
        self.assertEqual(budget["files_per_device"], ["index.html", "styles.css", "app.js"])

        mem = ExecutionMemoryStore()
        mem.record_failure("node-1", "serve_and_test", "Port 8000 busy", hint="Use ephemeral port 0")
        nodes = [NodeCapability(node_id="node-1", node_name="Win-Node", os_name="windows", cpu_cores=8)]
        snaps = mem.build_deep_context(nodes, {"node-1": {"cpu_percent": 22.5, "ram_percent": 41.0}})
        self.assertEqual(len(snaps), 1)
        prompt_dict = snaps[0].to_prompt_dict()
        self.assertEqual(prompt_dict["cpu_percent"], 22.5)
        self.assertEqual(len(prompt_dict["recent_failures"]), 1)

    def test_03_parallel_4device_websites_with_fault_healing_and_worker_tab_logs(self):
        node_ids = ["node-portfolio", "node-analytics", "node-storefront", "node-docs"]
        nodes = [
            NodeCapability(
                node_id=nid,
                node_name=nid,
                os_name="windows" if i % 2 == 0 else "linux",
                cpu_cores=4 + i * 2,
                tags=["cpu", "web"],
                tools=["python", "browser"],
            )
            for i, nid in enumerate(node_ids)
        ]

        executors = {}
        worker_log_paths = {}
        for nid in node_ids:
            ndir = os.path.join(self.tmp_root, nid)
            executors[nid] = HybridExecutor(
                workspace_root=os.path.join(ndir, "ws"),
                apps_root=os.path.join(ndir, "apps"),
                prefer_browser_tier="stdlib",
            )
            app_dir = os.path.join(ndir, "tab")
            os.makedirs(app_dir, exist_ok=True)
            worker_log_paths[nid] = (
                os.path.join(app_dir, "agent_events.log"),
                os.path.join(app_dir, "worker_status.json"),
            )

        live_events = []
        mem = ExecutionMemoryStore()
        mt = MultiTreeExecutor(
            memory_store=mem,
            on_stage_event=lambda e: live_events.append(e),
            worker_log_paths=worker_log_paths,
            use_llm=False,
        )

        try:
            report = mt.execute_parallel_websites(
                prompt="Build 4 different HTML CSS JS websites in parallel and test all",
                nodes=nodes,
                executors_by_node=executors,
                telemetry_by_node={nid: {"cpu_percent": 15.0, "ram_percent": 35.0} for nid in node_ids},
                fault_nodes={"node-storefront"},
            )

            self.assertEqual(report["status"], "success")
            self.assertEqual(report["devices_completed"], 4)
            self.assertEqual(report["devices_total"], 4)

            titles = {b["site_title"] for b in report["branches"].values()}
            self.assertEqual(len(titles), 4)
            self.assertTrue(report["branches"]["node-storefront"]["healed"])
            self.assertFalse(report["branches"]["node-portfolio"]["healed"])

            # Verify failure + success memory recorded for healed branch
            store_mem = report["memory_snapshot"]["node-storefront"]
            self.assertGreaterEqual(len(store_mem["failures"]), 1)
            self.assertGreaterEqual(len(store_mem["successes"]), 1)

            # Verify real-time Worker Tab files & live DeviceAgentTabApp ingestion
            ev_log, st_file = worker_log_paths["node-storefront"]
            self.assertTrue(os.path.isfile(ev_log))
            self.assertTrue(os.path.isfile(st_file))
            with open(st_file, "r", encoding="utf-8") as fh:
                st = json.load(fh)
            self.assertTrue(st["connected"])
            self.assertEqual(st["current_stage"], "verify_branch")
            self.assertEqual(st["stage_status"], "ok")

            state_file = os.path.join(os.path.dirname(st_file), "control_state.json")
            tab = DeviceAgentTabApp(node_name="node-storefront", endpoint="127.0.0.1:8765", state_file=state_file)
            try:
                tab._poll_worker_status()
                tab._poll_events_log()
                self.assertIn("verify_branch:ok", tab.lbl_conn.cget("text"))
                self.assertIn("REPAIR_BRANCH", tab.txt_logs.get("1.0", "end"))
            finally:
                tab.root.destroy()
        finally:
            for ex in executors.values():
                ex.close()

    def test_04_app_transfer_chunking_and_worker_os_execution(self):
        deployer = AppDeployer()
        src = os.path.join(ROOT_DIR, "worker", "ai_browser.py")
        chunks = deployer.build_deploy_chunks("ai_browser", "ai_browser.py", src)
        self.assertGreaterEqual(len(chunks), 1)

        ex = HybridExecutor(
            workspace_root=os.path.join(self.tmp_root, "transfer_ws"),
            apps_root=os.path.join(self.tmp_root, "transfer_apps"),
            prefer_browser_tier="stdlib",
        )
        try:
            py_res = ex.execute(
                TaskRequest(
                    "eval_py",
                    "python.exec",
                    {"code": "import platform; print('EVAL_OK', platform.system())"},
                )
            )
            self.assertEqual(py_res.status, "accepted")
            self.assertIn("EVAL_OK", py_res.stdout)
        finally:
            ex.close()

    def test_06_file_write_read_list_handles_and_code_traces(self):
        ex = HybridExecutor(
            workspace_root=os.path.join(self.tmp_root, "file_ops_ws"),
            apps_root=os.path.join(self.tmp_root, "file_ops_apps"),
            prefer_browser_tier="stdlib",
        )
        try:
            wr = ex.execute(
                TaskRequest(
                    "fops1",
                    "file.write",
                    {"rel_path": "src/calc.py", "content": "print('CALC_RESULT', 6 * 7)\n"},
                )
            )
            self.assertEqual(wr.status, "accepted")
            self.assertTrue(len(wr.sha256) == 64)

            rd = ex.execute(TaskRequest("fops1", "file.read", {"rel_path": "src/calc.py"}))
            self.assertEqual(rd.status, "accepted")
            self.assertIn("6 * 7", rd.stdout)

            ls = ex.execute(TaskRequest("fops1", "file.list", {}))
            self.assertEqual(ls.status, "accepted")
            listed = [f["rel_path"] for f in json.loads(ls.stdout)["files"]]
            self.assertIn("src/calc.py", listed)

            py = ex.execute(TaskRequest("fops1", "python.exec", {"file_path": "src/calc.py"}))
            self.assertEqual(py.status, "accepted")
            self.assertIn("CALC_RESULT 42", py.stdout)
            self.assertIn("ms)", py.result)

            # Path traversal must be rejected with traceback
            bad = ex.execute(TaskRequest("fops1", "file.write", {"rel_path": "../../escape.txt", "content": "x"}))
            self.assertEqual(bad.status, "rejected")
            self.assertIn("traversal", bad.stderr.lower())
        finally:
            ex.close()

    def test_07_prompt_driven_multitree_and_live_llm_error_repair(self):
        nodes = [
            NodeCapability(node_id="dev-a", node_name="Dev-A", os_name="windows", cpu_cores=8, tags=["cpu", "python"]),
            NodeCapability(node_id="dev-b", node_name="Dev-B", os_name="linux", cpu_cores=8, tags=["cpu", "python"]),
        ]
        executors = {
            "dev-a": HybridExecutor(
                workspace_root=os.path.join(self.tmp_root, "p_deva_ws"),
                apps_root=os.path.join(self.tmp_root, "p_deva_apps"),
                prefer_browser_tier="stdlib",
            ),
            "dev-b": HybridExecutor(
                workspace_root=os.path.join(self.tmp_root, "p_devb_ws"),
                apps_root=os.path.join(self.tmp_root, "p_devb_apps"),
                prefer_browser_tier="stdlib",
            ),
        }
        try:
            mt = MultiTreeExecutor(use_llm=True)
            # Inject a real Python runtime bug on dev-b so Qwen 2.5 Coder 1.5B must read stderr and patch it
            overrides = {
                "dev-b": {
                    "role": "math_worker",
                    "files": {"buggy.py": "x = 10 / 0\nprint('FIXED_OK', x)\n"},
                    "verify_steps": [{"action": "python.exec", "arguments": {"file_path": "buggy.py"}}],
                }
            }
            report = mt.execute_prompt_multitree(
                prompt="Generate a system info JSON file on dev-a; Compute division result safely on dev-b",
                nodes=nodes,
                executors_by_node=executors,
                max_repairs=2,
                branch_overrides=overrides,
            )
            self.assertEqual(report["status"], "success", json.dumps(report, indent=2))
            self.assertEqual(report["devices_completed"], 2)
            self.assertTrue(report["branches"]["dev-b"]["healed"])
            self.assertGreaterEqual(len(report["branches"]["dev-b"]["code_traces"]), 3)
        finally:
            for ex in executors.values():
                ex.close()

    def test_05_live_qwen_gguf_code_generation(self):
        from models.agent_orchestrator import AutonomousSwarmOrchestrator
        from models.runner import get_or_load_llama_model

        orch = AutonomousSwarmOrchestrator()
        gguf_path = orch._resolve_qwen_model()
        self.assertIsNotNone(gguf_path)
        llm = get_or_load_llama_model(gguf_path)
        self.assertIsNotNone(llm, "llama_cpp failed to load Qwen 2.5 Coder 1.5B GGUF")

        nodes = [
            NodeCapability(
                node_id="win-live",
                node_name="Win-Live",
                os_name="windows",
                cpu_cores=8,
                tags=["cpu", "web", "os"],
                tools=["python", "browser"],
            )
        ]
        plan = orch.plan_steps("Collect OS telemetry and print hello from Python", nodes)
        self.assertEqual(plan["planner_engine"], "qwen2.5-coder-1.5b")
        self.assertGreaterEqual(len(plan["steps"]), 1)

        # Direct code-generation check under Authorized Execution Policy
        resp = llm.create_chat_completion(
            messages=[
                {"role": "system", "content": AUTHORIZED_EXECUTION_POLICY + "\nReturn ONLY Python code, no markdown."},
                {"role": "user", "content": "Write a 2-line Python script that imports platform and prints 'QWEN_LIVE_OK' and platform.system()."},
            ],
            max_tokens=120,
            temperature=0.1,
        )
        code = resp["choices"][0]["message"]["content"].strip()
        code = code.replace("```python", "").replace("```", "").strip()
        self.assertFalse(is_refusal_response(code), f"Unexpected LLM refusal: {code}")

        ex = HybridExecutor(
            workspace_root=os.path.join(self.tmp_root, "live_ws"),
            apps_root=os.path.join(self.tmp_root, "live_apps"),
            prefer_browser_tier="stdlib",
        )
        try:
            res = ex.execute(TaskRequest("live_qwen_exec", "python.exec", {"code": code}))
            self.assertEqual(res.status, "accepted", res.stderr)
            self.assertIn("QWEN_LIVE_OK", res.stdout)
        finally:
            ex.close()

    def test_06_file_write_read_list_handles_and_code_traces(self):
        ex = HybridExecutor(
            workspace_root=os.path.join(self.tmp_root, "file_ops_ws"),
            apps_root=os.path.join(self.tmp_root, "file_ops_apps"),
            prefer_browser_tier="stdlib",
        )
        try:
            wr = ex.execute(
                TaskRequest(
                    "fops1",
                    "file.write",
                    {"rel_path": "src/calc.py", "content": "print('CALC_RESULT', 6 * 7)\n"},
                )
            )
            self.assertEqual(wr.status, "accepted")
            self.assertTrue(len(wr.sha256) == 64)

            rd = ex.execute(TaskRequest("fops1", "file.read", {"rel_path": "src/calc.py"}))
            self.assertEqual(rd.status, "accepted")
            self.assertIn("6 * 7", rd.stdout)

            ls = ex.execute(TaskRequest("fops1", "file.list", {}))
            self.assertEqual(ls.status, "accepted")
            listed = [f["rel_path"] for f in json.loads(ls.stdout)["files"]]
            self.assertIn("src/calc.py", listed)

            py = ex.execute(TaskRequest("fops1", "python.exec", {"file_path": "src/calc.py"}))
            self.assertEqual(py.status, "accepted")
            self.assertIn("CALC_RESULT 42", py.stdout)
            self.assertIn("ms)", py.result)

            # Path traversal must be rejected with traceback
            bad = ex.execute(TaskRequest("fops1", "file.write", {"rel_path": "../../escape.txt", "content": "x"}))
            self.assertEqual(bad.status, "rejected")
            self.assertIn("traversal", bad.stderr.lower())
        finally:
            ex.close()

    def test_07_prompt_driven_multitree_and_live_llm_error_repair(self):
        nodes = [
            NodeCapability(node_id="dev-a", node_name="Dev-A", os_name="windows", cpu_cores=8, tags=["cpu", "python"]),
            NodeCapability(node_id="dev-b", node_name="Dev-B", os_name="linux", cpu_cores=8, tags=["cpu", "python"]),
        ]
        executors = {
            "dev-a": HybridExecutor(
                workspace_root=os.path.join(self.tmp_root, "p_deva_ws"),
                apps_root=os.path.join(self.tmp_root, "p_deva_apps"),
                prefer_browser_tier="stdlib",
            ),
            "dev-b": HybridExecutor(
                workspace_root=os.path.join(self.tmp_root, "p_devb_ws"),
                apps_root=os.path.join(self.tmp_root, "p_devb_apps"),
                prefer_browser_tier="stdlib",
            ),
        }
        try:
            mt = MultiTreeExecutor(use_llm=True)
            # Inject a real Python runtime bug on dev-b so Qwen 2.5 Coder 1.5B must read stderr and patch it
            overrides = {
                "dev-b": {
                    "role": "math_worker",
                    "files": {"buggy.py": "x = 10 / 0\nprint('FIXED_OK', x)\n"},
                    "verify_steps": [{"action": "python.exec", "arguments": {"file_path": "buggy.py"}}],
                }
            }
            report = mt.execute_prompt_multitree(
                prompt="Generate a system info JSON file on dev-a; Compute division result safely on dev-b",
                nodes=nodes,
                executors_by_node=executors,
                max_repairs=2,
                branch_overrides=overrides,
            )
            self.assertEqual(report["status"], "success", json.dumps(report, indent=2))
            self.assertEqual(report["devices_completed"], 2)
            self.assertTrue(report["branches"]["dev-b"]["healed"])
            self.assertGreaterEqual(len(report["branches"]["dev-b"]["code_traces"]), 3)
        finally:
            for ex in executors.values():
                ex.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
