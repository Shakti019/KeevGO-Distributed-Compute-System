import { useEffect, useMemo, useState } from "react";
import { motion } from "framer-motion";
import {
  Activity,
  ArrowLeft,
  BatteryCharging,
  Cpu,
  Flame,
  Globe,
  HardDrive,
  Laptop,
  Lock,
  MemoryStick,
  Monitor,
  Network,
  Power,
  RefreshCw,
  RotateCcw,
  Shield,
  Skull,
  Sparkles,
  Sun,
  Terminal,
  Trash2,
  Usb,
  Zap,
} from "lucide-react";
import { keevgoBridge } from "../bridge";
import type { ActiveNode, HardwareSnapshot, ThemeMode } from "../types";

interface DeviceInspectorViewProps {
  theme: ThemeMode;
  node: ActiveNode;
  onBack: () => void;
  onOpenTerminal: (nodeId: string, addr: string) => void;
  onOpenScreen: (nodeId: string, addr: string) => void;
  onDeployTab: (nodeId: string) => void;
  onDeployBrowser: (nodeId: string) => void;
  onDisconnectNode: (nodeId: string) => void;
}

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

function formatUptime(sec: number): string {
  const d = Math.floor(sec / 86400);
  const h = Math.floor((sec % 86400) / 3600);
  const m = Math.floor((sec % 3600) / 60);
  return d > 0 ? `${d}d ${h}h ${m}m` : `${h}h ${m}m`;
}

