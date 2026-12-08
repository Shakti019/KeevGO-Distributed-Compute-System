import { useEffect, useMemo, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import {
  Activity,
  Cpu,
  Database,
  GripVertical,
  HardDrive,
  Layers,
  Lock,
  Play,
  RefreshCw,
  RotateCcw,
  Square,
  Terminal,
  Trash2,
  Unlock,
  Zap,
} from "lucide-react";
import { keevgoBridge } from "../bridge";
import type { ComputeGridState, GridNodeAllocation, GridTelemetryPoint, ThemeMode } from "../types";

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
    avg_cpu_pct: 0,
    total_ram_gb: 0,
    allocated_ram_gb: 0,
    locked_ram_gb: 0,
    used_ram_gb: 0,
    avg_ram_pct: 0,
    free_ram_gb: 0,
    total_vram_gb: 0,
  },
  nodes: [],
  jobs: [],
  telemetry_history: [],
};

function SpecRing({
  pct,
  center,
  title,
  sub,
  color,
  isDark,
}: {
  pct: number;
  center: string;
  title: string;
  sub: string;
  color: string;
  isDark: boolean;
}) {
  const clamped = Math.max(0, Math.min(100, pct));
  const r = 34;
  const circ = 2 * Math.PI * r;
  const offset = circ - (clamped / 100) * circ;
  return (
    <div className="flex flex-col items-center">
      <div className="relative flex h-24 w-24 items-center justify-center">
        <svg className="h-24 w-24 -rotate-90" viewBox="0 0 84 84">
          <circle cx="42" cy="42" r={r} fill="none" stroke={isDark ? "#27272A" : "#E4E4E7"} strokeWidth="7" />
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
            className="transition-all duration-700 ease-out"
          />
        </svg>
        <div className="absolute text-center tabular-nums">
          <div className="text-base font-bold leading-none">{center}</div>
        </div>
      </div>
      <div className="mt-1.5 text-xs font-semibold">{title}</div>
      <div className="text-[11px] opacity-60 tabular-nums">{sub}</div>
    </div>
  );
}

function MiniRing({ pct, color, label, isDark }: { pct: number; color: string; label: string; isDark: boolean }) {
  const c = Math.max(0, Math.min(100, pct));
  const r = 13;
  const circ = 2 * Math.PI * r;
  const off = circ - (c / 100) * circ;
  return (
    <div className="flex items-center gap-1.5">
      <div className="relative flex h-8 w-8 items-center justify-center">
        <svg className="h-8 w-8 -rotate-90" viewBox="0 0 34 34">
          <circle cx="17" cy="17" r={r} fill="none" stroke={isDark ? "#27272A" : "#E4E4E7"} strokeWidth="3.5" />
          <circle
            cx="17"
            cy="17"
            r={r}
            fill="none"
            stroke={color}
            strokeWidth="3.5"
            strokeLinecap="round"
            strokeDasharray={circ}
            strokeDashoffset={off}
            className="transition-all duration-500 ease-out"
          />
        </svg>
        <span className="absolute text-[9px] font-bold tabular-nums">{Math.round(c)}</span>
      </div>
      <span className="text-[10px] opacity-65">{label}</span>
    </div>
  );
}

function CompactSparkline({ history, isDark }: { history: GridTelemetryPoint[]; isDark: boolean }) {
  const pts = history.length >= 2 ? history : [
    { ts: 0, cpu_pct: 0, ram_pct: 0, ram_used_gb: 0, locked_cores: 0, throughput_sps: 0 },
    { ts: 1, cpu_pct: 0, ram_pct: 0, ram_used_gb: 0, locked_cores: 0, throughput_sps: 0 },
  ];
  const w = 360;
  const h = 64;
  const toPath = (vals: number[], maxVal = 100) =>
    vals
      .map((v, idx) => {
        const x = (idx / Math.max(1, vals.length - 1)) * w;
        const y = h - (Math.max(0, Math.min(maxVal, v)) / Math.max(1, maxVal)) * (h - 10) - 5;
        return `${idx === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`;
      })
      .join(" ");

  const cpuPath = toPath(pts.map((p) => p.cpu_pct), 100);
  const ramPath = toPath(pts.map((p) => p.ram_pct), 100);

  return (
    <svg viewBox={`0 0 ${w} ${h}`} className="mt-3 h-16 w-full overflow-visible">
      <line x1="0" x2={w} y1={h / 2} y2={h / 2} stroke={isDark ? "#27272A" : "#F4F4F5"} strokeDasharray="3 3" />
      <path d={ramPath} fill="none" stroke="#10B981" strokeWidth="2" className="transition-all duration-500" />
      <path d={cpuPath} fill="none" stroke="#3B82F6" strokeWidth="2" className="transition-all duration-500" />
    </svg>
  );
}

