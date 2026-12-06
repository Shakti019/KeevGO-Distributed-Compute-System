import { useEffect, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { Cpu, Layers, LayoutGrid, Lock, LogOut, Monitor, Moon, RefreshCw, ShieldCheck, Sparkles, Sun } from "lucide-react";
import { keevgoBridge } from "./bridge";
import { AgentStudioView } from "./components/AgentStudioView";
import { AuthConsentView } from "./components/AuthConsentView";
import { ComputeGridView } from "./components/ComputeGridView";
import { DesktopStatusFooter, ToastStack, type ToastItem } from "./components/DesktopShellChrome";
import { DeviceInspectorView } from "./components/DeviceInspectorView";
import { FleetView } from "./components/FleetView";
import { ModelsLogsView } from "./components/ModelsLogsView";
import { ScreenWallView } from "./components/ScreenWallView";
import type { ActiveNode, AuthState, LogEntry, SwarmState, ThemeMode, WorkspaceTab } from "./types";

const NAV_ITEMS: { id: WorkspaceTab; label: string; icon: typeof LayoutGrid }[] = [
  { id: "fleet", label: "Fleet & Devices", icon: LayoutGrid },
  { id: "grid", label: "Compute Grid", icon: Layers },
  { id: "studio", label: "Agent Studio", icon: Sparkles },
  { id: "screen", label: "Screen Wall", icon: Monitor },
  { id: "models", label: "Models & Logs", icon: Cpu },
];

export function App() {
  const [theme, setTheme] = useState<ThemeMode>("light");
  const [activeTab, setActiveTab] = useState<WorkspaceTab>("fleet");
  const [inspectedNode, setInspectedNode] = useState<ActiveNode | null>(null);
  const [logs, setLogs] = useState<LogEntry[]>([]);
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const [authState, setAuthState] = useState<AuthState | null>(null);
  const [authTransitioning, setAuthTransitioning] = useState(false);
  const [state, setState] = useState<SwarmState>({
    server_running: false,
    host: "0.0.0.0",
    port: 8765,
    channel_id: "Ready",
    active_nodes: [],
    pending_nodes: [],
    admin_authenticated: true,
  });

  useEffect(() => {
    document.documentElement.classList.toggle("dark", theme === "dark");
    keevgoBridge.setTheme(theme);
  }, [theme]);

  const pushToast = (level: ToastItem["level"], message: string) => {
    const id = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
    setToasts((prev) => [...prev.slice(-3), { id, level, message }]);
    setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 3400);
  };

  useEffect(() => {
    const offState = keevgoBridge.onState((next) => {
      setState(next);
      if (next.theme && next.theme !== theme) {
        setTheme(next.theme);
      }
    });
    const offLog = keevgoBridge.onLog((entry) => {
      setLogs((prev) => [entry, ...prev].slice(0, 200));
      const isNoise =
        entry.message.startsWith("[TASK]") ||
        entry.message.startsWith("Dispatched task") ||
        entry.message.startsWith("[CHANNEL] Auto-reconnected") ||
        entry.message.startsWith("Deployed & launched Device Agent Tab");
      if (!isNoise && (entry.level === "ERROR" || entry.level === "SUCCESS")) {
        pushToast(entry.level === "ERROR" ? "error" : "success", entry.message);
      }
    });
    let lastControlsKey = "";
    let sawUnauthenticated = false;
    let redirectTimer: ReturnType<typeof setTimeout> | null = null;
    const offAuth = keevgoBridge.onAuthState((next) => {
      const nextKey = JSON.stringify(next.controls || {});
      if (lastControlsKey && nextKey !== lastControlsKey && next.authenticated) {
        pushToast("info", "Embedded software controls updated in real time.");
      }
      lastControlsKey = nextKey;
      if (!next.authenticated) {
        sawUnauthenticated = true;
      } else if (sawUnauthenticated && !next.restricted) {
        sawUnauthenticated = false;
        setAuthTransitioning(true);
        if (redirectTimer) clearTimeout(redirectTimer);
        redirectTimer = setTimeout(() => {
          setAuthTransitioning(false);
        }, 850);
      }
      setAuthState(next);
    });

    const fallbackTimer = setTimeout(() => {
      setAuthState((prev) => {
        if (prev || !keevgoBridge.isDesktop) return prev;
        return {
          authenticated: false,
          user: null,
          controls: {
            status: "active",
            ban_reason: "",
            plan_tier: "pro",
            max_devices: 10,
            daily_task_limit: 500,
            daily_agent_runs_limit: 50,
            tasks_today: 0,
            agent_runs_today: 0,
            allow_gateway: true,
            allow_add_device: true,
            allow_screen_mirror: true,
            allow_remote_input: true,
            allow_hardware_inspector: true,
            allow_hardware_control: true,
            allow_agent_studio: true,
            allow_terminal: true,
            allow_ai_browser: true,
            allow_model_download: true,
          },
          ttl_days_remaining: 0,
          restricted: false,
          restriction_reason: "",
          auth_error: "Auth bridge timeout — click Continue with Google to sign in.",
        };
      });
    }, 2500);

    return () => {
      clearTimeout(fallbackTimer);
      if (redirectTimer) clearTimeout(redirectTimer);
      offState();
      offLog();
      offAuth();
    };
  }, []);

  const isDark = theme === "dark";
  const endpoint = `${state.host || "0.0.0.0"}:${state.port || 8765}`;

  if (keevgoBridge.isDesktop && !authState) {
    return (
      <div
        className={`flex h-screen w-screen flex-col items-center justify-center gap-3 ${
          isDark ? "keevgo-ambient-dark text-zinc-200" : "keevgo-ambient-light text-zinc-800"
        }`}
      >
        <ShieldCheck className="h-8 w-8 animate-pulse text-blue-500" />
        <p className="text-xs font-medium opacity-75">Verifying Google session &amp; Supabase controls...</p>
      </div>
    );
  }

  if (keevgoBridge.isDesktop && authState && (!authState.authenticated || authState.restricted || authTransitioning)) {
    return (
      <AuthConsentView
        authState={authState}
        theme={theme}
        onToggleTheme={() => setTheme((prev) => (prev === "light" ? "dark" : "light"))}
        onContinueWithGoogle={() => keevgoBridge.startGoogleLogin()}
        onSignOut={() => keevgoBridge.signOut()}
        onSync={() => keevgoBridge.syncUserControls()}
      />
    );
  }

  return (
    <div
      className={`flex h-screen w-screen flex-col overflow-hidden transition-colors duration-300 ${
        isDark
          ? "keevgo-ambient-dark text-zinc-100"
          : "keevgo-ambient-light text-zinc-900"
      }`}
    >
      <header
        className={`flex h-14 shrink-0 items-center justify-between border-b px-6 transition-colors ${
          isDark
            ? "border-zinc-800/80 bg-zinc-950"
            : "border-zinc-200/70 bg-white"
        }`}
      >
        <div className="flex items-center gap-2.5">
          <img
            src="./keevgo-logo.png"
            alt="KeevGO"
            className="h-8 w-8 rounded-lg object-contain"
          />
          <span className="text-sm font-bold tracking-tight">KeevGO</span>
          <span
            className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
              state.server_running
                ? "bg-emerald-500/15 text-emerald-500"
                : "bg-zinc-500/15 text-zinc-500"
            }`}
          >
            {state.server_running ? `${state.active_nodes.length} Online` : "Offline"}
          </span>
        </div>

        <nav
          className={`flex items-center gap-1 rounded-full border p-1 ${
            isDark
              ? "border-zinc-800 bg-zinc-900/90"
              : "border-zinc-200/90 bg-zinc-100/80"
          }`}
        >
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = activeTab === item.id;
            const isTabLocked =
              (item.id === "studio" && authState?.controls?.allow_agent_studio === false) ||
              (item.id === "screen" && authState?.controls?.allow_screen_mirror === false);
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => {
                  if (isTabLocked) {
                    pushToast("error", `${item.label} is disabled by your account policy.`);
                    return;
                  }
                  setInspectedNode(null);
                  setActiveTab(item.id);
                }}
                className={`relative flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-xs font-medium transition-colors ${
                  isTabLocked
                    ? "cursor-not-allowed opacity-45"
                    : active
                    ? "text-zinc-900"
                    : isDark
                    ? "text-zinc-400 hover:text-zinc-100"
                    : "text-zinc-600 hover:text-zinc-900"
                }`}
              >
                {active && !isTabLocked && (
                  <motion.span
                    layoutId="topNavPill"
                    transition={{ type: "spring", stiffness: 460, damping: 34 }}
                    className="absolute inset-0 rounded-full bg-white shadow-sm"
                  />
                )}
                <Icon className="relative z-10 h-3.5 w-3.5" />
                <span className="relative z-10">{item.label}</span>
                {isTabLocked && <Lock className="relative z-10 h-3 w-3 text-rose-500" />}
              </button>
            );
          })}
        </nav>

        <div className="flex items-center gap-2">
          {authState?.authenticated && (
            <div
              className={`flex items-center gap-2 rounded-full border px-3 py-1 text-xs ${
                isDark
                  ? "border-zinc-800 bg-zinc-900/90 text-zinc-300"
                  : "border-zinc-200 bg-white text-zinc-700 shadow-sm"
              }`}
              title={`7-day TTL: ${(authState.ttl_days_remaining ?? 0).toFixed(1)}d remaining`}
            >
              <ShieldCheck className="h-3.5 w-3.5 text-emerald-500" />
              <span className="max-w-[140px] truncate font-medium">{authState.user?.email}</span>
              <span className="rounded bg-blue-500/15 px-1.5 py-0.5 text-[10px] font-semibold uppercase text-blue-500">
                {authState.controls?.plan_tier || "pro"}
              </span>
              <button
                type="button"
                onClick={() => keevgoBridge.syncUserControls()}
                className="rounded-full p-0.5 text-zinc-400 transition-colors hover:text-blue-500"
                title="Sync controls now"
              >
                <RefreshCw className="h-3 w-3" />
              </button>
              <button
                type="button"
                onClick={() => keevgoBridge.signOut()}
                className="rounded-full p-0.5 text-zinc-400 transition-colors hover:text-rose-500"
                title="Sign out"
              >
                <LogOut className="h-3.5 w-3.5" />
              </button>
            </div>
          )}

          <motion.button
            type="button"
            whileHover={{ scale: 1.03 }}
            whileTap={{ scale: 0.96 }}
            onClick={() => setTheme((prev) => (prev === "light" ? "dark" : "light"))}
            className={`flex items-center gap-2 rounded-full border px-3.5 py-1.5 text-xs font-medium transition-colors ${
              isDark
                ? "border-zinc-800 bg-zinc-900 text-zinc-200 hover:border-zinc-700"
                : "border-zinc-200 bg-white text-zinc-700 shadow-sm hover:border-zinc-300"
            }`}
          >
            {isDark ? (
              <>
                <Sun className="h-3.5 w-3.5 text-amber-400" />
                <span>White Mode</span>
              </>
            ) : (
              <>
                <Moon className="h-3.5 w-3.5 text-indigo-600" />
                <span>Black Mode</span>
              </>
            )}
          </motion.button>
        </div>
      </header>

      <main className="relative flex-1 overflow-hidden">
        <AnimatePresence mode="wait">
          <motion.div
            key={activeTab}
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -8 }}
            transition={{ duration: 0.2, ease: [0.22, 1, 0.36, 1] }}
            className="h-full w-full"
          >
            {activeTab === "fleet" && inspectedNode ? (
              <DeviceInspectorView
                theme={theme}
                node={inspectedNode}
                onBack={() => setInspectedNode(null)}
                onOpenTerminal={(id, addr) => {
                  pushToast("info", `Opening Terminal for ${id}...`);
                  keevgoBridge.openTerminal(id, addr);
                }}
                onOpenScreen={(id, addr) => {
                  pushToast("info", `Opening Screen Mirror for ${id}...`);
                  keevgoBridge.openScreenMirror(id, addr);
                }}
                onDeployTab={(id) => {
                  pushToast("info", `Deploying Device Agent Tab to ${id}...`);
                  keevgoBridge.deployDeviceTab(id);
                }}
                onDeployBrowser={(id) => {
                  pushToast("info", `Deploying AI Browser to ${id}...`);
                  keevgoBridge.deployAiBrowser(id);
                }}
                onDisconnectNode={(id) => {
                  pushToast("info", `Disconnecting & removing ${id}...`);
                  keevgoBridge.disconnectNode(id);
                  setInspectedNode(null);
                }}
              />
            ) : activeTab === "fleet" && (
              <FleetView
                theme={theme}
                serverRunning={state.server_running}
                channelId={state.channel_id}
                endpoint={endpoint}
                activeNodes={state.active_nodes}
                pendingNodes={state.pending_nodes}
                onToggleServer={() =>
                  state.server_running
                    ? keevgoBridge.stopServer()
                    : keevgoBridge.startServer("0.0.0.0", 8765, "lan")
                }
                onGenerateInvite={() => keevgoBridge.createChannel(endpoint)}
                onApproveNode={(id) => keevgoBridge.approveNode(id)}
                onRejectNode={(id) => keevgoBridge.rejectNode(id)}
                onInspectHardware={(node) => setInspectedNode(node)}
                onOpenTerminal={(id, addr) => {
                  pushToast("info", `Opening Terminal for ${id}...`);
                  keevgoBridge.openTerminal(id, addr);
                }}
                onOpenScreen={(id, addr) => {
                  pushToast("info", `Opening Screen Mirror for ${id}...`);
                  keevgoBridge.openScreenMirror(id, addr);
                }}
                onDeployTab={(id) => {
                  pushToast("info", `Deploying Device Agent Tab to ${id}...`);
                  keevgoBridge.deployDeviceTab(id);
                }}
                onDeployBrowser={(id) => {
                  pushToast("info", `Deploying AI Browser to ${id}...`);
                  keevgoBridge.deployAiBrowser(id);
                }}
                onDisconnectNode={(id) => {
                  pushToast("info", `Disconnecting & removing ${id}...`);
                  keevgoBridge.disconnectNode(id);
                }}
                onEnterLocalMaster={() => setActiveTab("studio")}
              />
            )}

            {activeTab === "grid" && (
              <ComputeGridView theme={theme} onToast={pushToast} />
            )}

            {activeTab === "studio" && (
              <AgentStudioView theme={theme} activeNodes={state.active_nodes} />
            )}

            {activeTab === "screen" && (
              <ScreenWallView
                theme={theme}
                activeNodes={state.active_nodes}
                onOpenScreen={(id, addr) => keevgoBridge.openScreenMirror(id, addr)}
                onOpenTerminal={(id, addr) => keevgoBridge.openTerminal(id, addr)}
                onDeployTab={(id) => keevgoBridge.deployDeviceTab(id)}
                onDeployBrowser={(id) => keevgoBridge.deployAiBrowser(id)}
              />
            )}

            {activeTab === "models" && (
              <ModelsLogsView
                theme={theme}
                logs={logs}
                activeNodes={state.active_nodes}
              />
            )}
          </motion.div>
        </AnimatePresence>
      </main>

      <DesktopStatusFooter
        theme={theme}
        serverRunning={state.server_running}
        endpoint={endpoint}
        channelId={state.channel_id}
        activeCount={state.active_nodes.length}
        pendingCount={state.pending_nodes.length}
      />

      <ToastStack
        theme={theme}
        toasts={toasts}
        onDismiss={(id) => setToasts((prev) => prev.filter((t) => t.id !== id))}
      />
    </div>
  );
}

export default App;
