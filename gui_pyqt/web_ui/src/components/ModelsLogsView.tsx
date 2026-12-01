import { useEffect, useState } from "react";
import { motion } from "framer-motion";
import { Boxes, CheckCircle2, Cpu, Download, Play, ScrollText, Search, X } from "lucide-react";
import { keevgoBridge, type ModelDownloadEvent } from "../bridge";
import type { ActiveNode, LogEntry, ModelEntry, SkillEntry, ThemeMode } from "../types";

interface ModelsLogsViewProps {
  theme: ThemeMode;
  logs: LogEntry[];
  activeNodes: ActiveNode[];
}

export function ModelsLogsView({ theme, logs, activeNodes }: ModelsLogsViewProps) {
  const isDark = theme === "dark";
  const [subTab, setSubTab] = useState<"models" | "skills" | "logs">("models");
  const [models, setModels] = useState<ModelEntry[]>([]);
  const [skills, setSkills] = useState<SkillEntry[]>([]);
  const [search, setSearch] = useState("");
  const [dispatchedId, setDispatchedId] = useState<string | null>(null);
  const [downloads, setDownloads] = useState<Record<string, ModelDownloadEvent>>({});

  useEffect(() => {
    keevgoBridge.listModels().then(setModels);
    keevgoBridge.listSkills().then(setSkills);
    const off = keevgoBridge.onModelDownload((evt) => {
      setDownloads((prev) => ({ ...prev, [evt.model_id]: evt }));
      if (evt.status === "done") {
        keevgoBridge.listModels().then(setModels);
      }
    });
    return () => {
      off();
    };
  }, []);

  const filteredSkills = skills.filter(
    (s) =>
      s.name.toLowerCase().includes(search.toLowerCase()) ||
      s.category.toLowerCase().includes(search.toLowerCase()) ||
      s.action.toLowerCase().includes(search.toLowerCase())
  );

  const handleRunSkill = async (skill: SkillEntry) => {
    const target = activeNodes[0]?.id || "all";
    await keevgoBridge.sendTask(target, skill.action, {});
    setDispatchedId(skill.id);
    setTimeout(() => setDispatchedId(null), 1500);
  };

  return (
    <div className="mx-auto flex h-full w-full max-w-6xl flex-col px-8 py-6">
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <div
          className={`inline-flex rounded-xl border p-1 ${
            isDark ? "border-zinc-800 bg-zinc-900" : "border-zinc-200 bg-white/90 shadow-sm"
          }`}
        >
          {[
            { id: "models", label: "AI Models", icon: Cpu },
            { id: "skills", label: `Skills (${skills.length})`, icon: Boxes },
            { id: "logs", label: `Audit Logs (${logs.length})`, icon: ScrollText },
          ].map((tab) => {
            const Icon = tab.icon;
            const active = subTab === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => setSubTab(tab.id as "models" | "skills" | "logs")}
                className={`relative flex items-center gap-1.5 rounded-lg px-3.5 py-1.5 text-xs font-medium transition-colors ${
                  active
                    ? "text-white"
                    : isDark
                    ? "text-zinc-400 hover:text-zinc-200"
                    : "text-zinc-600 hover:text-zinc-900"
                }`}
              >
                {active && (
                  <motion.span
                    layoutId="modelsSubTab"
                    transition={{ type: "spring", stiffness: 450, damping: 32 }}
                    className="absolute inset-0 rounded-lg bg-blue-600"
                  />
                )}
                <Icon className="relative z-10 h-3.5 w-3.5" />
                <span className="relative z-10">{tab.label}</span>
              </button>
            );
          })}
        </div>

        {subTab === "skills" && (
          <div
            className={`flex items-center gap-2 rounded-xl border px-3 py-1.5 text-xs ${
              isDark ? "border-zinc-800 bg-zinc-900" : "border-zinc-200 bg-white"
            }`}
          >
            <Search className="h-3.5 w-3.5 opacity-50" />
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search skills or actions..."
              className="w-52 bg-transparent outline-none"
            />
          </div>
        )}
      </div>

      <div className="flex-1 overflow-y-auto pr-1">
        {subTab === "models" && (
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
            {models.map((m) => {
              const dl = downloads[m.id];
              const isDownloading = dl?.status === "downloading";
              return (
                <motion.div
                  key={m.id}
                  whileHover={{ y: -3 }}
                  className={`flex flex-col justify-between rounded-2xl border p-5 transition-colors ${
                    isDark
                      ? "border-zinc-800 bg-zinc-900/80"
                      : "border-zinc-200/80 bg-white/90 shadow-chrome-card"
                  }`}
                >
                  <div>
                    <div className="flex items-start justify-between gap-2">
                      <span className="rounded-full bg-blue-500/10 px-2.5 py-0.5 text-[11px] font-medium text-blue-500">
                        {m.category}
                      </span>
                      <span className="font-mono text-[11px] opacity-60">{m.quantization}</span>
                    </div>
                    <h3 className="mt-3 text-sm font-semibold">{m.name}</h3>
                    <p className={`mt-1 text-xs ${isDark ? "text-zinc-400" : "text-zinc-600"}`}>
                      {m.tagline}
                    </p>
                  </div>

                  {isDownloading && (
                    <div className="mt-3">
                      <div className="mb-1 flex justify-between text-[11px] opacity-75">
                        <span>{dl.percent ?? 0}%</span>
                        <span>{dl.speed || ""}</span>
                      </div>
                      <div className="h-1.5 w-full overflow-hidden rounded-full bg-zinc-500/20">
                        <div
                          className="h-full rounded-full bg-blue-600 transition-all"
                          style={{ width: `${dl.percent ?? 0}%` }}
                        />
                      </div>
                    </div>
                  )}

                  <div className="mt-4 flex items-center justify-between border-t border-zinc-500/15 pt-3 text-xs">
                    <span className="opacity-65">
                      {m.parameters} · {m.size_formatted}
                    </span>
                    {m.downloaded ? (
                      <span className="flex items-center gap-1 font-medium text-emerald-500">
                        <CheckCircle2 className="h-3.5 w-3.5" />
                        Ready
                      </span>
                    ) : isDownloading ? (
                      <button
                        type="button"
                        onClick={() => keevgoBridge.cancelDownload()}
                        className="flex items-center gap-1 rounded-lg bg-rose-500/15 px-2.5 py-1 font-medium text-rose-500 hover:bg-rose-500/25"
                      >
                        <X className="h-3 w-3" />
                        Cancel
                      </button>
                    ) : (
                      <motion.button
                        whileTap={{ scale: 0.95 }}
                        onClick={() => keevgoBridge.downloadModel(m.id)}
                        className="flex items-center gap-1 rounded-lg bg-blue-600 px-2.5 py-1 font-semibold text-white hover:bg-blue-500"
                      >
                        <Download className="h-3 w-3" />
                        Download
                      </motion.button>
                    )}
                  </div>
                </motion.div>
              );
            })}
          </div>
        )}

        {subTab === "skills" && (
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            {filteredSkills.slice(0, 60).map((sk) => (
              <div
                key={sk.id}
                className={`flex items-center justify-between rounded-2xl border px-4 py-3 transition-colors ${
                  isDark
                    ? "border-zinc-800 bg-zinc-900/75"
                    : "border-zinc-200/80 bg-white/90 shadow-sm"
                }`}
              >
                <div className="min-w-0 pr-3">
                  <div className="flex items-center gap-2">
                    <span className="truncate text-sm font-semibold">{sk.name}</span>
                    <span className="rounded-md bg-blue-500/10 px-1.5 py-0.5 font-mono text-[10px] text-blue-500">
                      {sk.action}
                    </span>
                  </div>
                  <p className="mt-0.5 truncate text-xs opacity-65">{sk.description}</p>
                </div>
                <motion.button
                  whileTap={{ scale: 0.95 }}
                  onClick={() => handleRunSkill(sk)}
                  className="flex shrink-0 items-center gap-1 rounded-xl bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white transition-colors hover:bg-blue-500"
                >
                  <Play className="h-3 w-3" />
                  <span>{dispatchedId === sk.id ? "Sent" : "Run"}</span>
                </motion.button>
              </div>
            ))}
          </div>
        )}

        {subTab === "logs" && (
          <div
            className={`rounded-2xl border p-4 font-mono text-xs ${
              isDark
                ? "border-zinc-800 bg-zinc-950/90 text-zinc-300"
                : "border-zinc-200 bg-white/95 text-zinc-800 shadow-chrome-card"
            }`}
          >
            {logs.length === 0 ? (
              <div className="py-12 text-center opacity-50">
                No audit events emitted yet in this session.
              </div>
            ) : (
              <div className="space-y-1.5">
                {logs.map((l) => (
                  <div key={l.id} className="flex gap-3 leading-relaxed">
                    <span className="shrink-0 opacity-45">{l.ts}</span>
                    <span
                      className={`w-16 shrink-0 font-semibold ${
                        l.level === "ERROR"
                          ? "text-rose-500"
                          : l.level === "SUCCESS"
                          ? "text-emerald-500"
                          : l.level === "WARNING"
                          ? "text-amber-500"
                          : "text-blue-500"
                      }`}
                    >
                      [{l.level}]
                    </span>
                    <span className="break-all">{l.message}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