function formatSamples(n: number): string {
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1)}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(0)}K`;
  return String(n);
}

export function ComputeGridView({ theme, onToast }: ComputeGridViewProps) {
  const isDark = theme === "dark";
  const [grid, setGrid] = useState<ComputeGridState>(EMPTY_GRID);
  const [jobType, setJobType] = useState<"monte_carlo" | "map_reduce" | "benchmark" | "parallel_exec">("monte_carlo");
  const [mcPreset, setMcPreset] = useState<"pi" | "option" | "integral" | "custom">("pi");
  const [mcSamples, setMcSamples] = useState<number>(10_000_000);
  const [mcSeed, setMcSeed] = useState<number>(42);
  const [timeoutSec, setTimeoutSec] = useState<number>(180);
  const [payload, setPayload] = useState("");
  const [reqCores, setReqCores] = useState<number>(0);
  const [useGpu, setUseGpu] = useState(false);
  const [dragNodeId, setDragNodeId] = useState<string | null>(null);
  const [expandedShard, setExpandedShard] = useState<string | null>(null);

  useEffect(() => {
    keevgoBridge.getGridState().then((s) => {
      if (s) setGrid(s);
    });
    const unsub = keevgoBridge.onGridState((s) => setGrid(s));
    const timer = window.setInterval(() => {
      keevgoBridge.refreshGridTelemetry();
    }, 3000);
    return () => {
      unsub();
      window.clearInterval(timer);
    };
  }, []);

  const activeNodes = useMemo(() => grid.nodes.filter((n) => n.pool === "active"), [grid.nodes]);
  const standbyNodes = useMemo(() => grid.nodes.filter((n) => n.pool === "standby"), [grid.nodes]);

  const usedRamGb = grid.summary.used_ram_gb ?? 0;
  const avgCpuPct = grid.summary.avg_cpu_pct ?? 0;
  const avgRamPct = grid.summary.avg_ram_pct ?? (grid.summary.total_ram_gb > 0 ? (usedRamGb / grid.summary.total_ram_gb) * 100 : 0);

  const latestJob = grid.jobs[0];
  const shardsDone = latestJob ? latestJob.shards.filter((s) => s.status === "done").length : 0;
  const shardsTotal = latestJob ? latestJob.shards.length : 0;
  const latestAgg = latestJob?.aggregated;
  const latestSps = latestAgg?.throughput_sps || latestAgg?.ops_per_sec || 0;

  const gpuCountTotal = activeNodes.reduce((acc, n) => acc + (n.gpu_count || 0), 0);
  const gpuEnabledCount = activeNodes.reduce((acc, n) => acc + (n.gpu_enabled ? n.gpu_count : 0), 0);

  const handleDropPool = (targetPool: "active" | "standby") => {
    if (!dragNodeId) return;
    const node = grid.nodes.find((n) => n.node_id === dragNodeId);
    if (node) {
      keevgoBridge.updateGridAllocation(node.node_id, targetPool, node.allocated_cores, node.allocated_ram_gb, node.gpu_enabled);
      onToast("info", `Moved ${node.name} to ${targetPool === "active" ? "Active Grid" : "Standby"}`);
    }
    setDragNodeId(null);
  };

  const handleRunJob = async () => {
    const opts =
      jobType === "monte_carlo"
        ? { preset: mcPreset, samples: mcSamples, seed: mcSeed, timeout: timeoutSec, use_gpu: useGpu }
        : { timeout: timeoutSec, use_gpu: useGpu };
    const res = await keevgoBridge.submitGridJob(jobType, payload, reqCores, useGpu, opts);
    if (res.ok) {
      onToast("success", `Dispatched ${jobType.replace("_", " ")} (${res.job_id})`);
    } else {
      onToast("error", res.error || "Grid job dispatch failed");
    }
  };

  const renderNodeCard = (n: GridNodeAllocation) => {
    const corePct = (n.allocated_cores / Math.max(1, n.total_cores)) * 100;
    const ramUsedGb = n.ram_used_gb ?? +((n.total_ram_gb * n.ram_used_pct) / 100).toFixed(1);
    const shortId = n.node_id.replace(/^vps-/, "").slice(0, 6);
    const isBusy = n.locked_cores > 0;
    return (
      <motion.div
        layout
        key={n.node_id}
        draggable
        onDragStart={() => setDragNodeId(n.node_id)}
        onDragEnd={() => setDragNodeId(null)}
        transition={{ duration: 0.25 }}
        className={`rounded-xl border p-3.5 transition-all duration-300 ${
          isDark
            ? "border-zinc-800 bg-zinc-900/90 hover:border-zinc-700"
            : "border-zinc-200 bg-white hover:border-zinc-300 shadow-sm"
        }`}
      >
        <div className="flex items-center justify-between gap-2">
          <div className="flex min-w-0 items-center gap-2">
            <GripVertical className="h-4 w-4 shrink-0 cursor-grab opacity-40" />
            <div className="min-w-0">
              <div className="flex items-center gap-1.5 text-sm font-semibold">
                <span className="truncate">{n.name}</span>
                <span className={`rounded px-1.5 py-0.5 font-mono text-[10px] ${isDark ? "bg-zinc-800 text-zinc-400" : "bg-zinc-100 text-zinc-600"}`}>
                  {shortId}
                </span>
              </div>
              <div className="text-[11px] opacity-60">
                {n.os} · {n.total_cores}C · {n.total_ram_gb}GB RAM
              </div>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <MiniRing pct={n.cpu_used_pct} color="#6366F1" label="CPU" isDark={isDark} />
            <MiniRing pct={n.ram_used_pct} color="#06B6D4" label="RAM" isDark={isDark} />
            <button
              type="button"
              onClick={() => keevgoBridge.updateGridAllocation(n.node_id, n.pool === "active" ? "standby" : "active", n.allocated_cores, n.allocated_ram_gb, n.gpu_enabled)}
              className={`rounded-lg border px-2 py-1 text-[10px] font-semibold transition-colors ${
                n.pool === "active"
                  ? isDark ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-400" : "border-emerald-200 bg-emerald-50 text-emerald-700"
                  : isDark ? "border-zinc-700 bg-zinc-800 text-zinc-300" : "border-zinc-200 bg-zinc-100 text-zinc-600"
              }`}
            >
              {n.pool === "active" ? "Active" : "Standby"}
            </button>
          </div>
        </div>

        {/* Core Cells for this specific PC */}
        <div className="mt-2.5 flex flex-wrap gap-1">
          {Array.from({ length: Math.min(32, n.total_cores) }).map((_, ci) => {
            const locked = ci < n.locked_cores;
            const alloc = ci < n.allocated_cores;
            return (
              <span
                key={ci}
                title={`${n.name} C${ci}: ${locked ? "Locked" : alloc ? "Allocated" : "Standby"}`}
                className={`h-2.5 w-2.5 rounded-sm transition-all duration-300 ${
                  locked
                    ? "animate-pulse bg-indigo-500"
                    : alloc
                      ? isDark ? "bg-emerald-500/70" : "bg-emerald-500"
                      : isDark ? "bg-zinc-800" : "bg-zinc-200"
                }`}
              />
            );
          })}
        </div>

        {/* Sliders & quick allocation presets */}
        <div className="mt-3 space-y-2 text-xs">
          <div>
            <div className="flex items-center justify-between">
              <span className="opacity-75">Cores: <strong className="tabular-nums">{n.allocated_cores}</strong> / {n.total_cores} ({Math.round(corePct)}%)</span>
              <div className="flex gap-1">
                {[0.25, 0.5, 1].map((frac) => (
                  <button
                    key={frac}
                    type="button"
                    onClick={() =>
                      keevgoBridge.updateGridAllocation(
                        n.node_id,
                        n.pool,
                        Math.max(1, Math.round(n.total_cores * frac)),
                        n.allocated_ram_gb,
                        n.gpu_enabled
                      )
                    }
                    className={`rounded px-1.5 py-0.5 text-[10px] font-medium transition-colors ${
                      isDark ? "bg-zinc-800 hover:bg-zinc-700" : "bg-zinc-100 hover:bg-zinc-200"
                    }`}
                  >
                    {frac * 100}%
                  </button>
                ))}
              </div>
            </div>
            <input
              type="range"
              min={1}
              max={Math.max(1, n.total_cores)}
              value={n.allocated_cores}
              onChange={(e) =>
                keevgoBridge.updateGridAllocation(n.node_id, n.pool, Number(e.target.value), n.allocated_ram_gb, n.gpu_enabled)
              }
              className="mt-1 h-1.5 w-full accent-indigo-500"
            />
          </div>

          <div>
            <div className="flex items-center justify-between">
              <span className="opacity-75">
                Memory Cap: <strong className="tabular-nums">{n.allocated_ram_gb} GB</strong> · Live OS Used:{" "}
                <strong className="tabular-nums text-cyan-500">{ramUsedGb} GB</strong>
              </span>
              {n.gpu_count > 0 && (
                <button
                  type="button"
                  onClick={() => keevgoBridge.updateGridAllocation(n.node_id, n.pool, n.allocated_cores, n.allocated_ram_gb, !n.gpu_enabled)}
                  className={`rounded px-1.5 py-0.5 text-[10px] font-medium ${
                    n.gpu_enabled ? "bg-amber-500/20 text-amber-400" : "bg-zinc-500/20 opacity-60"
                  }`}
                >
                  GPU {n.gpu_enabled ? "ON" : "OFF"}
                </button>
              )}
            </div>
            <input
              type="range"
              min={0.5}
              max={Math.max(1, n.total_ram_gb)}
              step={0.5}
              value={n.allocated_ram_gb}
              onChange={(e) =>
                keevgoBridge.updateGridAllocation(n.node_id, n.pool, n.allocated_cores, Number(e.target.value), n.gpu_enabled)
              }
              className="mt-1 h-1.5 w-full accent-cyan-500"
            />
          </div>
        </div>

        <div className="mt-2 flex items-center justify-between text-[11px] opacity-70 tabular-nums">
          <span>{isBusy ? `Locked ${n.locked_cores}C · ${n.locked_ram_gb}GB (${n.locked_by_job})` : "Ready / Unlocked"}</span>
          {isBusy ? <Lock className="h-3 w-3 text-indigo-400" /> : <Unlock className="h-3 w-3 text-emerald-500" />}
        </div>
      </motion.div>
    );
  };

  return (
    <div className="h-full overflow-y-auto px-6 py-5">
      {/* Header */}
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="flex items-center gap-2 text-xl font-bold tracking-tight">
            <Layers className="h-5 w-5 text-indigo-500" />
            Compute Grid Console
          </h1>
          <p className="text-xs opacity-65 tabular-nums">
            {grid.summary.active_nodes} Active · {grid.summary.standby_nodes} Standby · {grid.summary.total_cores} Cores ·{" "}
            {grid.summary.total_ram_gb} GB Combined RAM
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => keevgoBridge.refreshGridTelemetry()}
            className={`flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-medium transition-colors ${
              isDark ? "border-zinc-700 bg-zinc-900 hover:bg-zinc-800" : "border-zinc-200 bg-white hover:bg-zinc-50"
            }`}
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Sync Telemetry
          </button>
          <button
            type="button"
            onClick={() => {
              keevgoBridge.cleanGridJobs();
              onToast("info", "All locks released & jobs cleared");
            }}
            className={`flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-medium transition-colors ${
              isDark ? "border-zinc-700 bg-zinc-900 hover:bg-zinc-800" : "border-zinc-200 bg-white hover:bg-zinc-50"
            }`}
          >
            <Trash2 className="h-3.5 w-3.5" />
            Clean & Unlock
          </button>
          <button
            type="button"
            onClick={handleRunJob}
            className="flex items-center gap-1.5 rounded-xl bg-emerald-600 px-4 py-1.5 text-xs font-semibold text-white shadow-sm transition-all hover:bg-emerald-500 active:scale-95"
          >
            <Play className="h-3.5 w-3.5" />
            Run on Grid
          </button>
        </div>
      </div>

      {/* Top 3-Card Row (Matching Device Specifications Layout) */}
      <div className="mb-4 grid grid-cols-1 gap-4 lg:grid-cols-3">
        {/* Card 1: Circular Gauges (CPU Load + Memory + Task/GPU Summary) */}
        <motion.div
          initial={{ opacity: 0, y: 6 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.25 }}
          className={`flex flex-col justify-between rounded-2xl border p-5 transition-colors duration-300 ${
            isDark ? "border-zinc-800 bg-zinc-900/75 text-zinc-100" : "border-zinc-200 bg-white text-zinc-900 shadow-sm"
          }`}
        >
          <div className="flex items-center justify-around gap-4 py-2">
            <SpecRing
              pct={grid.summary.locked_cores > 0 ? (grid.summary.locked_cores / Math.max(1, grid.summary.allocated_cores)) * 100 : avgCpuPct}
              center={`${Math.round(avgCpuPct)}%`}
              title="CPU Load"
              sub={`${grid.summary.free_cores} Free / ${grid.summary.locked_cores} Busy (${grid.summary.total_cores}C)`}
              color="#3B82F6"
              isDark={isDark}
            />
            <SpecRing
              pct={avgRamPct}
              center={`${Math.round(avgRamPct)}%`}
              title="Memory"
              sub={`${usedRamGb} / ${grid.summary.total_ram_gb} GB`}
              color="#10B981"
              isDark={isDark}
            />
          </div>
          <div
            className={`mt-3 flex items-center justify-between rounded-xl border px-3 py-2 text-[11px] tabular-nums ${
              isDark ? "border-zinc-800 bg-zinc-950/60" : "border-zinc-100 bg-zinc-50"
            }`}
          >
            <span className="flex items-center gap-1.5 font-medium">
              <Activity className="h-3.5 w-3.5 text-emerald-500" />
              {latestJob ? `${latestJob.job_id} (${shardsDone}/${shardsTotal})` : "Grid Idle"}
            </span>
            <span className="opacity-75">
              {latestSps > 0 ? `${formatSamples(latestSps)}/s` : `${gpuEnabledCount}/${gpuCountTotal} GPUs`}
            </span>
          </div>
        </motion.div>

        {/* Card 2: CPU Cores Tile Grid (BUSY / FREE / OFF) */}
        <motion.div
          initial={{ opacity: 0, y: 6 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.3 }}
          className={`rounded-2xl border p-5 transition-colors duration-300 ${
            isDark ? "border-zinc-800 bg-zinc-900/75 text-zinc-100" : "border-zinc-200 bg-white text-zinc-900 shadow-sm"
          }`}
        >
          <div className="mb-3 flex items-center justify-between text-xs">
            <span className="flex items-center gap-1.5 font-semibold">
              <Cpu className="h-4 w-4 text-blue-500" />
              CPU Cores ({grid.summary.total_cores} Total)
            </span>
            <div className="flex items-center gap-1.5 text-[10px] font-semibold tabular-nums">
              <span className="rounded-md bg-blue-600 px-2 py-0.5 text-white">{grid.summary.locked_cores} Busy</span>
              <span className={`rounded-md px-2 py-0.5 ${isDark ? "bg-emerald-500/20 text-emerald-300" : "bg-emerald-100 text-emerald-800"}`}>
                {grid.summary.free_cores} Free
              </span>
            </div>
          </div>

          {grid.summary.total_cores === 0 ? (
            <div className="rounded-xl border border-dashed p-6 text-center text-xs opacity-50">No active CPU cores.</div>
          ) : (
            <div className="grid max-h-48 grid-cols-6 gap-1.5 overflow-y-auto pr-1">
              {Array.from({ length: grid.summary.total_cores }).map((_, ci) => {
                const busy = ci < grid.summary.locked_cores;
                const free = !busy && ci < grid.summary.allocated_cores;
                return (
                  <div
                    key={ci}
                    className={`flex flex-col items-center justify-center rounded-xl border py-1.5 text-center transition-all duration-300 ${
                      busy
                        ? "animate-pulse border-blue-500 bg-blue-600 text-white shadow-sm"
                        : free
                          ? isDark
                            ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                            : "border-emerald-200 bg-emerald-50/70 text-emerald-800"
                          : isDark
                            ? "border-zinc-800 bg-zinc-900 text-zinc-500"
                            : "border-zinc-200 bg-zinc-100 text-zinc-400"
                    }`}
                  >
                    <span className="text-[10px] font-bold leading-tight">{busy ? "BUSY" : free ? "FREE" : "OFF"}</span>
                    <span className="text-[9px] opacity-75">C{ci}</span>
                  </div>
                );
              })}
            </div>
          )}
        </motion.div>

        {/* Card 3: Memory Cells (1GB Pill Blocks) + Live Sparkline */}
        <motion.div
          initial={{ opacity: 0, y: 6 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.35 }}
          className={`flex flex-col justify-between rounded-2xl border p-5 transition-colors duration-300 ${
            isDark ? "border-zinc-800 bg-zinc-900/75 text-zinc-100" : "border-zinc-200 bg-white text-zinc-900 shadow-sm"
          }`}
        >
          <div>
            <div className="mb-3 flex items-center justify-between text-xs">
              <span className="flex items-center gap-1.5 font-semibold">
                <HardDrive className="h-4 w-4 text-emerald-500" />
                Memory Cells ({grid.summary.total_ram_gb} GB)
              </span>
              <span className={`rounded-md px-2 py-0.5 text-[10px] font-semibold ${isDark ? "bg-emerald-500/15 text-emerald-300" : "bg-emerald-50 text-emerald-700"}`}>
                {grid.summary.free_ram_gb} GB Free
              </span>
            </div>

            {grid.summary.total_ram_gb <= 0 ? (
              <div className="rounded-xl border border-dashed p-5 text-center text-xs opacity-50">No active memory.</div>
            ) : (
              <div className="flex flex-wrap gap-1.5">
                {Array.from({ length: Math.max(1, Math.round(grid.summary.total_ram_gb)) }).map((_, mi) => {
                  const lockedCells = Math.round(grid.summary.locked_ram_gb);
                  const usedCells = Math.round(usedRamGb);
                  const allocCells = Math.round(grid.summary.allocated_ram_gb);
                  const isLocked = mi < lockedCells;
                  const isUsed = !isLocked && mi < Math.min(allocCells, lockedCells + usedCells);
                  const isAlloc = mi < allocCells;
                  return (
                    <span
                      key={mi}
                      title={`1GB Cell #${mi + 1}: ${isLocked ? "Job Locked" : isUsed ? "OS Used" : isAlloc ? "Free" : "Unallocated"}`}
                      className={`h-4 w-3.5 rounded transition-all duration-300 ${
                        isLocked
                          ? "animate-pulse bg-blue-600"
                          : isUsed
                            ? "bg-emerald-500"
                            : isAlloc
                              ? isDark
                                ? "bg-zinc-700"
                                : "bg-zinc-200"
                              : isDark
                                ? "bg-zinc-800/60"
                                : "bg-zinc-100"
                      }`}
                    />
                  );
                })}
              </div>
            )}

            <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-[11px] opacity-80 tabular-nums">
              <span className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm bg-emerald-500" />Used {usedRamGb} GB</span>
              <span className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm bg-blue-600" />Locked {grid.summary.locked_ram_gb} GB</span>
              <span className="opacity-75">Free {grid.summary.free_ram_gb} GB</span>
            </div>
          </div>

          <CompactSparkline history={grid.telemetry_history || []} isDark={isDark} />
        </motion.div>
      </div>

      {/* Row 3: Two-Column Console (Node Allocation Matrix | Job Launcher + Task Monitor + Aggregated Result) */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        {/* Left: Active & Standby Pools */}
        <div className="space-y-4 lg:col-span-5">
          <div
            onDragOver={(e) => e.preventDefault()}
            onDrop={() => handleDropPool("active")}
            className={`rounded-2xl border p-4 transition-colors duration-300 ${
              isDark ? "border-zinc-800 bg-zinc-900/50" : "border-zinc-200 bg-zinc-50/70"
            }`}
          >
            <div className="mb-3 flex items-center justify-between text-xs font-semibold">
              <span className="flex items-center gap-1.5 text-emerald-500">
                <Cpu className="h-3.5 w-3.5" />
                Active Compute Pool ({activeNodes.length})
              </span>
              <span className="opacity-60">Drag to Standby to exclude</span>
            </div>
            <div className="space-y-2.5">
              {activeNodes.length === 0 ? (
                <div className="rounded-xl border border-dashed p-5 text-center text-xs opacity-50">
                  No active nodes in Grid.
                </div>
              ) : (
                activeNodes.map(renderNodeCard)
              )}
            </div>
          </div>

          <div
            onDragOver={(e) => e.preventDefault()}
            onDrop={() => handleDropPool("standby")}
            className={`rounded-2xl border p-4 transition-colors duration-300 ${
              isDark ? "border-zinc-800 bg-zinc-900/50" : "border-zinc-200 bg-zinc-50/70"
            }`}
          >
            <div className="mb-2 flex items-center justify-between text-xs font-semibold">
              <span className="flex items-center gap-1.5">
                <Database className="h-3.5 w-3.5 opacity-70" />
                Standby Pool ({standbyNodes.length})
              </span>
              <span className="opacity-60">Drag or click Standby to activate</span>
            </div>
            <div className="space-y-2.5">
              {standbyNodes.length === 0 ? (
                <div className="rounded-xl border border-dashed p-3 text-center text-xs opacity-45">
                  All connected devices are active in Grid.
                </div>
              ) : (
                standbyNodes.map(renderNodeCard)
              )}
            </div>
          </div>
        </div>

        {/* Right: Job Composer + Aggregated Result + Task Monitor */}
        <div className="space-y-4 lg:col-span-7">
          {/* Job Composer */}
          <div
            className={`rounded-2xl border p-4 transition-colors duration-300 ${
              isDark ? "border-zinc-800 bg-zinc-900/75" : "border-zinc-200 bg-white shadow-sm"
            }`}
          >
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-1.5 text-xs font-semibold">
                <Zap className="h-3.5 w-3.5 text-amber-500" />
                Distributed Execution Console
              </div>
              <div className="flex flex-wrap gap-1.5">
                {(["monte_carlo", "map_reduce", "benchmark", "parallel_exec"] as const).map((t) => (
                  <button
                    key={t}
                    type="button"
                    onClick={() => setJobType(t)}
                    className={`rounded-lg px-2.5 py-1 text-xs font-semibold transition-all ${
                      jobType === t
                        ? "bg-indigo-600 text-white shadow-sm"
                        : isDark ? "bg-zinc-800 text-zinc-300 hover:bg-zinc-700" : "bg-zinc-100 text-zinc-700 hover:bg-zinc-200"
                    }`}
                  >
                    {t === "monte_carlo" ? "Monte Carlo" : t === "map_reduce" ? "MapReduce" : t === "benchmark" ? "Benchmark" : "Shell"}
                  </button>
                ))}
              </div>
            </div>

            {jobType === "monte_carlo" && (
              <div className="mb-3 grid grid-cols-1 gap-2.5 sm:grid-cols-4">
                <div>
                  <label className="text-[11px] font-medium opacity-70">Simulation Preset</label>
                  <select
                    value={mcPreset}
                    onChange={(e) => setMcPreset(e.target.value as typeof mcPreset)}
                    className={`mt-1 w-full rounded-lg border px-2 py-1.5 text-xs ${
                      isDark ? "border-zinc-700 bg-zinc-950 text-zinc-100" : "border-zinc-300 bg-white"
                    }`}
                  >
                    <option value="pi">Pi Estimation (Dartboard)</option>
                    <option value="option">Option Pricing (Black-Scholes)</option>
                    <option value="integral">Integral ∫ e^(-x²) dx</option>
                    <option value="custom">Custom sample(rng)</option>
                  </select>
                </div>
                <div>
                  <label className="text-[11px] font-medium opacity-70">Total Samples (N)</label>
                  <div className="mt-1 flex gap-1">
                    {[1_000_000, 10_000_000, 50_000_000].map((val) => (
                      <button
                        key={val}
                        type="button"
                        onClick={() => setMcSamples(val)}
                        className={`flex-1 rounded-lg py-1.5 text-[11px] font-semibold transition-colors ${
                          mcSamples === val
                            ? "bg-emerald-600 text-white"
                            : isDark ? "bg-zinc-800 text-zinc-300" : "bg-zinc-100 text-zinc-700"
                        }`}
                      >
                        {formatSamples(val)}
                      </button>
                    ))}
                  </div>
                </div>
                <div>
                  <label className="text-[11px] font-medium opacity-70">Seed</label>
                  <input
                    type="number"
                    value={mcSeed}
                    onChange={(e) => setMcSeed(Number(e.target.value) || 42)}
                    className={`mt-1 w-full rounded-lg border px-2 py-1.5 text-xs tabular-nums ${
                      isDark ? "border-zinc-700 bg-zinc-950 text-zinc-100" : "border-zinc-300 bg-white"
                    }`}
                  />
                </div>
                <div>
                  <label className="text-[11px] font-medium opacity-70">Timeout (sec)</label>
                  <input
                    type="number"
                    min={15}
                    max={1800}
                    value={timeoutSec}
                    onChange={(e) => setTimeoutSec(Math.max(15, Number(e.target.value) || 180))}
                    className={`mt-1 w-full rounded-lg border px-2 py-1.5 text-xs tabular-nums ${
                      isDark ? "border-zinc-700 bg-zinc-950 text-zinc-100" : "border-zinc-300 bg-white"
                    }`}
                  />
                </div>
              </div>
            )}

            {(jobType === "map_reduce" || jobType === "parallel_exec" || (jobType === "monte_carlo" && mcPreset === "custom")) && (
              <textarea
                rows={3}
                value={payload}
                onChange={(e) => setPayload(e.target.value)}
                placeholder={
                  jobType === "monte_carlo"
                    ? "def sample(rng):\n    return 1.0 if rng.random()**2 + rng.random()**2 <= 1.0 else 0.0"
                    : jobType === "map_reduce"
                      ? "RESULT = {'shard': SHARD_INDEX, 'val': sum(i for i in range(100000))}"
                      : "hostname && python --version"
                }
                className={`mb-3 w-full rounded-xl border p-2.5 font-mono text-xs ${
                  isDark ? "border-zinc-800 bg-zinc-950 text-zinc-100" : "border-zinc-200 bg-zinc-50 text-zinc-900"
                }`}
              />
            )}

            <div className="flex flex-wrap items-center justify-between gap-3 text-xs">
              <div className="flex items-center gap-4">
                <label className="flex items-center gap-1.5">
                  <span className="opacity-70">Target Cores (0 = All):</span>
                  <input
                    type="number"
                    min={0}
                    max={Math.max(0, grid.summary.free_cores)}
                    value={reqCores}
                    onChange={(e) => setReqCores(Math.max(0, Number(e.target.value) || 0))}
                    className={`w-16 rounded-lg border px-2 py-1 text-xs tabular-nums ${
                      isDark ? "border-zinc-700 bg-zinc-950" : "border-zinc-300 bg-white"
                    }`}
                  />
                </label>
                <label className="flex items-center gap-1.5">
                  <input type="checkbox" checked={useGpu} onChange={(e) => setUseGpu(e.target.checked)} className="accent-amber-500" />
                  <span>Lock GPU</span>
                </label>
              </div>
              <button
                type="button"
                onClick={handleRunJob}
                className="flex items-center gap-1.5 rounded-xl bg-emerald-600 px-3.5 py-1.5 text-xs font-semibold text-white transition-all hover:bg-emerald-500 active:scale-95"
              >
                <Play className="h-3.5 w-3.5" />
                Execute on {activeNodes.length} Nodes
              </button>
            </div>
          </div>

          {/* Aggregated Monte Carlo / Benchmark Result Banner */}
          <AnimatePresence>
            {latestAgg && (
              <motion.div
                initial={{ opacity: 0, y: -8 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0 }}
                transition={{ duration: 0.3 }}
                className={`rounded-2xl border p-4 ${
                  isDark
                    ? "border-emerald-500/30 bg-emerald-950/25 text-emerald-100"
                    : "border-emerald-200 bg-emerald-50/80 text-emerald-950 shadow-sm"
                }`}
              >
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <div className="text-[11px] font-semibold uppercase tracking-wider opacity-70">
                      Combined Fleet Result ({latestAgg.shards_done}/{latestAgg.shards_total} shards)
                    </div>
                    {latestAgg.kind === "monte_carlo" ? (
                      <div className="mt-1 flex flex-wrap items-baseline gap-4 tabular-nums">
                        <span className="text-2xl font-extrabold">Estimate = {latestAgg.estimate}</span>
                        {latestAgg.error_pct !== null && latestAgg.error_pct !== undefined && (
                          <span className="text-xs font-semibold text-emerald-500">Error: {latestAgg.error_pct}%</span>
                        )}
                        <span className="text-xs opacity-75">StdErr: ±{latestAgg.std_error}</span>
                      </div>
                    ) : (
                      <div className="mt-1 flex flex-wrap items-baseline gap-4 tabular-nums">
                        <span className="text-2xl font-extrabold">{(latestAgg.total_ops || 0).toLocaleString()} ops</span>
                        <span className="text-xs opacity-75">
                          {latestAgg.cores_used} cores · {latestAgg.wall_ms}ms wall
                        </span>
                      </div>
                    )}
                  </div>
                  <div className="text-right text-xs tabular-nums">
                    <div className="font-bold">
                      {latestAgg.total_samples ? `${latestAgg.total_samples.toLocaleString()} samples` : ""}
                    </div>
                    <div className="opacity-75">
                      {latestSps > 0 ? `${Math.round(latestSps).toLocaleString()} / sec combined` : ""}
                    </div>
                  </div>
                </div>

                {/* Convergence steps when multiple shards finish */}
                {latestJob?.convergence && latestJob.convergence.length > 0 && (
                  <div className="mt-3 flex flex-wrap gap-2 text-[11px] tabular-nums">
                    {latestJob.convergence.map((pt) => (
                      <span
                        key={pt.step}
                        className={`rounded-lg px-2 py-0.5 ${isDark ? "bg-zinc-900/80" : "bg-white/90 border border-emerald-200"}`}
                      >
                        Step {pt.step} ({formatSamples(pt.samples)}): <strong>{pt.estimate}</strong>
                      </span>
                    ))}
                  </div>
                )}
              </motion.div>
            )}
          </AnimatePresence>

          {/* Live Task Monitor */}
          <div
            className={`rounded-2xl border p-4 transition-colors duration-300 ${
              isDark ? "border-zinc-800 bg-zinc-900/75" : "border-zinc-200 bg-white shadow-sm"
            }`}
          >
            <div className="mb-3 flex items-center justify-between text-xs font-semibold">
              <span className="flex items-center gap-1.5">
                <Terminal className="h-3.5 w-3.5 text-indigo-500" />
                Live Task Monitor & Shard Console ({grid.jobs.length})
              </span>
            </div>

            {grid.jobs.length === 0 ? (
              <div className="rounded-xl border border-dashed p-6 text-center text-xs opacity-50">
                Click <strong>Run on Grid</strong> to launch a distributed Monte Carlo, MapReduce, or Benchmark job across your fleet.
              </div>
            ) : (
              <div className="space-y-3">
                {grid.jobs.map((job) => (
                  <motion.div
                    layout
                    key={job.job_id}
                    className={`rounded-xl border p-3 text-xs ${isDark ? "border-zinc-800 bg-zinc-950/70" : "border-zinc-200 bg-zinc-50"}`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <span className="font-mono font-semibold">{job.job_id}</span>
                        <span className="opacity-65">
                          {job.job_type} · {job.total_cores}C / {job.total_ram_gb}GB
                        </span>
                      </div>
                      <div className="flex items-center gap-2">
                        <span
                          className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                            job.status === "running"
                              ? "bg-indigo-500/20 text-indigo-400"
                              : job.status === "completed"
                                ? "bg-emerald-500/20 text-emerald-400"
                                : "bg-zinc-500/20 text-zinc-400"
                          }`}
                        >
                          {job.status}
                        </span>
                        {job.status === "running" && (
                          <button
                            type="button"
                            onClick={() => keevgoBridge.stopGridJob(job.job_id)}
                            className="flex items-center gap-1 rounded-lg bg-rose-600 px-2 py-0.5 text-[10px] font-semibold text-white hover:bg-rose-500"
                          >
                            <Square className="h-2.5 w-2.5" />
                            Stop
                          </button>
                        )}
                      </div>
                    </div>

                    <div className="mt-2.5 space-y-1.5">
                      {job.shards.map((sh) => {
                        const isOpen = expandedShard === sh.shard_id;
                        const sps = sh.metrics?.samples_per_sec;
                        return (
                          <div
                            key={sh.shard_id}
                            className={`rounded-lg border p-2 transition-colors ${
                              isDark ? "border-zinc-800 bg-zinc-900/90" : "border-zinc-200 bg-white"
                            }`}
                          >
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <div className="flex items-center gap-2">
                                <span
                                  className={`h-2 w-2 rounded-full ${
                                    sh.status === "running"
                                      ? "animate-ping bg-indigo-400"
                                      : sh.status === "done"
                                        ? "bg-emerald-500"
                                        : sh.status === "failed"
                                          ? "bg-rose-500"
                                          : "bg-zinc-400"
                                  }`}
                                />
                                <span className="font-semibold">{sh.node_name}</span>
                                <span className="opacity-60 tabular-nums">
                                  ({sh.cores}C · {sh.ram_gb}GB{sh.target_samples ? ` · ${formatSamples(sh.target_samples)}` : ""})
                                </span>
                              </div>
                              <div className="flex items-center gap-2 tabular-nums">
                                {sps ? <span className="text-[10px] font-medium text-emerald-500">{Math.round(sps).toLocaleString()}/s</span> : null}
                                <span className="opacity-65">
                                  {sh.status} · {sh.elapsed_ms}ms
                                </span>
                                {(sh.status === "failed" || sh.status === "stopped") && (
                                  <button
                                    type="button"
                                    onClick={() => keevgoBridge.retryGridShard(job.job_id, sh.shard_id)}
                                    className="flex items-center gap-1 rounded bg-amber-500/20 px-1.5 py-0.5 text-[10px] font-semibold text-amber-400 hover:bg-amber-500/30"
                                  >
                                    <RotateCcw className="h-2.5 w-2.5" />
                                    Retry
                                  </button>
                                )}
                                {sh.output && (
                                  <button
                                    type="button"
                                    onClick={() => setExpandedShard(isOpen ? null : sh.shard_id)}
                                    className="rounded px-1.5 py-0.5 text-[10px] opacity-70 hover:opacity-100"
                                  >
                                    {isOpen ? "Hide" : "Console"}
                                  </button>
                                )}
                              </div>
                            </div>
                            {sh.output && (
                              <pre
                                className={`mt-1.5 overflow-x-auto rounded p-2 font-mono text-[10px] ${
                                  isDark ? "bg-zinc-950 text-zinc-300" : "bg-zinc-900 text-zinc-100"
                                } ${isOpen ? "" : "max-h-14 overflow-hidden"}`}
                              >
                                {sh.output}
                              </pre>
                            )}
                          </div>
                        );
                      })}
                    </div>
                  </motion.div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
