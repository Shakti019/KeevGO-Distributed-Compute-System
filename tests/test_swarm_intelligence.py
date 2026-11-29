"""
End-to-end test suite and execution loop for KeevGO Swarm Intelligence:
- Deadlock-free DAG validation (cycle detection, slot leases, resource_key mutex)
- Platform & capability decision selection (CPU vs GPU, web vs data, load balancing)
- Isolated parallel execution + context chaining across simulated devices
- Self-healing recovery loop & offline-node watchdog
- Fine-tuning dataset generation & schema verification
"""

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from bootstrap.pipeline_base import TaskRequest
from bootstrap.runtime_worker import ParallelComputePipeline
from models.agent_orchestrator import AutonomousSwarmOrchestrator
from models.dag_scheduler import (
    DAGCycleError,
    DAGScheduler,
    DAGTaskStep,
    NodeCapability,
)
from models.fine_tune_qwen import generate_swarm_training_dataset


class TestSwarmIntelligenceLoop(unittest.TestCase):
    def setUp(self):
        self.nodes = [
            NodeCapability(
                node_id="node-web",
                node_name="WinWebNode",
                os_name="windows",
                cpu_cores=8,
                cpu_workers=4,
                gpu_count=0,
                gpu_workers=1,
                ram_gb=16.0,
                tools=["node", "npm", "git", "python"],
                tags=["cpu", "web"],
            ),
            NodeCapability(
                node_id="node-gpu",
                node_name="LinuxGPUNode",
                os_name="linux",
                cpu_cores=12,
                cpu_workers=4,
                gpu_count=1,
                gpu_workers=1,
                ram_gb=32.0,
                tools=["kaggle", "python", "nvidia-smi"],
                python_packages=["pandas", "torch"],
                tags=["cpu", "gpu", "data"],
            ),
        ]

    def test_01_cycle_detection_prevents_deadlock(self):
        scheduler = DAGScheduler()
        scheduler.register_nodes(self.nodes)
        with self.assertRaises(DAGCycleError):
            scheduler.load_plan([
                DAGTaskStep("step_a", "A", "python.exec", depends_on=["step_b"]),
                DAGTaskStep("step_b", "B", "python.exec", depends_on=["step_a"]),
            ])

    def test_02_resource_key_mutex_and_slot_leases(self):
        scheduler = DAGScheduler()
        scheduler.register_nodes(self.nodes)
        scheduler.load_plan([
            DAGTaskStep("lock_1", "Shared 1", "python.exec", resource_key="repo:main"),
            DAGTaskStep("lock_2", "Shared 2", "python.exec", resource_key="repo:main"),
            DAGTaskStep("free_1", "Independent", "python.exec"),
        ])

        batch_1 = scheduler.pop_ready_dispatches()
        dispatched_ids_1 = {step.step_id for step, _, _ in batch_1}
        self.assertIn("lock_1", dispatched_ids_1)
        self.assertIn("free_1", dispatched_ids_1)
        self.assertNotIn("lock_2", dispatched_ids_1)

        scheduler.complete_step("lock_1", True, stdout="done_1")
        batch_2 = scheduler.pop_ready_dispatches()
        self.assertEqual([step.step_id for step, _, _ in batch_2], ["lock_2"])

    def test_03_platform_and_capability_decision_selection(self):
        orch = AutonomousSwarmOrchestrator()
        plan = orch.plan_steps(
            "Build a website and run Kaggle dataset analysis, then combine them.",
            self.nodes,
        )
        self.assertEqual(
            plan["topo_order"],
            ["build_website", "data_analysis", "synthesize_deliverable"],
        )

        dispatches = {step.step_id: node_id for step, node_id, _ in orch.scheduler.pop_ready_dispatches()}
        self.assertEqual(dispatches["build_website"], "node-web")
        self.assertEqual(dispatches["data_analysis"], "node-gpu")

    def test_04_parallel_isolated_execution_and_context_chaining_loop(self):
        orch = AutonomousSwarmOrchestrator()
        orch.plan_steps(
            "Build a website and analyze Kaggle data, then merge results.",
            self.nodes,
        )

        with tempfile.TemporaryDirectory() as tmp_root:
            workers = {
                "node-web": ParallelComputePipeline(
                    "WinWebNode", cpu_workers=4, gpu_workers=1,
                    workspace_root=os.path.join(tmp_root, "web"),
                ),
                "node-gpu": ParallelComputePipeline(
                    "LinuxGPUNode", cpu_workers=4, gpu_workers=1,
                    workspace_root=os.path.join(tmp_root, "gpu"),
                ),
            }
            try:
                def dispatch_fn(node_id, action, args):
                    tid = f"{node_id}_{args['step_id']}"
                    return tid

                # Autonomous execution loop
                max_rounds = 10
                rounds = 0
                while not orch.scheduler.is_finished() and rounds < max_rounds:
                    rounds += 1
                    ready = orch.scheduler.pop_ready_dispatches()
                    self.assertTrue(ready, "Scheduler stalled before completion")

                    futures = []
                    for step, node_id, chained_args in ready:
                        tid = dispatch_fn(node_id, step.action, chained_args)
                        step.task_id = tid
                        fut = workers[node_id].submit(TaskRequest(tid, step.action, chained_args))
                        futures.append((step.step_id, fut))

                    for sid, fut in futures:
                        res = fut.result(timeout=15)
                        self.assertEqual(res.status, "accepted", res.stderr)
                        orch.scheduler.complete_step(
                            sid,
                            success=True,
                            stdout=res.stdout,
                            stderr=res.stderr,
                            result=res.result,
                        )

                self.assertTrue(orch.scheduler.is_finished())
                snap = orch.scheduler.snapshot()
                self.assertEqual(snap["steps"]["synthesize_deliverable"]["status"], "completed")
                synth = orch.scheduler._steps["synthesize_deliverable"]
                self.assertIn("build_website", synth.stdout)
                self.assertIn("data_analysis", synth.stdout)

                # Verify isolated workspaces were created per task_id
                self.assertTrue(os.path.isdir(os.path.join(tmp_root, "web", "node-web_build_website")))
                self.assertTrue(os.path.isdir(os.path.join(tmp_root, "gpu", "node-gpu_data_analysis")))
            finally:
                for w in workers.values():
                    w.shutdown()

    def test_05_self_healing_and_offline_node_recovery(self):
        orch = AutonomousSwarmOrchestrator()
        orch.scheduler.register_nodes(self.nodes)
        orch.scheduler.load_plan([
            DAGTaskStep(
                step_id="eda_step",
                description="Run pandas EDA",
                action="python.exec",
                arguments={"code": "import pandas as pd\nprint(1)"},
                required_tags=["data"],
                max_retries=2,
            )
        ])

        ready = orch.scheduler.pop_ready_dispatches()
        step, node_id, _ = ready[0]
        failed = orch.scheduler.complete_step(
            step.step_id,
            success=False,
            stderr="ModuleNotFoundError: No module named 'pandas'",
            result="python exit code: 1",
        )
        repaired_args = orch.repair_failed_step(failed)
        self.assertIsNotNone(repaired_args)
        self.assertIn("pip", repaired_args["code"])
        self.assertTrue(orch.scheduler.reschedule_step(step.step_id, repaired_args))

        # Simulate assigned node going offline mid-run -> watchdog recovers & re-routes
        ready_2 = orch.scheduler.pop_ready_dispatches()
        _, assigned_2, _ = ready_2[0]
        remaining_nodes = [n for n in self.nodes if n.node_id != assigned_2]
        orch.scheduler.register_nodes(remaining_nodes)
        expired = orch.scheduler.check_timeouts_and_offline()
        self.assertEqual(len(expired), 1)
        self.assertTrue(orch.scheduler.reschedule_step(step.step_id))
        ready_3 = orch.scheduler.pop_ready_dispatches()
        self.assertEqual(ready_3[0][1], remaining_nodes[0].node_id)

    def test_06_fine_tuning_dataset_generation_and_schema(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            out_file = os.path.join(tmp_dir, "qwen_swarm_dataset.json")
            records = generate_swarm_training_dataset(out_file)
            self.assertGreaterEqual(len(records), 11)
            self.assertTrue(os.path.isfile(out_file))

            with open(out_file, "r", encoding="utf-8") as handle:
                loaded = json.load(handle)
            self.assertEqual(len(loaded), len(records))

            dag_examples = [r for r in loaded if '"tasks"' in r["output"]]
            self.assertGreaterEqual(len(dag_examples), 2)
            for ex in dag_examples:
                parsed = json.loads(ex["output"])
                self.assertIn("tasks", parsed)
                for task in parsed["tasks"]:
                    self.assertIn("step_id", task)
                    self.assertIn("action", task)
                    self.assertIn("device_pool", task)


if __name__ == "__main__":
    unittest.main(verbosity=2)
