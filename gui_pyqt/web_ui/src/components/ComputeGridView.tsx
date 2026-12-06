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

function RadialGauge({
  value,
  label,
  sub,
  color,
  isDark,
}: {
  value: number;
  label: string;
  sub: string;
  color: string;
  isDark: boolean;
}) {
  const clamped = Math.max(0, Math.min(100, value));
  const r = 34;
  const circ = 2 * Math.PI * r;
  const offset = circ - (clamped / 100) * circ;
  return (
    <div className="flex flex-col items-center">
      <div className="relative flex h-24 w-24 items-center justify-center">
        <svg className="h-24 w-24 -rotate-90" viewBox="0 0 84 84">
          <circle
            cx="42"
            cy="42"
            r={r}
            fill="none"
            stroke={isDark ? "#27272A" : "#E4E4E7"}
            strokeWidth="7"
          />
          <circle
            cx="42"
            cy="42"
            r={r}
            fill="none"
            stroke={color}
            strokeWidth="7"
            strokeLinecap="round"
            strokeDasharray={circ}
            strokeDashoffset={offset}
            className="transition-all duration-500"
          />
        </svg>
        <div className="absolute text-center">
          <div className="text-base font-bold">{Math.round(clamped)}%</div>
        </div>
      </div>
      <div className="mt-1 text-xs font-semibold">{label}</div>
      <div className="text-[11px] opacity-60">{sub}</div>
    </div>
  );
}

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

  const cardClass = isDark
    ? "border-zinc-800/80 bg-zinc-950/90 text-zinc-100"
    : "border-zinc-200/90 bg-white/90 text-zinc-900 shadow-sm";
  const subCardClass = isDark
    ? "border-zinc-800 bg-zinc-900/60"
    : "border-zinc-200/80 bg-zinc-50/80";

  const cpuAllocPct = summary.total_cores > 0 ? (summary.allocated_cores / summary.total_cores) * 100 : 0;
  const ramAllocPct = summary.total_ram_gb > 0 ? (summary.allocated_ram_gb / summary.total_ram_gb) * 100 : 0;
  const gpuCountTotal = activeNodes.reduce((acc, n) => acc + (n.gpu_count || 0), 0);
  const gpuEnabledCount = activeNodes.reduce((acc, n) => acc + (n.gpu_enabled ? n.gpu_count : 0), 0);
  const gpuPct = gpuCountTotal > 0 ? (gpuEnabledCount / gpuCountTotal) * 100 : 0;

  // Build flat virtual core map across all active nodes (capped at 24 tiles for clean UI)
  const coreTiles: { nodeName: string; coreIdx: number; state: "locked" | "free" | "unallocated" }[] = [];
  for (const nd of activeNodes) {
    for (let i = 0; i < nd.total_cores && coreTiles.length < 24; i++) {
      if (i < nd.locked_cores) coreTiles.push({ nodeName: nd.name, coreIdx: i, state: "locked" });
      else if (i < nd.allocated_cores) coreTiles.push({ nodeName: nd.name, coreIdx: i, state: "free" });
      else coreTiles.push({ nodeName: nd.name, coreIdx: i, state: "unallocated" });
    }
  }

  // Memory cells (36 blocks)
  const memCellsTotal = 36;
  const lockedMemCells = summary.total_ram_gb > 0 ? Math.round((summary.locked_ram_gb / summary.total_ram_gb) * memCellsTotal) : 0;
  const allocMemCells = summary.total_ram_gb > 0 ? Math.round((summary.allocated_ram_gb / summary.total_ram_gb) * memCellsTotal) : 0;

  const handleScaleAllCores = (pct: number) => {
    for (const nd of activeNodes) {
      const target = Math.max(1, Math.round((nd.total_cores * pct) / 100));
      keevgoBridge.updateGridAllocation(nd.node_id, nd.pool, target, nd.allocated_ram_gb, nd.gpu_enabled);
    }
  };

  const handleDropTo = (targetPool: "active" | "standby") => {
    if (!dragNodeId) return;
    const nd = grid.nodes.find((n) => n.node_id === dragNodeId);
    setDragNodeId(null);
    if (!nd || nd.pool === targetPool) return;
    if (nd.locked_cores > 0 && targetPool === "standby") {
      onToast("error", `Cannot move ${nd.name} to Standby while ${nd.locked_cores} cores are locked.`);
      return;
    }
    keevgoBridge.updateGridAllocation(nd.node_id, targetPool, nd.allocated_cores, nd.allocated_ram_gb, nd.gpu_enabled);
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
        className={`rounded-2xl border p-4 transition-all cursor-grab active:cursor-grabbing ${cardClass}`}
      >
        <div className="mb-3 flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 min-w-0">
            <GripVertical className="h-4 w-4 shrink-0 text-zinc-400" />
            <div className="min-w-0">
              <div className="truncate text-xs font-bold">{nd.name}</div>
              <div className="text-[10px] opacity-60">
                {nd.os} · {nd.addr}
              </div>
            </div>
          </div>

          <div className="flex items-center gap-1.5">
            <span
              className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                isLocked ? "bg-amber-500/15 text-amber-500" : "bg-emerald-500/15 text-emerald-500"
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
                isDark ? "border-zinc-800 bg-zinc-900 hover:bg-zinc-800" : "border-zinc-200 bg-white hover:bg-zinc-100"
              }`}
            >
              {nd.pool === "active" ? "Standby" : "Activate"}
            </button>
          </div>
        </div>

        <div className="space-y-2.5 text-xs">
          <div>
            <div className="mb-1 flex justify-between text-[11px]">
              <span className="opacity-70">CPU Slice</span>
              <span className="font-mono font-semibold">
                {nd.allocated_cores}/{nd.total_cores}C ({nd.cpu_used_pct}% live)
              </span>
            </div>
            <input
              type="range"
              min={Math.max(1, nd.locked_cores)}
              max={nd.total_cores}
              step={1}
              value={nd.allocated_cores}
              onChange={(e) =>
                keevgoBridge.updateGridAllocation(nd.node_id, nd.pool, Number(e.target.value), nd.allocated_ram_gb, nd.gpu_enabled)
              }
              className="w-full accent-blue-500"
            />
          </div>

          <div>
            <div className="mb-1 flex justify-between text-[11px]">
              <span className="opacity-70">RAM Slice</span>
              <span className="font-mono font-semibold">
                {nd.allocated_ram_gb}/{nd.total_ram_gb} GB ({nd.ram_used_pct}% live)
              </span>
            </div>
            <input
              type="range"
              min={Math.max(0.5, nd.locked_ram_gb)}
              max={Math.max(1, nd.total_ram_gb)}
              step={0.5}
              value={nd.allocated_ram_gb}
              onChange={(e) =>
                keevgoBridge.updateGridAllocation(nd.node_id, nd.pool, nd.allocated_cores, Number(e.target.value), nd.gpu_enabled)
              }
              className="w-full accent-emerald-500"
            />
          </div>

          {nd.gpu_count > 0 && (
            <div className="flex items-center justify-between pt-1 text-[11px]">
              <span className="truncate opacity-70">
                {nd.gpu_name || `${nd.gpu_count}x GPU`} · {Math.round(nd.gpu_vram_mb)} MB
              </span>
              <button
                type="button"
                onClick={() =>
                  keevgoBridge.updateGridAllocation(nd.node_id, nd.pool, nd.allocated_cores, nd.allocated_ram_gb, !nd.gpu_enabled)
                }
                className={`rounded-full px-2.5 py-0.5 text-[10px] font-semibold ${
                  nd.gpu_enabled ? "bg-violet-500/15 text-violet-500" : "bg-zinc-500/15 text-zinc-500"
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
    <div className="h-full overflow-y-auto px-6 py-5">
      {/* Header matching DeviceInspectorView */}
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div
            className={`flex h-9 w-9 items-center justify-center rounded-xl border ${
              isDark ? "border-zinc-800 bg-zinc-900" : "border-zinc-200 bg-white shadow-sm"
            }`}
          >
            <Layers className="h-4 w-4 text-blue-500" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h2 className="text-lg font-bold tracking-tight">Unified Compute Grid</h2>
              <span className="rounded-md bg-emerald-500/15 px-2 py-0.5 text-[11px] font-semibold text-emerald-500">
                {summary.active_nodes} Active · {summary.standby_nodes} Standby
              </span>
            </div>
            <p className="text-xs opacity-60">
              {summary.total_cores} Combined Cores · {summary.total_ram_gb} GB RAM · {summary.total_vram_gb} GB VRAM
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => {
              keevgoBridge.cleanGridJobs();
              onToast("info", "Cleared grid jobs & released all resource locks.");
            }}
            className={`flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-medium ${
              isDark ? "border-zinc-800 bg-zinc-900 hover:bg-zinc-800" : "border-zinc-200 bg-white hover:bg-zinc-100"
            }`}
          >
            <Trash2 className="h-3.5 w-3.5 text-rose-500" />
            <span>Clean &amp; Unlock</span>
          </button>
          <button
            type="button"
            onClick={handleRunJob}
            className="flex items-center gap-1.5 rounded-xl bg-emerald-600 px-3.5 py-1.5 text-xs font-semibold text-white shadow-sm hover:bg-emerald-500"
          >
            <Play className="h-3.5 w-3.5" />
            <span>Run on Grid</span>
          </button>
        </div>
      </div>

      {/* Row 1: Exact 3-Card Hardware Bento matching DeviceInspectorView */}
      <div className="mb-4 grid grid-cols-1 gap-4 lg:grid-cols-3">
        {/* Card 1: Combined Radial Gauges */}
        <div className={`flex items-center justify-around rounded-2xl border p-5 ${cardClass}`}>
          <RadialGauge
            value={cpuAllocPct}
            label="CPU Pool"
            sub={`${summary.free_cores} / ${summary.allocated_cores} Free`}
            color="#3B82F6"
            isDark={isDark}
          />
          <RadialGauge
            value={ramAllocPct}
            label="Memory Pool"
            sub={`${summary.free_ram_gb} / ${summary.allocated_ram_gb} GB`}
            color="#10B981"
            isDark={isDark}
          />
          <RadialGauge
            value={gpuPct}
            label="GPU Pool"
            sub={`${summary.total_vram_gb} GB VRAM`}
            color="#8B5CF6"
            isDark={isDark}
          />
        </div>

        {/* Card 2: Combined CPU Core Matrix */}
        <div className={`rounded-2xl border p-5 ${cardClass}`}>
          <div className="mb-3 flex items-center justify-between">
            <div className="flex items-center gap-2 text-sm font-semibold">
              <Cpu className="h-4 w-4 text-blue-500" />
              <span>Grid Cores ({summary.allocated_cores} / {summary.total_cores})</span>
            </div>
            <div className="flex items-center gap-1">
              {[25, 50, 75, 100].map((pct) => (
                <button
                  key={pct}
                  type="button"
                  onClick={() => handleScaleAllCores(pct)}
                  className={`rounded-lg px-2 py-0.5 text-[10px] font-semibold transition-colors ${
                    isDark ? "bg-zinc-800 text-zinc-400 hover:text-zinc-100" : "bg-zinc-100 text-zinc-600 hover:text-zinc-900"
                  }`}
                >
                  {pct}%
                </button>
              ))}
            </div>
          </div>
          {coreTiles.length === 0 ? (
            <div className="py-8 text-center text-xs opacity-60">No active nodes in Compute Grid.</div>
          ) : (
            <div className="grid grid-cols-4 gap-2 sm:grid-cols-6">
              {coreTiles.map((c, idx) => {
                const tone =
                  c.state === "locked"
                    ? "border-amber-500/40 bg-amber-500/15 text-amber-500"
                    : c.state === "free"
                    ? isDark
                      ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-400"
                      : "border-emerald-500/30 bg-emerald-50 text-emerald-700"
                    : "border-zinc-500/20 bg-zinc-500/5 text-zinc-500 opacity-45";
                return (
                  <div
                    key={idx}
                    title={`${c.nodeName} Core ${c.coreIdx}: ${c.state}`}
                    className={`flex flex-col items-center justify-center rounded-xl border py-1.5 ${tone}`}
                  >
                    <span className="font-mono text-[10px] font-bold">
                      {c.state === "locked" ? "LOCK" : c.state === "free" ? "FREE" : "OFF"}
                    </span>
                    <span className="text-[9px] opacity-70">C{idx}</span>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Card 3: Combined Memory Cells */}
        <div className={`rounded-2xl border p-5 ${cardClass}`}>
          <div className="mb-3 flex items-center justify-between">
            <div className="flex items-center gap-2 text-sm font-semibold">
              <Database className="h-4 w-4 text-emerald-500" />
              <span>Grid Memory Cells ({summary.total_ram_gb} GB)</span>
            </div>
            <span className="rounded-lg bg-amber-500/15 px-2.5 py-1 text-[11px] font-semibold text-amber-500">
              {summary.locked_ram_gb} GB Locked
            </span>
          </div>
          <div className="grid grid-cols-12 gap-1">
            {Array.from({ length: memCellsTotal }).map((_, i) => {
              const cls =
                i < lockedMemCells
                  ? "bg-amber-500"
                  : i < allocMemCells
                  ? "bg-emerald-500"
                  : isDark
                  ? "bg-zinc-800"
                  : "bg-zinc-200";
              return <div key={i} className={`h-3.5 rounded-sm transition-colors ${cls}`} />;
            })}
          </div>
          <div className="mt-3 flex flex-wrap justify-between text-[11px] opacity-75">
            <span className="text-amber-500">■ Locked {summary.locked_ram_gb} GB</span>
            <span className="text-emerald-500">■ Free Pool {summary.free_ram_gb} GB</span>
            <span>■ Unallocated {Math.max(0, +(summary.total_ram_gb - summary.allocated_ram_gb).toFixed(1))} GB</span>
          </div>
        </div>
      </div>

      {/* Row 2: Draggable Active Pool vs Standby Pool + Task Execution Card */}
      <div className="mb-4 grid grid-cols-1 gap-4 lg:grid-cols-3">
        <div
          onDragOver={(e) => e.preventDefault()}
          onDrop={() => handleDropTo("active")}
          className={`rounded-2xl border p-4 lg:col-span-2 ${subCardClass}`}
        >
          <div className="mb-3 flex items-center justify-between">
            <span className="text-xs font-bold uppercase tracking-wider text-emerald-500">
              Active Compute Grid Pool ({activeNodes.length})
            </span>
            <span className="text-[11px] opacity-60">Drag devices here to combine compute</span>
          </div>
          {activeNodes.length === 0 ? (
            <div className="rounded-xl border border-dashed border-zinc-400/30 p-8 text-center text-xs opacity-60">
              No active devices in Grid Pool. Connect a device or drag one from Standby.
            </div>
          ) : (
            <div className="grid grid-cols-1 gap-3 md:grid-cols-2">{activeNodes.map(renderNodeCard)}</div>
          )}
        </div>

        <div className="space-y-4">
          <div
            onDragOver={(e) => e.preventDefault()}
            onDrop={() => handleDropTo("standby")}
            className={`rounded-2xl border p-4 ${subCardClass}`}
          >
            <div className="mb-3 flex items-center justify-between">
              <span className="text-xs font-bold uppercase tracking-wider opacity-60">
                Standby Pool ({standbyNodes.length})
              </span>
              <HardDrive className="h-3.5 w-3.5 opacity-50" />
            </div>
            {standbyNodes.length === 0 ? (
              <div className="rounded-xl border border-dashed border-zinc-400/30 p-5 text-center text-xs opacity-60">
                Drag a device here to exclude it from Grid.
              </div>
            ) : (
              <div className="space-y-3">{standbyNodes.map(renderNodeCard)}</div>
            )}
          </div>

          <div className={`rounded-2xl border p-4 ${cardClass}`}>
            <div className="mb-2.5 flex items-center justify-between">
              <span className="flex items-center gap-1.5 text-xs font-bold">
                <Zap className="h-3.5 w-3.5 text-amber-500" />
                <span>Workload Mode</span>
              </span>
              <div className="flex gap-1">
                {(["benchmark", "map_reduce", "parallel_exec"] as const).map((t) => (
                  <button
                    key={t}
                    type="button"
                    onClick={() => setJobType(t)}
                    className={`rounded-lg px-2 py-0.5 text-[10px] font-semibold ${
                      jobType === t
                        ? "bg-blue-600 text-white"
                        : isDark
                        ? "bg-zinc-800 text-zinc-400"
                        : "bg-zinc-100 text-zinc-600"
                    }`}
                  >
                    {t === "benchmark" ? "Bench" : t === "map_reduce" ? "MapRed" : "Shell"}
                  </button>
                ))}
              </div>
            </div>

            {jobType !== "benchmark" && (
              <textarea
                rows={3}
                value={payload}
                onChange={(e) => setPayload(e.target.value)}
                className={`mb-2.5 w-full rounded-xl border p-2.5 font-mono text-[11px] outline-none ${
                  isDark ? "border-zinc-800 bg-zinc-900 text-zinc-100" : "border-zinc-200 bg-zinc-50 text-zinc-900"
                }`}
              />
            )}

            <div className="flex items-center justify-between gap-2 text-[11px]">
              <label className="flex items-center gap-1.5">
                <span className="opacity-70">Cores:</span>
                <input
                  type="number"
                  min={0}
                  max={Math.max(0, summary.free_cores)}
                  value={reqCores}
                  onChange={(e) => setReqCores(Math.max(0, Number(e.target.value)))}
                  className={`w-16 rounded-lg border px-2 py-0.5 text-xs ${
                    isDark ? "border-zinc-800 bg-zinc-900" : "border-zinc-200 bg-white"
                  }`}
                />
              </label>
              <label className="flex items-center gap-1 cursor-pointer">
                <input type="checkbox" checked={useGpu} onChange={(e) => setUseGpu(e.target.checked)} />
                <span>Lock GPU</span>
              </label>
            </div>
          </div>
        </div>
      </div>

      {/* Row 3: Live Grid Jobs & Shard Execution */}
      {grid.jobs.length > 0 && (
        <div className={`rounded-2xl border p-4 ${cardClass}`}>
          <div className="mb-3 text-sm font-bold">Active &amp; Recent Grid Executions ({grid.jobs.length})</div>
          <div className="space-y-3">
            {grid.jobs.map((job) => (
              <div key={job.job_id} className={`rounded-xl border p-3 ${subCardClass}`}>
                <div className="mb-2 flex items-center justify-between">
                  <div className="flex items-center gap-2 text-xs font-bold">
                    <span>{job.job_id}</span>
                    <span className="rounded-full bg-blue-500/15 px-2 py-0.5 text-[10px] text-blue-500">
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
                        <span className="opacity-60">{sh.status} {sh.elapsed_ms ? `· ${sh.elapsed_ms}ms` : ""}</span>
                      </div>
                      {sh.output && (
                        <pre className="mt-1.5 max-h-20 overflow-auto whitespace-pre-wrap font-mono text-[10px] opacity-75">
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
