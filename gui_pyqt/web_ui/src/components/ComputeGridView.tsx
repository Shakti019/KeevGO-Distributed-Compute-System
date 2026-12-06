import { useEffect, useState } from "react";
import {
  Cpu,
  Database,
  GripVertical,
  HardDrive,
  Layers,
  Lock,
  Play,
  Square,
  Trash2,
  Unlock,
  Zap,
} from "lucide-react";
import { keevgoBridge } from "../bridge";
import type { ComputeGridState, GridNodeAllocation, ThemeMode } from "../types";

interface ComputeGridViewProps {
  theme: ThemeMode;
  onToast: (level: "info" | "success" | "error", msg: string) => void;
}

const EMPTY_GRID: ComputeGridState = {
  summary: {
    active_nodes: 0,
    standby_nodes: 0,
    total_cores: 0,
    allocated_cores: 0,
    locked_cores: 0,
    free_cores: 0,
    total_ram_gb: 0,
    allocated_ram_gb: 0,
    locked_ram_gb: 0,
    free_ram_gb: 0,
    total_vram_gb: 0,
  },
  nodes: [],
  jobs: [],
};

export function ComputeGridView({ theme, onToast }: ComputeGridViewProps) {
  const isDark = theme === "dark";
  const [grid, setGrid] = useState<ComputeGridState>(EMPTY_GRID);
  const [dragNodeId, setDragNodeId] = useState<string | null>(null);
  const [jobType, setJobType] = useState<"benchmark" | "map_reduce" | "parallel_exec">("benchmark");
  const [payload, setPayload] = useState<string>(
    "RESULT = {'shard': SHARD_INDEX, 'sum_sq': sum(i * i for i in range(1, 250000))}"
  );
  const [reqCores, setReqCores] = useState<number>(0);
  const [useGpu, setUseGpu] = useState<boolean>(false);

  useEffect(() => {
    keevgoBridge.getGridState().then((snap) => {
      if (snap) setGrid(snap);
    });
    const unsub = keevgoBridge.onGridState((snap) => setGrid(snap));
    return () => {
      unsub();
    };
  }, []);

  const activeNodes = grid.nodes.filter((n) => n.pool === "active");
  const standbyNodes = grid.nodes.filter((n) => n.pool === "standby");
  const { summary } = grid;

  const cardCls = isDark
    ? "border-zinc-800/90 bg-zinc-950/80 text-zinc-100"
    : "border-zinc-200/90 bg-white/85 text-zinc-900 shadow-sm";
  const subCardCls = isDark
    ? "border-zinc-800 bg-zinc-900/70"
    : "border-zinc-200/80 bg-zinc-50/80";

  const handleDropTo = (targetPool: "active" | "standby") => {
    if (!dragNodeId) return;
    const nd = grid.nodes.find((n) => n.node_id === dragNodeId);
    setDragNodeId(null);
    if (!nd || nd.pool === targetPool) return;
    if (nd.locked_cores > 0 && targetPool === "standby") {
      onToast("error", `Cannot move ${nd.name} to Standby while ${nd.locked_cores} cores are locked by a running job.`);
      return;
    }
    keevgoBridge.updateGridAllocation(
      nd.node_id,
      targetPool,
      nd.allocated_cores,
      nd.allocated_ram_gb,
      nd.gpu_enabled
    );
  };

  const handleRunJob = async () => {
    const res = await keevgoBridge.submitGridJob(jobType, payload, reqCores, useGpu);
    if (!res.ok) {
      onToast("error", res.error || "Failed to dispatch Compute Grid job.");
      return;
    }
    onToast("success", `Dispatched Grid Job ${res.job_id}`);
  };

  const renderNodeCard = (nd: GridNodeAllocation) => {
    const isLocked = nd.locked_cores > 0;
    return (
      <div
        key={nd.node_id}
        draggable
        onDragStart={() => setDragNodeId(nd.node_id)}
        onDragEnd={() => setDragNodeId(null)}
        className={`rounded-2xl border p-4 transition-all cursor-grab active:cursor-grabbing ${cardCls}`}
      >
        <div className="mb-3 flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 min-w-0">
            <GripVertical className="h-4 w-4 shrink-0 text-zinc-400" />
            <div className="min-w-0">
              <div className="truncate text-xs font-bold">{nd.name}</div>
              <div className="text-[10px] text-zinc-500">
                {nd.os} · {nd.addr}
              </div>
            </div>
          </div>

          <div className="flex items-center gap-1.5">
            <span
              className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                isLocked
                  ? "bg-amber-500/15 text-amber-500"
                  : "bg-emerald-500/15 text-emerald-500"
              }`}
            >
              {isLocked ? <Lock className="h-3 w-3" /> : <Unlock className="h-3 w-3" />}
              {isLocked ? `${nd.locked_cores}C Locked` : "Free"}
            </span>
            <button
              type="button"
              onClick={() =>
                keevgoBridge.updateGridAllocation(
                  nd.node_id,
                  nd.pool === "active" ? "standby" : "active",
                  nd.allocated_cores,
                  nd.allocated_ram_gb,
                  nd.gpu_enabled
                )
              }
              className={`rounded-lg border px-2 py-1 text-[10px] font-medium ${
                isDark
                  ? "border-zinc-800 bg-zinc-900 hover:bg-zinc-800"
                  : "border-zinc-200 bg-white hover:bg-zinc-100"
              }`}
            >
              {nd.pool === "active" ? "To Standby" : "Add to Grid"}
            </button>
          </div>
        </div>

        <div className="space-y-2.5 text-xs">
          <div>
            <div className="mb-1 flex justify-between text-[11px]">
              <span className="text-zinc-500">CPU Allocation</span>
              <span className="font-semibold">
                {nd.allocated_cores} / {nd.total_cores} Cores ({nd.cpu_used_pct}% live)
              </span>
            </div>
            <input
              type="range"
              min={Math.max(1, nd.locked_cores)}
              max={nd.total_cores}
              step={1}
              value={nd.allocated_cores}
              onChange={(e) =>
                keevgoBridge.updateGridAllocation(
                  nd.node_id,
                  nd.pool,
                  Number(e.target.value),
                  nd.allocated_ram_gb,
                  nd.gpu_enabled
                )
              }
              className="w-full accent-sky-500"
            />
          </div>

          <div>
            <div className="mb-1 flex justify-between text-[11px]">
              <span className="text-zinc-500">RAM Allocation</span>
              <span className="font-semibold">
                {nd.allocated_ram_gb} / {nd.total_ram_gb} GB ({nd.ram_used_pct}% live)
              </span>
            </div>
            <input
              type="range"
              min={Math.max(0.5, nd.locked_ram_gb)}
              max={Math.max(1, nd.total_ram_gb)}
              step={0.5}
              value={nd.allocated_ram_gb}
              onChange={(e) =>
                keevgoBridge.updateGridAllocation(
                  nd.node_id,
                  nd.pool,
                  nd.allocated_cores,
                  Number(e.target.value),
                  nd.gpu_enabled
                )
              }
              className="w-full accent-emerald-500"
            />
          </div>

          {nd.gpu_count > 0 && (
            <div className="flex items-center justify-between pt-1 text-[11px]">
              <span className="text-zinc-500 truncate">
                GPU: {nd.gpu_name || `${nd.gpu_count}x GPU`} ({Math.round(nd.gpu_vram_mb)} MB)
              </span>
              <button
                type="button"
                onClick={() =>
                  keevgoBridge.updateGridAllocation(
                    nd.node_id,
                    nd.pool,
                    nd.allocated_cores,
                    nd.allocated_ram_gb,
                    !nd.gpu_enabled
                  )
                }
                className={`rounded-full px-2.5 py-0.5 text-[10px] font-semibold ${
                  nd.gpu_enabled
                    ? "bg-violet-500/15 text-violet-500"
                    : "bg-zinc-500/15 text-zinc-500"
                }`}
              >
                {nd.gpu_enabled ? "GPU Active" : "GPU Off"}
              </button>
            </div>
          )}
        </div>
      </div>
    );
  };

  return (
    <div className="mx-auto max-w-6xl space-y-5 p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold tracking-tight">Unified Compute Grid</h1>
          <p className="text-xs text-zinc-500">
            Drag devices between Standby and Active Grid, adjust core/RAM allocations, lock resources per job, and stop/clean anytime.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => {
              keevgoBridge.cleanGridJobs();
              onToast("info", "Cleared grid jobs & released all resource locks.");
            }}
            className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-2 text-xs font-semibold ${
              isDark
                ? "border-zinc-800 bg-zinc-900 hover:bg-zinc-800"
                : "border-zinc-200 bg-white hover:bg-zinc-100"
            }`}
          >
            <Trash2 className="h-3.5 w-3.5 text-rose-500" />
            <span>Clean &amp; Unlock All</span>
          </button>
        </div>
      </div>

      {/* Combined System Compute Summary */}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <div className={`rounded-2xl border p-4 ${cardCls}`}>
          <div className="flex items-center justify-between text-xs text-zinc-500">
            <span>Grid CPU Cores</span>
            <Cpu className="h-4 w-4 text-sky-500" />
          </div>
          <div className="mt-1.5 text-2xl font-bold">
            {summary.free_cores} <span className="text-xs font-medium text-zinc-500">/ {summary.allocated_cores} free</span>
          </div>
          <div className="mt-1 text-[11px] text-amber-500">{summary.locked_cores} cores locked</div>
        </div>

        <div className={`rounded-2xl border p-4 ${cardCls}`}>
          <div className="flex items-center justify-between text-xs text-zinc-500">
            <span>Grid Memory</span>
            <Database className="h-4 w-4 text-emerald-500" />
          </div>
          <div className="mt-1.5 text-2xl font-bold">
            {summary.free_ram_gb} <span className="text-xs font-medium text-zinc-500">/ {summary.allocated_ram_gb} GB</span>
          </div>
          <div className="mt-1 text-[11px] text-amber-500">{summary.locked_ram_gb} GB locked</div>
        </div>

        <div className={`rounded-2xl border p-4 ${cardCls}`}>
          <div className="flex items-center justify-between text-xs text-zinc-500">
            <span>Combined VRAM</span>
            <Zap className="h-4 w-4 text-violet-500" />
          </div>
          <div className="mt-1.5 text-2xl font-bold">{summary.total_vram_gb} GB</div>
          <div className="mt-1 text-[11px] text-zinc-500">GPU compute pool</div>
        </div>

        <div className={`rounded-2xl border p-4 ${cardCls}`}>
          <div className="flex items-center justify-between text-xs text-zinc-500">
            <span>Cluster Nodes</span>
            <Layers className="h-4 w-4 text-blue-500" />
          </div>
          <div className="mt-1.5 text-2xl font-bold">{summary.active_nodes} Active</div>
          <div className="mt-1 text-[11px] text-zinc-500">{summary.standby_nodes} on standby</div>
        </div>
      </div>

      {/* Draggable Pools */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <div
          onDragOver={(e) => e.preventDefault()}
          onDrop={() => handleDropTo("active")}
          className={`rounded-2xl border p-4 lg:col-span-2 ${subCardCls}`}
        >
          <div className="mb-3 flex items-center justify-between">
            <span className="text-xs font-bold uppercase tracking-wider text-emerald-500">
              Active Compute Grid Pool ({activeNodes.length})
            </span>
            <span className="text-[11px] text-zinc-500">Drag devices here to combine compute</span>
          </div>
          {activeNodes.length === 0 ? (
            <div className="rounded-xl border border-dashed border-zinc-400/30 p-8 text-center text-xs text-zinc-500">
              No active devices in Grid Pool. Connect a device or drag one from Standby.
            </div>
          ) : (
            <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
              {activeNodes.map(renderNodeCard)}
            </div>
          )}
        </div>

        <div
          onDragOver={(e) => e.preventDefault()}
          onDrop={() => handleDropTo("standby")}
          className={`rounded-2xl border p-4 ${subCardCls}`}
        >
          <div className="mb-3 flex items-center justify-between">
            <span className="text-xs font-bold uppercase tracking-wider text-zinc-500">
              Standby Pool ({standbyNodes.length})
            </span>
            <HardDrive className="h-3.5 w-3.5 text-zinc-400" />
          </div>
          {standbyNodes.length === 0 ? (
            <div className="rounded-xl border border-dashed border-zinc-400/30 p-8 text-center text-xs text-zinc-500">
              Drag any device here to exclude it from Grid allocation.
            </div>
          ) : (
            <div className="space-y-3">{standbyNodes.map(renderNodeCard)}</div>
          )}
        </div>
      </div>

      {/* Compute Job Launcher */}
      <div className={`rounded-2xl border p-4 ${cardCls}`}>
        <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
          <span className="text-sm font-bold">Dispatch Grid Compute Task</span>
          <div className="flex flex-wrap items-center gap-2">
            {(["benchmark", "map_reduce", "parallel_exec"] as const).map((t) => (
              <button
                key={t}
                type="button"
                onClick={() => setJobType(t)}
                className={`rounded-full px-3 py-1 text-xs font-semibold transition-colors ${
                  jobType === t
                    ? "bg-sky-500 text-white"
                    : isDark
                    ? "bg-zinc-900 text-zinc-400 hover:text-zinc-200"
                    : "bg-zinc-100 text-zinc-600 hover:text-zinc-900"
                }`}
              >
                {t === "benchmark" ? "CPU Grid Benchmark" : t === "map_reduce" ? "Map-Reduce Python" : "Parallel Shell"}
              </button>
            ))}
          </div>
        </div>

        {jobType !== "benchmark" && (
          <textarea
            rows={3}
            value={payload}
            onChange={(e) => setPayload(e.target.value)}
            placeholder={
              jobType === "map_reduce"
                ? "Python code using SHARD_INDEX, TOTAL_SHARDS, ALLOCATED_CORES; assign RESULT = ..."
                : "Shell command to run in parallel across all Active Grid devices..."
            }
            className={`mb-3 w-full rounded-xl border p-3 font-mono text-xs outline-none ${
              isDark
                ? "border-zinc-800 bg-zinc-900 text-zinc-100"
                : "border-zinc-200 bg-zinc-50 text-zinc-900"
            }`}
          />
        )}

        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-4 text-xs">
            <label className="flex items-center gap-2">
              <span className="text-zinc-500">Cores to Lock (0 = All Free):</span>
              <input
                type="number"
                min={0}
                max={Math.max(0, summary.free_cores)}
                value={reqCores}
                onChange={(e) => setReqCores(Math.max(0, Number(e.target.value)))}
                className={`w-20 rounded-lg border px-2 py-1 text-xs ${
                  isDark ? "border-zinc-800 bg-zinc-900" : "border-zinc-200 bg-white"
                }`}
              />
            </label>
            <label className="flex items-center gap-1.5 cursor-pointer">
              <input
                type="checkbox"
                checked={useGpu}
                onChange={(e) => setUseGpu(e.target.checked)}
              />
              <span>Lock GPUs</span>
            </label>
          </div>

          <button
            type="button"
            onClick={handleRunJob}
            className="inline-flex items-center gap-2 rounded-xl bg-emerald-500 px-4 py-2 text-xs font-bold text-white shadow-sm hover:bg-emerald-600"
          >
            <Play className="h-3.5 w-3.5" />
            <span>Lock Resources &amp; Run on Grid</span>
          </button>
        </div>
      </div>

      {/* Active & Recent Grid Jobs */}
      {grid.jobs.length > 0 && (
        <div className={`rounded-2xl border p-4 ${cardCls}`}>
          <div className="mb-3 text-sm font-bold">Grid Job Executions ({grid.jobs.length})</div>
          <div className="space-y-3">
            {grid.jobs.map((job) => (
              <div key={job.job_id} className={`rounded-xl border p-3 ${subCardCls}`}>
                <div className="mb-2 flex items-center justify-between">
                  <div className="flex items-center gap-2 text-xs font-bold">
                    <span>{job.job_id}</span>
                    <span className="rounded-full bg-sky-500/15 px-2 py-0.5 text-[10px] text-sky-500">
                      {job.job_type} · {job.total_cores}C / {job.total_ram_gb}GB
                    </span>
                    <span
                      className={`rounded-full px-2 py-0.5 text-[10px] uppercase ${
                        job.status === "running"
                          ? "bg-amber-500/15 text-amber-500"
                          : job.status === "completed"
                          ? "bg-emerald-500/15 text-emerald-500"
                          : "bg-rose-500/15 text-rose-500"
                      }`}
                    >
                      {job.status}
                    </span>
                  </div>
                  {job.status === "running" && (
                    <button
                      type="button"
                      onClick={() => keevgoBridge.stopGridJob(job.job_id)}
                      className="inline-flex items-center gap-1 rounded-lg bg-rose-500/15 px-2.5 py-1 text-[11px] font-semibold text-rose-500 hover:bg-rose-500/25"
                    >
                      <Square className="h-3 w-3" />
                      <span>Stop &amp; Release</span>
                    </button>
                  )}
                </div>

                <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
                  {job.shards.map((sh) => (
                    <div
                      key={sh.shard_id}
                      className={`rounded-lg border p-2.5 text-[11px] ${
                        isDark ? "border-zinc-800 bg-zinc-950" : "border-zinc-200 bg-white"
                      }`}
                    >
                      <div className="flex items-center justify-between font-semibold">
                        <span>{sh.node_name} ({sh.cores}C · {sh.ram_gb}GB)</span>
                        <span className="text-zinc-500">{sh.status} {sh.elapsed_ms ? `· ${sh.elapsed_ms}ms` : ""}</span>
                      </div>
                      {sh.output && (
                        <pre className="mt-1.5 max-h-20 overflow-auto whitespace-pre-wrap font-mono text-[10px] text-zinc-500">
                          {sh.output}
                        </pre>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
