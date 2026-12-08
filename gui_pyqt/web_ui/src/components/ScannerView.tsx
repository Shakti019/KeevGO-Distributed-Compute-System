import { useEffect, useMemo, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import {
  ArrowLeft,
  Check,
  Monitor,
  Power,
  Radar,
  RefreshCw,
  Search,
  Shield,
  Terminal,
  Wifi,
  Zap,
} from "lucide-react";
import { keevgoBridge } from "../bridge";
import type { ActiveNode, PendingNode, ScannerDevice, ScannerState, ThemeMode } from "../types";

interface Props {
  theme: ThemeMode;
  activeNodes: ActiveNode[];
  pendingNodes: PendingNode[];
  onApproveNode: (id: string) => void;
  onOpenTerminal: (id: string, addr: string) => void;
  onOpenScreen: (id: string, addr: string) => void;
  onBackToFleet: () => void;
  onToast: (level: "info" | "success" | "error", msg: string) => void;
}

export function ScannerView({
  theme,
  activeNodes,
  pendingNodes,
  onApproveNode,
  onOpenTerminal,
  onOpenScreen,
  onBackToFleet,
  onToast,
}: Props) {
  const isDark = theme === "dark";
  const [scanning, setScanning] = useState(true);
  const [filter, setFilter] = useState<"all" | "online" | "orange" | "offline">("all");
  const [query, setQuery] = useState("");
  const [hovered, setHovered] = useState<ScannerDevice | null>(null);
  const [scannerState, setScannerState] = useState<ScannerState | null>(null);

  useEffect(() => {
    const off = keevgoBridge.onScannerState((st) => {
      setScannerState(st);
      setScanning(false);
    });
    // Auto-trigger initial scan when opening Scanner inside Fleet
    keevgoBridge.triggerScannerScan();
    const timer = setTimeout(() => setScanning(false), 2800);
    return () => {
      off();
      clearTimeout(timer);
    };
  }, []);

  const devices: ScannerDevice[] = useMemo(() => {
    if (scannerState && scannerState.devices.length > 0) {
      return scannerState.devices;
    }
    const list: ScannerDevice[] = [];
    for (const n of activeNodes) {
      list.push({
        node_id: n.id,
        name: n.name || n.id,
        os: n.capabilities?.os || "Windows",
        mac_addr: "",
        stage: "online",
        dot: "green",
        connected: true,
        approved: true,
        screen_locked: false,
        keep_awake: false,
        cpu_pct: n.capabilities?.telemetry?.cpu_percent || 0,
        ram_pct: n.capabilities?.telemetry?.ram_percent || 0,
        latency_ms: 12,
        last_seen: Math.floor(Date.now() / 1000),
      });
    }
    for (const p of pendingNodes) {
      list.push({
        node_id: p.id,
        name: p.name || p.id,
        os: "Windows",
        mac_addr: "",
        stage: "pending",
        dot: "orange",
        connected: true,
        approved: false,
        screen_locked: false,
        keep_awake: false,
        cpu_pct: 0,
        ram_pct: 0,
        latency_ms: 0,
        last_seen: Math.floor(Date.now() / 1000),
      });
    }
    return list;
  }, [scannerState, activeNodes, pendingNodes]);

  const counts = useMemo(() => {
    let online = 0;
    let orange = 0;
    let offline = 0;
    for (const d of devices) {
      if (d.dot === "green") online++;
      else if (d.dot === "orange") orange++;
      else offline++;
    }
    return { total: devices.length, online, orange, offline };
  }, [devices]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return devices.filter((d) => {
      if (filter === "online" && d.dot !== "green") return false;
      if (filter === "orange" && d.dot !== "orange") return false;
      if (filter === "offline" && d.dot !== "red") return false;
      if (q && !d.name.toLowerCase().includes(q) && !d.node_id.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [devices, filter, query]);

  const radarDots = useMemo(() => {
    return filtered.slice(0, 160).map((d, idx) => {
      const ringPct =
        d.dot === "green"
          ? 0.28 + (idx % 3) * 0.08
          : d.dot === "orange"
          ? 0.56 + (idx % 2) * 0.09
          : 0.84;
      const angle = ((idx * 137.508) % 360) * (Math.PI / 180);
      const x = 50 + Math.cos(angle) * ringPct * 45;
      const y = 50 + Math.sin(angle) * ringPct * 45;
      return { d, x, y };
    });
  }, [filtered]);

  const handleStartScan = () => {
    setScanning(true);
    keevgoBridge.triggerScannerScan();
    onToast("info", "Broadcasting Fleet Scanner wake & presence signal...");
    setTimeout(() => setScanning(false), 3000);
  };

  const mutedCls = isDark ? "text-zinc-400" : "text-zinc-500";
  const ringStroke = isDark ? "rgba(255,255,255,0.08)" : "rgba(0,0,0,0.08)";
  const spokeStroke = isDark ? "rgba(255,255,255,0.05)" : "rgba(0,0,0,0.05)";

  return (
    <motion.div
      initial={{ opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, y: -10 }}
      transition={{ duration: 0.25, ease: [0.22, 1, 0.36, 1] }}
      className="flex h-full flex-col gap-3 overflow-hidden px-6 py-4"
    >
      {/* Borderless Header Controls */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <motion.button
            whileHover={{ scale: 1.05 }}
            whileTap={{ scale: 0.95 }}
            onClick={onBackToFleet}
            className={`flex items-center gap-1.5 rounded-full px-3 py-1.5 text-xs font-medium transition-colors ${
              isDark ? "bg-white/5 text-zinc-200 hover:bg-white/10" : "bg-black/5 text-zinc-800 hover:bg-black/10"
            }`}
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            <span>Fleet</span>
          </motion.button>
          <div className="flex items-center gap-2">
            <Radar className={`h-4 w-4 text-emerald-500 ${scanning ? "animate-spin" : ""}`} />
            <span className="text-sm font-semibold tracking-tight">Fleet Signal Radar</span>
            <span className={`text-xs ${mutedCls}`}>· {counts.total} devices</span>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <button
            onClick={() => setFilter("all")}
            className={`rounded-full px-3 py-1 text-xs font-medium transition-all ${
              filter === "all"
                ? isDark ? "bg-zinc-100 text-zinc-900" : "bg-zinc-900 text-white"
                : isDark ? "text-zinc-400 hover:bg-white/5" : "text-zinc-600 hover:bg-black/5"
            }`}
          >
            All ({counts.total})
          </button>
          <button
            onClick={() => setFilter("online")}
            className={`flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-medium transition-all ${
              filter === "online" ? "bg-emerald-500/20 text-emerald-500" : `${mutedCls} hover:bg-emerald-500/10`
            }`}
          >
            <span className="h-2 w-2 rounded-full bg-emerald-500" /> Online ({counts.online})
          </button>
          <button
            onClick={() => setFilter("orange")}
            className={`flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-medium transition-all ${
              filter === "orange" ? "bg-amber-500/20 text-amber-500" : `${mutedCls} hover:bg-amber-500/10`
            }`}
          >
            <span className="h-2 w-2 rounded-full bg-amber-500" /> Locked/Pending ({counts.orange})
          </button>
          <button
            onClick={() => setFilter("offline")}
            className={`flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-medium transition-all ${
              filter === "offline" ? "bg-rose-500/20 text-rose-500" : `${mutedCls} hover:bg-rose-500/10`
            }`}
          >
            <span className="h-2 w-2 rounded-full bg-rose-500" /> Offline ({counts.offline})
          </button>

          <motion.button
            whileHover={{ scale: 1.03 }}
            whileTap={{ scale: 0.97 }}
            onClick={handleStartScan}
            className="ml-2 flex items-center gap-1.5 rounded-full bg-emerald-600 px-4 py-1.5 text-xs font-semibold text-white shadow-sm transition-colors hover:bg-emerald-500"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${scanning ? "animate-spin" : ""}`} />
            <span>{scanning ? "Scanning..." : "Scan & Wake"}</span>
          </motion.button>
        </div>
      </div>

      {/* Borderless Main Layout: Big Centered Radar (8 cols) + Compact Slim Side List (4 cols) */}
      <div className="grid min-h-0 flex-1 grid-cols-1 items-center gap-6 lg:grid-cols-12">
        {/* Big Centered Spider-Web Radar */}
        <div className="relative flex h-full min-h-0 items-center justify-center lg:col-span-8">
          <div className="relative aspect-square w-full max-w-[min(520px,56vh)]">
            {/* Ambient Pulse Rings */}
            {scanning && (
              <motion.div
                initial={{ scale: 0.15, opacity: 0.45 }}
                animate={{ scale: 0.98, opacity: 0 }}
                transition={{ repeat: Infinity, duration: 2.2, ease: "easeOut" }}
                className="pointer-events-none absolute inset-0 rounded-full border border-emerald-500/35"
              />
            )}

            <svg viewBox="0 0 100 100" className="h-full w-full overflow-visible">
              <defs>
                <radialGradient id="radarGlow" cx="50%" cy="50%" r="50%">
                  <stop offset="0%" stopColor="#10b981" stopOpacity={isDark ? "0.10" : "0.08"} />
                  <stop offset="100%" stopColor="#10b981" stopOpacity="0" />
                </radialGradient>
              </defs>
              <circle cx="50" cy="50" r="46" fill="url(#radarGlow)" />
              {[12, 23, 34, 45].map((r) => (
                <circle
                  key={r}
                  cx="50"
                  cy="50"
                  r={r}
                  fill="none"
                  stroke={ringStroke}
                  strokeWidth="0.4"
                  strokeDasharray={r === 45 ? "none" : "1.2 1.2"}
                />
              ))}
              {Array.from({ length: 12 }).map((_, i) => {
                const a = (i * 30 * Math.PI) / 180;
                return (
                  <line
                    key={i}
                    x1="50"
                    y1="50"
                    x2={50 + Math.cos(a) * 45}
                    y2={50 + Math.sin(a) * 45}
                    stroke={spokeStroke}
                    strokeWidth="0.35"
                  />
                );
              })}
              <circle cx="50" cy="50" r="2.8" fill="#10b981" />
            </svg>

            {/* Continuous Smooth Radar Sweep */}
            <motion.div
              animate={{ rotate: 360 }}
              transition={{ repeat: Infinity, duration: scanning ? 2.0 : 6.0, ease: "linear" }}
              className="pointer-events-none absolute inset-[4%] rounded-full"
              style={{
                background: scanning
                  ? "conic-gradient(from 0deg, rgba(16,185,129,0.22) 0deg, rgba(16,185,129,0) 70deg)"
                  : "conic-gradient(from 0deg, rgba(16,185,129,0.08) 0deg, rgba(16,185,129,0) 55deg)",
              }}
            />

            {/* Smooth Animated Device Dots */}
            {radarDots.map(({ d, x, y }) => {
              const isSelected = hovered?.node_id === d.node_id;
              const dotColor =
                d.dot === "green"
                  ? "bg-emerald-500 shadow-[0_0_12px_rgba(16,185,129,0.65)]"
                  : d.dot === "orange"
                  ? "bg-amber-500 shadow-[0_0_12px_rgba(245,158,11,0.65)]"
                  : "bg-rose-500 shadow-[0_0_12px_rgba(244,63,94,0.55)]";
              return (
                <motion.button
                  key={d.node_id}
                  initial={{ scale: 0, opacity: 0 }}
                  animate={{ scale: isSelected ? 1.45 : 1, opacity: 1 }}
                  whileHover={{ scale: 1.5 }}
                  transition={{ type: "spring", stiffness: 320, damping: 22 }}
                  onMouseEnter={() => setHovered(d)}
                  onClick={() => setHovered(d)}
                  style={{ left: `${x}%`, top: `${y}%` }}
                  className={`absolute -translate-x-1/2 -translate-y-1/2 h-3.5 w-3.5 rounded-full ${dotColor}`}
                  title={`${d.name} (${d.stage})`}
                />
              );
            })}

            {/* Translucent Hover Details & Controls Popover */}
            <AnimatePresence>
              {hovered && (
                <motion.div
                  key={hovered.node_id}
                  initial={{ opacity: 0, y: 8, scale: 0.96 }}
                  animate={{ opacity: 1, y: 0, scale: 1 }}
                  exit={{ opacity: 0, y: 6, scale: 0.96 }}
                  transition={{ duration: 0.16, ease: [0.22, 1, 0.36, 1] }}
                  className={`absolute bottom-2 left-4 right-4 z-20 flex items-center justify-between gap-3 rounded-2xl px-4 py-3 backdrop-blur-md ${
                    isDark ? "bg-zinc-900/75 text-zinc-100" : "bg-white/85 text-zinc-900 shadow-lg"
                  }`}
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span
                        className={`h-2 w-2 rounded-full ${
                          hovered.dot === "green" ? "bg-emerald-500" : hovered.dot === "orange" ? "bg-amber-500" : "bg-rose-500"
                        }`}
                      />
                      <span className="truncate text-sm font-semibold">{hovered.name}</span>
                      <span className={`text-[10px] font-semibold uppercase tracking-wider ${mutedCls}`}>
                        {hovered.stage}
                      </span>
                    </div>
                    <div className={`mt-0.5 truncate text-[11px] ${mutedCls}`}>
                      {hovered.node_id} · {hovered.os} · CPU {hovered.cpu_pct.toFixed(0)}% · RAM {hovered.ram_pct.toFixed(0)}%
                      {hovered.screen_locked ? " · Lock Screen" : ""}
                    </div>
                  </div>

                  <div className="flex shrink-0 items-center gap-1.5">
                    {hovered.stage === "pending" && (
                      <motion.button
                        whileHover={{ scale: 1.08 }}
                        whileTap={{ scale: 0.92 }}
                        onClick={() => {
                          onApproveNode(hovered.node_id);
                          onToast("success", `Approved ${hovered.name}`);
                        }}
                        title="Approve & Join"
                        className="rounded-full bg-emerald-600 p-2 text-white hover:bg-emerald-500"
                      >
                        <Check className="h-3.5 w-3.5" />
                      </motion.button>
                    )}
                    <motion.button
                      whileHover={{ scale: 1.08 }}
                      whileTap={{ scale: 0.92 }}
                      onClick={() => {
                        keevgoBridge.wakeScannerDevice(hovered.node_id, hovered.mac_addr);
                        onToast("info", `Wake & rejoin signal sent to ${hovered.name}`);
                      }}
                      title="Send Wake / Reconnect Signal"
                      className="rounded-full bg-amber-500/15 p-2 text-amber-500 hover:bg-amber-500/25"
                    >
                      <Zap className="h-3.5 w-3.5" />
                    </motion.button>
                    <motion.button
                      whileHover={{ scale: 1.08 }}
                      whileTap={{ scale: 0.92 }}
                      onClick={() => {
                        keevgoBridge.setKeepAwake(hovered.node_id, !hovered.keep_awake);
                        onToast("info", `Keep-Awake ${!hovered.keep_awake ? "ON" : "OFF"} for ${hovered.name}`);
                      }}
                      title="Toggle Keep-Awake"
                      className={`rounded-full p-2 ${
                        hovered.keep_awake ? "bg-emerald-500/20 text-emerald-500" : isDark ? "bg-white/5 text-zinc-400" : "bg-black/5 text-zinc-500"
                      }`}
                    >
                      <Power className="h-3.5 w-3.5" />
                    </motion.button>
                    {hovered.connected && (
                      <>
                        <motion.button
                          whileHover={{ scale: 1.08 }}
                          whileTap={{ scale: 0.92 }}
                          onClick={() => onOpenTerminal(hovered.node_id, "global-relay")}
                          title="Terminal"
                          className={`rounded-full p-2 ${isDark ? "bg-white/5 hover:bg-white/10" : "bg-black/5 hover:bg-black/10"}`}
                        >
                          <Terminal className="h-3.5 w-3.5" />
                        </motion.button>
                        <motion.button
                          whileHover={{ scale: 1.08 }}
                          whileTap={{ scale: 0.92 }}
                          onClick={() => onOpenScreen(hovered.node_id, "global-relay")}
                          title="Screen Mirror"
                          className={`rounded-full p-2 ${isDark ? "bg-white/5 hover:bg-white/10" : "bg-black/5 hover:bg-black/10"}`}
                        >
                          <Monitor className="h-3.5 w-3.5" />
                        </motion.button>
                      </>
                    )}
                  </div>
                </motion.div>
              )}
            </AnimatePresence>
          </div>
        </div>

        {/* Slim Borderless Side Fleet List (4 cols) */}
        <div className="flex h-full min-h-0 flex-col lg:col-span-4">
          <div className={`mb-2 flex items-center gap-2 rounded-full px-3 py-1.5 ${isDark ? "bg-white/5" : "bg-black/5"}`}>
            <Search className="h-3.5 w-3.5 text-zinc-400" />
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Filter devices..."
              className="w-full bg-transparent text-xs outline-none"
            />
          </div>

          <div className="flex-1 divide-y divide-zinc-500/10 overflow-y-auto pr-1">
            {filtered.slice(0, 100).map((d) => (
              <motion.div
                key={d.node_id}
                whileHover={{ x: 2 }}
                transition={{ duration: 0.12 }}
                onMouseEnter={() => setHovered(d)}
                className={`flex items-center justify-between gap-2 rounded-lg px-2 py-2 transition-colors ${
                  hovered?.node_id === d.node_id
                    ? isDark ? "bg-white/5" : "bg-black/5"
                    : "hover:bg-zinc-500/5"
                }`}
              >
                <div className="flex min-w-0 items-center gap-2">
                  <span
                    className={`h-2 w-2 shrink-0 rounded-full ${
                      d.dot === "green" ? "bg-emerald-500" : d.dot === "orange" ? "bg-amber-500" : "bg-rose-500"
                    }`}
                  />
                  <div className="min-w-0">
                    <div className="truncate text-xs font-medium">{d.name}</div>
                    <div className={`truncate text-[10px] ${mutedCls}`}>
                      {d.stage.toUpperCase()} · {d.node_id}
                    </div>
                  </div>
                </div>

                <div className="flex shrink-0 items-center gap-1">
                  {d.stage === "pending" && (
                    <button
                      onClick={() => onApproveNode(d.node_id)}
                      title="Approve & Join"
                      className="rounded-full bg-emerald-600 p-1.5 text-white hover:bg-emerald-500"
                    >
                      <Check className="h-3 w-3" />
                    </button>
                  )}
                  <button
                    onClick={() => {
                      keevgoBridge.wakeScannerDevice(d.node_id, d.mac_addr);
                      onToast("info", `Wake signal sent to ${d.name}`);
                    }}
                    title="Wake / Rejoin"
                    className="rounded-full p-1.5 text-amber-500 transition-colors hover:bg-amber-500/15"
                  >
                    <Zap className="h-3.5 w-3.5" />
                  </button>
                  <button
                    onClick={() => keevgoBridge.setKeepAwake(d.node_id, !d.keep_awake)}
                    title="Keep Awake"
                    className={`rounded-full p-1.5 transition-colors ${
                      d.keep_awake ? "text-emerald-500 hover:bg-emerald-500/15" : "text-zinc-400 hover:bg-zinc-500/15"
                    }`}
                  >
                    {d.keep_awake ? <Wifi className="h-3.5 w-3.5" /> : <Shield className="h-3.5 w-3.5" />}
                  </button>
                </div>
              </motion.div>
            ))}
            {filtered.length === 0 && (
              <div className={`py-10 text-center text-xs ${mutedCls}`}>
                No devices found. Click <strong>Scan &amp; Wake</strong> to probe.
              </div>
            )}
          </div>
        </div>
      </div>
    </motion.div>
  );
}
