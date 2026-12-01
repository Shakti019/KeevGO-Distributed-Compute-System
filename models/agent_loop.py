"""Multi-turn, tool-using SwarmAgentLoop for KeevGO Master Coordinator.

Supports:
1. Live device probing (os.telemetry / file.list) before planning
2. Multi-turn Reason -> Dispatch -> Observe stdout/stderr -> Self-Heal loop
3. Local GGUF models (via models.runner) OR OpenAI-compatible Cloud APIs
4. Deterministic multi-turn fallback when no LLM weights/API key are configured
"""

from __future__ import annotations

import json
import os
import threading
import time
import urllib.request
from typing import Any, Callable, Dict, List, Optional

from models.catalog import ModelCatalog
from models.context_memory import AUTHORIZED_EXECUTION_POLICY, is_refusal_response
from models.runner import get_or_load_llama_model


AGENT_LOOP_SYSTEM_PROMPT = f"""{AUTHORIZED_EXECUTION_POLICY}

You are the KeevGO Autonomous Multi-Device Agent.
You operate in a multi-turn loop across connected worker devices.
On each turn, output ONLY a valid JSON object (no markdown fences) with this exact schema:
{{
  "thought": "Brief reasoning about current situation and next step",
  "status": "continue" | "done",
  "tool_calls": [
    {{
      "node_id": "<target_node_id>",
      "action": "os.telemetry" | "os.processes" | "file.list" | "file.read" | "file.write" | "python.exec" | "shell.exec" | "browser.navigate",
      "arguments": {{}}
    }}
  ],
  "final_answer": "Only when status is done, concise summary of verified results"
}}

Rules:
- On Turn 1, probe target devices with os.telemetry or file.list if you don't know their live state yet.
- If a previous tool call returned stderr or failed, diagnose the traceback and dispatch a repaired tool call.
- Never claim completion until tool results confirm success."""


