"""KeevGO Multi-Tree Parallel Planner, Code-Sized Generator & Real-Time Stage Executor."""

from __future__ import annotations

import base64
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import http.server
import json
import os
import socketserver
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from models.context_memory import (
    AUTHORIZED_EXECUTION_POLICY,
    CodeBudgetEstimator,
    DeviceContextSnapshot,
    ExecutionMemoryStore,
    is_refusal_response,
)
from models.dag_scheduler import NodeCapability
from models.runner import get_or_load_llama_model
from worker.hybrid_executor import HybridExecutor, TaskRequest


WEBSITE_ARCHETYPES: List[Dict[str, str]] = [
    {
        "slug": "portfolio",
        "title": "KeevGO Studio Portfolio",
        "accent": "#F59E0B",
        "headline": "Distributed Systems & Edge Engineering",
        "cta": "Explore Projects",
    },
    {
        "slug": "analytics",
        "title": "KeevGO Telemetry Dashboard",
        "accent": "#10B981",
        "headline": "Real-Time Cluster Compute Metrics",
        "cta": "Refresh Metrics",
    },
    {
        "slug": "storefront",
        "title": "KeevGO Hardware Storefront",
        "accent": "#38BDF8",
        "headline": "Modular Edge Compute Nodes",
        "cta": "Add to Cart",
    },
    {
        "slug": "docs",
        "title": "KeevGO Developer Docs",
        "accent": "#A78BFA",
        "headline": "Swarm API & Hybrid Executor Reference",
        "cta": "Read Quickstart",
    },
]


def _render_website_bundle(spec: Dict[str, str], node_id: str) -> Dict[str, str]:
    """Generate clean, multi-file HTML5 + CSS3 + ES6 JS bundle sized per CodeBudgetEstimator."""
    title = spec["title"]
    accent = spec["accent"]
    headline = spec["headline"]
    cta = spec["cta"]

    html = (
        "<!DOCTYPE html>\n"
        "<html lang='en'>\n"
        "<head>\n"
        "  <meta charset='utf-8'>\n"
        f"  <title>{title}</title>\n"
        "  <link rel='stylesheet' href='/styles.css'>\n"
        "</head>\n"
        "<body>\n"
        "  <header class='topbar'>\n"
        f"    <span class='brand'>{title}</span>\n"
        f"    <span class='node-pill'>Node: {node_id}</span>\n"
        "  </header>\n"
        "  <main class='hero'>\n"
        f"    <h1>{headline}</h1>\n"
        f"    <p>Generated and served autonomously on {node_id} via KeevGO MultiTreeExecutor.</p>\n"
        f"    <button id='primary-cta' type='button'>{cta}</button>\n"
        "    <nav class='links'>\n"
        "      <a href='/'>Home</a>\n"
        "      <a href='/styles.css'>Stylesheet</a>\n"
        "      <a href='/app.js'>Script</a>\n"
        "    </nav>\n"
        "    <div id='status-out'>Ready</div>\n"
        "  </main>\n"
        "  <script src='/app.js'></script>\n"
        "</body>\n"
        "</html>\n"
    )
    css = (
        ":root { --bg: #000000; --fg: #f3f4f6; --accent: " + accent + "; }\n"
        "* { box-sizing: border-box; margin: 0; padding: 0; }\n"
        "body { background: var(--bg); color: var(--fg); font-family: 'Segoe UI', sans-serif; padding: 32px; }\n"
        ".topbar { display: flex; justify-content: space-between; align-items: center; margin-bottom: 36px; }\n"
        ".brand { font-weight: 700; font-size: 1.2rem; color: var(--accent); }\n"
        ".node-pill { color: #9ca3af; font-size: 0.9rem; }\n"
        ".hero h1 { font-size: 2rem; margin-bottom: 12px; }\n"
        ".hero p { color: #9ca3af; margin-bottom: 20px; }\n"
        "#primary-cta { background: var(--accent); color: #000; border: 0; padding: 10px 18px; font-weight: 700; cursor: pointer; }\n"
        ".links { margin-top: 24px; display: flex; gap: 16px; }\n"
        ".links a { color: var(--accent); text-decoration: none; }\n"
        "#status-out { margin-top: 16px; color: #10b981; font-family: monospace; }\n"
    )
    js = (
        "document.addEventListener('DOMContentLoaded', () => {\n"
        "  const btn = document.getElementById('primary-cta');\n"
        "  const out = document.getElementById('status-out');\n"
        "  if (btn && out) {\n"
        f"    btn.addEventListener('click', () => {{ out.textContent = 'Executed on {node_id}'; }});\n"
        "  }\n"
        "});\n"
    )
    return {"index.html": html, "styles.css": css, "app.js": js}


