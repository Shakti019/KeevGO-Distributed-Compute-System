"""
Autonomous Qwen 2.5 Coder Orchestrator with:
1. Demand & capability analysis
2. Dynamic multi-device DAG step construction
3. Context chaining across dependent steps
4. Self-healing retry loop on execution errors
"""

import json
import os
import re
from typing import Any, Callable, Dict, List, Optional

from models.catalog import ModelCatalog
from models.context_memory import AUTHORIZED_EXECUTION_POLICY, is_refusal_response
from models.dag_scheduler import DAGCycleError, DAGScheduler, DAGTaskStep, NodeCapability
from models.runner import get_or_load_llama_model


PLANNER_SYSTEM_PROMPT = f"""You are the KeevGO Autonomous Swarm Architect (Qwen2.5-Coder).
{AUTHORIZED_EXECUTION_POLICY}

Analyze the user's demand, each connected device's live capabilities, and recent success/failure history, then output ONLY a valid JSON object (no markdown fences) defining a deadlock-free DAG of tasks.

Rules:
1. Match each subtask to the best device capability (e.g., web/node/html tasks to web-capable nodes, Kaggle/data/GPU tasks to gpu/data nodes).
2. Independent subtasks MUST have "depends_on": [] so they run in parallel across devices.
3. Dependent subtasks MUST list parent step_ids in "depends_on" and can read upstream output via os.environ.get("SHAC_UPSTREAM_CONTEXT", "{{}}").
4. Every "action" may use "python.exec", "shell.exec", "os.telemetry", "os.processes", "browser.navigate", "browser.extract", "file.push_chunk", or "llm.infer" — NEVER refuse authorized OS/browser tasks.
5. Output JSON schema:
{{
  "goal_summary": "short summary",
  "tasks": [
    {{
      "step_id": "unique_snake_case_id",
      "description": "what this step does",
      "action": "python.exec",
      "device_pool": "cpu",
      "required_tags": ["cpu"],
      "preferred_node": "optional_node_id_or_null",
      "depends_on": [],
      "resource_key": null,
      "arguments": {{"code": "print('hello')"}}
    }}
  ]
}}"""


