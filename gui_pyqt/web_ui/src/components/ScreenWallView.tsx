import { motion } from "framer-motion";
import { Globe, Laptop, Monitor, MousePointerClick, Terminal } from "lucide-react";
import type { ActiveNode, ThemeMode } from "../types";

interface ScreenWallViewProps {
  theme: ThemeMode;
  activeNodes: ActiveNode[];
  onOpenScreen: (nodeId: string, addr: string) => void;
  onOpenTerminal: (nodeId: string, addr: string) => void;
  onDeployTab: (nodeId: string) => void;
  onDeployBrowser: (nodeId: string) => void;
}

export function ScreenWallView({
  theme,
  activeNodes,
  onOpenScreen,
  onOpenTerminal,
  onDeployTab,
  onDeployBrowser,
}: ScreenWallViewProps) {
  const isDark = theme === "dark";

  return (
    <div className="mx-auto flex h-full w-full max-w-6xl flex-col overflow-y-auto px-8 py-6">
      <div className="mb-5 flex items-center justify-between">
        <div>
          <h2 className="text-lg font-semibold tracking-tight">Live Screen Wall &amp; Remote Control</h2>
          <p className={`text-xs ${isDark ? "text-zinc-400" : "text-zinc-600"}`}>
            Launch HD JPEG screen mirroring, remote mouse/keyboard control, or transferable worker apps.
          </p>
        </div>
        <span
          className={`rounded-full border px-3 py-1 text-xs font-medium ${
            isDark
              ? "border-zinc-800 bg-zinc-900 text-zinc-300"
              : "border-zinc-200 bg-white text-zinc-700"
          }`}
        >
          {activeNodes.length} Online
        </span>
      </div>

      {activeNodes.length === 0 ? (
        <div
          className={`flex flex-1 flex-col items-center justify-center rounded-2xl border border-dashed p-12 text-center ${
            isDark
              ? "border-zinc-800 bg-zinc-900/40 text-zinc-400"
              : "border-zinc-300 bg-white/60 text-zinc-500"
          }`}
        >
          <Monitor className="mb-3 h-10 w-10 opacity-40" />
          <p className="text-sm font-medium">No remote devices connected yet</p>
          <p className="mt-1 text-xs opacity-75">
            Approve a worker from Fleet &amp; Devices to mirror and control its screen here.
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-5 md:grid-cols-2">
          {activeNodes.map((node) => (
            <motion.div
              key={node.id}
              whileHover={{ y: -3 }}
              transition={{ duration: 0.2 }}
              className={`overflow-hidden rounded-2xl border transition-colors ${
                isDark
                  ? "border-zinc-800 bg-zinc-900/80 shadow-dark-card"
                  : "border-zinc-200/85 bg-white/90 shadow-chrome-card hover:shadow-chrome-card-hover"
              }`}
            >
              <div
                onClick={() => onOpenScreen(node.id, node.addr)}
                className={`group relative flex h-48 cursor-pointer flex-col items-center justify-center border-b ${
                  isDark
                    ? "border-zinc-800 bg-zinc-950 text-zinc-400"
                    : "border-zinc-100 bg-zinc-900 text-zinc-300"
                }`}
              >
                <Monitor className="mb-2 h-10 w-10 opacity-40 transition-transform duration-200 group-hover:scale-110 group-hover:text-blue-400" />
                <span className="text-xs font-medium">
                  Click to Open HD Mirror &amp; Input Control
                </span>
                <span className="mt-1 flex items-center gap-1 rounded-full bg-emerald-500/15 px-2.5 py-0.5 text-[11px] font-medium text-emerald-400">
                  <MousePointerClick className="h-3 w-3" />
                  Ready ({node.addr})
                </span>
              </div>

              <div className="flex items-center justify-between px-4 py-3">
                <div>
                  <div className="text-sm font-semibold">{node.name}</div>
                  <div className="text-[11px] opacity-60">
                    {node.capabilities?.os || "worker"} · {node.capabilities?.cpu_cores ?? "?"} cores
                  </div>
                </div>
                <div className="flex items-center gap-1.5">
                  <motion.button
                    whileTap={{ scale: 0.95 }}
                    onClick={() => onOpenTerminal(node.id, node.addr)}
                    title="Terminal"
                    className={`rounded-xl border p-2 transition-colors ${
                      isDark
                        ? "border-zinc-800 bg-zinc-950 hover:bg-zinc-800"
                        : "border-zinc-200 bg-zinc-50 hover:bg-zinc-100"
                    }`}
                  >
                    <Terminal className="h-3.5 w-3.5 text-blue-500" />
                  </motion.button>
                  <motion.button
                    whileTap={{ scale: 0.95 }}
                    onClick={() => onDeployTab(node.id)}
                    title="Launch Agent HUD"
                    className={`rounded-xl border p-2 transition-colors ${
                      isDark
                        ? "border-zinc-800 bg-zinc-950 hover:bg-zinc-800"
                        : "border-zinc-200 bg-zinc-50 hover:bg-zinc-100"
                    }`}
                  >
                    <Laptop className="h-3.5 w-3.5 text-violet-500" />
                  </motion.button>
                  <motion.button
                    whileTap={{ scale: 0.95 }}
                    onClick={() => onDeployBrowser(node.id)}
                    title="Open AI Browser"
                    className={`rounded-xl border p-2 transition-colors ${
                      isDark
                        ? "border-zinc-800 bg-zinc-950 hover:bg-zinc-800"
                        : "border-zinc-200 bg-zinc-50 hover:bg-zinc-100"
                    }`}
                  >
                    <Globe className="h-3.5 w-3.5 text-amber-500" />
                  </motion.button>
                  <motion.button
                    whileTap={{ scale: 0.96 }}
                    onClick={() => onOpenScreen(node.id, node.addr)}
                    className="ml-1 rounded-xl bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white transition-colors hover:bg-blue-500"
                  >
                    Control
                  </motion.button>
                </div>
              </div>
            </motion.div>
          ))}
        </div>
      )}
    </div>
  );
}