export function DeviceInspectorView({
  theme,
  node,
  onBack,
  onOpenTerminal,
  onOpenScreen,
  onDeployTab,
  onDeployBrowser,
  onDisconnectNode,
}: DeviceInspectorViewProps) {
  const isDark = theme === "dark";
  const [snap, setSnap] = useState<HardwareSnapshot | null>(null);
  const [snapError, setSnapError] = useState<string | null>(null);
  const [history, setHistory] = useState<{ cpu: number; mem: number }[]>([]);
  const [pollMs, setPollMs] = useState<number>(2000);
  const [procFilter, setProcFilter] = useState("");
  const [brightness, setBrightness] = useState<number>(75);
  const [gpuWatts, setGpuWatts] = useState<number>(120);
  const [ctrlBanner, setCtrlBanner] = useState<{ ok: boolean; text: string } | null>(null);
  const [confirmPower, setConfirmPower] = useState<string | null>(null);

  useEffect(() => {
    setSnap(null);
    setSnapError(null);
    setHistory([]);
    setCtrlBanner(null);
    setConfirmPower(null);

    const offSnap = keevgoBridge.onHardwareSnapshot((data) => {
      if (data.node_id !== node.id) return;
      if (data.error) {
        setSnapError(data.error);
        return;
      }
      setSnapError(null);
      setSnap(data);
      if (data.display?.brightness_percent !== null && data.display?.brightness_percent !== undefined) {
        setBrightness(data.display.brightness_percent);
      }
      if (data.gpus?.[0]?.power_limit_w) {
        setGpuWatts(Math.round(data.gpus[0].power_limit_w));
      }
      setHistory((prev) => [
        ...prev.slice(-29),
        { cpu: data.cpu.total_percent, mem: data.memory.percent },
      ]);
    });

    const offCtrl = keevgoBridge.onHardwareControl((res) => {
      if (res.node_id !== node.id) return;
      setCtrlBanner({
        ok: res.ok,
        text: res.ok ? res.message || "Control executed" : res.error || "Control failed",
      });
      setTimeout(() => setCtrlBanner(null), 3500);
      keevgoBridge.requestHardwareSnapshot(node.id);
    });

    keevgoBridge.requestHardwareSnapshot(node.id);

    return () => {
      offSnap();
      offCtrl();
    };
  }, [node.id]);

  useEffect(() => {
    if (pollMs <= 0) return;
    const id = setInterval(() => {
      keevgoBridge.requestHardwareSnapshot(node.id);
    }, pollMs);
    return () => clearInterval(id);
  }, [node.id, pollMs]);

  const sendCtrl = (command: string, params: Record<string, unknown> = {}) => {
    keevgoBridge.sendHardwareControl(node.id, command, params);
  };

  const filteredProcs = useMemo(() => {
    if (!snap?.top_processes) return [];
    const q = procFilter.trim().toLowerCase();
    return q
      ? snap.top_processes.filter(
          (p) => p.name.toLowerCase().includes(q) || String(p.pid).includes(q)
        )
      : snap.top_processes;
  }, [snap?.top_processes, procFilter]);

  const cardCls = `rounded-2xl border p-5 transition-colors ${
    isDark
      ? "border-zinc-800 bg-zinc-900/80 shadow-dark-card"
      : "border-zinc-200/85 bg-white/90 shadow-chrome-card"
  }`;

  const sparkPath = (values: number[]) => {
    if (values.length < 2) return "";
    return values
      .map((v, i) => {
        const x = (i / Math.max(1, values.length - 1)) * 220;
        const y = 44 - (Math.max(0, Math.min(100, v)) / 100) * 40;
        return `${x.toFixed(1)},${y.toFixed(1)}`;
      })
      .join(" ");
  };

  return (
    <div className="mx-auto flex h-full w-full max-w-6xl flex-col overflow-y-auto px-6 py-5">
      {/* Top Breadcrumb & Quick Actions */}
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <motion.button
            whileTap={{ scale: 0.96 }}
            onClick={onBack}
            className={`flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-semibold transition-colors ${
              isDark
                ? "border-zinc-800 bg-zinc-900 text-zinc-200 hover:bg-zinc-800"
                : "border-zinc-200 bg-white text-zinc-800 hover:bg-zinc-100"
            }`}
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            <span>Fleet</span>
          </motion.button>

          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-lg font-bold tracking-tight">{node.name}</h1>
              <span className="rounded-full bg-emerald-500/15 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-500">
                {snap ? `${snap.system.os} ${snap.system.release}` : node.addr}
              </span>
              {snap?.system.is_admin && (
                <span className="flex items-center gap-1 rounded-full bg-amber-500/15 px-2 py-0.5 text-[10px] font-semibold text-amber-500">
                  <Shield className="h-3 w-3" /> Admin
                </span>
              )}
            </div>
            <p className="text-[11px] opacity-60">
              {snap
                ? `${snap.system.processor} · ${snap.system.arch} · Uptime ${formatUptime(
                    snap.system.uptime_sec
                  )}`
                : "Querying live hardware sensors & compute topology..."}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            value={pollMs}
            onChange={(e) => setPollMs(Number(e.target.value))}
            className={`rounded-xl border px-2.5 py-1.5 text-xs font-medium outline-none ${
              isDark
                ? "border-zinc-800 bg-zinc-900 text-zinc-200"
                : "border-zinc-200 bg-white text-zinc-800"
            }`}
          >
            <option value={1500}>Live 1.5s</option>
            <option value={3000}>Live 3s</option>
            <option value={0}>Paused</option>
          </select>

          <button
            type="button"
            onClick={() => keevgoBridge.requestHardwareSnapshot(node.id)}
            title="Refresh Now"
            className={`rounded-xl border p-2 transition-colors ${
              isDark
                ? "border-zinc-800 bg-zinc-900 hover:bg-zinc-800"
                : "border-zinc-200 bg-white hover:bg-zinc-100"
            }`}
          >
            <RefreshCw className="h-3.5 w-3.5" />
          </button>

          <button
            type="button"
            onClick={() => onOpenTerminal(node.id, node.addr)}
            className={`flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-medium ${
              isDark
                ? "border-zinc-800 bg-zinc-900 hover:bg-zinc-800"
                : "border-zinc-200 bg-white hover:bg-zinc-100"
            }`}
          >
            <Terminal className="h-3.5 w-3.5 text-blue-500" />
            <span>CLI</span>
          </button>

          <button
            type="button"
            onClick={() => onOpenScreen(node.id, node.addr)}
            className={`flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-medium ${
              isDark
                ? "border-zinc-800 bg-zinc-900 hover:bg-zinc-800"
                : "border-zinc-200 bg-white hover:bg-zinc-100"
            }`}
          >
            <Monitor className="h-3.5 w-3.5 text-emerald-500" />
            <span>Screen</span>
          </button>

          <button
            type="button"
            onClick={() => onDeployTab(node.id)}
            className={`flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-medium ${
              isDark
                ? "border-zinc-800 bg-zinc-900 hover:bg-zinc-800"
                : "border-zinc-200 bg-white hover:bg-zinc-100"
            }`}
          >
            <Laptop className="h-3.5 w-3.5 text-violet-500" />
            <span>HUD</span>
          </button>

          <button
            type="button"
            onClick={() => onDeployBrowser(node.id)}
            className={`flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-medium ${
              isDark
                ? "border-zinc-800 bg-zinc-900 hover:bg-zinc-800"
                : "border-zinc-200 bg-white hover:bg-zinc-100"
            }`}
          >
            <Globe className="h-3.5 w-3.5 text-amber-500" />
            <span>Browser</span>
          </button>

          <button
            type="button"
            title="Disconnect & Remove Device (zero-trace uninstall)"
            onClick={() => onDisconnectNode(node.id)}
            className={`flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-medium ${
              isDark
                ? "border-rose-900/50 bg-rose-950/40 text-rose-400 hover:bg-rose-900/50"
                : "border-rose-200 bg-rose-50 text-rose-600 hover:bg-rose-100"
            }`}
          >
            <Power className="h-3.5 w-3.5" />
            <span>Disconnect</span>
          </button>
        </div>
      </div>

      {ctrlBanner && (
        <div
          className={`mb-4 rounded-xl border px-4 py-2 text-xs font-medium ${
            ctrlBanner.ok
              ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-500"
              : "border-rose-500/30 bg-rose-500/10 text-rose-500"
          }`}
        >
          {ctrlBanner.text}
        </div>
      )}

      {!snap ? (
        <div className={`${cardCls} flex h-64 flex-col items-center justify-center text-center`}>
          <RefreshCw className={`mb-3 h-7 w-7 ${snapError ? "text-rose-500" : "animate-spin text-blue-500"}`} />
          <p className="text-sm font-semibold">
            {snapError ? "Hardware Inspection Error" : "Inspecting Remote Hardware..."}
          </p>
          <p className="mt-1 max-w-lg text-xs opacity-60">
            {snapError
              ? snapError
              : `Reading CPU cores, RAM distribution, GPUs, disks, thermal sensors, and processes from ${node.name}`}
          </p>
        </div>
      ) : (
        <div className="space-y-5 pb-6">
          {/* Row 1: Visual Gauges + Live History */}
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
            <div className={`${cardCls} flex items-center justify-around`}>
              <RadialGauge
                value={snap.cpu.total_percent}
                label="CPU Load"
                sub={`${snap.cpu.physical_cores}C / ${snap.cpu.logical_cores}T`}
                color="#3B82F6"
                isDark={isDark}
              />
              <RadialGauge
                value={snap.memory.percent}
                label="Memory"
                sub={`${snap.memory.used_gb} / ${snap.memory.total_gb} GB`}
                color="#10B981"
                isDark={isDark}
              />
              {snap.gpus.length > 0 && (
                <RadialGauge
                  value={snap.gpus[0].util_percent}
                  label="GPU Core"
                  sub={`${Math.round(snap.gpus[0].temp_c)}°C`}
                  color="#8B5CF6"
                  isDark={isDark}
                />
              )}
            </div>

            {/* CPU Per-Core Distribution & Power Plan */}
            <div className={cardCls}>
              <div className="mb-3 flex items-center justify-between">
                <div className="flex items-center gap-2 text-sm font-semibold">
                  <Cpu className="h-4 w-4 text-blue-500" />
                  <span>
                    CPU Cores ({Math.round(snap.cpu.freq_mhz)} MHz
                    {snap.cpu.package_power_w ? ` · ${snap.cpu.package_power_w}W` : ""})
                  </span>
                </div>
                <div className="flex gap-1">
                  {[
                    { id: "power_saver", label: "Eco" },
                    { id: "balanced", label: "Bal" },
                    { id: "high_performance", label: "Perf" },
                  ].map((p) => (
                    <button
                      key={p.id}
                      type="button"
                      onClick={() => sendCtrl("set_power_plan", { plan: p.id })}
                      className={`rounded-lg px-2 py-0.5 text-[10px] font-semibold transition-colors ${
                        snap.cpu.power_plan === p.id
                          ? "bg-blue-600 text-white"
                          : isDark
                          ? "bg-zinc-800 text-zinc-400 hover:text-zinc-100"
                          : "bg-zinc-100 text-zinc-600 hover:text-zinc-900"
                      }`}
                    >
                      {p.label}
                    </button>
                  ))}
                </div>
              </div>
              <div className="grid grid-cols-4 gap-2 sm:grid-cols-6">
                {snap.cpu.per_core.map((pct, i) => {
                  const pinnedList = snap.compute_policy?.cpu_affinity_cores || [];
                  const isPinned = pinnedList.length === 0 || pinnedList.includes(i);
                  const mhz = snap.cpu.per_core_mhz?.[i];
                  const cellTone = !isPinned
                    ? "border-zinc-500/20 bg-zinc-500/5 text-zinc-500 opacity-45"
                    : pct >= 80
                    ? "border-rose-500/40 bg-rose-500/15 text-rose-500"
                    : pct >= 45
                    ? "border-blue-500/40 bg-blue-500/15 text-blue-500"
                    : isDark
                    ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-400"
                    : "border-emerald-500/30 bg-emerald-50 text-emerald-700";
                  return (
                    <button
                      type="button"
                      key={i}
                      onClick={() => {
                        const all = snap.cpu.per_core.map((_, idx) => idx);
                        const base = pinnedList.length === 0 ? all : pinnedList;
                        const next = base.includes(i)
                          ? base.filter((c) => c !== i)
                          : [...base, i].sort((a, b) => a - b);
                        const finalCores = next.length === all.length || next.length === 0 ? [] : next;
                        sendCtrl("set_compute_policy", { cpu_affinity_cores: finalCores });
                      }}
                      title={`Core ${i}: ${pct}%${mhz ? ` (${mhz} MHz)` : ""} · Click to toggle grid affinity`}
                      className={`flex flex-col items-center justify-center rounded-xl border py-2 transition-all duration-300 hover:scale-[1.03] ${cellTone}`}
                    >
                      <span className="font-mono text-[11px] font-bold">{Math.round(pct)}%</span>
                      <span className="text-[9px] font-medium opacity-70">
                        C{i}{mhz ? ` · ${Math.round(mhz)}` : ""}
                      </span>
                    </button>
                  );
                })}
              </div>

              <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-zinc-500/15 pt-2.5 text-[11px]">
                <div className="flex items-center gap-1.5">
                  <span className="opacity-70">Boost:</span>
                  {(["disabled", "enabled", "aggressive", "efficient"] as const).map((bm) => (
                    <button
                      key={bm}
                      type="button"
                      onClick={() => sendCtrl("set_cpu_boost_mode", { mode: bm })}
                      className={`rounded-md px-1.5 py-0.5 text-[10px] font-semibold capitalize ${
                        snap.cpu.boost_mode === bm
                          ? "bg-blue-600 text-white"
                          : isDark
                          ? "bg-zinc-800 text-zinc-400 hover:text-zinc-100"
                          : "bg-zinc-100 text-zinc-600 hover:text-zinc-900"
                      }`}
                    >
                      {bm === "aggressive" ? "Aggr" : bm === "efficient" ? "Eff" : bm}
                    </button>
                  ))}
                </div>
                <div className="flex items-center gap-1.5">
                  <span className="opacity-70">Max Clock:</span>
                  {[50, 75, 90, 100].map((cap) => (
                    <button
                      key={cap}
                      type="button"
                      onClick={() => sendCtrl("set_cpu_throttle", { min_pct: 5, max_pct: cap })}
                      className={`rounded-md px-1.5 py-0.5 text-[10px] font-semibold ${
                        snap.cpu.max_throttle_pct === cap
                          ? "bg-amber-500 text-white"
                          : isDark
                          ? "bg-zinc-800 text-zinc-400 hover:text-zinc-100"
                          : "bg-zinc-100 text-zinc-600 hover:text-zinc-900"
                      }`}
                    >
                      {cap}%
                    </button>
                  ))}
                </div>
              </div>
            </div>

            {/* Memory Cells / Cubits & 60s Sparkline */}
            <div className={cardCls}>
              <div className="mb-2 flex items-center justify-between">
                <div className="flex items-center gap-2 text-sm font-semibold">
                  <MemoryStick className="h-4 w-4 text-emerald-500" />
                  <span>Memory Cells ({snap.memory.total_gb} GB)</span>
                </div>
                <button
                  type="button"
                  onClick={() => sendCtrl("trim_memory")}
                  className="rounded-lg bg-emerald-500/15 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-500 hover:bg-emerald-500/25"
                >
                  Trim RAM
                </button>
              </div>

              {/* 32-Cell Physical Memory Matrix */}
              <div className="mb-2 grid grid-cols-16 gap-1" style={{ gridTemplateColumns: "repeat(16, minmax(0, 1fr))" }}>
                {Array.from({ length: 32 }).map((_, idx) => {
                  const total = Math.max(0.1, snap.memory.total_gb);
                  const usedCells = Math.round((snap.memory.used_gb / total) * 32);
                  const cachedCells = Math.round((snap.memory.cached_gb / total) * 32);
                  const bg =
                    idx < usedCells
                      ? "bg-emerald-500"
                      : idx < usedCells + cachedCells
                      ? "bg-sky-400"
                      : isDark
                      ? "bg-zinc-800"
                      : "bg-zinc-200";
                  return (
                    <div
                      key={idx}
                      title={`Block ${idx + 1}/32`}
                      className={`h-3.5 rounded-[3px] transition-colors duration-300 ${bg}`}
                    />
                  );
                })}
              </div>
              <div className="mb-2 flex justify-between text-[11px] opacity-75">
                <span className="flex items-center gap-1">
                  <span className="inline-block h-2 w-2 rounded-sm bg-emerald-500" />
                  Used {snap.memory.used_gb} GB
                </span>
                <span className="flex items-center gap-1">
                  <span className="inline-block h-2 w-2 rounded-sm bg-sky-400" />
                  Cache {snap.memory.cached_gb} GB
                </span>
                <span>Free {snap.memory.available_gb} GB</span>
              </div>

              <div className="text-[11px] opacity-60">
                Swap: {snap.memory.swap_used_gb} / {snap.memory.swap_total_gb} GB (
                {snap.memory.swap_percent}%)
              </div>

              {/* Sparkline */}
              <svg className="mt-2 h-10 w-full" viewBox="0 0 220 46" preserveAspectRatio="none">
                <polyline
                  fill="none"
                  stroke="#3B82F6"
                  strokeWidth="2"
                  points={sparkPath(history.map((h) => h.cpu))}
                />
                <polyline
                  fill="none"
                  stroke="#10B981"
                  strokeWidth="2"
                  points={sparkPath(history.map((h) => h.mem))}
                />
              </svg>
            </div>
          </div>

          {/* Row 2: GPU + Storage + Sensors/Controls */}
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
            {/* GPU & VRAM */}
            <div className={cardCls}>
              <div className="mb-3 flex items-center gap-2 text-sm font-semibold">
                <Sparkles className="h-4 w-4 text-violet-500" />
                <span>GPU &amp; AI Compute</span>
              </div>
              {snap.gpus.length === 0 ? (
                <div className="py-6 text-center text-xs opacity-60">
                  No discrete GPU detected on this device.
                </div>
              ) : (
                <div className="space-y-3">
                  {snap.gpus.map((g) => (
                    <div
                      key={g.index}
                      className={`rounded-xl border p-3 ${
                        isDark ? "border-zinc-800 bg-zinc-950/70" : "border-zinc-200 bg-zinc-50"
                      }`}
                    >
                      <div className="flex items-center justify-between text-xs font-semibold">
                        <span className="truncate">{g.name}</span>
                        <span className="text-violet-500">{Math.round(g.temp_c)}°C</span>
                      </div>
                      <div className="mt-2 h-2 w-full overflow-hidden rounded-full bg-zinc-500/20">
                        <div
                          className="h-full rounded-full bg-violet-500"
                          style={{
                            width: `${(g.vram_used_mb / Math.max(1, g.vram_total_mb)) * 100}%`,
                          }}
                        />
                      </div>
                      <div className="mt-1.5 flex justify-between text-[11px] opacity-70">
                        <span>
                          VRAM: {Math.round(g.vram_used_mb)} / {Math.round(g.vram_total_mb)} MB
                          {g.pcie_gen ? ` · PCIe ${g.pcie_gen}.0 x${g.pcie_width || 16}` : ""}
                        </span>
                        <span>
                          {Math.round(g.power_w)}W · Fan {Math.round(g.fan_percent)}%
                          {g.clock_mhz ? ` · ${Math.round(g.clock_mhz)} MHz` : ""}
                          {g.pstate ? ` · ${g.pstate}` : ""}
                        </span>
                      </div>
                      {g.vendor === "nvidia" && snap.capabilities.can_gpu_limit && (
                        <div className="mt-2 flex flex-wrap items-center gap-2">
                          <input
                            type="number"
                            value={gpuWatts}
                            onChange={(e) => setGpuWatts(Number(e.target.value))}
                            className={`w-20 rounded-lg border px-2 py-1 text-xs outline-none ${
                              isDark ? "border-zinc-700 bg-zinc-900" : "border-zinc-300 bg-white"
                            }`}
                          />
                          <button
                            type="button"
                            onClick={() =>
                              sendCtrl("set_gpu_power_limit", {
                                gpu_index: g.index,
                                watts: gpuWatts,
                              })
                            }
                            className="rounded-lg bg-violet-600 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-violet-500"
                          >
                            Set TDP (W)
                          </button>
                          <button
                            type="button"
                            onClick={() =>
                              sendCtrl("set_gpu_clocks", {
                                gpu_index: g.index,
                                min_mhz: 300,
                                max_mhz: 1500,
                              })
                            }
                            className="rounded-lg bg-blue-600/20 px-2 py-1 text-[11px] font-semibold text-blue-400 hover:bg-blue-600/30"
                          >
                            Lock 1500 MHz
                          </button>
                          <button
                            type="button"
                            onClick={() => sendCtrl("reset_gpu_clocks", { gpu_index: g.index })}
                            className="rounded-lg bg-zinc-500/20 px-2 py-1 text-[11px] font-semibold hover:bg-zinc-500/30"
                          >
                            Reset Clocks
                          </button>
                        </div>
                      )}
                      {g.vendor === "nvidia" && !snap.capabilities.can_gpu_limit && (
                        <div className="mt-1.5 text-[10px] opacity-55">
                          GPU TDP control requires elevated Administrator/root privileges on this node.
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Compute Grid Execution Flow Controls */}
            {snap.compute_policy && (
              <div className={cardCls}>
                <div className="mb-3 flex items-center justify-between">
                  <div className="flex items-center gap-2 text-sm font-semibold">
                    <Cpu className="h-4 w-4 text-sky-500" />
                    <span>Compute Grid &amp; Execution Flow</span>
                  </div>
                  <span
                    className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                      snap.execution_status?.allowed !== false
                        ? "bg-emerald-500/15 text-emerald-500"
                        : "bg-rose-500/15 text-rose-500"
                    }`}
                  >
                    {snap.execution_status?.allowed !== false
                      ? snap.compute_policy.execution_state.toUpperCase()
                      : "BLOCKED"}
                  </span>
                </div>

                {snap.execution_status?.allowed === false && snap.execution_status.reason && (
                  <div className="mb-3 rounded-lg bg-rose-500/10 px-3 py-1.5 text-[11px] text-rose-500">
                    {snap.execution_status.reason}
                  </div>
                )}

                <div className="space-y-3 text-xs">
                  <div>
                    <div className="mb-1 text-[11px] font-medium opacity-70">Execution State</div>
                    <div className="grid grid-cols-3 gap-1.5">
                      {(["accepting", "paused", "draining"] as const).map((st) => (
                        <button
                          key={st}
                          type="button"
                          onClick={() => sendCtrl("set_compute_policy", { execution_state: st })}
                          className={`rounded-lg border py-1.5 text-[11px] font-semibold capitalize transition-colors ${
                            snap.compute_policy?.execution_state === st
                              ? "border-sky-500 bg-sky-500/15 text-sky-500"
                              : isDark
                              ? "border-zinc-800 bg-zinc-950/60 hover:bg-zinc-800"
                              : "border-zinc-200 bg-zinc-50 hover:bg-zinc-100"
                          }`}
                        >
                          {st}
                        </button>
                      ))}
                    </div>
                  </div>

                  <div>
                    <div className="mb-1 text-[11px] font-medium opacity-70">Performance Profile</div>
                    <div className="grid grid-cols-3 gap-1.5">
                      {(["eco", "balanced", "performance"] as const).map((pm) => (
                        <button
                          key={pm}
                          type="button"
                          onClick={() => sendCtrl("set_compute_policy", { performance_mode: pm })}
                          className={`rounded-lg border py-1.5 text-[11px] font-semibold capitalize transition-colors ${
                            snap.compute_policy?.performance_mode === pm
                              ? "border-violet-500 bg-violet-500/15 text-violet-500"
                              : isDark
                              ? "border-zinc-800 bg-zinc-950/60 hover:bg-zinc-800"
                              : "border-zinc-200 bg-zinc-50 hover:bg-zinc-100"
                          }`}
                        >
                          {pm}
                        </button>
                      ))}
                    </div>
                  </div>

                  <div className="flex items-center justify-between gap-3">
                    <span className="text-[11px] opacity-75">
                      CPU Slice Cap: <strong>{snap.compute_policy.max_cpu_percent}%</strong>
                    </span>
                    <input
                      type="range"
                      min={10}
                      max={100}
                      step={10}
                      value={snap.compute_policy.max_cpu_percent}
                      onChange={(e) =>
                        sendCtrl("set_compute_policy", { max_cpu_percent: Number(e.target.value) })
                      }
                      className="w-36 accent-sky-500"
                    />
                  </div>

                  <div className="flex items-center justify-between gap-3">
                    <span className="text-[11px] opacity-75">
                      Thermal Guard: <strong>{snap.compute_policy.thermal_ceiling_c || "Off"}°C</strong>
                    </span>
                    <input
                      type="range"
                      min={65}
                      max={105}
                      step={5}
                      value={snap.compute_policy.thermal_ceiling_c || 95}
                      onChange={(e) =>
                        sendCtrl("set_compute_policy", { thermal_ceiling_c: Number(e.target.value) })
                      }
                      className="w-36 accent-rose-500"
                    />
                  </div>

                  <div>
                    <div className="mb-1 text-[11px] font-medium opacity-70">GPU Compute Target</div>
                    <div className="flex flex-wrap gap-1.5">
                      <button
                        type="button"
                        onClick={() => sendCtrl("set_compute_policy", { gpu_device_ids: [] })}
                        className={`rounded-lg border px-2.5 py-1 text-[10px] font-semibold ${
                          !snap.compute_policy?.gpu_device_ids?.length
                            ? "border-emerald-500 bg-emerald-500/15 text-emerald-500"
                            : isDark
                            ? "border-zinc-800 bg-zinc-950/60"
                            : "border-zinc-200 bg-zinc-50"
                        }`}
                      >
                        All GPUs
                      </button>
                      {snap.gpus.map((g) => {
                        const active =
                          snap.compute_policy?.gpu_device_ids?.length === 1 &&
                          snap.compute_policy.gpu_device_ids[0] === g.index;
                        return (
                          <button
                            key={g.index}
                            type="button"
                            onClick={() =>
                              sendCtrl("set_compute_policy", { gpu_device_ids: [g.index] })
                            }
                            className={`rounded-lg border px-2.5 py-1 text-[10px] font-semibold ${
                              active
                                ? "border-violet-500 bg-violet-500/15 text-violet-500"
                                : isDark
                                ? "border-zinc-800 bg-zinc-950/60"
                                : "border-zinc-200 bg-zinc-50"
                            }`}
                          >
                            GPU {g.index}
                          </button>
                        );
                      })}
                      <button
                        type="button"
                        onClick={() => sendCtrl("set_compute_policy", { gpu_device_ids: [-1] })}
                        className={`rounded-lg border px-2.5 py-1 text-[10px] font-semibold ${
                          snap.compute_policy?.gpu_device_ids?.[0] === -1
                            ? "border-amber-500 bg-amber-500/15 text-amber-500"
                            : isDark
                            ? "border-zinc-800 bg-zinc-950/60"
                            : "border-zinc-200 bg-zinc-50"
                        }`}
                      >
                        CPU-Only
                      </button>
                    </div>
                  </div>
                </div>
              </div>
            )}

            {/* Storage & Partitions */}
            <div className={cardCls}>
              <div className="mb-3 flex items-center justify-between">
                <div className="flex items-center gap-2 text-sm font-semibold">
                  <HardDrive className="h-4 w-4 text-amber-500" />
                  <span>Storage &amp; Drives</span>
                </div>
                <button
                  type="button"
                  onClick={() => sendCtrl("purge_workspaces")}
                  className="flex items-center gap-1 rounded-lg bg-amber-500/15 px-2.5 py-1 text-[11px] font-semibold text-amber-500 hover:bg-amber-500/25"
                >
                  <Trash2 className="h-3 w-3" />
                  <span>Purge Temp</span>
                </button>
              </div>
              <div className="space-y-3 overflow-hidden">
                {snap.disks.map((d) => (
                  <div key={d.mountpoint} className="min-w-0">
                    <div className="flex items-center justify-between gap-2 text-xs font-medium">
                      <span className="min-w-0 truncate" title={d.mountpoint}>
                        {d.mountpoint} <span className="opacity-50">({d.fstype})</span>
                      </span>
                      <span className="shrink-0 font-mono text-[11px] opacity-80">
                        {d.free_gb} / {d.total_gb} GB
                      </span>
                    </div>
                    <div className="mt-1 h-2 w-full overflow-hidden rounded-full bg-zinc-500/20">
                      <div
                        className={`h-full rounded-full ${
                          d.percent > 88 ? "bg-rose-500" : "bg-amber-500"
                        }`}
                        style={{ width: `${d.percent}%` }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            </div>

            {/* Sensors, Battery & Display Brightness */}
            <div className={cardCls}>
              <div className="mb-3 flex items-center gap-2 text-sm font-semibold">
                <Flame className="h-4 w-4 text-rose-500" />
                <span>Sensors, Battery &amp; Display</span>
              </div>

              {/* Brightness Slider */}
              <div className="mb-3 rounded-xl border border-zinc-500/15 p-3">
                <div className="mb-1 flex items-center justify-between text-xs font-medium">
                  <span className="flex items-center gap-1.5">
                    <Sun className="h-3.5 w-3.5 text-amber-400" />
                    Display Brightness
                  </span>
                  <span>
                    {snap.display.supported ? `${brightness}%` : "External / N/A"}
                  </span>
                </div>
                <input
                  type="range"
                  min={5}
                  max={100}
                  value={brightness}
                  disabled={!snap.display.supported}
                  onChange={(e) => setBrightness(Number(e.target.value))}
                  onMouseUp={() => sendCtrl("set_brightness", { level: brightness })}
                  className="w-full accent-blue-600 disabled:opacity-40"
                />
              </div>

              {/* Battery */}
              <div className="mb-3 flex items-center justify-between text-xs">
                <span className="flex items-center gap-1.5 font-medium">
                  <BatteryCharging className="h-3.5 w-3.5 text-emerald-500" />
                  Battery
                </span>
                <span>
                  {snap.sensors.battery.present
                    ? `${snap.sensors.battery.percent}% (${
                        snap.sensors.battery.plugged ? "Charging / AC" : "On Battery"
                      })`
                    : "AC Desktop / No Battery"}
                </span>
              </div>

              {/* Temps & Fans */}
              <div className="flex flex-wrap gap-1.5">
                {snap.sensors.temps.map((t, i) => (
                  <span
                    key={i}
                    className="rounded-lg bg-rose-500/10 px-2 py-1 text-[11px] font-medium text-rose-500"
                  >
                    {t.label}: {t.current_c}°C
                  </span>
                ))}
                {snap.sensors.fans.map((f, i) => (
                  <span
                    key={i}
                    className="rounded-lg bg-blue-500/10 px-2 py-1 text-[11px] font-medium text-blue-500"
                  >
                    {f.label}: {f.rpm} RPM
                  </span>
                ))}
                {snap.sensors.temps.length === 0 && snap.sensors.fans.length === 0 && (
                  <span className="text-[11px] opacity-55">
                    OS thermal/fan sensors not exposed by firmware
                  </span>
                )}
              </div>
            </div>
          </div>

          {/* Row 3: Network + USB + System Power Controls */}
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
            <div className={`${cardCls} lg:col-span-2`}>
              <div className="mb-3 flex items-center justify-between">
                <div className="flex items-center gap-2 text-sm font-semibold">
                  <Network className="h-4 w-4 text-blue-500" />
                  <span>Network Interfaces</span>
                </div>
                <button
                  type="button"
                  onClick={() => sendCtrl("flush_dns")}
                  className="flex items-center gap-1 rounded-lg bg-blue-500/15 px-2.5 py-1 text-[11px] font-semibold text-blue-500 hover:bg-blue-500/25"
                >
                  <Zap className="h-3 w-3" />
                  <span>Flush DNS</span>
                </button>
              </div>
              <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                {snap.network.map((nic) => (
                  <div
                    key={nic.name}
                    className={`rounded-xl border p-3 text-xs ${
                      isDark ? "border-zinc-800 bg-zinc-950/70" : "border-zinc-200 bg-zinc-50"
                    }`}
                  >
                    <div className="flex items-center justify-between font-semibold">
                      <span className="truncate">{nic.name}</span>
                      <span className={nic.is_up ? "text-emerald-500" : "text-zinc-500"}>
                        {nic.is_up ? `${nic.speed_mbps || "UP"} Mbps` : "DOWN"}
                      </span>
                    </div>
                    <div className="mt-1 font-mono text-[11px] opacity-75">
                      IP: {nic.ipv4 || "—"} · TX {nic.bytes_sent_mb} MB / RX {nic.bytes_recv_mb} MB
                    </div>
                  </div>
                ))}
              </div>
            </div>

            {/* USB & Power Actions */}
            <div className={cardCls}>
              <div className="mb-2 flex items-center gap-2 text-sm font-semibold">
                <Usb className="h-4 w-4 text-emerald-500" />
                <span>Hardware &amp; Power</span>
              </div>
              <div className="mb-3 max-h-24 space-y-1 overflow-y-auto text-[11px] opacity-75">
                {snap.usb_devices.length === 0 ? (
                  <span>No USB/HID devices listed.</span>
                ) : (
                  snap.usb_devices.map((u, idx) => (
                    <div key={idx} className="truncate">
                      • [{u.category}] {u.name}
                    </div>
                  ))
                )}
              </div>

              <div className="grid grid-cols-2 gap-2 border-t border-zinc-500/15 pt-3">
                <button
                  type="button"
                  onClick={() => sendCtrl("lock_screen")}
                  className="flex items-center justify-center gap-1 rounded-xl border border-zinc-500/25 py-1.5 text-xs font-semibold hover:bg-zinc-500/10"
                >
                  <Lock className="h-3.5 w-3.5" />
                  <span>Lock</span>
                </button>
                <button
                  type="button"
                  onClick={() => setConfirmPower("sleep")}
                  className="flex items-center justify-center gap-1 rounded-xl border border-zinc-500/25 py-1.5 text-xs font-semibold hover:bg-zinc-500/10"
                >
                  <Activity className="h-3.5 w-3.5" />
                  <span>Sleep</span>
                </button>
                <button
                  type="button"
                  onClick={() => setConfirmPower("restart")}
                  className="flex items-center justify-center gap-1 rounded-xl bg-amber-500/15 py-1.5 text-xs font-semibold text-amber-500 hover:bg-amber-500/25"
                >
                  <RotateCcw className="h-3.5 w-3.5" />
                  <span>Restart</span>
                </button>
                <button
                  type="button"
                  onClick={() => setConfirmPower("shutdown")}
                  className="flex items-center justify-center gap-1 rounded-xl bg-rose-500/15 py-1.5 text-xs font-semibold text-rose-500 hover:bg-rose-500/25"
                >
                  <Power className="h-3.5 w-3.5" />
                  <span>Shutdown</span>
                </button>
              </div>

              {confirmPower && (
                <div className="mt-2 flex items-center justify-between rounded-xl bg-rose-500/15 px-3 py-2 text-xs text-rose-500">
                  <span>Confirm {confirmPower}?</span>
                  <div className="flex gap-1.5">
                    <button
                      type="button"
                      onClick={() => {
                        sendCtrl("power_action", { action: confirmPower });
                        setConfirmPower(null);
                      }}
                      className="rounded-lg bg-rose-600 px-2 py-0.5 font-semibold text-white"
                    >
                      Yes
                    </button>
                    <button
                      type="button"
                      onClick={() => setConfirmPower(null)}
                      className="rounded-lg bg-zinc-700 px-2 py-0.5 text-white"
                    >
                      No
                    </button>
                  </div>
                </div>
              )}
            </div>
          </div>

          {/* Row 4: Live Process & Compute Control Table */}
          <div className={cardCls}>
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <div className="text-sm font-semibold">
                Running Processes ({filteredProcs.length})
              </div>
              <input
                value={procFilter}
                onChange={(e) => setProcFilter(e.target.value)}
                placeholder="Filter by process name or PID..."
                className={`rounded-xl border px-3 py-1.5 text-xs outline-none ${
                  isDark ? "border-zinc-800 bg-zinc-950" : "border-zinc-200 bg-zinc-50"
                }`}
              />
            </div>

            <div className="max-h-64 overflow-y-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-zinc-500/15 text-[11px] uppercase opacity-60">
                  <tr>
                    <th className="py-2">PID</th>
                    <th className="py-2">Process</th>
                    <th className="py-2">CPU %</th>
                    <th className="py-2">Memory</th>
                    <th className="py-2 text-right">Controls</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-zinc-500/10">
                  {filteredProcs.map((p) => (
                    <tr key={p.pid} className="hover:bg-zinc-500/5">
                      <td className="py-2 font-mono opacity-65">{p.pid}</td>
                      <td className="py-2 font-medium">{p.name}</td>
                      <td className="py-2 font-mono">{p.cpu_percent}%</td>
                      <td className="py-2 font-mono">{p.memory_mb} MB</td>
                      <td className="py-2 text-right">
                        <div className="inline-flex items-center gap-1">
                          <select
                            defaultValue="normal"
                            onChange={(e) =>
                              sendCtrl("set_process_priority", {
                                pid: p.pid,
                                priority: e.target.value,
                              })
                            }
                            className={`rounded-lg border px-1.5 py-0.5 text-[11px] outline-none ${
                              isDark ? "border-zinc-700 bg-zinc-900" : "border-zinc-200 bg-white"
                            }`}
                          >
                            <option value="low">Low</option>
                            <option value="normal">Normal</option>
                            <option value="high">High</option>
                          </select>
                          <button
                            type="button"
                            onClick={() =>
                              sendCtrl(
                                p.status === "stopped" ? "resume_process" : "suspend_process",
                                { pid: p.pid }
                              )
                            }
                            className="rounded-lg bg-amber-500/15 px-1.5 py-0.5 text-[10px] font-semibold text-amber-500 hover:bg-amber-500/25"
                          >
                            {p.status === "stopped" ? "Resume" : "Pause"}
                          </button>
                          <button
                            type="button"
                            onClick={() => sendCtrl("kill_process", { pid: p.pid })}
                            title="Terminate Process"
                            className="rounded-lg bg-rose-500/15 p-1 text-rose-500 hover:bg-rose-500/25"
                          >
                            <Skull className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