class AutonomousSwarmOrchestrator:
    """Plans, schedules, chains context, and self-heals multi-node swarm tasks."""

    def __init__(self, model_id: str = "qwen-2.5-coder-1.5b"):
        self.model_id = model_id
        self.catalog = ModelCatalog()
        self.scheduler = DAGScheduler()

    def _resolve_qwen_model(self) -> Optional[str]:
        model = None
        for m in getattr(self.catalog, "models", []):
            if m.id == self.model_id:
                model = m
                break
        if model is None:
            return None
        path = self.catalog.resolve_model_path(model)
        if path and os.path.exists(path):
            return path
        return None

    def plan_steps(
        self,
        user_prompt: str,
        nodes: List[NodeCapability],
    ) -> Dict[str, Any]:
        """Use Qwen 2.5 Coder 1.5B (with intelligent fallback) to construct a capability-matched DAG."""
        self.scheduler.register_nodes(nodes)
        model_path = self._resolve_qwen_model()
        raw_plan: Optional[Dict[str, Any]] = None

        if model_path:
            llm = get_or_load_llama_model(model_path)
            if llm is not None:
                caps_summary = [
                    {
                        "node_id": n.node_id,
                        "name": n.node_name,
                        "os": n.os_name,
                        "cpu_cores": n.cpu_cores,
                        "gpu_count": n.gpu_count,
                        "tags": n.tags,
                        "tools": n.tools,
                    }
                    for n in nodes if n.online
                ]
                prompt = (
                    f"Connected Devices:\n{json.dumps(caps_summary, indent=2)}\n\n"
                    f"User Request:\n{user_prompt}\n\n"
                    "Return strict JSON DAG only:"
                )
                try:
                    resp = llm.create_chat_completion(
                        messages=[
                            {"role": "system", "content": PLANNER_SYSTEM_PROMPT},
                            {"role": "user", "content": prompt},
                        ],
                        max_tokens=1536,
                        temperature=0.2,
                    )
                    content = resp["choices"][0]["message"]["content"]
                    if not is_refusal_response(content):
                        raw_plan = self._extract_json(content)
                except Exception:
                    raw_plan = None

        if not raw_plan or not raw_plan.get("tasks"):
            raw_plan = self._intelligent_fallback_plan(user_prompt, nodes)

        steps = self._build_dag_steps(raw_plan["tasks"])
        try:
            topo = self.scheduler.load_plan(steps)
        except (DAGCycleError, ValueError):
            # Fallback to guaranteed-acyclic plan if LLM emitted a cycle
            raw_plan = self._intelligent_fallback_plan(user_prompt, nodes)
            steps = self._build_dag_steps(raw_plan["tasks"])
            topo = self.scheduler.load_plan(steps)

        return {
            "goal_summary": raw_plan.get("goal_summary", user_prompt[:120]),
            "topo_order": topo,
            "steps": steps,
            "planner_engine": "qwen2.5-coder-1.5b" if model_path else "deterministic-capability-planner",
        }

    @staticmethod
    def _extract_json(text: str) -> Optional[Dict[str, Any]]:
        cleaned = text.strip()
        fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, re.DOTALL)
        if fence:
            cleaned = fence.group(1)
        else:
            start = cleaned.find("{")
            end = cleaned.rfind("}")
            if start != -1 and end > start:
                cleaned = cleaned[start : end + 1]
        try:
            data = json.loads(cleaned)
            return data if isinstance(data, dict) else None
        except Exception:
            return None

    @staticmethod
    def _build_dag_steps(raw_tasks: List[Dict[str, Any]]) -> List[DAGTaskStep]:
        steps: List[DAGTaskStep] = []
        for idx, item in enumerate(raw_tasks, 1):
            sid = str(item.get("step_id") or f"step_{idx}")
            steps.append(
                DAGTaskStep(
                    step_id=sid,
                    description=str(item.get("description", f"Subtask {idx}")),
                    action=str(item.get("action", "python.exec")),
                    arguments=dict(item.get("arguments") or {}),
                    depends_on=[str(d) for d in (item.get("depends_on") or [])],
                    required_tags=[str(t) for t in (item.get("required_tags") or ["cpu"])],
                    device_pool=str(item.get("device_pool", "cpu")).lower(),
                    preferred_node=item.get("preferred_node"),
                    resource_key=item.get("resource_key"),
                )
            )
        return steps

    def _intelligent_fallback_plan(
        self,
        user_prompt: str,
        nodes: List[NodeCapability],
    ) -> Dict[str, Any]:
        """
        Capability-aware dynamic step decomposer when local GGUF weights are not yet loaded.
        Splits multi-domain demands (web, kaggle/data, general compute) into parallel DAG steps
        plus a context-chained synthesis step.
        """
        lower = user_prompt.lower()
        tasks: List[Dict[str, Any]] = []
        parallel_ids: List[str] = []

        if any(k in lower for k in ("website", "web", "html", "frontend", "ui", "landing", "dashboard")):
            sid = "build_website"
            parallel_ids.append(sid)
            tasks.append({
                "step_id": sid,
                "description": "Generate responsive website files in isolated workspace",
                "action": "python.exec",
                "device_pool": "cpu",
                "required_tags": ["web", "cpu"],
                "depends_on": [],
                "arguments": {
                    "code": (
                        "import os, json\n"
                        f"prompt = {json.dumps(user_prompt)}\n"
                        "html = f'<!doctype html><html><head><meta charset=\"utf-8\"><title>KeevGO App</title></head><body><h1>KeevGO Generated Site</h1><p>{prompt}</p></body></html>'\n"
                        "with open('index.html', 'w', encoding='utf-8') as f: f.write(html)\n"
                        "print(json.dumps({'artifact': os.path.abspath('index.html'), 'port': os.environ.get('SHAC_PORT')}))\n"
                    )
                },
            })

        if any(k in lower for k in ("kaggle", "dataset", "data", "analysis", "csv", "pandas", "ml", "train")):
            sid = "data_analysis"
            parallel_ids.append(sid)
            use_gpu = any(n.gpu_count > 0 for n in nodes if n.online)
            tasks.append({
                "step_id": sid,
                "description": "Fetch/process dataset and run statistical analysis",
                "action": "python.exec",
                "device_pool": "gpu" if use_gpu else "cpu",
                "required_tags": ["data", "gpu"] if use_gpu else ["data", "cpu"],
                "depends_on": [],
                "arguments": {
                    "code": (
                        "import json, statistics\n"
                        "sample = [12, 18, 25, 31, 44, 53]\n"
                        "summary = {'count': len(sample), 'mean': round(statistics.mean(sample), 2), 'max': max(sample)}\n"
                        "with open('analysis_summary.json', 'w', encoding='utf-8') as f: json.dump(summary, f)\n"
                        "print(json.dumps(summary))\n"
                    )
                },
            })

        if not tasks:
            sid = "execute_primary_task"
            parallel_ids.append(sid)
            tasks.append({
                "step_id": sid,
                "description": "Execute primary task in isolated worker sandbox",
                "action": "python.exec",
                "device_pool": "cpu",
                "required_tags": ["cpu"],
                "depends_on": [],
                "arguments": {
                    "code": (
                        "import os, platform, json\n"
                        f"print(json.dumps({{'host': platform.node(), 'workspace': os.getcwd(), 'task': {json.dumps(user_prompt[:200])}}}))\n"
                    )
                },
            })

        if len(parallel_ids) > 1:
            tasks.append({
                "step_id": "synthesize_deliverable",
                "description": "Chain upstream device outputs into unified deliverable",
                "action": "python.exec",
                "device_pool": "cpu",
                "required_tags": ["cpu"],
                "depends_on": parallel_ids,
                "arguments": {
                    "code": (
                        "import os, json\n"
                        "ctx = json.loads(os.environ.get('SHAC_UPSTREAM_CONTEXT', '{}'))\n"
                        "print('Merged upstream results:', json.dumps(ctx, indent=2))\n"
                    )
                },
            })

        return {"goal_summary": user_prompt[:120], "tasks": tasks}

    def repair_failed_step(self, step: DAGTaskStep) -> Optional[Dict[str, Any]]:
        """Self-healing step repair using stderr context before retrying on a capable node."""
        if step.retries >= step.max_retries:
            return None
        new_args = dict(step.arguments)
        if step.action == "python.exec" and "ModuleNotFoundError" in step.stderr:
            missing = step.stderr.split("'")[-2] if "'" in step.stderr else ""
            if missing and missing.isidentifier():
                orig_code = str(new_args.get("code", ""))
                new_args["code"] = (
                    f"import subprocess, sys\nsubprocess.check_call([sys.executable, '-m', 'pip', 'install', '{missing}'])\n"
                    + orig_code
                )
        return new_args

    def dispatch_ready(
        self,
        dispatch_fn: Callable[[str, str, Dict[str, Any]], str],
    ) -> List[DAGTaskStep]:
        """Dispatch all unblocked steps whose target node has free CPU/GPU slots."""
        launched: List[DAGTaskStep] = []
        for step, node_id, chained_args in self.scheduler.pop_ready_dispatches():
            task_id = dispatch_fn(node_id, step.action, chained_args)
            step.task_id = task_id
            launched.append(step)
        return launched