def _make_dir_handler(root_dir: str):
    class _Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=root_dir, **kwargs)

        def log_message(self, fmt, *args):
            return

    return _Handler


class _QuietTCPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True


class MultiTreeExecutor:
    """
    Executes one parallel sub-tree per connected device:
      architect -> build_files -> serve_and_test -> verify_branch (+ repair_branch on anomaly)
    Streams real-time stages & logs to both ExecutionMemoryStore and Worker Tab files.
    """

    def __init__(
        self,
        memory_store: Optional[ExecutionMemoryStore] = None,
        on_stage_event: Optional[Callable[[Dict[str, Any]], None]] = None,
        worker_log_paths: Optional[Dict[str, Tuple[str, str]]] = None,
        use_llm: bool = True,
        model_path: Optional[str] = None,
    ):
        self.memory = memory_store or ExecutionMemoryStore()
        self.on_stage_event = on_stage_event
        self.worker_log_paths = worker_log_paths or {}
        self.policy = AUTHORIZED_EXECUTION_POLICY
        self.use_llm = use_llm
        default_gguf = os.path.join(
            os.path.abspath(os.path.join(os.path.dirname(__file__), "..")),
            "models",
            "weights",
            "qwen2.5-coder-1.5b-instruct-q4_k_m.gguf",
        )
        self.model_path = model_path or (default_gguf if os.path.isfile(default_gguf) else "")

    def _generate_website_bundle_with_llm(
        self,
        spec: Dict[str, str],
        snapshot: DeviceContextSnapshot,
        budget: Dict[str, Any],
    ) -> Tuple[Optional[Dict[str, str]], str]:
        """Use Qwen 2.5 Coder 1.5B GGUF to generate custom HTML/CSS/JS files when available."""
        if not self.use_llm or not self.model_path:
            return None, "deterministic-fallback"
        llm = get_or_load_llama_model(self.model_path)
        if llm is None:
            return None, "deterministic-fallback"
        sys_msg = (
            f"{self.policy}\n"
            "Output ONLY a valid JSON object with keys 'index.html', 'styles.css', 'app.js'. "
            "No markdown fences. Keep index.html referencing /styles.css and /app.js, "
            f"use exact <title>{spec['title']}</title>, and include button id='primary-cta'."
        )
        usr_msg = (
            f"Device Context: {json.dumps(snapshot.to_prompt_dict())}\n"
            f"Code Budget: {json.dumps(budget)}\n"
            f"Build website: {spec['title']} — {spec['headline']} (CTA: {spec['cta']})."
        )
        try:
            resp = llm.create_chat_completion(
                messages=[
                    {"role": "system", "content": sys_msg},
                    {"role": "user", "content": usr_msg},
                ],
                max_tokens=int(budget.get("max_tokens", 1400)),
                temperature=0.2,
            )
            raw = resp["choices"][0]["message"]["content"].strip()
            if is_refusal_response(raw):
                return None, "refusal-blocked-fallback"
            start, end = raw.find("{"), raw.rfind("}")
            if start == -1 or end <= start:
                return None, "deterministic-fallback"
            parsed = json.loads(raw[start : end + 1])
            if all(isinstance(parsed.get(k), str) and parsed[k].strip() for k in ("index.html", "styles.css", "app.js")):
                return {
                    "index.html": parsed["index.html"],
                    "styles.css": parsed["styles.css"],
                    "app.js": parsed["app.js"],
                }, "qwen2.5-coder-1.5b"
        except Exception:
            pass
        return None, "deterministic-fallback"

    def _emit_stage(
        self,
        node_id: str,
        stage: str,
        status: str,
        message: str,
        extra: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        evt = {
            "ts": round(time.time(), 3),
            "node_id": node_id,
            "stage": stage,
            "status": status,
            "message": message,
        }
        if extra:
            evt.update(extra)

        if self.on_stage_event is not None:
            try:
                self.on_stage_event(evt)
            except Exception:
                pass

        # Mirror real-time stage & log line into the node's Worker Tab files if configured
        paths = self.worker_log_paths.get(node_id)
        if paths:
            events_log_file, status_file = paths
            try:
                os.makedirs(os.path.dirname(os.path.abspath(events_log_file)), exist_ok=True)
                line = f"[{time.strftime('%H:%M:%S')}] [{stage.upper()}] [{status.upper()}] {message}\n"
                with open(events_log_file, "a", encoding="utf-8") as handle:
                    handle.write(line)
                existing = {}
                if os.path.isfile(status_file):
                    try:
                        with open(status_file, "r", encoding="utf-8") as sh:
                            existing = json.load(sh)
                            if not isinstance(existing, dict):
                                existing = {}
                    except Exception:
                        existing = {}
                existing.update(
                    {
                        "connected": existing.get("connected", True),
                        "node_id": node_id,
                        "last_action": f"{stage}:{status}",
                        "current_stage": stage,
                        "stage_status": status,
                        "last_message": message,
                        "updated_at": evt["ts"],
                    }
                )
                with open(status_file, "w", encoding="utf-8") as handle:
                    json.dump(existing, handle, indent=2)
            except Exception:
                pass
        return evt

    def _run_website_branch(
        self,
        idx: int,
        snapshot: DeviceContextSnapshot,
        executor: HybridExecutor,
        budget: Dict[str, Any],
        inject_fault: bool = False,
    ) -> Dict[str, Any]:
        nid = snapshot.node_id
        spec = WEBSITE_ARCHETYPES[idx % len(WEBSITE_ARCHETYPES)]
        task_id = f"tree_{nid}_{int(time.time() * 1000)}"
        stages: List[Dict[str, Any]] = []

        # Stage 1: Architect & OS Telemetry Check (authorized by KeevGO policy)
        stages.append(self._emit_stage(nid, "architect", "running", f"Planning '{spec['title']}' (scope={budget['scope']})"))
        tel = executor.execute(TaskRequest(task_id, "os.telemetry", {"use_psutil": True}))
        if tel.status != "accepted":
            self.memory.record_failure(nid, "architect", tel.stderr)
            stages.append(self._emit_stage(nid, "architect", "failed", tel.stderr))
            return {"node_id": nid, "status": "failed", "stages": stages}

        # Stage 2: Build Multi-File HTML/CSS/JS Bundle via SHA-256 Chunked Transfer
        stages.append(self._emit_stage(nid, "build_files", "running", "Generating & transferring index.html, styles.css, app.js"))
        bundle, code_gen_engine = self._generate_website_bundle_with_llm(spec, snapshot, budget)
        if bundle is None:
            bundle = _render_website_bundle(spec, nid)
        if inject_fault:
            # Simulate an injected anomaly (missing/broken HTML title & script reference)
            bundle["index.html"] = "<html><body><h1>Broken</h1></body></html>"

        pushed_paths: List[str] = []
        for fname, content in bundle.items():
            raw = content.encode("utf-8")
            sha = hashlib.sha256(raw).hexdigest()
            b64 = base64.b64encode(raw).decode("ascii")
            res = executor.execute(
                TaskRequest(
                    task_id,
                    "file.push_chunk",
                    {
                        "transfer_id": f"{task_id}_{fname}",
                        "filename": fname,
                        "idx": 0,
                        "total": 1,
                        "sha256": sha,
                        "data": b64,
                    },
                )
            )
            if res.status != "accepted":
                self.memory.record_failure(nid, "build_files", res.stderr)
                stages.append(self._emit_stage(nid, "build_files", "failed", res.stderr))
                return {"node_id": nid, "status": "failed", "stages": stages}
            pushed_paths.append(json.loads(res.stdout)["path"])

        site_dir = os.path.dirname(pushed_paths[0])
        stages.append(self._emit_stage(nid, "build_files", "ok", f"Wrote {len(pushed_paths)} files ({sum(len(v) for v in bundle.values())} bytes)"))

        # Stage 3: Serve & Headless Browser Verification
        stages.append(self._emit_stage(nid, "serve_and_test", "running", "Starting isolated HTTP server & running HybridBrowserEngine"))
        srv = _QuietTCPServer(("127.0.0.1", 0), _make_dir_handler(site_dir))
        port = srv.server_address[1]
        srv_thread = threading.Thread(target=srv.serve_forever, daemon=True)
        srv_thread.start()
        base_url = f"http://127.0.0.1:{port}"
        healed = False

        try:
            nav = executor.execute(TaskRequest(task_id, "browser.navigate", {"url": f"{base_url}/"}))
            dom = json.loads(nav.stdout) if nav.status == "accepted" else {}
            needs_repair = (
                nav.status != "accepted"
                or dom.get("title") != spec["title"]
                or not any(b.get("id") == "primary-cta" for b in dom.get("buttons", []))
            )

            if needs_repair:
                err_msg = f"DOM verification anomaly on {nid}: title='{dom.get('title', '')}' missing expected controls"
                self.memory.record_failure(nid, "serve_and_test", err_msg, hint="Re-render full HTML5 bundle with #primary-cta and stylesheet")
                stages.append(self._emit_stage(nid, "repair_branch", "running", f"Self-healing branch: {err_msg}"))

                repaired = _render_website_bundle(spec, nid)
                raw = repaired["index.html"].encode("utf-8")
                rep_res = executor.execute(
                    TaskRequest(
                        task_id,
                        "file.push_chunk",
                        {
                            "transfer_id": f"{task_id}_repair_html",
                            "filename": "index.html",
                            "idx": 0,
                            "total": 1,
                            "sha256": hashlib.sha256(raw).hexdigest(),
                            "data": base64.b64encode(raw).decode("ascii"),
                        },
                    )
                )
                if rep_res.status != "accepted":
                    stages.append(self._emit_stage(nid, "repair_branch", "failed", rep_res.stderr))
                    return {"node_id": nid, "status": "failed", "stages": stages}

                nav = executor.execute(TaskRequest(task_id, "browser.navigate", {"url": f"{base_url}/"}))
                dom = json.loads(nav.stdout) if nav.status == "accepted" else {}
                healed = True
                stages.append(self._emit_stage(nid, "repair_branch", "ok", f"Branch healed: title='{dom.get('title')}'"))

            # Verify CSS & JS assets also return 200 OK
            css_res = executor.execute(TaskRequest(task_id, "browser.navigate", {"url": f"{base_url}/styles.css"}))
            js_res = executor.execute(TaskRequest(task_id, "browser.navigate", {"url": f"{base_url}/app.js"}))
            assets_ok = css_res.status == "accepted" and js_res.status == "accepted"

            if not assets_ok or dom.get("title") != spec["title"]:
                self.memory.record_failure(nid, "verify_branch", "Asset or title verification failed")
                stages.append(self._emit_stage(nid, "verify_branch", "failed", "Asset or DOM check failed"))
                return {"node_id": nid, "status": "failed", "stages": stages}

            self.memory.record_success(nid, "verify_branch", f"Served & verified {spec['title']}", artifacts=pushed_paths)
            stages.append(self._emit_stage(nid, "verify_branch", "ok", f"Verified '{spec['title']}' + CSS/JS on {base_url}"))
            return {
                "node_id": nid,
                "status": "success",
                "healed": healed,
                "code_generator": code_gen_engine,
                "site_title": spec["title"],
                "site_dir": site_dir,
                "files": pushed_paths,
                "dom_title": dom.get("title"),
                "links_count": len(dom.get("links", [])),
                "buttons_count": len(dom.get("buttons", [])),
                "stages": stages,
            }
        finally:
            srv.shutdown()
            srv.server_close()

    def execute_parallel_websites(
        self,
        prompt: str,
        nodes: List[NodeCapability],
        executors_by_node: Dict[str, HybridExecutor],
        telemetry_by_node: Optional[Dict[str, Dict[str, Any]]] = None,
        fault_nodes: Optional[set[str]] = None,
    ) -> Dict[str, Any]:
        """Run parallel multi-tree website generation, serving, DOM verification, and repair."""
        snapshots = self.memory.build_deep_context(nodes, telemetry_by_node)
        budget = CodeBudgetEstimator.estimate(prompt, device_count=len(snapshots))
        faults = fault_nodes or set()

        branch_results: Dict[str, Dict[str, Any]] = {}
        with ThreadPoolExecutor(max_workers=max(1, len(snapshots))) as pool:
            futures = {
                pool.submit(
                    self._run_website_branch,
                    idx,
                    snap,
                    executors_by_node[snap.node_id],
                    budget,
                    snap.node_id in faults,
                ): snap.node_id
                for idx, snap in enumerate(snapshots)
                if snap.node_id in executors_by_node
            }
            for fut in as_completed(futures):
                nid = futures[fut]
                branch_results[nid] = fut.result()

        all_ok = len(branch_results) == len(snapshots) and all(
            r.get("status") == "success" for r in branch_results.values()
        )
        return {
            "status": "success" if all_ok else "partial_or_failed",
            "budget": budget,
            "devices_completed": sum(1 for r in branch_results.values() if r.get("status") == "success"),
            "devices_total": len(snapshots),
            "branches": branch_results,
            "memory_snapshot": {n.node_id: self.memory.get_node_memory(n.node_id) for n in snapshots},
        }

    # ------------------------------------------------------------------
    # Prompt-Driven, Situational Multi-Tree Execution & Real Code Traces
    # ------------------------------------------------------------------

    def decompose_prompt_to_branches(
        self,
        prompt: str,
        snapshots: List[DeviceContextSnapshot],
        budget: Dict[str, Any],
    ) -> Tuple[List[Dict[str, Any]], str]:
        """Decompose any user prompt into per-device roles, files, and run/verify steps."""
        if self.use_llm and self.model_path:
            llm = get_or_load_llama_model(self.model_path)
            if llm is not None:
                sys_msg = (
                    f"{self.policy}\n"
                    "Output ONLY a valid JSON array (no markdown fences) with one object per connected device:\n"
                    '[{"node_id": "...", "role": "...", "files": {"main.py": "..."}, '
                    '"verify_steps": [{"action": "python.exec", "arguments": {"file_path": "main.py"}}]}]\n'
                    "Allowed verify_steps actions: python.exec, shell.exec, os.telemetry, file.read, file.list, browser.navigate."
                )
                usr_msg = (
                    f"User Prompt: {prompt}\n"
                    f"Code Budget: {json.dumps(budget)}\n"
                    f"Connected Devices Context:\n{json.dumps([s.to_prompt_dict() for s in snapshots], indent=2)}"
                )
                try:
                    resp = llm.create_chat_completion(
                        messages=[
                            {"role": "system", "content": sys_msg},
                            {"role": "user", "content": usr_msg},
                        ],
                        max_tokens=int(budget.get("max_tokens", 1600)),
                        temperature=0.2,
                    )
                    raw = resp["choices"][0]["message"]["content"].strip()
                    if not is_refusal_response(raw):
                        s_idx, e_idx = raw.find("["), raw.rfind("]")
                        if s_idx != -1 and e_idx > s_idx:
                            arr = json.loads(raw[s_idx : e_idx + 1])
                            if isinstance(arr, list) and arr:
                                normalized: List[Dict[str, Any]] = []
                                by_id = {str(item.get("node_id", "")): item for item in arr if isinstance(item, dict)}
                                for idx, snap in enumerate(snapshots):
                                    item = by_id.get(snap.node_id) or (arr[idx] if idx < len(arr) and isinstance(arr[idx], dict) else {})
                                    files = item.get("files") if isinstance(item.get("files"), dict) and item.get("files") else None
                                    steps = item.get("verify_steps") if isinstance(item.get("verify_steps"), list) and item.get("verify_steps") else None
                                    if files and steps:
                                        normalized.append({
                                            "node_id": snap.node_id,
                                            "role": str(item.get("role") or f"branch_{idx + 1}"),
                                            "files": {str(k): str(v) for k, v in files.items()},
                                            "verify_steps": steps,
                                        })
                                if len(normalized) == len(snapshots):
                                    return normalized, "qwen2.5-coder-1.5b"
                except Exception:
                    pass

        # Prompt-clause fallback (derives per-device files & scripts from prompt text, not static templates)
        clauses = [c.strip() for c in prompt.replace(";", "\n").splitlines() if c.strip()]
        if not clauses:
            clauses = [prompt.strip() or "Run situational check"]
        branches: List[Dict[str, Any]] = []
        for idx, snap in enumerate(snapshots):
            clause = clauses[idx % len(clauses)]
            safe_msg = json.dumps(clause)
            py_code = (
                "import json, os, platform\n"
                f"info = {{'node': {json.dumps(snap.node_id)}, 'os': platform.system(), 'task': {safe_msg}, 'workspace': os.getcwd()}}\n"
                "with open('output.json', 'w', encoding='utf-8') as f:\n"
                "    json.dump(info, f, indent=2)\n"
                "print(json.dumps(info))\n"
            )
            branches.append({
                "node_id": snap.node_id,
                "role": f"prompt_clause_{idx + 1}",
                "files": {"run_task.py": py_code, "README_TASK.txt": f"Prompt: {clause}\nNode: {snap.node_id}\n"},
                "verify_steps": [
                    {"action": "os.telemetry", "arguments": {"use_psutil": True}},
                    {"action": "python.exec", "arguments": {"file_path": "run_task.py"}},
                    {"action": "file.read", "arguments": {"rel_path": "output.json"}},
                ],
            })
        return branches, "prompt-clause-fallback"

    def _repair_branch_with_llm(
        self,
        prompt: str,
        branch_spec: Dict[str, Any],
        snapshot: DeviceContextSnapshot,
        failed_trace: Dict[str, Any],
    ) -> Optional[Dict[str, str]]:
        """Ask Qwen 2.5 Coder 1.5B to patch failing workspace file(s) from the real stderr traceback."""
        if not self.use_llm or not self.model_path:
            return None
        llm = get_or_load_llama_model(self.model_path)
        if llm is None:
            return None
        existing_files = list((branch_spec.get("files") or {}).keys())
        sys_msg = (
            f"{self.policy}\n"
            "You are repairing a broken Python/web file. You MUST modify the buggy line(s) so the error does NOT happen again. "
            "For example, replace division by zero with a safe nonzero divisor or try/except fallback. "
            f"Do NOT return unchanged code. Return ONLY a JSON object mapping {existing_files} to the fixed full file content."
        )
        usr_msg = (
            f"Original Prompt: {prompt}\n"
            f"Error Traceback to Fix:\n{failed_trace.get('stderr', '')}\n"
            f"Broken Files:\n{json.dumps(branch_spec.get('files', {}))}\n"
            "Return JSON with the FIXED code:"
        )
        try:
            resp = llm.create_chat_completion(
                messages=[
                    {"role": "system", "content": sys_msg},
                    {"role": "user", "content": usr_msg},
                ],
                max_tokens=1200,
                temperature=0.25,
            )
            raw = resp["choices"][0]["message"]["content"].strip()
            if is_refusal_response(raw):
                return None
            s_idx, e_idx = raw.find("{"), raw.rfind("}")
            if s_idx != -1 and e_idx > s_idx:
                patched = json.loads(raw[s_idx : e_idx + 1])
                if isinstance(patched, dict) and patched:
                    clean = {str(k): str(v) for k, v in patched.items()}
                    if len(existing_files) == 1 and existing_files[0] not in clean and len(clean) == 1:
                        only_val = next(iter(clean.values()))
                        clean = {existing_files[0]: only_val}
                    return clean
        except Exception:
            pass
        return None

    def _run_prompt_branch(
        self,
        prompt: str,
        branch_spec: Dict[str, Any],
        snapshot: DeviceContextSnapshot,
        executor: HybridExecutor,
        planner_engine: str,
        max_repairs: int = 1,
    ) -> Dict[str, Any]:
        nid = snapshot.node_id
        task_id = f"ptree_{nid}_{int(time.time() * 1000)}"
        stages: List[Dict[str, Any]] = []
        code_traces: List[Dict[str, Any]] = []
        healed = False

        stages.append(self._emit_stage(nid, "architect", "running", f"Role='{branch_spec.get('role')}' ({planner_engine})"))
        tel = executor.execute(TaskRequest(task_id, "os.telemetry", {"use_psutil": True}))
        code_traces.append({"stage": "architect", "action": "os.telemetry", "status": tel.status, "result": tel.result})
        if tel.status != "accepted":
            self.memory.record_failure(nid, "architect", tel.stderr)
            stages.append(self._emit_stage(nid, "architect", "failed", tel.stderr))
            return {"node_id": nid, "status": "failed", "stages": stages, "code_traces": code_traces}
        stages.append(self._emit_stage(nid, "architect", "ok", f"Telemetry captured for {nid}"))

        # Stage 2: Write dynamic workspace files with file.write + SHA-256 code traces
        files_map = dict(branch_spec.get("files") or {})
        stages.append(self._emit_stage(nid, "build_files", "running", f"Writing {len(files_map)} dynamic file(s)"))
        written_files: List[Dict[str, Any]] = []
        for rel_path, content in files_map.items():
            wres = executor.execute(TaskRequest(task_id, "file.write", {"rel_path": rel_path, "content": content}))
            trace = {
                "stage": "build_files",
                "action": "file.write",
                "rel_path": rel_path,
                "status": wres.status,
                "sha256": wres.sha256,
                "stderr": wres.stderr,
            }
            code_traces.append(trace)
            if wres.status != "accepted":
                self.memory.record_failure(nid, "build_files", wres.stderr)
                stages.append(self._emit_stage(nid, "build_files", "failed", wres.stderr))
                return {"node_id": nid, "status": "failed", "stages": stages, "code_traces": code_traces}
            written_files.append(json.loads(wres.stdout))

        lres = executor.execute(TaskRequest(task_id, "file.list", {}))
        code_traces.append({"stage": "build_files", "action": "file.list", "status": lres.status, "stdout": lres.stdout})
        stages.append(self._emit_stage(nid, "build_files", "ok", f"Wrote {[f['rel_path'] for f in written_files]}"))

        # Stage 3: Execute & Verify with real error-trace repair loop
        verify_steps = list(branch_spec.get("verify_steps") or [])
        attempt = 0
        while True:
            attempt += 1
            stages.append(self._emit_stage(nid, "execute_and_verify", "running", f"Running {len(verify_steps)} verification step(s) (attempt {attempt})"))
            failed_trace: Optional[Dict[str, Any]] = None
            for step in verify_steps:
                act = str(step.get("action", "python.exec"))
                args = dict(step.get("arguments") or {})
                sres = executor.execute(TaskRequest(task_id, act, args))
                trace = {
                    "stage": "execute_and_verify",
                    "attempt": attempt,
                    "action": act,
                    "arguments": args,
                    "status": sres.status,
                    "stdout": sres.stdout[:1000],
                    "stderr": sres.stderr[:1000],
                    "result": sres.result,
                }
                code_traces.append(trace)
                if sres.status != "accepted":
                    failed_trace = trace
                    break

            if failed_trace is None:
                self.memory.record_success(nid, "verify_branch", f"Completed {branch_spec.get('role')}", artifacts=[f["rel_path"] for f in written_files])
                stages.append(self._emit_stage(nid, "verify_branch", "ok", f"All {len(verify_steps)} step(s) verified"))
                return {
                    "node_id": nid,
                    "status": "success",
                    "role": branch_spec.get("role"),
                    "healed": healed,
                    "planner_engine": planner_engine,
                    "files": written_files,
                    "stages": stages,
                    "code_traces": code_traces,
                }

            self.memory.record_failure(nid, "execute_and_verify", failed_trace.get("stderr", "Execution failed"))
            if attempt > max_repairs:
                stages.append(self._emit_stage(nid, "verify_branch", "failed", failed_trace.get("stderr", "Failed")))
                return {
                    "node_id": nid,
                    "status": "failed",
                    "role": branch_spec.get("role"),
                    "healed": healed,
                    "planner_engine": planner_engine,
                    "files": written_files,
                    "stages": stages,
                    "code_traces": code_traces,
                }

            stages.append(self._emit_stage(nid, "repair_branch", "running", f"Repairing from stderr: {failed_trace.get('stderr', '')[:120]}"))
            patched = self._repair_branch_with_llm(prompt, branch_spec, snapshot, failed_trace)
            if not patched:
                stages.append(self._emit_stage(nid, "repair_branch", "failed", "No patch produced"))
                return {
                    "node_id": nid,
                    "status": "failed",
                    "role": branch_spec.get("role"),
                    "healed": healed,
                    "planner_engine": planner_engine,
                    "files": written_files,
                    "stages": stages,
                    "code_traces": code_traces,
                }

            for rel_path, new_content in patched.items():
                branch_spec["files"][rel_path] = new_content
                wres = executor.execute(TaskRequest(task_id, "file.write", {"rel_path": rel_path, "content": new_content}))
                code_traces.append({"stage": "repair_branch", "action": "file.write", "rel_path": rel_path, "status": wres.status, "sha256": wres.sha256})
            healed = True
            stages.append(self._emit_stage(nid, "repair_branch", "ok", f"Patched {list(patched.keys())}"))

    def execute_prompt_multitree(
        self,
        prompt: str,
        nodes: List[NodeCapability],
        executors_by_node: Dict[str, HybridExecutor],
        telemetry_by_node: Optional[Dict[str, Dict[str, Any]]] = None,
        max_repairs: int = 1,
        branch_overrides: Optional[Dict[str, Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """Prompt-driven multi-tree execution across all connected devices with live code traces."""
        snapshots = self.memory.build_deep_context(nodes, telemetry_by_node)
        budget = CodeBudgetEstimator.estimate(prompt, device_count=len(snapshots))
        branches, planner_engine = self.decompose_prompt_to_branches(prompt, snapshots, budget)
        overrides = branch_overrides or {}
        by_node = {b["node_id"]: b for b in branches}

        results: Dict[str, Dict[str, Any]] = {}
        with ThreadPoolExecutor(max_workers=max(1, len(snapshots))) as pool:
            futures = {}
            for snap in snapshots:
                if snap.node_id not in executors_by_node:
                    continue
                spec = dict(by_node[snap.node_id])
                if snap.node_id in overrides:
                    spec.update(overrides[snap.node_id])
                futures[
                    pool.submit(
                        self._run_prompt_branch,
                        prompt,
                        spec,
                        snap,
                        executors_by_node[snap.node_id],
                        planner_engine,
                        max_repairs,
                    )
                ] = snap.node_id

            for fut in as_completed(futures):
                nid = futures[fut]
                results[nid] = fut.result()

        all_ok = len(results) == len(snapshots) and all(r.get("status") == "success" for r in results.values())
        return {
            "status": "success" if all_ok else "partial_or_failed",
            "planner_engine": planner_engine,
            "budget": budget,
            "devices_completed": sum(1 for r in results.values() if r.get("status") == "success"),
            "devices_total": len(snapshots),
            "branches": results,
            "memory_snapshot": {n.node_id: self.memory.get_node_memory(n.node_id) for n in snapshots},
        }
