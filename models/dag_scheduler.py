"""
Deadlock-free, collision-free multi-device DAG scheduler with capability routing,
per-device CPU/GPU slot leases, resource-key mutual exclusion, and context chaining.
"""

from collections import deque
from dataclasses import dataclass, field
import threading
import time
from typing import Any, Dict, List, Optional, Set, Tuple


@dataclass
class NodeCapability:
    node_id: str
    node_name: str = ""
    os_name: str = "unknown"
    cpu_cores: int = 2
    cpu_workers: int = 4
    gpu_count: int = 0
    gpu_workers: int = 1
    ram_gb: float = 0.0
    tools: List[str] = field(default_factory=list)
    python_packages: List[str] = field(default_factory=list)
    tags: List[str] = field(default_factory=lambda: ["cpu"])
    online: bool = True

    @classmethod
    def from_dict(cls, node_id: str, data: Dict[str, Any]) -> "NodeCapability":
        caps = data.get("capabilities") or data
        return cls(
            node_id=node_id,
            node_name=str(data.get("name") or caps.get("node_name") or node_id),
            os_name=str(caps.get("os", "unknown")),
            cpu_cores=max(1, int(caps.get("cpu_cores", 2))),
            cpu_workers=max(1, int(caps.get("cpu_workers", 4))),
            gpu_count=max(0, int(caps.get("gpu_count", 0))),
            gpu_workers=max(1, int(caps.get("gpu_workers", 1))),
            ram_gb=float(caps.get("ram_gb", 0.0)),
            tools=list(caps.get("tools", [])),
            python_packages=list(caps.get("python_packages", [])),
            tags=list(caps.get("tags", ["cpu"])),
            online=bool(data.get("online", True)),
        )


@dataclass
class DAGTaskStep:
    step_id: str
    description: str
    action: str
    arguments: Dict[str, Any] = field(default_factory=dict)
    depends_on: List[str] = field(default_factory=list)
    required_tags: List[str] = field(default_factory=list)
    device_pool: str = "cpu"  # "cpu" | "gpu"
    preferred_node: Optional[str] = None
    resource_key: Optional[str] = None
    timeout_s: float = 120.0
    max_retries: int = 2

    # Runtime state
    status: str = "pending"  # pending | running | completed | failed
    assigned_node: Optional[str] = None
    task_id: Optional[str] = None
    started_at: float = 0.0
    retries: int = 0
    stdout: str = ""
    stderr: str = ""
    result: str = ""


class DAGCycleError(ValueError):
    """Raised when a task plan contains a circular dependency."""


