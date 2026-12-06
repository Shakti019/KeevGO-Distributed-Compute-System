"""Git-like Version Control System (VCS) for Distributed Compute Grid Tasks."""

from __future__ import annotations

import difflib
import hashlib
import json
from pathlib import Path
import threading
import time
from typing import Any, Dict, List, Optional


class TaskVCS:
    """Immutable commit-graph VCS for Compute Grid jobs, allocations, and benchmarks."""

    def __init__(self, repo_path: Optional[Path] = None):
        self._path = repo_path or (Path.home() / ".keevgo" / "grid_vcs" / "repo.json")
        self._lock = threading.RLock()
        self._repo = self._load()

    def _load(self) -> Dict[str, Any]:
        if self._path.is_file():
            try:
                data = json.loads(self._path.read_text(encoding="utf-8"))
                if isinstance(data, dict) and "commits" in data:
                    return data
            except Exception:
                pass
        return {"head": "main", "branches": {"main": None}, "commits": {}}

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(json.dumps(self._repo, indent=2), encoding="utf-8")

    def commit_job(self, job: Dict[str, Any], message: str = "") -> Dict[str, Any]:
        with self._lock:
            branch = str(self._repo.get("head") or "main")
            parent = self._repo.get("branches", {}).get(branch)
            ts = time.time()
            elapsed_ms = 0
            if job.get("finished_at") and job.get("started_at"):
                elapsed_ms = max(1, int((job["finished_at"] - job["started_at"]) * 1000))

            body = {
                "parent": parent,
                "branch": branch,
                "timestamp": ts,
                "message": message or f"{job.get('job_type', 'grid')} ({job.get('total_cores', 0)}C, {job.get('status', 'done')})",
                "job_id": job.get("job_id", ""),
                "job_type": job.get("job_type", "benchmark"),
                "payload": job.get("payload", ""),
                "total_cores": int(job.get("total_cores") or 0),
                "total_ram_gb": float(job.get("total_ram_gb") or 0.0),
                "status": str(job.get("status") or "completed"),
                "elapsed_ms": elapsed_ms,
                "shards": [
                    {
                        "node_name": s.get("node_name"),
                        "cores": s.get("cores"),
                        "elapsed_ms": s.get("elapsed_ms"),
                        "status": s.get("status"),
                        "output": str(s.get("output") or "")[:400],
                    }
                    for s in (job.get("shards") or [])
                ],
            }
            digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode("utf-8")).hexdigest()[:8]
            body["hash"] = digest
            self._repo["commits"][digest] = body
            self._repo.setdefault("branches", {})[branch] = digest
            self._save()
            return body

    def log(self, branch: Optional[str] = None, limit: int = 20) -> List[Dict[str, Any]]:
        with self._lock:
            commits = list(self._repo.get("commits", {}).values())
            if branch:
                commits = [c for c in commits if c.get("branch") == branch]
            commits.sort(key=lambda c: c.get("timestamp", 0), reverse=True)
            return commits[:limit]

    def create_branch(self, name: str) -> str:
        clean = (name or "").strip()
        if not clean:
            raise ValueError("Branch name cannot be empty")
        with self._lock:
            cur_branch = str(self._repo.get("head") or "main")
            cur_hash = self._repo.get("branches", {}).get(cur_branch)
            self._repo.setdefault("branches", {})[clean] = cur_hash
            self._repo["head"] = clean
            self._save()
            return clean

    def checkout(self, target: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            if target in self._repo.get("branches", {}):
                self._repo["head"] = target
                self._save()
                h = self._repo["branches"][target]
                return self._repo["commits"].get(h) if h else {"branch": target, "hash": None}
            commit = self._repo.get("commits", {}).get(target)
            if commit:
                return commit
            return None

    def diff(self, hash_a: str, hash_b: str) -> Dict[str, Any]:
        with self._lock:
            ca = self._repo.get("commits", {}).get(hash_a)
            cb = self._repo.get("commits", {}).get(hash_b)
            if not ca or not cb:
                return {"ok": False, "error": "One or both commit hashes not found."}
            payload_diff = "\n".join(
                difflib.unified_diff(
                    str(ca.get("payload") or "").splitlines(),
                    str(cb.get("payload") or "").splitlines(),
                    fromfile=f"{hash_a} ({ca.get('total_cores')}C)",
                    tofile=f"{hash_b} ({cb.get('total_cores')}C)",
                    lineterm="",
                )
            )
            ms_a = max(1, int(ca.get("elapsed_ms") or 1))
            ms_b = max(1, int(cb.get("elapsed_ms") or 1))
            return {
                "ok": True,
                "from": hash_a,
                "to": hash_b,
                "cores_delta": int(cb.get("total_cores", 0)) - int(ca.get("total_cores", 0)),
                "elapsed_ms_a": ms_a,
                "elapsed_ms_b": ms_b,
                "speedup": round(ms_a / ms_b, 2),
                "payload_diff": payload_diff or "(identical payload)",
            }
