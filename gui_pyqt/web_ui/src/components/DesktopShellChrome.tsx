import { AnimatePresence, motion } from "framer-motion";
import { Activity, CheckCircle2, Info, ShieldCheck, X, AlertTriangle } from "lucide-react";
import type { ThemeMode } from "../types";

export interface ToastItem {
  id: string;
  level: "info" | "success" | "error";
  message: string;
}

interface DesktopStatusFooterProps {
  theme: ThemeMode;
  serverRunning: boolean;
  endpoint: string;
  channelId: string;
  activeCount: number;
  pendingCount: number;
}

export function DesktopStatusFooter({
  theme,
  serverRunning,
  endpoint,
  channelId,
  activeCount,
  pendingCount,
}: DesktopStatusFooterProps) {
  const isDark = theme === "dark";
  return (
    <footer
      className={`flex h-8 shrink-0 items-center justify-between border-t px-5 text-[11px] font-medium select-none ${
        isDark
          ? "border-zinc-900 bg-black text-zinc-400"
          : "border-zinc-200 bg-white text-zinc-600"
      }`}
    >
      <div className="flex items-center gap-4">
        <span className="flex items-center gap-1.5">
          <span
            className={`h-2 w-2 rounded-full ${
              serverRunning ? "bg-emerald-500" : "bg-zinc-400"
            }`}
          />
          <span>
            {serverRunning ? `Gateway Live (${endpoint})` : "Gateway Stopped"}
          </span>
        </span>
        <span className="opacity-30">|</span>
        <span>Channel: {channelId || "Ready"}</span>
        <span className="opacity-30">|</span>
        <span className="flex items-center gap-1">
          <ShieldCheck className="h-3.5 w-3.5 text-emerald-500" />
          <span>SHA-256 Gatekeeper E2E</span>
        </span>
      </div>

      <div className="flex items-center gap-4">
        {pendingCount > 0 && (
          <span className="rounded-full bg-amber-500/15 px-2 py-0.5 text-[10px] font-semibold text-amber-500">
            {pendingCount} Pending Approval
          </span>
        )}
        <span className="flex items-center gap-1.5">
          <Activity className="h-3.5 w-3.5 text-blue-500" />
          <span>{activeCount} Connected</span>
        </span>
      </div>
    </footer>
  );
}

interface ToastStackProps {
  theme: ThemeMode;
  toasts: ToastItem[];
  onDismiss: (id: string) => void;
}

export function ToastStack({ theme, toasts, onDismiss }: ToastStackProps) {
  const isDark = theme === "dark";
  return (
    <div className="pointer-events-none fixed bottom-11 right-5 z-50 flex w-80 flex-col gap-2">
      <AnimatePresence>
        {toasts.map((t) => {
          const Icon =
            t.level === "success"
              ? CheckCircle2
              : t.level === "error"
              ? AlertTriangle
              : Info;
          const accent =
            t.level === "success"
              ? "text-emerald-500"
              : t.level === "error"
              ? "text-rose-500"
              : "text-blue-500";
          return (
            <motion.div
              key={t.id}
              initial={{ opacity: 0, y: 12, scale: 0.96 }}
              animate={{ opacity: 1, y: 0, scale: 1 }}
              exit={{ opacity: 0, y: 8, scale: 0.96 }}
              transition={{ duration: 0.18 }}
              className={`pointer-events-auto flex items-start gap-2.5 rounded-xl border px-3.5 py-2.5 text-xs shadow-lg ${
                isDark
                  ? "border-zinc-800 bg-zinc-950 text-zinc-100"
                  : "border-zinc-200 bg-white text-zinc-900"
              }`}
            >
              <Icon className={`mt-0.5 h-4 w-4 shrink-0 ${accent}`} />
              <span className="flex-1 leading-snug">{t.message}</span>
              <button
                type="button"
                onClick={() => onDismiss(t.id)}
                className="opacity-50 transition-opacity hover:opacity-100"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </motion.div>
          );
        })}
      </AnimatePresence>
    </div>
  );
}
