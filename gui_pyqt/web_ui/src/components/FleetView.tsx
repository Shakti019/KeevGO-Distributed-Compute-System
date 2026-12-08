import { useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import {
  Check,
  Copy,
  Cpu,
  Globe,
  Laptop,
  Monitor,
  MoreVertical,
  Plus,
  Radar,
  ShieldCheck,
  Terminal,
  X,
} from "lucide-react";
import type { ActiveNode, PendingNode, ThemeMode } from "../types";
import { keevgoBridge } from "../bridge";
import { ScannerView } from "./ScannerView";

interface FleetViewProps {
  theme: ThemeMode;
  serverRunning: boolean;
  channelId: string;
  endpoint: string;
  activeNodes: ActiveNode[];
  pendingNodes: PendingNode[];
  onToggleServer: () => void;
  onGenerateInvite: () => Promise<string>;
  onApproveNode: (requestId: string) => void;
  onRejectNode: (requestId: string) => void;
  onInspectHardware: (node: ActiveNode) => void;
  onOpenTerminal: (nodeId: string, addr: string) => void;
  onOpenScreen: (nodeId: string, addr: string) => void;
  onDeployTab: (nodeId: string) => void;
  onDeployBrowser: (nodeId: string) => void;
  onDisconnectNode: (nodeId: string) => void;
  onEnterLocalMaster: () => void;
  onToast?: (level: "info" | "success" | "error", msg: string) => void;
}

const RING_COLORS = [
  "from-blue-500 to-cyan-400",
  "from-pink-500 to-rose-400",
  "from-violet-500 to-indigo-400",
  "from-emerald-500 to-teal-400",
  "from-amber-500 to-orange-400",
];

export function FleetView({
  theme,
  serverRunning,
  channelId,
  endpoint,
  activeNodes,
  pendingNodes,
  onToggleServer,
  onGenerateInvite,
  onApproveNode,
  onRejectNode,
  onInspectHardware,
  onOpenTerminal,
  onOpenScreen,
  onDeployTab,
  onDeployBrowser,
  onDisconnectNode,
  onEnterLocalMaster,
  onToast,
}: FleetViewProps) {
  const [showScanner, setShowScanner] = useState(false);
  const [menuNodeId, setMenuNodeId] = useState<string | null>(null);
  const [inviteCmd, setInviteCmd] = useState<string | null>(null);
  const [cmdModeTab, setCmdModeTab] = useState<"connect" | "cli" | "linux" | "windows" | "lan">("connect");
  const [relayUrl, setRelayUrl] = useState("http://187.55.162.65");
  const [globalJoin, setGlobalJoin] = useState<{
    code: string;
    username?: string;
    connect_cmd?: string;
    linux_cmd: string;
    windows_cmd: string;
    cli_cmd: string;
  } | null>(null);
  const [copied, setCopied] = useState(false);
  const [loadingInvite, setLoadingInvite] = useState(false);

  const isDark = theme === "dark";

  const handleOpenInvite = async () => {
    setLoadingInvite(true);
    try {
      const [cmd, gj] = await Promise.all([
        onGenerateInvite(),
        keevgoBridge.createGlobalJoinCode(relayUrl),
      ]);
      if (gj) setGlobalJoin(gj);
      if (cmd || gj) {
        setInviteCmd(cmd || gj?.cli_cmd || "");
        setCopied(false);
      }
    } finally {
      setLoadingInvite(false);
    }
  };

  const activeModalCommand =
    cmdModeTab === "connect"
      ? globalJoin?.connect_cmd || "keevgo connect --username <your_username>"
      : cmdModeTab === "cli"
      ? globalJoin?.cli_cmd || ""
      : cmdModeTab === "linux"
      ? globalJoin?.linux_cmd || ""
      : cmdModeTab === "windows"
      ? globalJoin?.windows_cmd || ""
      : inviteCmd || "";

  const handleCopyInvite = async () => {
    if (!activeModalCommand) return;
    const ok = await keevgoBridge.copyToClipboard(activeModalCommand);
    if (ok) {
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } else {
      setCopied(false);
    }
  };

  if (showScanner) {
    return (
      <ScannerView
        theme={theme}
        activeNodes={activeNodes}
        pendingNodes={pendingNodes}
        onApproveNode={onApproveNode}
        onOpenTerminal={onOpenTerminal}
        onOpenScreen={onOpenScreen}
        onBackToFleet={() => setShowScanner(false)}
        onToast={onToast || (() => {})}
      />
    );
  }

  return (
    <div className="relative flex h-full flex-col justify-between overflow-y-auto px-8 pb-6 pt-6">
      <div className="flex justify-end pb-2">
        <motion.button
          type="button"
          whileHover={{ scale: 1.04 }}
          whileTap={{ scale: 0.96 }}
          onClick={() => setShowScanner(true)}
          title="Open Fleet Spider-Web Scanner"
          className={`flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-xs font-medium transition-colors ${
            isDark
              ? "bg-white/5 text-emerald-400 hover:bg-emerald-500/15"
              : "bg-black/5 text-emerald-700 hover:bg-emerald-500/10"
          }`}
        >
          <Radar className="h-3.5 w-3.5" />
          <span>Scanner</span>
        </motion.button>
      </div>
      <AnimatePresence>
        {pendingNodes.length > 0 && (
          <motion.div
            initial={{ opacity: 0, y: -14 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -14 }}
            className={`mx-auto mb-5 w-full max-w-4xl rounded-2xl border p-3.5 transition-colors ${
              isDark
                ? "border-amber-500/30 bg-zinc-900 text-amber-100"
                : "border-amber-300/80 bg-amber-50 text-amber-950 shadow-sm"
            }`}
          >
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2.5 text-sm font-medium">
                <span className="relative flex h-2.5 w-2.5">
                  <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-amber-400 opacity-75" />
                  <span className="relative inline-flex h-2.5 w-2.5 rounded-full bg-amber-500" />
                </span>
                <span>
                  {pendingNodes.length} device{pendingNodes.length > 1 ? "s" : ""} requesting
                  Gatekeeper approval
                </span>
              </div>
              <div className="flex flex-wrap gap-2">
                {pendingNodes.map((req) => (
                  <div
                    key={req.id}
                    className={`flex items-center gap-2 rounded-xl border px-3 py-1.5 text-xs ${
                      isDark
                        ? "border-zinc-700 bg-zinc-900/90 text-zinc-100"
                        : "border-zinc-200 bg-white text-zinc-800"
                    }`}
                  >
                    <span className="font-semibold">{req.name}</span>
                    <span className="opacity-60">{req.addr}</span>
                    <motion.button
                      whileHover={{ scale: 1.04 }}
                      whileTap={{ scale: 0.96 }}
                      onClick={() => onApproveNode(req.id)}
                      className="rounded-lg bg-emerald-600 px-2.5 py-1 font-semibold text-white transition-colors hover:bg-emerald-500"
                    >
                      Allow
                    </motion.button>
                    <motion.button
                      whileHover={{ scale: 1.04 }}
                      whileTap={{ scale: 0.96 }}
                      onClick={() => onRejectNode(req.id)}
                      className={`rounded-lg px-2 py-1 font-medium transition-colors ${
                        isDark
                          ? "bg-zinc-800 text-zinc-300 hover:bg-zinc-700"
                          : "bg-zinc-100 text-zinc-600 hover:bg-zinc-200"
                      }`}
                    >
                      Decline
                    </motion.button>
                  </div>
                ))}
              </div>
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      <div className="mx-auto my-auto flex w-full max-w-5xl flex-col items-center">
        <motion.div
          initial={{ opacity: 0, scale: 0.94 }}
          animate={{ opacity: 1, scale: 1 }}
          transition={{ duration: 0.35, ease: [0.22, 1, 0.36, 1] }}
          className="mb-8 text-center"
        >
          <img
            src="./keevgo-logo.png"
            alt="KeevGO"
            className="mx-auto mb-3.5 h-12 w-12 rounded-2xl object-contain shadow-md"
          />
          <h1
            className={`text-2xl font-semibold tracking-tight ${
              isDark ? "text-zinc-50" : "text-zinc-900"
            }`}
          >
            Who&apos;s in your KeevGO Swarm?
          </h1>
          <p
            className={`mx-auto mt-1.5 max-w-lg text-sm leading-relaxed ${
              isDark ? "text-zinc-400" : "text-zinc-600"
            }`}
          >
            Connect consented Windows &amp; Linux devices in one line, monitor live telemetry, and
            orchestrate autonomous AI workflows across your fleet.
          </p>
        </motion.div>

        <div className="grid w-full max-w-4xl grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4">
          <AnimatePresence>
            {activeNodes.map((node, idx) => {
              const ring = RING_COLORS[idx % RING_COLORS.length];
              const initial = (node.name || node.id || "N").charAt(0).toUpperCase();
              const cpu = node.capabilities?.telemetry?.cpu_percent;
              const ram = node.capabilities?.telemetry?.ram_percent;
              const gpuCount = node.capabilities?.gpu_count ?? 0;
              const isMenuOpen = menuNodeId === node.id;

              return (
                <motion.div
                  key={node.id}
                  initial={{ opacity: 0, y: 12, scale: 0.96 }}
                  animate={{ opacity: 1, y: 0, scale: 1 }}
                  exit={{ opacity: 0, scale: 0.92 }}
                  whileHover={{ y: -4 }}
                  transition={{ duration: 0.22, ease: [0.22, 1, 0.36, 1] }}
                  onClick={() => onInspectHardware(node)}
                  className={`group relative flex cursor-pointer flex-col items-center rounded-2xl border p-5 transition-all duration-200 ${
                    isDark
                      ? "border-zinc-800/90 bg-zinc-900/75 shadow-dark-card hover:border-zinc-700 hover:bg-zinc-900"
                      : "border-zinc-200/80 bg-white/85 shadow-chrome-card hover:border-zinc-300 hover:bg-white hover:shadow-chrome-card-hover"
                  }`}
                >
                  <div
                    className="absolute right-2.5 top-2.5 z-20"
                    onClick={(e) => {
                      e.stopPropagation();
                      setMenuNodeId(isMenuOpen ? null : node.id);
                    }}
                  >
                    <button
                      type="button"
                      aria-label="Device actions"
                      className={`rounded-full p-1.5 transition-colors ${
                        isDark
                          ? "text-zinc-400 hover:bg-zinc-800 hover:text-zinc-100"
                          : "text-zinc-500 hover:bg-zinc-100 hover:text-zinc-900"
                      }`}
                    >
                      <MoreVertical className="h-4 w-4" />
                    </button>

                    <AnimatePresence>
                      {isMenuOpen && (
                        <motion.div
                          initial={{ opacity: 0, scale: 0.94, y: -4 }}
                          animate={{ opacity: 1, scale: 1, y: 0 }}
                          exit={{ opacity: 0, scale: 0.94, y: -4 }}
                          transition={{ duration: 0.14 }}
                          className={`absolute right-0 mt-1 w-44 rounded-xl border p-1.5 text-left text-xs shadow-xl ${
                            isDark
                              ? "border-zinc-800 bg-zinc-950 text-zinc-200"
                              : "border-zinc-200 bg-white text-zinc-800"
                          }`}
                        >
                          <button
                            type="button"
                            onClick={() => {
                              setMenuNodeId(null);
                              onOpenTerminal(node.id, node.addr);
                            }}
                            className={`flex w-full items-center gap-2 rounded-lg px-2.5 py-2 transition-colors ${
                              isDark ? "hover:bg-zinc-800" : "hover:bg-zinc-100"
                            }`}
                          >
                            <Terminal className="h-3.5 w-3.5 text-blue-500" />
                            <span>Open Terminal</span>
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              setMenuNodeId(null);
                              onOpenScreen(node.id, node.addr);
                            }}
                            className={`flex w-full items-center gap-2 rounded-lg px-2.5 py-2 transition-colors ${
                              isDark ? "hover:bg-zinc-800" : "hover:bg-zinc-100"
                            }`}
                          >
                            <Monitor className="h-3.5 w-3.5 text-emerald-500" />
                            <span>Screen Control</span>
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              setMenuNodeId(null);
                              onDeployTab(node.id);
                            }}
                            className={`flex w-full items-center gap-2 rounded-lg px-2.5 py-2 transition-colors ${
                              isDark ? "hover:bg-zinc-800" : "hover:bg-zinc-100"
                            }`}
                          >
                            <Laptop className="h-3.5 w-3.5 text-violet-500" />
                            <span>Launch Agent HUD</span>
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              setMenuNodeId(null);
                              onDeployBrowser(node.id);
                            }}
                            className={`flex w-full items-center gap-2 rounded-lg px-2.5 py-2 transition-colors ${
                              isDark ? "hover:bg-zinc-800" : "hover:bg-zinc-100"
                            }`}
                          >
                            <Globe className="h-3.5 w-3.5 text-amber-500" />
                            <span>Open AI Browser</span>
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              setMenuNodeId(null);
                              onDisconnectNode(node.id);
                            }}
                            className={`flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-rose-500 transition-colors ${
                              isDark ? "hover:bg-rose-950/50" : "hover:bg-rose-50"
                            }`}
                          >
                            <X className="h-3.5 w-3.5" />
                            <span>Disconnect &amp; Remove</span>
                          </button>
                        </motion.div>
                      )}
                    </AnimatePresence>
                  </div>

                  <span className="mb-3 text-[11px] font-medium uppercase tracking-wider text-zinc-500">
                    {node.capabilities?.os || "worker"}
                  </span>

                  <div
                    className={`relative mb-3.5 rounded-full bg-gradient-to-tr ${ring} p-[2.5px] transition-transform duration-200 group-hover:scale-105`}
                  >
                    <div
                      className={`flex h-16 w-16 items-center justify-center rounded-full border-2 text-2xl font-semibold ${
                        isDark
                          ? "border-zinc-900 bg-zinc-800 text-white"
                          : "border-white bg-zinc-900 text-white"
                      }`}
                    >
                      {initial}
                    </div>
                    <span
                      title="Online"
                      className="absolute bottom-0.5 right-0.5 h-3.5 w-3.5 rounded-full border-2 border-white bg-emerald-500 dark:border-zinc-900"
                    />
                  </div>

                  <div
                    className={`max-w-full truncate text-sm font-semibold ${
                      isDark ? "text-zinc-100" : "text-zinc-900"
                    }`}
                  >
                    {node.name}
                  </div>
                  <div
                    className={`mt-0.5 text-[11px] ${
                      isDark ? "text-zinc-400" : "text-zinc-500"
                    }`}
                  >
                    {cpu !== undefined ? `CPU ${cpu}%` : node.addr}
                    {ram !== undefined ? ` · RAM ${ram}%` : ""}
                    {gpuCount > 0 ? ` · ${gpuCount} GPU` : ""}
                  </div>
                </motion.div>
              );
            })}
          </AnimatePresence>

          <motion.button
            type="button"
            whileHover={{ y: -4, scale: 1.01 }}
            whileTap={{ scale: 0.98 }}
            onClick={handleOpenInvite}
            disabled={loadingInvite}
            className={`group flex flex-col items-center justify-center rounded-2xl border border-dashed p-5 transition-all duration-200 ${
              isDark
                ? "border-zinc-800 bg-zinc-900/40 text-zinc-300 hover:border-zinc-600 hover:bg-zinc-900/80"
                : "border-zinc-300 bg-white/60 text-zinc-700 hover:border-blue-400 hover:bg-white hover:shadow-chrome-card"
            }`}
          >
            <span className="mb-3 text-[11px] font-medium uppercase tracking-wider opacity-60">
              {loadingInvite ? "Generating..." : "Zero-Install"}
            </span>
            <div
              className={`mb-3.5 flex h-16 w-16 items-center justify-center rounded-full transition-colors duration-200 ${
                isDark
                  ? "bg-zinc-800 text-zinc-200 group-hover:bg-blue-600 group-hover:text-white"
                  : "bg-zinc-100 text-zinc-600 group-hover:bg-blue-600 group-hover:text-white"
              }`}
            >
              <Plus className="h-7 w-7" />
            </div>
            <span className="text-sm font-semibold">Add Device</span>
            <span className="mt-0.5 text-[11px] opacity-60">1-line Python invite</span>
          </motion.button>
        </div>
      </div>

      <div className="mx-auto mt-6 flex w-full max-w-5xl flex-wrap items-center justify-between gap-3 pt-3">
        <motion.button
          type="button"
          whileHover={{ scale: 1.02 }}
          whileTap={{ scale: 0.98 }}
          onClick={onEnterLocalMaster}
          className={`flex items-center gap-2 rounded-full border px-4 py-2 text-xs font-medium transition-colors ${
            isDark
              ? "border-zinc-800 bg-zinc-900/90 text-zinc-200 hover:border-zinc-700 hover:bg-zinc-800"
              : "border-zinc-300 bg-white/90 text-blue-700 shadow-sm hover:border-blue-300 hover:bg-blue-50/60"
          }`}
        >
          <Cpu className="h-3.5 w-3.5" />
          <span>Local Master Studio</span>
        </motion.button>

        <div className="flex items-center gap-5 text-xs">
          <div className="flex items-center gap-2 opacity-75">
            <ShieldCheck className="h-3.5 w-3.5 text-emerald-500" />
            <span>Channel: {channelId || "Ready"}</span>
            <span className="opacity-40">•</span>
            <span>{endpoint}</span>
          </div>

          <button
            type="button"
            onClick={onToggleServer}
            className="flex items-center gap-2.5 font-medium"
          >
            <span className={isDark ? "text-zinc-300" : "text-zinc-700"}>
              Gateway {serverRunning ? "Online" : "Offline"}
            </span>
            <span
              className={`relative inline-flex h-5 w-9 items-center rounded-full transition-colors duration-200 ${
                serverRunning
                  ? "bg-blue-600"
                  : isDark
                  ? "bg-zinc-700"
                  : "bg-zinc-300"
              }`}
            >
              <motion.span
                layout
                transition={{ type: "spring", stiffness: 500, damping: 32 }}
                className={`inline-block h-3.5 w-3.5 rounded-full bg-white shadow ${
                  serverRunning ? "ml-[18px]" : "ml-[3px]"
                }`}
              />
            </span>
          </button>
        </div>
      </div>

      <AnimatePresence>
        {inviteCmd && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4"
            onClick={() => setInviteCmd(null)}
          >
            <motion.div
              initial={{ opacity: 0, scale: 0.94, y: 12 }}
              animate={{ opacity: 1, scale: 1, y: 0 }}
              exit={{ opacity: 0, scale: 0.94, y: 12 }}
              transition={{ duration: 0.2 }}
              onClick={(e) => e.stopPropagation()}
              className={`w-full max-w-xl rounded-2xl border p-6 shadow-2xl ${
                isDark
                  ? "border-zinc-800 bg-zinc-950 text-zinc-100"
                  : "border-zinc-200 bg-white text-zinc-900"
              }`}
            >
              <div className="mb-3 flex items-center justify-between">
                <div>
                  <h3 className="text-base font-semibold">
                    Command Mode Connect {globalJoin?.code ? `(${globalJoin.code})` : ""}
                  </h3>
                  <p className={`text-xs ${isDark ? "text-zinc-400" : "text-zinc-500"}`}>
                    Run one short command on any VPS, Linux, or Windows device to connect globally.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setInviteCmd(null)}
                  className={`rounded-lg p-1.5 transition-colors ${
                    isDark ? "hover:bg-zinc-800" : "hover:bg-zinc-100"
                  }`}
                >
                  <X className="h-4 w-4" />
                </button>
              </div>

              <div className="mb-3 flex items-center gap-2">
                <input
                  value={relayUrl}
                  onChange={(e) => setRelayUrl(e.target.value)}
                  placeholder="https://relay.yourdomain.com"
                  className={`flex-1 rounded-xl border px-3 py-1.5 text-xs outline-none ${
                    isDark ? "border-zinc-800 bg-zinc-900 text-zinc-200" : "border-zinc-200 bg-zinc-50 text-zinc-800"
                  }`}
                />
                <button
                  type="button"
                  onClick={async () => {
                    const gj = await keevgoBridge.createGlobalJoinCode(relayUrl);
                    if (gj) setGlobalJoin(gj);
                  }}
                  className="rounded-xl bg-zinc-800 px-3 py-1.5 text-xs font-semibold text-white hover:bg-zinc-700"
                >
                  New Code
                </button>
              </div>

              <div className="mb-3 flex flex-wrap gap-1.5">
                {[
                  { id: "connect", label: "keevgo connect" },
                  { id: "windows", label: "Windows CMD" },
                  { id: "linux", label: "VPS / Linux" },
                  { id: "cli", label: "Join Code" },
                  { id: "lan", label: "LAN Fallback" },
                ].map((tab) => (
                  <button
                    key={tab.id}
                    type="button"
                    onClick={() => setCmdModeTab(tab.id as "connect" | "cli" | "linux" | "windows" | "lan")}
                    className={`rounded-lg px-2.5 py-1 text-xs font-semibold transition-colors ${
                      cmdModeTab === tab.id
                        ? "bg-blue-600 text-white"
                        : isDark
                        ? "bg-zinc-900 text-zinc-400 hover:text-zinc-100"
                        : "bg-zinc-100 text-zinc-600 hover:text-zinc-900"
                    }`}
                  >
                    {tab.label}
                  </button>
                ))}
              </div>

              <pre
                className={`max-h-40 select-all overflow-auto rounded-xl border p-3 font-mono text-[11px] leading-relaxed ${
                  isDark
                    ? "border-zinc-800 bg-zinc-900 text-zinc-300"
                    : "border-zinc-200 bg-zinc-50 text-zinc-700"
                }`}
              >
                {activeModalCommand}
              </pre>

              <div className="mt-4 flex items-center justify-between">
                <span className="text-xs opacity-60">
                  {cmdModeTab === "lan"
                    ? `LAN String: ${activeModalCommand.length} chars`
                    : `Global Short Code: ${globalJoin?.code || "KV-READY"}`}
                </span>
                <motion.button
                  whileHover={{ scale: 1.03 }}
                  whileTap={{ scale: 0.97 }}
                  onClick={handleCopyInvite}
                  className="flex items-center gap-2 rounded-xl bg-blue-600 px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-blue-500"
                >
                  {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
                  <span>{copied ? "Copied!" : "Copy Command"}</span>
                </motion.button>
              </div>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