class DAGScheduler:
    """
    Thread-safe, deadlock-free DAG scheduler:
    - Validates acyclicity via Kahn's topological sort before any dispatch.
    - Never holds locks across network I/O.
    - Enforces per-node CPU/GPU slot leases and optional resource_key mutexes.
    - Chains upstream parent outputs into downstream task arguments.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._nodes: Dict[str, NodeCapability] = {}
        self._steps: Dict[str, DAGTaskStep] = {}
        self._active_cpu: Dict[str, int] = {}
        self._active_gpu: Dict[str, int] = {}
        self._active_resources: Set[str] = set()

    def register_nodes(self, nodes: List[NodeCapability]) -> None:
        with self._lock:
            seen_ids = set()
            for node in nodes:
                seen_ids.add(node.node_id)
                self._nodes[node.node_id] = node
                self._active_cpu.setdefault(node.node_id, 0)
                self._active_gpu.setdefault(node.node_id, 0)
            for nid in list(self._nodes.keys()):
                if nid not in seen_ids:
                    self._nodes[nid].online = False

    def load_plan(self, steps: List[DAGTaskStep]) -> List[str]:
        """Validate DAG for cycles and missing dependencies; return topological order."""
        step_map = {s.step_id: s for s in steps}
        in_degree: Dict[str, int] = {s.step_id: 0 for s in steps}
        dependents: Dict[str, List[str]] = {s.step_id: [] for s in steps}

        for step in steps:
            for dep in step.depends_on:
                if dep not in step_map:
                    raise ValueError(f"Step '{step.step_id}' depends on unknown step '{dep}'.")
                in_degree[step.step_id] += 1
                dependents[dep].append(step.step_id)

        queue = deque([sid for sid, deg in in_degree.items() if deg == 0])
        topo_order: List[str] = []
        while queue:
            cur = queue.popleft()
            topo_order.append(cur)
            for nxt in dependents[cur]:
                in_degree[nxt] -= 1
                if in_degree[nxt] == 0:
                    queue.append(nxt)

        if len(topo_order) != len(steps):
            raise DAGCycleError("Task plan contains a circular dependency (deadlock risk).")

        with self._lock:
            self._steps = step_map
            self._active_resources.clear()
            for nid in self._active_cpu:
                self._active_cpu[nid] = 0
            for nid in self._active_gpu:
                self._active_gpu[nid] = 0
        return topo_order

    def _score_node(self, node: NodeCapability, step: DAGTaskStep) -> Optional[float]:
        if not node.online:
            return None

        if step.device_pool == "gpu":
            used = self._active_gpu.get(node.node_id, 0)
            cap = node.gpu_workers
        else:
            used = self._active_cpu.get(node.node_id, 0)
            cap = node.cpu_workers

        if used >= cap:
            return None

        score = (cap - used) / float(cap)
        if step.preferred_node and node.node_id == step.preferred_node:
            score += 2.0

        node_caps = set(node.tags) | set(node.tools) | set(node.python_packages)
        for req in step.required_tags:
            if req in node_caps:
                score += 1.5
            elif req == "gpu" and node.gpu_count == 0:
                score -= 5.0
            else:
                score -= 0.5

        if step.device_pool == "gpu" and node.gpu_count > 0:
            score += 2.0
        return score

    def _build_chained_arguments(self, step: DAGTaskStep) -> Dict[str, Any]:
        args = dict(step.arguments)
        args["step_id"] = step.step_id
        args["device"] = step.device_pool

        upstream: Dict[str, Dict[str, Any]] = {}
        for dep_id in step.depends_on:
            parent = self._steps.get(dep_id)
            if parent is not None:
                upstream[dep_id] = {
                    "node_id": parent.assigned_node,
                    "status": parent.status,
                    "stdout": parent.stdout,
                    "result": parent.result,
                }
        if upstream:
            args["upstream_context"] = upstream
            for key in ("code", "command", "prompt"):
                if isinstance(args.get(key), str):
                    val = args[key]
                    for dep_id, ctx in upstream.items():
                        val = val.replace(f"{{{{context.{dep_id}}}}}", ctx["stdout"])
                    args[key] = val
        return args

    def pop_ready_dispatches(self) -> List[Tuple[DAGTaskStep, str, Dict[str, Any]]]:
        """
        Atomically lease node slots + resource locks for all ready steps.
        Returns [(step, target_node_id, chained_arguments)].
        """
        dispatches: List[Tuple[DAGTaskStep, str, Dict[str, Any]]] = []
        with self._lock:
            for step in self._steps.values():
                if step.status != "pending":
                    continue
                if any(self._steps[d].status != "completed" for d in step.depends_on):
                    continue
                if step.resource_key and step.resource_key in self._active_resources:
                    continue

                best_node: Optional[NodeCapability] = None
                best_score = -1e9
                for node in self._nodes.values():
                    sc = self._score_node(node, step)
                    if sc is not None and sc > best_score:
                        best_score = sc
                        best_node = node

                if best_node is None:
                    continue

                # Acquire lease
                if step.device_pool == "gpu":
                    self._active_gpu[best_node.node_id] = self._active_gpu.get(best_node.node_id, 0) + 1
                else:
                    self._active_cpu[best_node.node_id] = self._active_cpu.get(best_node.node_id, 0) + 1
                if step.resource_key:
                    self._active_resources.add(step.resource_key)

                step.status = "running"
                step.assigned_node = best_node.node_id
                step.started_at = time.monotonic()
                chained_args = self._build_chained_arguments(step)
                dispatches.append((step, best_node.node_id, chained_args))
        return dispatches

    def _release_lease_locked(self, step: DAGTaskStep) -> None:
        if step.assigned_node:
            if step.device_pool == "gpu":
                cur = self._active_gpu.get(step.assigned_node, 0)
                self._active_gpu[step.assigned_node] = max(0, cur - 1)
            else:
                cur = self._active_cpu.get(step.assigned_node, 0)
                self._active_cpu[step.assigned_node] = max(0, cur - 1)
        if step.resource_key:
            self._active_resources.discard(step.resource_key)

    def complete_step(
        self,
        step_id: str,
        success: bool,
        stdout: str = "",
        stderr: str = "",
        result: str = "",
    ) -> Optional[DAGTaskStep]:
        with self._lock:
            step = self._steps.get(step_id)
            if step is None or step.status != "running":
                return None
            self._release_lease_locked(step)
            step.stdout = stdout
            step.stderr = stderr
            step.result = result
            step.status = "completed" if success else "failed"
            return step

    def reschedule_step(self, step_id: str, updated_arguments: Optional[Dict[str, Any]] = None) -> bool:
        with self._lock:
            step = self._steps.get(step_id)
            if step is None or step.retries >= step.max_retries:
                return False
            if step.status == "running":
                self._release_lease_locked(step)
            step.retries += 1
            step.status = "pending"
            step.assigned_node = None
            if updated_arguments is not None:
                step.arguments = updated_arguments
            return True

    def check_timeouts_and_offline(self) -> List[DAGTaskStep]:
        """Release leases for timed-out or offline-node running steps so they can be retried."""
        expired: List[DAGTaskStep] = []
        now = time.monotonic()
        with self._lock:
            for step in self._steps.values():
                if step.status != "running":
                    continue
                node = self._nodes.get(step.assigned_node or "")
                node_dead = node is None or not node.online
                timed_out = (now - step.started_at) > step.timeout_s
                if node_dead or timed_out:
                    self._release_lease_locked(step)
                    step.stderr = "Node disconnected" if node_dead else f"Timed out after {step.timeout_s}s"
                    step.status = "failed"
                    expired.append(step)
        return expired

    def is_finished(self) -> bool:
        with self._lock:
            if not self._steps:
                return True
            return all(s.status in ("completed", "failed") for s in self._steps.values())

    def snapshot(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "steps": {
                    sid: {
                        "status": s.status,
                        "assigned_node": s.assigned_node,
                        "device_pool": s.device_pool,
                        "retries": s.retries,
                        "result": s.result,
                    }
                    for sid, s in self._steps.items()
                },
                "active_cpu": dict(self._active_cpu),
                "active_gpu": dict(self._active_gpu),
            }
