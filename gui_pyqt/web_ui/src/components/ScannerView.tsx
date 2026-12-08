import { useEffect, useMemo, useState } from "react";
import { motion } from "framer-motion";
import {
  Check,
  Monitor,
  Power,
  Radar,
  RefreshCw,
  Search,
  ShieldAlert,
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
  onToast: (level: "info" | "success" | "error", msg: string) => void;
}

export function ScannerView({
  theme,
  activeNodes,
  pendingNodes,
  onApproveNode,
  onOpenTerminal,
  onOpenScreen,
  onToast,
}: Props) {
  const isDark = theme === "dark";
  const [scanning, setScanning] = useState(false);
  const [filter, setFilter] = useState<"all" | "online" | "orange" | "offline">("all");
  const [query, setQuery] = useState("");
  const [hovered, setHovered] = useState<ScannerDevice | null>(null);
  const [scannerState, setScannerState] = useState<ScannerState | null>(null);

  useEffect(() => {
    const off = keevgoBridge.onScannerState((st) => {
      setScannerState(st);
      setScanning(false);
    });
    return off;
  }, []);

  // Merge live LAN/relay nodes if VPS scanner hasn't responded yet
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

  // Cap plotted spider-web dots at 160 for crisp 60fps rendering even at 2000 devices
  const radarDots = useMemo(() => {
    return filtered.slice(0, 160).map((d, idx) => {
      const ringPct = d.dot === "green" ? 0.28 + ((idx % 3) * 0.08) : d.dot === "orange" ? 0.56 + ((idx % 2) * 0.08) : 0.84;
      const angle = ((idx * 137.508) % 360) * (Math.PI / 180);
      const x = 50 + Math.cos(angle) * ringPct * 46;
      const y = 50 + Math.sin(angle) * ringPct * 46;
      return { d, x, y };
    });
  }, [filtered]);

  const handleStartScan = () => {
    setScanning(true);
    keevgoBridge.triggerScannerScan();
    onToast("info", "Broadcasting Fleet Scanner wake & status signal...");
    setTimeout(() => setScanning(false), 3200);
  };

  const cardCls = isDark
    ? "border-zinc-800 bg-zinc-900/70 text-zinc-100"
    : "border-zinc-200 bg-white text-zinc-900";
  const mutedCls = isDark ? "text-zinc-400" : "text-zinc-500";

  return (
    <div className="flex h-full flex-col gap-4 overflow-y-auto p-5">
      {/* Top Bar */}
      <div className={`flex flex-wrap items-center justify-between gap-3 rounded-xl border p-4 ${cardCls}`}>
        <div className="flex items-center gap-3">
          <div className={`flex h-10 w-10 items-center justify-center rounded-lg ${isDark ? "bg-emerald-500/15 text-emerald-400" : "bg-emerald-50 text-emerald-600"}`}>
            <Radar className={`h-5 w-5 ${scanning ? "animate-spin" : ""}`} />
          </div>
          <div>
            <h2 className="text-base font-semibold tracking-tight">Global Fleet Spider-Web Scanner</h2>
            <p className={`text-xs ${mutedCls}`}>
              Live presence, lock-screen detection, Wake-on-LAN signaling &amp; 1-click rejoin ({counts.total} devices)
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={() => setFilter("all")}
            className={`rounded-lg px-2.5 py-1 text-xs font-medium ${filter === "all" ? (isDark ? "bg-zinc-100 text-zinc-900" : "bg-zinc-900 text-white") : (isDark ? "bg-zinc-800 text-zinc-300" : "bg-zinc-100 text-zinc-700")}`}
          >
            All ({counts.total})
          </button>
          <button
            onClick={() => setFilter("online")}
            className={`flex items-center gap-1.5 rounded-lg px-2.5 py-1 text-xs font-medium ${filter === "online" ? "bg-emerald-600 text-white" : (isDark ? "bg-zinc-800 text-emerald-400" : "bg-emerald-50 text-emerald-700")}`}
          >
            <span className="h-2 w-2 rounded-full bg-emerald-500" /> Online ({counts.online})
          </button>
          <button
            onClick={() => setFilter("orange")}
            className={`flex items-center gap-1.5 rounded-lg px-2.5 py-1 text-xs font-medium ${filter === "orange" ? "bg-amber-600 text-white" : (isDark ? "bg-zinc-800 text-amber-400" : "bg-amber-50 text-amber-700")}`}
          >
            <span className="h-2 w-2 rounded-full bg-amber-500" /> Locked/Pending ({counts.orange})
          </button>
          <button
            onClick={() => setFilter("offline")}
            className={`flex items-center gap-1.5 rounded-lg px-2.5 py-1 text-xs font-medium ${filter === "offline" ? "bg-rose-600 text-white" : (isDark ? "bg-zinc-800 text-rose-400" : "bg-rose-50 text-rose-700")}`}
          >
            <span className="h-2 w-2 rounded-full bg-rose-500" /> Offline ({counts.offline})
          </button>

          <button
            onClick={handleStartScan}
            className="flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3.5 py-1.5 text-xs font-semibold text-white shadow-sm hover:bg-emerald-500"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${scanning ? "animate-spin" : ""}`} />
            {scanning ? "Scanning..." : "Broadcast Scan"}
          </button>
        </div>
      </div>

      {/* Main Split: Spider-Web Radar + Controls/List */}
      <div className="grid min-h-0 flex-1 grid-cols-1 gap-4 lg:grid-cols-12">
        {/* Left: Circular Spider-Web Radar */}
        <div className={`relative flex flex-col items-center justify-center rounded-xl border p-4 lg:col-span-6 ${cardCls}`}>
          <div className="relative aspect-square w-full max-w-[440px]">
            <svg viewBox="0 0 100 100" className="h-full w-full overflow-visible">
              {/* Concentric Spider-Web Rings */}
              {[14, 26, 38, 46].map((r) => (
                <circle
                  key={r}
                  cx="50"
                  cy="50"
                  r={r}
                  fill="none"
                  stroke={isDark ? "#27272a" : "#e4e4e7"}
                  strokeWidth="0.45"
                  strokeDasharray={r === 46 ? "none" : "1.2 1.2"}
                />
              ))}
              {/* Radial Spider-Web Spokes */}
              {Array.from({ length: 12 }).map((_, i) => {
                const a = (i * 30 * Math.PI) / 180;
                return (
                  <line
                    key={i}
                    x1="50"
                    y1="50"
                    x2={50 + Math.cos(a) * 46}
                    y2={50 + Math.sin(a) * 46}
                    stroke={isDark ? "#27272a" : "#e4e4e7"}
                    strokeWidth="0.35"
                  />
                );
              })}
              {/* Center VPS Hub */}
              <circle cx="50" cy="50" r="3.2" fill={isDark ? "#10b981" : "#059669"} />
            </svg>

            {/* Rotating Radar Sweep */}
            {scanning && (
              <motion.div
                animate={{ rotate: 360 }}
                transition={{ repeat: Infinity, duration: 2.2, ease: "linear" }}
                className="pointer-events-none absolute inset-0 rounded-full"
                style={{
                  background: "conic-gradient(from 0deg, rgba(16,185,129,0.22) 0deg, rgba(16,185,129,0) 65deg)",
                }}
              />
            )}

            {/* Plotted Device Activity Dots */}
            {radarDots.map(({ d, x, y }) => {
              const dotColor =
                d.dot === "green"
                  ? "bg-emerald-500 ring-emerald-500/30"
                  : d.dot === "orange"
                  ? "bg-amber-500 ring-amber-500/30"
                  : "bg-rose-500 ring-rose-500/30";
              return (
                <button
                  key={d.node_id}
                  onMouseEnter={() => setHovered(d)}
                  onClick={() => setHovered(d)}
                  style={{ left: `${x}%`, top: `${y}%` }}
                  className={`absolute -translate-x-1/2 -translate-y-1/2 h-3.5 w-3.5 rounded-full ring-4 transition-transform hover:scale-150 ${dotColor}`}
                  title={`${d.name} (${d.stage})`}
                />
              );
            })}

            {/* Hover Popup Card */}
            {hovered && (
              <div className={`absolute bottom-2 left-2 right-2 z-20 rounded-xl border p-3 shadow-lg ${cardCls}`}>
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-semibold">{hovered.name}</span>
                      <span className="rounded bg-zinc-500/15 px-1.5 py-0.5 text-[10px] font-semibold uppercase">
                        {hovered.stage}
                      </span>
                    </div>
                    <div className={`mt-0.5 text-[11px] ${mutedCls}`}>
                      {hovered.node_id} · {hovered.os} · CPU {hovered.cpu_pct.toFixed(0)}% · RAM {hovered.ram_pct.toFixed(0)}%
                      {hovered.screen_locked ? " · Lock Screen" : ""}
                    </div>
                  </div>
                  <div className="flex items-center gap-1">
                    {hovered.stage === "pending" && (
                      <button
                        onClick={() => {
                          onApproveNode(hovered.node_id);
                          onToast("success", `Approved ${hovered.name}`);
                        }}
                        title="Approve & Join"
                        className="rounded-md bg-emerald-600 p-1.5 text-white hover:bg-emerald-500"
                      >
                        <Check className="h-3.5 w-3.5" />
                      </button>
                    )}
                    <button
                      onClick={() => {
                        keevgoBridge.wakeScannerDevice(hovered.node_id, hovered.mac_addr);
                        onToast("info", `Sent wake/rejoin signal to ${hovered.name}`);
                      }}
                      title="Wake / Reconnect Signal"
                      className="rounded-md bg-amber-500/15 p-1.5 text-amber-500 hover:bg-amber-500/25"
                    >
                      <Zap className="h-3.5 w-3.5" />
                    </button>
                    <button
                      onClick={() => {
                        keevgoBridge.setKeepAwake(hovered.node_id, !hovered.keep_awake);
                        onToast("info", `Keep-Awake ${!hovered.keep_awake ? "ON" : "OFF"} for ${hovered.name}`);
                      }}
                      title="Toggle Keep-Awake"
                      className={`rounded-md p-1.5 ${hovered.keep_awake ? "bg-emerald-500/20 text-emerald-500" : "bg-zinc-500/15 text-zinc-400"}`}
                    >
                      <Power className="h-3.5 w-3.5" />
                    </button>
                    {hovered.connected && (
                      <>
                        <button
                          onClick={() => onOpenTerminal(hovered.node_id, "global-relay")}
                          title="Terminal"
                          className="rounded-md bg-zinc-500/15 p-1.5 hover:bg-zinc-500/25"
                        >
                          <Terminal className="h-3.5 w-3.5" />
                        </button>
                        <button
                          onClick={() => onOpenScreen(hovered.node_id, "global-relay")}
                          title="Screen Mirror"
                          className="rounded-md bg-zinc-500/15 p-1.5 hover:bg-zinc-500/25"
                        >
                          <Monitor className="h-3.5 w-3.5" />
                        </button>
                      </>
                    )}
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>

        {/* Right: Searchable Fleet Status & Controls */}
        <div className={`flex min-h-0 flex-col rounded-xl border p-4 lg:col-span-6 ${cardCls}`}>
          <div className="mb-3 flex items-center gap-2">
            <div className={`flex flex-1 items-center gap-2 rounded-lg border px-3 py-1.5 ${isDark ? "border-zinc-800 bg-zinc-950" : "border-zinc-200 bg-zinc-50"}`}>
              <Search className="h-3.5 w-3.5 text-zinc-400" />
              <input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search hostname or device_id..."
                className="w-full bg-transparent text-xs outline-none"
              />
            </div>
          </div>

          <div className="flex-1 space-y-2 overflow-y-auto pr-1">
            {filtered.slice(0, 100).map((d) => (
              <div
                key={d.node_id}
                onMouseEnter={() => setHovered(d)}
                className={`flex items-center justify-between gap-2 rounded-lg border p-2.5 ${isDark ? "border-zinc-800 bg-zinc-950/60" : "border-zinc-200 bg-zinc-50/60"}`}
              >
                <div className="flex min-w-0 items-center gap-2.5">
                  <span
                    className={`h-2.5 w-2.5 shrink-0 rounded-full ${
                      d.dot === "green" ? "bg-emerald-500" : d.dot === "orange" ? "bg-amber-500" : "bg-rose-500"
                    }`}
                  />
                  <div className="min-w-0">
                    <div className="truncate text-xs font-semibold">{d.name}</div>
                    <div className={`truncate text-[11px] ${mutedCls}`}>
                      {d.node_id} · {d.stage.toUpperCase()}
                      {d.screen_locked ? " · LOCKED" : ""}
                    </div>
                  </div>
                </div>

                <div className="flex shrink-0 items-center gap-1">
                  {d.stage === "pending" && (
                    <button
                      onClick={() => onApproveNode(d.node_id)}
                      className="rounded bg-emerald-600 px-2 py-1 text-[11px] font-semibold text-white hover:bg-emerald-500"
                    >
                      Join
                    </button>
                  )}
                  <button
                    onClick={() => {
                      keevgoBridge.wakeScannerDevice(d.node_id, d.mac_addr);
                      onToast("info", `Wake signal sent to ${d.name}`);
                    }}
                    className="rounded bg-amber-500/15 px-2 py-1 text-[11px] font-semibold text-amber-500 hover:bg-amber-500/25"
                  >
                    Wake
                  </button>
                  <button
                    onClick={() => keevgoBridge.setKeepAwake(d.node_id, !d.keep_awake)}
                    title="Keep Awake"
                    className={`rounded p-1 ${d.keep_awake ? "bg-emerald-500/20 text-emerald-500" : "bg-zinc-500/10 text-zinc-400"}`}
                  >
                    {d.keep_awake ? <Wifi className="h-3.5 w-3.5" /> : <ShieldAlert className="h-3.5 w-3.5" />}
                  </button>
                </div>
              </div>
            ))}
            {filtered.length === 0 && (
              <div className={`py-12 text-center text-xs ${mutedCls}`}>
                No devices match this filter. Click <strong>Broadcast Scan</strong> to probe all connected nodes.
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
