"""Hybrid AI Browser + Deep OS Agent Planner & Self-Healing Executor.

Uses local Qwen 2.5 Coder 1.5B (via llama_cpp when available) with a clean
deterministic fallback planner to convert natural-language goals into multi-step
Browser + OS + Python + File-Transfer plans and execute them with anomaly recovery.
"""

from __future__ import annotations

import json
import re
import time
from typing import Any, Callable, Dict, List, Optional

from worker.hybrid_executor import HybridExecutor, TaskRequest, TaskResult
from models.context_memory import AUTHORIZED_EXECUTION_POLICY, is_refusal_response

try:
    from models.agent_orchestrator import _resolve_qwen_model, get_or_load_llama_model
except Exception:
    _resolve_qwen_model = None
    get_or_load_llama_model = None


HYBRID_PLANNER_PROMPT = (
    f"{AUTHORIZED_EXECUTION_POLICY}\n\n"
    "You are KeevGO Hybrid Browser & OS Agent. Output ONLY a JSON array of steps. "
    "Each step must have: id (str), action (one of browser.navigate, browser.search, "
    "browser.click, browser.type, browser.eval_js, browser.extract, browser.download, "
    "browser.upload, os.telemetry, os.processes, os.windows, os.launch, python.exec, "
    "shell.exec, file.push_chunk, file.pull_chunk), arguments (dict), depends_on (list)."
)


class HybridBrowserOSAgent:
    """Plans and executes combined Browser + OS tasks with anomaly self-healing."""

    def __init__(self, model_path: Optional[str] = None):
        self.model_path = model_path or (_resolve_qwen_model() if _resolve_qwen_model else "")

    def _plan_with_llm(self, goal: str) -> Optional[List[Dict[str, Any]]]:
        if not self.model_path or get_or_load_llama_model is None:
            return None
        llm = get_or_load_llama_model(self.model_path)
        if llm is None:
            return None
        try:
            resp = llm.create_chat_completion(
                messages=[
                    {"role": "system", "content": HYBRID_PLANNER_PROMPT},
                    {"role": "user", "content": goal},
                ],
                temperature=0.1,
                max_tokens=700,
            )
            raw = resp["choices"][0]["message"]["content"].strip()
            if is_refusal_response(raw):
                return None
            match = re.search(r"\[.*\]", raw, re.DOTALL)
            if not match:
                return None
            parsed = json.loads(match.group(0))
            return parsed if isinstance(parsed, list) and parsed else None
        except Exception:
            return None

    def plan_goal(self, goal: str) -> List[Dict[str, Any]]:
        """Generate an ordered list of HybridExecutor steps from a user goal."""
        llm_plan = self._plan_with_llm(goal)
        if llm_plan:
            return llm_plan
        return self._deterministic_plan(goal)

    def _deterministic_plan(self, goal: str) -> List[Dict[str, Any]]:
        clauses = [c.strip() for c in re.split(r"\s*(?:->|;|\bthen\b)\s*", goal) if c.strip()]
        if not clauses:
            clauses = [goal.strip()]

        steps: List[Dict[str, Any]] = []
        prev_id: Optional[str] = None

        for idx, clause in enumerate(clauses, start=1):
            step_id = f"step_{idx}"
            low = clause.lower()
            deps = [prev_id] if prev_id else []

            url_match = re.search(r"https?://[^\s\"']+", clause)
            if low.startswith("python:"):
                action, args = "python.exec", {"code": clause.split(":", 1)[1].strip()}
            elif low.startswith("shell:"):
                action, args = "shell.exec", {"command": clause.split(":", 1)[1].strip()}
            elif "upload" in low and url_match:
                path_match = re.search(r"(?:upload|file)\s+([^\s\"']+)", clause, re.IGNORECASE)
                action = "browser.upload"
                args = {
                    "url": url_match.group(0),
                    "file_path": path_match.group(1) if path_match else "",
                }
            elif "download" in low and url_match:
                action, args = "browser.download", {"url": url_match.group(0)}
            elif ("navigate" in low or "open" in low or "fetch" in low) and url_match:
                action, args = "browser.navigate", {"url": url_match.group(0)}
            elif "extract" in low:
                action, args = "browser.extract", {"url": url_match.group(0)} if url_match else {}
            elif "telemetry" in low or "cpu" in low or "ram" in low:
                action, args = "os.telemetry", {"use_psutil": True}
            elif "process" in low:
                action, args = "os.processes", {"limit": 15}
            elif url_match:
                action, args = "browser.navigate", {"url": url_match.group(0)}
            else:
                q = re.sub(r"^(search|find)\s+", "", clause, flags=re.IGNORECASE).strip()
                action, args = "browser.search", {"query": q, "max_results": 5}

            steps.append({"id": step_id, "action": action, "arguments": args, "depends_on": deps})
            prev_id = step_id

        return steps

    def execute_goal(
        self,
        goal: str,
        executor: Optional[HybridExecutor] = None,
        steps: Optional[List[Dict[str, Any]]] = None,
        max_retries: int = 2,
        self_heal_fn: Optional[Callable[[Dict[str, Any], TaskResult, int], Optional[Dict[str, Any]]]] = None,
    ) -> Dict[str, Any]:
        """Execute a multi-step Browser + OS plan with anomaly detection and self-healing."""
        own_executor = executor is None
        exec_inst = executor or HybridExecutor()
        plan = steps if steps is not None else self.plan_goal(goal)

        results: List[Dict[str, Any]] = []
        healed_count = 0
        overall_ok = True

        try:
            for step in plan:
                step_id = str(step.get("id") or f"step_{len(results) + 1}")
                action = str(step["action"])
                args = dict(step.get("arguments") or {})

                attempt = 0
                res: Optional[TaskResult] = None
                while attempt <= max_retries:
                    attempt += 1
                    res = exec_inst.execute(
                        TaskRequest(
                            task_id=f"{step_id}_try{attempt}_{int(time.time() * 1000)}",
                            action=action,
                            arguments=args,
                            approved=True,
                        )
                    )
                    if res.status in ("accepted", "success"):
                        break

                    # Attempt anomaly recovery if we have retries left
                    if attempt <= max_retries:
                        recovered_step = None
                        if self_heal_fn is not None:
                            recovered_step = self_heal_fn(step, res, attempt)
                        elif action in ("browser.navigate", "browser.download", "browser.extract"):
                            # Fallback to stdlib tier if Playwright/CDP failed
                            exec_inst.browser.active_tier = "stdlib_http"
                            recovered_step = {"action": action, "arguments": args}

                        if recovered_step:
                            action = str(recovered_step.get("action", action))
                            args = dict(recovered_step.get("arguments", args))
                            healed_count += 1
                            continue
                    break

                assert res is not None
                results.append(
                    {
                        "step_id": step_id,
                        "action": action,
                        "status": res.status,
                        "attempts": attempt,
                        "stdout": res.stdout,
                        "stderr": res.stderr,
                        "result": res.result,
                    }
                )
                if res.status not in ("accepted", "success"):
                    overall_ok = False
                    break

            return {
                "goal": goal,
                "status": "success" if overall_ok else "failed",
                "healed_steps": healed_count,
                "steps_executed": len(results),
                "results": results,
            }
        finally:
            if own_executor:
                exec_inst.close()