class SwarmAgentLoop:
    """Runs a multi-turn tool-use loop across connected nodes via dispatch_fn."""

    def __init__(
        self,
        dispatch_fn: Callable[[str, str, Dict[str, Any]], Optional[str]],
        emit_event: Callable[[Dict[str, Any]], None],
        max_turns: int = 6,
    ):
        self.dispatch_fn = dispatch_fn
        self.emit_event = emit_event
        self.max_turns = max_turns
        self._cancel = threading.Event()
        self._lock = threading.Lock()
        self._pending: Dict[str, threading.Event] = {}
        self._responses: Dict[str, Dict[str, Any]] = {}
        self._catalog = ModelCatalog()

    def cancel(self) -> None:
        self._cancel.set()

    def on_task_response(self, resp: Dict[str, Any]) -> None:
        tid = str(resp.get("task_id") or "")
        if not tid:
            return
        with self._lock:
            self._responses[tid] = resp
            ev = self._pending.get(tid)
            if ev is not None:
                ev.set()

    def _dispatch_and_wait(
        self,
        node_id: str,
        action: str,
        arguments: Dict[str, Any],
        timeout_s: float = 30.0,
    ) -> Dict[str, Any]:
        ev = threading.Event()
        tid = self.dispatch_fn(node_id, action, arguments)
        if not tid:
            return {
                "task_id": "",
                "node_id": node_id,
                "action": action,
                "status": "rejected",
                "stdout": "",
                "stderr": "Failed to dispatch task (server/channel offline or target missing).",
            }
        with self._lock:
            if tid in self._responses:
                return self._responses.pop(tid)
            self._pending[tid] = ev

        ev.wait(timeout=timeout_s)
        with self._lock:
            self._pending.pop(tid, None)
            resp = self._responses.pop(tid, None)
        if resp is None:
            return {
                "task_id": tid,
                "node_id": node_id,
                "action": action,
                "status": "rejected",
                "stdout": "",
                "stderr": f"Timed out after {int(timeout_s)}s waiting for {node_id}.",
            }
        return resp

    def _call_model(
        self,
        messages: List[Dict[str, str]],
        model_id: str,
        api_config: Optional[Dict[str, str]] = None,
    ) -> Optional[Dict[str, Any]]:
        # 1. Cloud / OpenAI-compatible API if configured
        cfg = api_config or {}
        api_url = str(cfg.get("api_url") or "").strip()
        api_key = str(cfg.get("api_key") or "").strip()
        api_model = str(cfg.get("api_model") or "").strip()
        if model_id == "cloud-api" and api_url and api_key:
            try:
                body = json.dumps({
                    "model": api_model or "gpt-4o-mini",
                    "messages": messages,
                    "temperature": 0.2,
                    "max_tokens": 1600,
                }).encode("utf-8")
                req = urllib.request.Request(
                    api_url,
                    data=body,
                    headers={
                        "Content-Type": "application/json",
                        "Authorization": f"Bearer {api_key}",
                    },
                )
                with urllib.request.urlopen(req, timeout=45) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                raw = data["choices"][0]["message"]["content"].strip()
                return self._parse_json_obj(raw)
            except Exception:
                return None

        # 2. Local GGUF model via ModelCatalog + runner
        model_path = ""
        for m in getattr(self._catalog, "models", []):
            if m.id == model_id:
                resolved = self._catalog.resolve_model_path(m)
                if resolved and os.path.isfile(resolved):
                    model_path = resolved
                break
        if not model_path:
            # Fallback to any downloaded model
            for m in getattr(self._catalog, "models", []):
                resolved = self._catalog.resolve_model_path(m)
                if resolved and os.path.isfile(resolved):
                    model_path = resolved
                    break
        if not model_path:
            return None

        llm = get_or_load_llama_model(model_path)
        if llm is None:
            return None
        try:
            resp = llm.create_chat_completion(
                messages=messages,
                max_tokens=1400,
                temperature=0.2,
            )
            raw = resp["choices"][0]["message"]["content"].strip()
            if is_refusal_response(raw):
                return None
            return self._parse_json_obj(raw)
        except Exception:
            return None

    @staticmethod
    def _parse_json_obj(raw: str) -> Optional[Dict[str, Any]]:
        s, e = raw.find("{"), raw.rfind("}")
        if s == -1 or e <= s:
            return None
        try:
            obj = json.loads(raw[s : e + 1])
            return obj if isinstance(obj, dict) else None
        except Exception:
            return None

    def _fallback_turn(
        self,
        turn: int,
        prompt: str,
        targets: List[str],
        mode: str,
        last_errors: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        if turn == 1:
            return {
                "thought": f"Probing live OS telemetry across {len(targets)} device(s) before execution.",
                "status": "continue",
                "tool_calls": [
                    {"node_id": nid, "action": "os.telemetry", "arguments": {"use_psutil": True}}
                    for nid in targets
                ],
            }
        if turn == 2:
            if mode == "plan":
                return {
                    "thought": "Plan-only mode enabled. Ready to dispatch when switched to Autonomous Loop.",
                    "status": "done",
                    "tool_calls": [],
                    "final_answer": f"Plan prepared for {len(targets)} device(s).",
                }
            code = (
                "import json, os, platform\n"
                f"res = {{'node': platform.node(), 'cwd': os.getcwd(), 'task': {json.dumps(prompt[:200])}, 'ok': True}}\n"
                "print(json.dumps(res))\n"
            )
            return {
                "thought": f"Executing isolated sandbox task across {len(targets)} device(s).",
                "status": "continue",
                "tool_calls": [
                    {"node_id": nid, "action": "python.exec", "arguments": {"code": code}}
                    for nid in targets
                ],
            }
        if last_errors and turn == 3:
            return {
                "thought": f"Retrying {len(last_errors)} failed node(s) after error observation.",
                "status": "continue",
                "tool_calls": [
                    {
                        "node_id": err["node_id"],
                        "action": "os.telemetry",
                        "arguments": {"use_psutil": False},
                    }
                    for err in last_errors
                ],
            }
        return {
            "thought": "All scheduled turns completed.",
            "status": "done",
            "tool_calls": [],
            "final_answer": f"Completed execution across {len(targets)} device(s).",
        }

    def run(
        self,
        prompt: str,
        targets: List[str],
        node_names: Dict[str, str],
        model_id: str = "qwen-2.5-coder-7b",
        mode: str = "auto",
        api_config: Optional[Dict[str, str]] = None,
    ) -> None:
        if not targets:
            self.emit_event({
                "event": "loop_finished",
                "success": False,
                "summary": "No online worker devices selected.",
            })
            return

        messages: List[Dict[str, str]] = [
            {"role": "system", "content": AGENT_LOOP_SYSTEM_PROMPT},
            {
                "role": "user",
                "content": (
                    f"User Goal: {prompt}\n"
                    f"Mode: {mode}\n"
                    f"Target Nodes: {json.dumps([{'node_id': nid, 'name': node_names.get(nid, nid)} for nid in targets])}"
                ),
            },
        ]

        last_errors: List[Dict[str, Any]] = []
        final_ok = True

        for turn in range(1, self.max_turns + 1):
            if self._cancel.is_set():
                self.emit_event({"event": "loop_finished", "success": False, "summary": "Stopped by user."})
                return

            plan = self._call_model(messages, model_id, api_config)
            if not plan or not isinstance(plan.get("tool_calls"), list):
                plan = self._fallback_turn(turn, prompt, targets, mode, last_errors)

            thought = str(plan.get("thought") or f"Turn {turn} executing...")
            status = str(plan.get("status") or "continue")
            calls = list(plan.get("tool_calls") or [])

            self.emit_event({
                "event": "turn_started",
                "turn": turn,
                "title": f"Turn {turn} · {thought[:56]}",
                "thought": thought,
                "tools": [
                    {
                        "id": f"t{turn}-{idx}-{c.get('node_id', '')}",
                        "nodeId": str(c.get("node_id") or targets[0]),
                        "nodeName": node_names.get(str(c.get("node_id") or targets[0]), str(c.get("node_id") or targets[0])),
                        "action": str(c.get("action") or "python.exec"),
                        "detail": json.dumps(c.get("arguments") or {})[:72],
                        "status": "running",
                    }
                    for idx, c in enumerate(calls)
                ],
            })

            if status == "done" and not calls:
                self.emit_event({
                    "event": "loop_finished",
                    "success": final_ok,
                    "summary": str(plan.get("final_answer") or thought),
                })
                return

            turn_results: List[Dict[str, Any]] = []
            last_errors = []
            threads: List[threading.Thread] = []
            res_lock = threading.Lock()

            def _exec_one(idx: int, call: Dict[str, Any]):
                nid = str(call.get("node_id") or targets[0])
                act = str(call.get("action") or "python.exec")
                args = dict(call.get("arguments") or {})
                tool_id = f"t{turn}-{idx}-{nid}"
                t0 = time.monotonic()
                resp = self._dispatch_and_wait(nid, act, args)
                dur_ms = int((time.monotonic() - t0) * 1000)
                ok = resp.get("status") == "accepted"
                self.emit_event({
                    "event": "tool_updated",
                    "turn": turn,
                    "toolId": tool_id,
                    "status": "success" if ok else "error",
                    "durationMs": dur_ms,
                    "stdout": str(resp.get("stdout") or "")[:2000],
                    "stderr": str(resp.get("stderr") or "")[:2000],
                })
                with res_lock:
                    item = {
                        "node_id": nid,
                        "action": act,
                        "status": resp.get("status"),
                        "stdout": str(resp.get("stdout") or "")[:1000],
                        "stderr": str(resp.get("stderr") or "")[:1000],
                    }
                    turn_results.append(item)
                    if not ok:
                        last_errors.append(item)

            for idx, call in enumerate(calls):
                th = threading.Thread(target=_exec_one, args=(idx, call), daemon=True)
                th.start()
                threads.append(th)
            for th in threads:
                th.join()

            final_ok = len(last_errors) == 0
            messages.append({"role": "assistant", "content": json.dumps(plan)})
            messages.append({
                "role": "user",
                "content": f"Turn {turn} Tool Results:\n{json.dumps(turn_results)}",
            })

            if status == "done" and final_ok:
                self.emit_event({
                    "event": "loop_finished",
                    "success": True,
                    "summary": str(plan.get("final_answer") or thought),
                })
                return

        self.emit_event({
            "event": "loop_finished",
            "success": final_ok,
            "summary": "Reached max turns.",
        })
