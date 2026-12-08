"""Unified Distributed Compute Grid Manager.

Aggregates CPU, RAM, and GPU compute across all connected LAN + VPS nodes,
manages adjustable/draggable node allocations, atomic resource locking,
weighted shard execution, and clean Stop / Release / Cleanup lifecycle.
"""

from __future__ import annotations

import json
import threading
import time
import uuid
from typing import Any, Callable, Dict, List, Optional

from compute_grid.task_vcs import TaskVCS


class ComputeGridManager:
    """Thread-safe Compute Grid resource pool, lock manager, and shard dispatcher."""

    def __init__(
        self,
        dispatch_fn: Callable[[str, str, Dict[str, Any]], str],
        on_state_changed: Optional[Callable[[Dict[str, Any]], None]] = None,
    ):
        self._dispatch_fn = dispatch_fn
        self._on_state_changed = on_state_changed
        self._lock = threading.RLock()
        self._nodes: Dict[str, Dict[str, Any]] = {}
        self._jobs: Dict[str, Dict[str, Any]] = {}
        self._task_to_shard: Dict[str, tuple[str, str]] = {}  # task_id -> (job_id, shard_id)
        self._telemetry_history: List[Dict[str, Any]] = []
        self.vcs = TaskVCS()

    def sync_active_nodes(self, active_nodes: List[Dict[str, Any]]) -> None:
        failover_dispatches: List[tuple[str, str, str, str, Dict[str, Any]]] = []
        with self._lock:
            online_ids = {str(n.get("id") or "") for n in active_nodes if isinstance(n, dict) and n.get("id")}
            offline_ids = [nid for nid in list(self._nodes.keys()) if nid not in online_ids]
            for nid in offline_ids:
                self._nodes.pop(nid, None)

            for n in active_nodes:
                if not isinstance(n, dict) or not n.get("id"):
                    continue
                nid = str(n["id"])
                caps = n.get("capabilities") or {}
                cores = max(1, int(caps.get("cpu_cores") or caps.get("logical_cores") or 4))
                ram_gb = float(caps.get("ram_gb") or 8.0)
                gpu_count = int(caps.get("gpu_count") or 0)
                if nid not in self._nodes:
                    self._nodes[nid] = {
                        "node_id": nid,
                        "name": str(n.get("name") or nid),
                        "addr": str(n.get("addr") or "lan"),
                        "os": str(caps.get("os") or "Windows"),
                        "pool": "active",
                        "total_cores": cores,
                        "allocated_cores": cores,
                        "locked_cores": 0,
                        "total_ram_gb": round(ram_gb, 2),
                        "allocated_ram_gb": round(ram_gb, 1),
                        "locked_ram_gb": 0.0,
                        "ram_used_gb": 0.0,
                        "gpu_count": gpu_count,
                        "gpu_name": "",
                        "gpu_vram_mb": 0,
                        "gpu_enabled": gpu_count > 0,
                        "gpu_locked": False,
                        "cpu_used_pct": 0.0,
                        "ram_used_pct": 0.0,
                        "locked_by_job": "",
                        "user_customized": False,
                    }
                else:
                    nd = self._nodes[nid]
                    nd["name"] = str(n.get("name") or nd["name"])
                    nd["addr"] = str(n.get("addr") or nd["addr"])

            # Mid-job automatic failover for shards whose node went offline
            if offline_ids:
                offline_set = set(offline_ids)
                for job_id, job in self._jobs.items():
                    if job["status"] != "running":
                        continue
                    for idx, sh in enumerate(job["shards"]):
                        if sh["status"] == "running" and sh["node_id"] in offline_set:
                            # Pick healthiest remaining active node with free cores
                            candidates = [
                                nd for nd in self._nodes.values()
                                if nd["pool"] == "active" and (nd["allocated_cores"] - nd["locked_cores"]) > 0
                            ]
                            candidates.sort(key=lambda x: (x["allocated_cores"] - x["locked_cores"]), reverse=True)
                            if candidates:
                                target = candidates[0]
                                avail_c = max(1, target["allocated_cores"] - target["locked_cores"])
                                take_c = min(avail_c, sh["cores"])
                                take_r = round(min(max(0.5, target["allocated_ram_gb"] - target["locked_ram_gb"]), sh["ram_gb"]), 1)
                                target["locked_cores"] += take_c
                                target["locked_ram_gb"] = round(target["locked_ram_gb"] + take_r, 1)
                                target["locked_by_job"] = job_id
                                sh["node_id"] = target["node_id"]
                                sh["node_name"] = f"{target['name']} (failover)"
                                sh["cores"] = take_c
                                sh["ram_gb"] = take_r
                                action, args = self._build_shard_task(
                                    job["job_type"],
                                    job.get("payload", ""),
                                    idx,
                                    len(job["shards"]),
                                    take_c,
                                )
                                args["step_id"] = sh["shard_id"]
                                failover_dispatches.append((job_id, sh["shard_id"], target["node_id"], action, args))
                            else:
                                sh["status"] = "failed"
                                sh["output"] = "Node went offline (no failover capacity available)"
                    if all(s["status"] in ("done", "failed", "stopped") for s in job["shards"]):
                        job["status"] = "completed"
                        job["finished_at"] = time.time()

        for job_id, shard_id, nid, action, args in failover_dispatches:
            tid = self._dispatch_fn(nid, action, args)
            with self._lock:
                for sh in self._jobs.get(job_id, {}).get("shards", []):
                    if sh["shard_id"] == shard_id:
                        sh["task_id"] = tid
                        break
                if tid:
                    self._task_to_shard[tid] = (job_id, shard_id)

        self._emit()

    def update_from_hardware_snapshot(self, node_id: str, snap: Dict[str, Any]) -> None:
        with self._lock:
            nd = self._nodes.get(node_id)
            if nd is None:
                return
            cpu = snap.get("cpu") or {}
            mem = snap.get("memory") or {}
            gpus = snap.get("gpus") or []

            total_cores = max(1, int(cpu.get("logical_cores") or nd["total_cores"]))
            total_ram = round(float(mem.get("total_gb") or nd["total_ram_gb"]), 2)
            vram_mb = sum(int(g.get("memory_total_mb") or 0) for g in gpus if isinstance(g, dict))
            gpu_name = str(gpus[0].get("name") or "") if gpus and isinstance(gpus[0], dict) else ""

            nd["total_cores"] = total_cores
            if not nd.get("user_customized") and nd["locked_cores"] == 0:
                nd["allocated_cores"] = total_cores
            elif nd["allocated_cores"] > total_cores:
                nd["allocated_cores"] = total_cores
            nd["total_ram_gb"] = total_ram
            if not nd.get("user_customized") and nd["locked_ram_gb"] == 0:
                nd["allocated_ram_gb"] = round(total_ram, 1)
            elif nd["allocated_ram_gb"] > total_ram:
                nd["allocated_ram_gb"] = round(total_ram, 1)
            nd["cpu_used_pct"] = round(float(cpu.get("total_percent") or 0.0), 1)
            nd["ram_used_pct"] = round(float(mem.get("percent") or 0.0), 1)
            nd["ram_used_gb"] = round(float(mem.get("used_gb") or (total_ram * nd["ram_used_pct"] / 100.0)), 2)
            nd["gpu_count"] = len(gpus)
            nd["gpu_name"] = gpu_name
            nd["gpu_vram_mb"] = vram_mb
            self._record_telemetry_point()
        self._emit()

    def set_node_allocation(
        self,
        node_id: str,
        pool: Optional[str] = None,
        allocated_cores: Optional[int] = None,
        allocated_ram_gb: Optional[float] = None,
        gpu_enabled: Optional[bool] = None,
    ) -> bool:
        with self._lock:
            nd = self._nodes.get(node_id)
            if nd is None:
                return False
            if pool in ("active", "standby"):
                nd["pool"] = pool
            if allocated_cores is not None:
                nd["user_customized"] = True
                min_c = max(1, int(nd["locked_cores"]))
                nd["allocated_cores"] = max(min_c, min(int(nd["total_cores"]), int(allocated_cores)))
            if allocated_ram_gb is not None:
                nd["user_customized"] = True
                min_r = max(0.5, float(nd["locked_ram_gb"]))
                nd["allocated_ram_gb"] = round(max(min_r, min(float(nd["total_ram_gb"]), float(allocated_ram_gb))), 1)
            if gpu_enabled is not None:
                nd["gpu_enabled"] = bool(gpu_enabled) and nd["gpu_count"] > 0
        self._emit()
        return True

    def submit_job(
        self,
        job_type: str,
        payload: str = "",
        requested_cores: int = 0,
        use_gpu: bool = False,
        options: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        opts = dict(options or {})
        mc_preset = str(opts.get("preset") or "pi").strip().lower()
        mc_samples = max(10_000, int(opts.get("samples") or 5_000_000))
        mc_seed = int(opts.get("seed") or 42)
        timeout_sec = max(15, min(1800, int(opts.get("timeout") or 180)))
        job_id = f"grid-{uuid.uuid4().hex[:8]}"
        with self._lock:
            eligible = [
                nd for nd in self._nodes.values()
                if nd["pool"] == "active" and (nd["allocated_cores"] - nd["locked_cores"]) > 0
            ]
            if not eligible:
                return {"ok": False, "error": "No free active nodes in Compute Grid. Drag a device to Active Grid or release locks."}

            # Allocate & lock resources per eligible node
            shards: List[Dict[str, Any]] = []
            total_locked_cores = 0
            total_locked_ram = 0.0

            remaining = requested_cores if requested_cores > 0 else sum(
                max(1, nd["allocated_cores"] - nd["locked_cores"]) for nd in eligible
            )
            eligible.sort(key=lambda x: (x["allocated_cores"] - x["locked_cores"]), reverse=True)

            for idx, nd in enumerate(eligible):
                avail_c = max(0, nd["allocated_cores"] - nd["locked_cores"])
                if avail_c <= 0 or remaining <= 0:
                    continue
                take_c = min(avail_c, remaining) if requested_cores > 0 else avail_c
                avail_r = max(0.5, round(nd["allocated_ram_gb"] - nd["locked_ram_gb"], 1))
                take_r = round(min(avail_r, max(0.5, avail_r * (take_c / max(1, nd["allocated_cores"])))), 1)

                nd["locked_cores"] += take_c
                nd["locked_ram_gb"] = round(nd["locked_ram_gb"] + take_r, 1)
                nd["gpu_locked"] = bool(use_gpu and nd["gpu_enabled"])
                nd["locked_by_job"] = job_id

                total_locked_cores += take_c
                total_locked_ram = round(total_locked_ram + take_r, 1)
                remaining -= take_c

                shard_id = f"{job_id}-s{idx + 1}"
                shards.append({
                    "shard_id": shard_id,
                    "node_id": nd["node_id"],
                    "node_name": nd["name"],
                    "cores": take_c,
                    "ram_gb": take_r,
                    "gpu": nd["gpu_locked"],
                    "status": "running",
                    "task_id": "",
                    "output": "",
                    "elapsed_ms": 0,
                    "metrics": {},
                })

            # Assign core-weighted sample counts for Monte Carlo
            if job_type == "monte_carlo" and shards and total_locked_cores > 0:
                assigned = 0
                for idx, sh in enumerate(shards):
                    if idx == len(shards) - 1:
                        sh_samples = max(1000, mc_samples - assigned)
                    else:
                        sh_samples = max(1000, int(round(mc_samples * (sh["cores"] / total_locked_cores))))
                        assigned += sh_samples
                    sh["target_samples"] = sh_samples

            job = {
                "job_id": job_id,
                "job_type": job_type,
                "payload": payload,
                "options": {
                    "preset": mc_preset,
                    "samples": mc_samples,
                    "seed": mc_seed,
                    "timeout": timeout_sec,
                    "use_gpu": bool(use_gpu),
                },
                "status": "running",
                "started_at": time.time(),
                "finished_at": None,
                "total_cores": total_locked_cores,
                "total_ram_gb": total_locked_ram,
                "shards": shards,
                "aggregated": None,
                "convergence": [],
            }
            self._jobs[job_id] = job
            self._record_telemetry_point()

        # Dispatch shards concurrently outside lock
        total_shards = len(shards)
        for idx, sh in enumerate(shards):
            action, args = self._build_shard_task(
                job_type,
                payload,
                idx,
                total_shards,
                sh["cores"],
                sh["ram_gb"],
                shard_samples=int(sh.get("target_samples") or 0),
                mc_preset=mc_preset,
                mc_seed=mc_seed,
                timeout_sec=timeout_sec,
                use_gpu=bool(use_gpu),
            )
            args["step_id"] = sh["shard_id"]
            tid = self._dispatch_fn(sh["node_id"], action, args)
            with self._lock:
                sh["task_id"] = tid
                if tid:
                    self._task_to_shard[tid] = (job_id, sh["shard_id"])

        self._emit()
        return {"ok": True, "job_id": job_id, "shards": total_shards, "locked_cores": total_locked_cores}

    def _build_shard_task(
        self,
        job_type: str,
        payload: str,
        shard_idx: int,
        total_shards: int,
        cores: int,
        ram_limit_gb: float = 0.0,
        shard_samples: int = 0,
        mc_preset: str = "pi",
        mc_seed: int = 42,
        timeout_sec: int = 180,
        use_gpu: bool = False,
    ) -> tuple[str, Dict[str, Any]]:
        if job_type == "monte_carlo":
            samples = max(1000, int(shard_samples or 1_000_000))
            seed = int(mc_seed) + (shard_idx * 1009)
            custom_body = payload.strip() if mc_preset == "custom" else ""
            mc_code = (
                "import concurrent.futures, json, math, random, time\n"
                f"CORES = {max(1, cores)}\n"
                f"SAMPLES = {samples}\n"
                f"PRESET = {json.dumps(mc_preset)}\n"
                f"BASE_SEED = {seed}\n"
                f"CUSTOM_CODE = {json.dumps(custom_body)}\n"
                "def _run_chunk(args):\n"
                "    n_sub, sub_seed = args\n"
                "    rng = random.Random(sub_seed)\n"
                "    hits = 0\n"
                "    val_sum = 0.0\n"
                "    val_sq = 0.0\n"
                "    if PRESET == 'pi':\n"
                "        r = rng.random\n"
                "        for _ in range(n_sub):\n"
                "            x = r(); y = r()\n"
                "            if x*x + y*y <= 1.0:\n"
                "                hits += 1\n"
                "        est = 4.0 * hits / n_sub\n"
                "        return hits, n_sub, hits * 4.0, hits * 16.0\n"
                "    elif PRESET == 'option':\n"
                "        s0, k, r_rate, sigma, t = 100.0, 105.0, 0.05, 0.2, 1.0\n"
                "        drift = (r_rate - 0.5 * sigma * sigma) * t\n"
                "        vol = sigma * math.sqrt(t)\n"
                "        disc = math.exp(-r_rate * t)\n"
                "        gauss = rng.gauss\n"
                "        for _ in range(n_sub):\n"
                "            st = s0 * math.exp(drift + vol * gauss(0.0, 1.0))\n"
                "            payoff = disc * (st - k) if st > k else 0.0\n"
                "            val_sum += payoff\n"
                "            val_sq += payoff * payoff\n"
                "        return 0, n_sub, val_sum, val_sq\n"
                "    elif PRESET == 'integral':\n"
                "        r = rng.random; exp = math.exp\n"
                "        for _ in range(n_sub):\n"
                "            x = r()\n"
                "            fx = exp(-x * x)\n"
                "            val_sum += fx\n"
                "            val_sq += fx * fx\n"
                "        return 0, n_sub, val_sum, val_sq\n"
                "    else:\n"
                "        ns = {'math': math, 'random': random}\n"
                "        if CUSTOM_CODE:\n"
                "            exec(CUSTOM_CODE, ns)\n"
                "        fn = ns.get('sample')\n"
                "        if callable(fn):\n"
                "            for _ in range(n_sub):\n"
                "                v = float(fn(rng))\n"
                "                val_sum += v; val_sq += v * v\n"
                "        else:\n"
                "            r = rng.random\n"
                "            for _ in range(n_sub):\n"
                "                v = r(); val_sum += v; val_sq += v * v\n"
                "        return 0, n_sub, val_sum, val_sq\n"
                "if __name__ == '__main__':\n"
                "    t0 = time.perf_counter()\n"
                "    workers = min(CORES, max(1, SAMPLES // 1000))\n"
                "    per = SAMPLES // workers\n"
                "    tasks = [(per + (SAMPLES % workers if i == workers - 1 else 0), BASE_SEED + i) for i in range(workers)]\n"
                "    try:\n"
                "        import sys as _sys\n"
                "        if workers > 1 and not getattr(_sys, 'frozen', False):\n"
                "            with concurrent.futures.ProcessPoolExecutor(max_workers=workers) as ex:\n"
                "                rows = list(ex.map(_run_chunk, tasks))\n"
                "        elif workers > 1:\n"
                "            with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:\n"
                "                rows = list(ex.map(_run_chunk, tasks))\n"
                "        else:\n"
                "            rows = [_run_chunk(tasks[0])]\n"
                "    except Exception:\n"
                "        rows = [_run_chunk((SAMPLES, BASE_SEED))]\n"
                "    dt = round((time.perf_counter() - t0) * 1000, 1)\n"
                "    hits = sum(r[0] for r in rows)\n"
                "    n_tot = sum(r[1] for r in rows)\n"
                "    v_sum = sum(r[2] for r in rows)\n"
                "    v_sq = sum(r[3] for r in rows)\n"
                "    est = round(v_sum / max(1, n_tot), 8)\n"
                "    sps = round(n_tot / max(0.001, dt / 1000.0), 1)\n"
                "    print(json.dumps({'preset': PRESET, 'cores_used': workers, 'samples': n_tot, 'hits': hits, 'sum': v_sum, 'sum_sq': v_sq, 'estimate': est, 'elapsed_ms': dt, 'samples_per_sec': sps}))\n"
            )
            return "python.exec", {
                "code": mc_code,
                "cpu_cores": cores,
                "ram_limit_gb": ram_limit_gb,
                "timeout": timeout_sec,
                "use_gpu": use_gpu,
            }
        if job_type == "parallel_exec":
            return "shell.exec", {"command": payload or "hostname && echo SHARD_OK", "cpu_cores": cores, "ram_limit_gb": ram_limit_gb, "timeout": timeout_sec}
        if job_type == "map_reduce":
            user_code = payload.strip() or "RESULT = {'shard': SHARD_INDEX, 'sum': sum(i*i for i in range(1, 200000))}"
            wrapped = (
                "import json, time\n"
                f"SHARD_INDEX = {shard_idx}\n"
                f"TOTAL_SHARDS = {total_shards}\n"
                f"ALLOCATED_CORES = {cores}\n"
                "t0 = time.perf_counter()\n"
                f"{user_code}\n"
                "dt = round((time.perf_counter() - t0) * 1000, 1)\n"
                "print(json.dumps({'shard': SHARD_INDEX, 'elapsed_ms': dt, 'result': locals().get('RESULT', 'ok')}))\n"
            )
            return "python.exec", {"code": wrapped, "cpu_cores": cores, "ram_limit_gb": ram_limit_gb, "timeout": timeout_sec}
        # Default: Distributed CPU + Memory Compute Benchmark across cores
        bench_code = (
            "import json, math, time, concurrent.futures\n"
            f"CORES = {max(1, cores)}\n"
            "def _crunch(n):\n"
            "    s = 0.0\n"
            "    for k in range(1, 350000):\n"
            "        s += math.sqrt(k + n)\n"
            "    return round(s, 2)\n"
            "t0 = time.perf_counter()\n"
            "with concurrent.futures.ThreadPoolExecutor(max_workers=CORES) as ex:\n"
            "    vals = list(ex.map(_crunch, range(CORES)))\n"
            "dt = round((time.perf_counter() - t0) * 1000, 1)\n"
            "print(json.dumps({'cores_used': CORES, 'elapsed_ms': dt, 'ops': CORES * 350000, 'checksum': round(sum(vals), 2)}))\n"
        )
        return "python.exec", {"code": bench_code, "cpu_cores": cores, "ram_limit_gb": ram_limit_gb, "timeout": timeout_sec}

    def handle_task_response(self, resp: Dict[str, Any]) -> bool:
        tid = str(resp.get("task_id") or "")
        step_id = str(resp.get("step_id") or "")
        match = self._task_to_shard.pop(tid, None)
        if not match and step_id.startswith("grid-"):
            # Match by step_id fallback
            for jid, job in self._jobs.items():
                for sh in job["shards"]:
                    if sh["shard_id"] == step_id:
                        match = (jid, step_id)
                        break
        if not match:
            return False

        job_id, shard_id = match
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return True
            for sh in job["shards"]:
                if sh["shard_id"] == shard_id:
                    status = str(resp.get("status") or "accepted")
                    sh["status"] = "done" if status == "accepted" else "failed"
                    raw_out = (str(resp.get("stdout") or "") or str(resp.get("stderr") or "")).strip()
                    sh["output"] = raw_out[:1500]
                    sh["elapsed_ms"] = int((time.time() - job["started_at"]) * 1000)
                    try:
                        parsed = json.loads(raw_out.splitlines()[-1]) if raw_out else {}
                        if isinstance(parsed, dict):
                            sh["metrics"] = parsed
                    except Exception:
                        pass
                    # Release this node's locked resources immediately
                    self._release_node_lock(sh["node_id"], sh["cores"], sh["ram_gb"], job_id)
                    break

            self._reduce_job_locked(job)
            self._record_telemetry_point()

            if all(s["status"] in ("done", "failed", "stopped") for s in job["shards"]):
                if job["status"] == "running":
                    job["status"] = "completed"
                job["finished_at"] = time.time()
                self.vcs.commit_job(job)
        self._emit()
        return True

    def _reduce_job_locked(self, job: Dict[str, Any]) -> None:
        done_shards = [s for s in job["shards"] if s.get("status") == "done"]
        if not done_shards:
            return
        jtype = job.get("job_type")
        if jtype == "monte_carlo":
            tot_samples = 0
            tot_sum = 0.0
            tot_sq = 0.0
            tot_hits = 0
            tot_sps = 0.0
            preset = str((job.get("options") or {}).get("preset") or "pi")
            for s in done_shards:
                m = s.get("metrics") or {}
                n_s = int(m.get("samples") or 0)
                if n_s <= 0:
                    continue
                tot_samples += n_s
                tot_hits += int(m.get("hits") or 0)
                tot_sum += float(m.get("sum") or 0.0)
                tot_sq += float(m.get("sum_sq") or 0.0)
                tot_sps += float(m.get("samples_per_sec") or 0.0)
            if tot_samples > 0:
                est = tot_sum / tot_samples
                var = max(0.0, (tot_sq / tot_samples) - (est * est))
                std_err = (var / tot_samples) ** 0.5
                ref = 3.141592653589793 if preset == "pi" else (0.746824132812427 if preset == "integral" else None)
                err_pct = round(abs(est - ref) / ref * 100.0, 5) if ref else None
                job["aggregated"] = {
                    "kind": "monte_carlo",
                    "preset": preset,
                    "estimate": round(est, 6),
                    "std_error": round(std_err, 6),
                    "error_pct": err_pct,
                    "total_samples": tot_samples,
                    "total_hits": tot_hits,
                    "throughput_sps": round(tot_sps, 1),
                    "shards_done": len(done_shards),
                    "shards_total": len(job["shards"]),
                }
                conv = job.setdefault("convergence", [])
                conv.append({
                    "step": len(done_shards),
                    "samples": tot_samples,
                    "estimate": round(est, 6),
                    "std_error": round(std_err, 6),
                })
        elif jtype == "benchmark":
            tot_ops = sum(int((s.get("metrics") or {}).get("ops") or 0) for s in done_shards)
            tot_c = sum(int((s.get("metrics") or {}).get("cores_used") or s.get("cores") or 0) for s in done_shards)
            wall_ms = max((int(s.get("elapsed_ms") or 0) for s in done_shards), default=1)
            job["aggregated"] = {
                "kind": "benchmark",
                "total_ops": tot_ops,
                "cores_used": tot_c,
                "wall_ms": wall_ms,
                "ops_per_sec": round(tot_ops / max(0.001, wall_ms / 1000.0), 1),
                "shards_done": len(done_shards),
                "shards_total": len(job["shards"]),
            }

    def retry_shard(self, job_id: str, shard_id: str) -> bool:
        dispatch_info = None
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return False
            for idx, sh in enumerate(job["shards"]):
                if sh["shard_id"] == shard_id and sh["status"] in ("failed", "stopped"):
                    nd = self._nodes.get(sh["node_id"])
                    if not nd or nd["pool"] != "active" or (nd["allocated_cores"] - nd["locked_cores"]) <= 0:
                        return False
                    take_c = min(sh["cores"], nd["allocated_cores"] - nd["locked_cores"])
                    take_r = round(min(sh["ram_gb"], max(0.5, nd["allocated_ram_gb"] - nd["locked_ram_gb"])), 1)
                    nd["locked_cores"] += take_c
                    nd["locked_ram_gb"] = round(nd["locked_ram_gb"] + take_r, 1)
                    nd["locked_by_job"] = job_id
                    sh["cores"] = take_c
                    sh["ram_gb"] = take_r
                    sh["status"] = "running"
                    sh["output"] = "Retrying shard..."
                    job["status"] = "running"
                    opts = job.get("options") or {}
                    action, args = self._build_shard_task(
                        job["job_type"],
                        job.get("payload", ""),
                        idx,
                        len(job["shards"]),
                        take_c,
                        take_r,
                        shard_samples=int(sh.get("target_samples") or 0),
                        mc_preset=str(opts.get("preset") or "pi"),
                        mc_seed=int(opts.get("seed") or 42),
                        timeout_sec=int(opts.get("timeout") or 180),
                        use_gpu=bool(opts.get("use_gpu", False)),
                    )
                    args["step_id"] = sh["shard_id"]
                    dispatch_info = (sh["node_id"], action, args)
                    break
        if not dispatch_info:
            return False
        nid, action, args = dispatch_info
        tid = self._dispatch_fn(nid, action, args)
        with self._lock:
            for sh in self._jobs.get(job_id, {}).get("shards", []):
                if sh["shard_id"] == shard_id:
                    sh["task_id"] = tid
                    break
            if tid:
                self._task_to_shard[tid] = (job_id, shard_id)
        self._emit()
        return True

    def _record_telemetry_point(self) -> None:
        nodes = [n for n in self._nodes.values() if n["pool"] == "active"]
        avg_cpu = round(sum(n.get("cpu_used_pct", 0.0) for n in nodes) / max(1, len(nodes)), 1)
        avg_ram = round(sum(n.get("ram_used_pct", 0.0) for n in nodes) / max(1, len(nodes)), 1)
        ram_used_gb = round(sum(n.get("ram_used_gb", 0.0) for n in nodes), 2)
        locked_cores = sum(int(n.get("locked_cores") or 0) for n in nodes)
        latest_sps = 0.0
        for j in sorted(self._jobs.values(), key=lambda x: x["started_at"], reverse=True):
            agg = j.get("aggregated") or {}
            if agg.get("throughput_sps"):
                latest_sps = float(agg["throughput_sps"])
                break
        self._telemetry_history.append({
            "ts": int(time.time()),
            "cpu_pct": avg_cpu,
            "ram_pct": avg_ram,
            "ram_used_gb": ram_used_gb,
            "locked_cores": locked_cores,
            "throughput_sps": latest_sps,
        })
        if len(self._telemetry_history) > 30:
            self._telemetry_history = self._telemetry_history[-30:]

    def _release_node_lock(self, node_id: str, cores: int, ram_gb: float, job_id: str) -> None:
        nd = self._nodes.get(node_id)
        if not nd:
            return
        nd["locked_cores"] = max(0, int(nd["locked_cores"]) - int(cores))
        nd["locked_ram_gb"] = max(0.0, round(float(nd["locked_ram_gb"]) - float(ram_gb), 1))
        if nd["locked_cores"] == 0:
            nd["gpu_locked"] = False
            if nd["locked_by_job"] == job_id:
                nd["locked_by_job"] = ""

    def stop_job(self, job_id: str) -> bool:
        cancellations: List[tuple[str, str]] = []
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return False
            job["status"] = "stopped"
            job["finished_at"] = time.time()
            for sh in job["shards"]:
                if sh["status"] == "running":
                    sh["status"] = "stopped"
                    sh["output"] = "Stopped, remote PID cancelled & resources released"
                    if sh.get("task_id"):
                        cancellations.append((sh["node_id"], sh["task_id"]))
                    self._release_node_lock(sh["node_id"], sh["cores"], sh["ram_gb"], job_id)
            self.vcs.commit_job(job, message=f"stopped {job_id}")
        for nid, tid in cancellations:
            try:
                self._dispatch_fn(nid, "task.cancel", {"target_task_id": tid})
            except Exception:
                pass
        self._emit()
        return True

    def clean_all(self) -> None:
        with self._lock:
            for jid in list(self._jobs.keys()):
                if self._jobs[jid]["status"] == "running":
                    self.stop_job(jid)
            self._jobs.clear()
            self._task_to_shard.clear()
            for nd in self._nodes.values():
                nd["locked_cores"] = 0
                nd["locked_ram_gb"] = 0.0
                nd["gpu_locked"] = False
                nd["locked_by_job"] = ""
        self._emit()

    def get_snapshot(self) -> Dict[str, Any]:
        with self._lock:
            nodes_list = list(self._nodes.values())
            active = [n for n in nodes_list if n["pool"] == "active"]
            total_cores = sum(n["total_cores"] for n in active)
            allocated_cores = sum(n["allocated_cores"] for n in active)
            locked_cores = sum(n["locked_cores"] for n in active)
            total_ram = round(sum(n["total_ram_gb"] for n in active), 1)
            allocated_ram = round(sum(n["allocated_ram_gb"] for n in active), 1)
            locked_ram = round(sum(n["locked_ram_gb"] for n in active), 1)
            used_ram_gb = round(sum(n.get("ram_used_gb", 0.0) for n in active), 2)
            avg_cpu_pct = round(sum(n.get("cpu_used_pct", 0.0) for n in active) / max(1, len(active)), 1)
            avg_ram_pct = round(sum(n.get("ram_used_pct", 0.0) for n in active) / max(1, len(active)), 1)
            total_vram_gb = round(sum(n["gpu_vram_mb"] for n in active if n["gpu_enabled"]) / 1024.0, 1)
            jobs_list = sorted(self._jobs.values(), key=lambda j: j["started_at"], reverse=True)[:12]
            return {
                "summary": {
                    "active_nodes": len(active),
                    "standby_nodes": len(nodes_list) - len(active),
                    "total_cores": total_cores,
                    "allocated_cores": allocated_cores,
                    "locked_cores": locked_cores,
                    "free_cores": max(0, allocated_cores - locked_cores),
                    "avg_cpu_pct": avg_cpu_pct,
                    "total_ram_gb": total_ram,
                    "allocated_ram_gb": allocated_ram,
                    "locked_ram_gb": locked_ram,
                    "used_ram_gb": used_ram_gb,
                    "avg_ram_pct": avg_ram_pct,
                    "free_ram_gb": max(0.0, round(allocated_ram - locked_ram, 1)),
                    "total_vram_gb": total_vram_gb,
                },
                "nodes": nodes_list,
                "jobs": jobs_list,
                "telemetry_history": list(self._telemetry_history),
            }

    def _emit(self) -> None:
        if callable(self._on_state_changed):
            try:
                self._on_state_changed(self.get_snapshot())
            except Exception:
                pass
