import { useEffect, useState } from "react";
import { motion } from "framer-motion";
import { Download, Layers, LayoutGrid, Lock, LogOut, Monitor, Moon, RefreshCw, ScrollText, ShieldCheck, Sparkles, Sun } from "lucide-react";
import { keevgoBridge, type DesktopUpdateState } from "./bridge";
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
  { id: "fleet", label: "Fleet", icon: LayoutGrid },
  { id: "grid", label: "Grid", icon: Layers },
  { id: "studio", label: "Studio", icon: Sparkles },
  { id: "screen", label: "Screen", icon: Monitor },
];

export function App() {
  const [theme, setTheme] = useState<ThemeMode>("light");
  const [desktopUpdate, setDesktopUpdate] = useState<DesktopUpdateState | null>(null);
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

    const offUpdate = keevgoBridge.onDesktopUpdate((u) => {
      setDesktopUpdate(u);
      if (u.error) {
        pushToast("error", `Update failed: ${u.error}`);
      }
    });

    return () => {
      clearTimeout(fallbackTimer);
      if (redirectTimer) clearTimeout(redirectTimer);
      offState();
      offLog();
      offAuth();
      offUpdate();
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
        className={`flex min-h-14 shrink-0 flex-wrap items-center justify-between gap-2 border-b px-3 py-1.5 transition-colors sm:px-6 ${
          isDark
            ? "border-zinc-800/80 bg-zinc-950"
            : "border-zinc-200/70 bg-white"
        }`}
      >
        <div className="flex shrink-0 items-center gap-2.5">
          <img
            src="./keevgo-logo.png"
            alt="KeevGO"
            className="h-8 w-8 rounded-lg object-contain"
          />
          <span className="whitespace-nowrap text-sm font-bold tracking-tight">KeevGO</span>
          <span
            className={`whitespace-nowrap rounded-full px-2.5 py-0.5 text-[10px] font-semibold ${
              state.server_running
                ? "bg-emerald-500/15 text-emerald-500"
                : "bg-zinc-500/15 text-zinc-500"
            }`}
          >
            {state.server_running ? `${state.active_nodes.length} Online` : "Offline"}
          </span>
        </div>

        <nav
          className={`flex shrink-0 items-center gap-1 rounded-full border p-1 ${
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
                title={item.label}
                onClick={() => {
                  if (isTabLocked) {
                    pushToast("error", `${item.label} is disabled by your account policy.`);
                    return;
                  }
                  setInspectedNode(null);
                  setActiveTab(item.id);
                }}
                className={`relative flex items-center gap-1.5 whitespace-nowrap rounded-full px-3 py-1.5 text-xs font-medium transition-colors ${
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
                <Icon className="relative z-10 h-3.5 w-3.5 shrink-0" />
                <span className="relative z-10 hidden md:inline">{item.label}</span>
                {isTabLocked && <Lock className="relative z-10 h-3 w-3 shrink-0 text-rose-500" />}
              </button>
            );
          })}
        </nav>

        <div className="flex shrink-0 items-center gap-2">
          {desktopUpdate?.available && (
            <button
              type="button"
              disabled={desktopUpdate.installing}
              onClick={() => keevgoBridge.installDesktopUpdate()}
              title={desktopUpdate.notes || `Update KeevGO to v${desktopUpdate.latest_version}`}
              className="flex items-center gap-1.5 whitespace-nowrap rounded-full bg-emerald-600 px-3 py-1 text-xs font-semibold text-white shadow-sm transition-all hover:bg-emerald-500 disabled:opacity-75"
            >
              <Download className="h-3.5 w-3.5" />
              {desktopUpdate.installing
                ? `Updating ${desktopUpdate.progress}%`
                : `Update v${desktopUpdate.latest_version}`}
            </button>
          )}

          {authState?.authenticated && (
            <div
              className={`flex items-center gap-2 whitespace-nowrap rounded-full border px-3 py-1 text-xs ${
                isDark
                  ? "border-zinc-800 bg-zinc-900/90 text-zinc-300"
                  : "border-zinc-200 bg-white text-zinc-700 shadow-sm"
              }`}
              title={`7-day TTL: ${(authState.ttl_days_remaining ?? 0).toFixed(1)}d remaining`}
            >
              <ShieldCheck className="h-3.5 w-3.5 shrink-0 text-emerald-500" />
              <span className="hidden max-w-[115px] truncate font-medium lg:inline">{authState.user?.email}</span>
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

          <button
            type="button"
            onClick={() => {
              setInspectedNode(null);
              setActiveTab((prev) => (prev === "models" ? "fleet" : "models"));
            }}
            title="Models & System Logs"
            className={`flex h-8 w-8 items-center justify-center rounded-full border transition-colors ${
              activeTab === "models"
                ? "border-sky-500 bg-sky-500/15 text-sky-500"
                : isDark
                ? "border-zinc-800 bg-zinc-900 text-zinc-300 hover:border-zinc-700"
                : "border-zinc-200 bg-white text-zinc-600 shadow-sm hover:border-zinc-300"
            }`}
          >
            <ScrollText className="h-3.5 w-3.5" />
          </button>

          <motion.button
            type="button"
            whileHover={{ scale: 1.05 }}
            whileTap={{ scale: 0.95 }}
            onClick={() => setTheme((prev) => (prev === "light" ? "dark" : "light"))}
            title={isDark ? "Switch to White Mode" : "Switch to Black Mode"}
            className={`flex h-8 w-8 items-center justify-center rounded-full border transition-colors ${
              isDark
                ? "border-zinc-800 bg-zinc-900 text-amber-400 hover:border-zinc-700"
                : "border-zinc-200 bg-white text-indigo-600 shadow-sm hover:border-zinc-300"
            }`}
          >
            {isDark ? <Sun className="h-3.5 w-3.5" /> : <Moon className="h-3.5 w-3.5" />}
          </motion.button>
        </div>
      </header>

      <main className="relative min-h-0 flex-1 overflow-hidden">
          <div className="h-full w-full">
            <div className={activeTab === "fleet" ? "h-full w-full" : "hidden"}>
              {inspectedNode ? (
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
              ) : (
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
                  onToast={pushToast}
                />
              )}
            </div>

            <div className={activeTab === "grid" ? "h-full w-full" : "hidden"}>
              <ComputeGridView theme={theme} onToast={pushToast} />
            </div>

            <div className={activeTab === "studio" ? "h-full w-full" : "hidden"}>
              <AgentStudioView theme={theme} activeNodes={state.active_nodes} />
            </div>

            <div className={activeTab === "screen" ? "h-full w-full" : "hidden"}>
              <ScreenWallView
                theme={theme}
                activeNodes={state.active_nodes}
                onOpenScreen={(id, addr) => keevgoBridge.openScreenMirror(id, addr)}
                onOpenTerminal={(id, addr) => keevgoBridge.openTerminal(id, addr)}
                onDeployTab={(id) => keevgoBridge.deployDeviceTab(id)}
                onDeployBrowser={(id) => keevgoBridge.deployAiBrowser(id)}
              />
            </div>

            <div className={activeTab === "models" ? "h-full w-full" : "hidden"}>
              <ModelsLogsView
                theme={theme}
                logs={logs}
                activeNodes={state.active_nodes}
              />
            </div>
          </div>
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
