import { useEffect, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import {
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Cpu,
  KeyRound,
  Loader2,
  Play,
  Sparkles,
  Square,
  Terminal,
  Wrench,
  XCircle,
} from "lucide-react";
import { keevgoBridge } from "../bridge";
import type { ActiveNode, ThemeMode, TurnRecord } from "../types";

interface AgentStudioViewProps {
  theme: ThemeMode;
  activeNodes: ActiveNode[];
}

export function AgentStudioView({ theme, activeNodes }: AgentStudioViewProps) {
  const isDark = theme === "dark";
  const [prompt, setPrompt] = useState("");
  const [selectedNodes, setSelectedNodes] = useState<string[]>([]);
  const [modelId, setModelId] = useState("qwen-2.5-coder-7b");
  const [execMode, setExecMode] = useState<"auto" | "ask" | "plan">("auto");
  const [isRunning, setIsRunning] = useState(false);
  const [turns, setTurns] = useState<TurnRecord[]>([]);
  const [finalSummary, setFinalSummary] = useState<string | null>(null);
  const [expandedTools, setExpandedTools] = useState<Record<string, boolean>>({});
  const [showApiConfig, setShowApiConfig] = useState(false);
  const [apiUrl, setApiUrl] = useState("https://api.openai.com/v1/chat/completions");
  const [apiModel, setApiModel] = useState("gpt-4o-mini");
  const [apiKey, setApiKey] = useState("");

  useEffect(() => {
    const off = keevgoBridge.onAgentEvent((evt) => {
      if (evt.event === "turn_started" && evt.turn !== undefined) {
        setTurns((prev) => [
          ...prev,
          {
            turn: evt.turn!,
            title: evt.title || `Turn ${evt.turn}`,
            thought: evt.thought || "",
            status: "running",
            tools: evt.tools || [],
          },
        ]);
      } else if (evt.event === "tool_updated" && evt.turn !== undefined && evt.toolId) {
        setTurns((prev) =>
          prev.map((turn) => {
            if (turn.turn !== evt.turn) return turn;
            const nextTools = turn.tools.map((tl) =>
              tl.id === evt.toolId
                ? {
                    ...tl,
                    status: evt.status || "success",
                    durationMs: evt.durationMs,
                    stdout: evt.stdout,
                    stderr: evt.stderr,
                  }
                : tl
            );
            const allDone = nextTools.every((tl) => tl.status !== "running");
            const anyErr = nextTools.some((tl) => tl.status === "error");
            return {
              ...turn,
              status: allDone ? (anyErr ? "error" : "done") : "running",
              tools: nextTools,
            };
          })
        );
      } else if (evt.event === "loop_finished") {
        setIsRunning(false);
        setFinalSummary(evt.summary || "Completed.");
      }
    });
    return () => {
      off();
    };
  }, []);

  useEffect(() => {
    if (selectedNodes.length === 0 && activeNodes.length > 0) {
      setSelectedNodes(activeNodes.map((n) => n.id));
    }
  }, [activeNodes, selectedNodes.length]);

  const toggleNode = (id: string) => {
    setSelectedNodes((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  };

  const toggleToolOutput = (id: string) => {
    setExpandedTools((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  const handleRun = () => {
    const trimmed = prompt.trim();
    if (!trimmed || isRunning) return;

    const targets =
      selectedNodes.length > 0
        ? selectedNodes
        : activeNodes.length > 0
        ? [activeNodes[0].id]
        : [];

    setTurns([]);
    setFinalSummary(null);
    setIsRunning(true);
    keevgoBridge.runAgentLoop(trimmed, targets, modelId, execMode, {
      api_url: apiUrl,
      api_model: apiModel,
      api_key: apiKey,
    });
  };

  const handleStop = () => {
    keevgoBridge.stopAgentLoop();
    setIsRunning(false);
  };

  return (
    <div className="mx-auto flex h-full w-full max-w-5xl flex-col px-6 pb-5 pt-4">
      <div
        className={`mb-4 flex flex-wrap items-center justify-between gap-3 rounded-2xl border p-3 transition-colors ${
          isDark
            ? "border-zinc-800 bg-zinc-900/75"
            : "border-zinc-200/80 bg-white/85 shadow-chrome-card"
        }`}
      >
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs font-semibold uppercase tracking-wider opacity-60">
            Targets:
          </span>
          {activeNodes.length === 0 ? (
            <span className="rounded-full bg-amber-500/10 px-3 py-1 text-xs font-medium text-amber-500">
              No Remote Nodes Online
            </span>
          ) : (
            activeNodes.map((n) => {
              const selected = selectedNodes.includes(n.id);
              return (
                <motion.button
                  key={n.id}
                  whileTap={{ scale: 0.96 }}
                  onClick={() => toggleNode(n.id)}
                  className={`flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-medium transition-all ${
                    selected
                      ? "border-blue-500 bg-blue-600 text-white shadow-sm"
                      : isDark
                      ? "border-zinc-700 bg-zinc-800 text-zinc-300 hover:border-zinc-600"
                      : "border-zinc-200 bg-zinc-100 text-zinc-700 hover:border-zinc-300"
                  }`}
                >
                  <span
                    className={`h-1.5 w-1.5 rounded-full ${
                      selected ? "bg-white" : "bg-emerald-500"
                    }`}
                  />
                  {n.name}
                </motion.button>
              );
            })
          )}
        </div>

        <div className="flex items-center gap-2">
          <select
            value={modelId}
            onChange={(e) => {
              setModelId(e.target.value);
              if (e.target.value === "cloud-api") setShowApiConfig(true);
            }}
            className={`rounded-xl border px-2.5 py-1.5 text-xs font-medium outline-none transition-colors ${
              isDark
                ? "border-zinc-700 bg-zinc-800 text-zinc-100"
                : "border-zinc-200 bg-zinc-50 text-zinc-800"
            }`}
          >
            <option value="qwen-2.5-coder-7b">Qwen 2.5 Coder 7B (Master)</option>
            <option value="qwen-2.5-coder-1.5b">Qwen 2.5 Coder 1.5B (Fast)</option>
            <option value="cloud-api">Cloud API (OpenAI / Gemini)</option>
          </select>

          {modelId === "cloud-api" && (
            <button
              type="button"
              onClick={() => setShowApiConfig((v) => !v)}
              title="API Configuration"
              className={`rounded-xl border p-1.5 transition-colors ${
                isDark
                  ? "border-zinc-700 bg-zinc-800 text-zinc-200 hover:bg-zinc-700"
                  : "border-zinc-200 bg-zinc-50 text-zinc-700 hover:bg-zinc-100"
              }`}
            >
              <KeyRound className="h-3.5 w-3.5 text-blue-500" />
            </button>
          )}

          <select
            value={execMode}
            onChange={(e) => setExecMode(e.target.value as "auto" | "ask" | "plan")}
            className={`rounded-xl border px-2.5 py-1.5 text-xs font-medium outline-none transition-colors ${
              isDark
                ? "border-zinc-700 bg-zinc-800 text-zinc-100"
                : "border-zinc-200 bg-zinc-50 text-zinc-800"
            }`}
          >
            <option value="auto">Autonomous Loop</option>
            <option value="ask">Ask Before Shell</option>
            <option value="plan">Plan Only</option>
          </select>
        </div>
      </div>

      <AnimatePresence>
        {showApiConfig && modelId === "cloud-api" && (
          <motion.div
            initial={{ opacity: 0, height: 0 }}
            animate={{ opacity: 1, height: "auto" }}
            exit={{ opacity: 0, height: 0 }}
            className={`mb-3 overflow-hidden rounded-2xl border p-3 text-xs ${
              isDark
                ? "border-zinc-800 bg-zinc-900/90"
                : "border-zinc-200 bg-white/95 shadow-sm"
            }`}
          >
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
              <input
                value={apiUrl}
                onChange={(e) => setApiUrl(e.target.value)}
                placeholder="Endpoint URL"
                className={`rounded-xl border px-2.5 py-1.5 outline-none ${
                  isDark ? "border-zinc-700 bg-zinc-950" : "border-zinc-200 bg-zinc-50"
                }`}
              />
              <input
                value={apiModel}
                onChange={(e) => setApiModel(e.target.value)}
                placeholder="Model name"
                className={`rounded-xl border px-2.5 py-1.5 outline-none ${
                  isDark ? "border-zinc-700 bg-zinc-950" : "border-zinc-200 bg-zinc-50"
                }`}
              />
              <input
                type="password"
                value={apiKey}
                onChange={(e) => setApiKey(e.target.value)}
                placeholder="API Key (sk-...)"
                className={`rounded-xl border px-2.5 py-1.5 outline-none ${
                  isDark ? "border-zinc-700 bg-zinc-950" : "border-zinc-200 bg-zinc-50"
                }`}
              />
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      <div className="flex-1 space-y-3 overflow-y-auto pr-1">
        {turns.length === 0 && !finalSummary ? (
          <div className="flex h-full flex-col items-center justify-center text-center opacity-75">
            <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-2xl bg-blue-600/15 text-blue-500">
              <Sparkles className="h-6 w-6" />
            </div>
            <h2 className="text-base font-semibold">Multi-Device Agent Studio</h2>
            <p className="mt-1 max-w-md text-xs opacity-70">
              Powered by Python SwarmAgentLoop: Probes devices → Dispatches tools → Feeds real
              stdout/stderr back to the model → Self-heals until verified.
            </p>
          </div>
        ) : (
          <AnimatePresence>
            {turns.map((turn) => (
              <motion.div
                key={turn.turn}
                initial={{ opacity: 0, y: 10 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.22 }}
                className={`rounded-2xl border p-4 transition-colors ${
                  isDark
                    ? "border-zinc-800 bg-zinc-900/80"
                    : "border-zinc-200/90 bg-white/90 shadow-chrome-card"
                }`}
              >
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2.5">
                    {turn.status === "running" ? (
                      <Loader2 className="h-4 w-4 animate-spin text-blue-500" />
                    ) : turn.status === "done" ? (
                      <CheckCircle2 className="h-4 w-4 text-emerald-500" />
                    ) : (
                      <XCircle className="h-4 w-4 text-rose-500" />
                    )}
                    <span className="text-sm font-semibold">{turn.title}</span>
                  </div>
                  <span
                    className={`rounded-full px-2.5 py-0.5 text-[11px] font-medium ${
                      turn.status === "running"
                        ? "bg-blue-500/15 text-blue-500"
                        : turn.status === "done"
                        ? "bg-emerald-500/15 text-emerald-500"
                        : "bg-rose-500/15 text-rose-500"
                    }`}
                  >
                    {turn.status === "running"
                      ? "In Progress"
                      : turn.status === "done"
                      ? "Verified"
                      : "Attention"}
                  </span>
                </div>

                <p className={`mt-2 text-xs leading-relaxed ${isDark ? "text-zinc-400" : "text-zinc-600"}`}>
                  {turn.thought}
                </p>

                {turn.tools.length > 0 && (
                  <div className="mt-3 space-y-2">
                    {turn.tools.map((tl) => {
                      const isOpen = !!expandedTools[tl.id];
                      return (
                        <div
                          key={tl.id}
                          className={`rounded-xl border transition-colors ${
                            isDark
                              ? "border-zinc-800 bg-zinc-950/70"
                              : "border-zinc-200/80 bg-zinc-50/80"
                          }`}
                        >
                          <button
                            type="button"
                            onClick={() => toggleToolOutput(tl.id)}
                            className="flex w-full items-center justify-between px-3 py-2 text-left text-xs"
                          >
                            <div className="flex items-center gap-2 truncate pr-2">
                              {isOpen ? (
                                <ChevronDown className="h-3.5 w-3.5 shrink-0 opacity-60" />
                              ) : (
                                <ChevronRight className="h-3.5 w-3.5 shrink-0 opacity-60" />
                              )}
                              <span className="shrink-0 font-semibold text-blue-500">
                                [{tl.nodeName}]
                              </span>
                              <span className="shrink-0 font-mono font-medium">{tl.action}</span>
                              <span className="truncate opacity-60">— {tl.detail}</span>
                            </div>
                            <div className="flex shrink-0 items-center gap-2">
                              {tl.durationMs !== undefined && (
                                <span className="font-mono text-[11px] opacity-55">
                                  {tl.durationMs}ms
                                </span>
                              )}
                              {tl.status === "running" && (
                                <Loader2 className="h-3.5 w-3.5 animate-spin text-blue-500" />
                              )}
                              {tl.status === "success" && (
                                <CheckCircle2 className="h-3.5 w-3.5 text-emerald-500" />
                              )}
                              {tl.status === "repairing" && (
                                <Wrench className="h-3.5 w-3.5 text-amber-500" />
                              )}
                              {tl.status === "error" && (
                                <XCircle className="h-3.5 w-3.5 text-rose-500" />
                              )}
                            </div>
                          </button>

                          <AnimatePresence>
                            {isOpen && (tl.stdout || tl.stderr) && (
                              <motion.div
                                initial={{ height: 0, opacity: 0 }}
                                animate={{ height: "auto", opacity: 1 }}
                                exit={{ height: 0, opacity: 0 }}
                                className="overflow-hidden border-t border-zinc-800/30 px-3 py-2"
                              >
                                <pre className="whitespace-pre-wrap font-mono text-[11px] opacity-85">
                                  {tl.stdout || tl.stderr}
                                </pre>
                              </motion.div>
                            )}
                          </AnimatePresence>
                        </div>
                      );
                    })}
                  </div>
                )}
              </motion.div>
            ))}
          </AnimatePresence>
        )}

        {finalSummary && (
          <motion.div
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            className={`rounded-2xl border p-4 text-xs font-medium ${
              isDark
                ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-200"
                : "border-emerald-200 bg-emerald-50 text-emerald-900"
            }`}
          >
            {finalSummary}
          </motion.div>
        )}
      </div>

      <div
        className={`mt-4 flex items-end gap-3 rounded-2xl border p-3 transition-colors ${
          isDark
            ? "border-zinc-800 bg-zinc-900/90"
            : "border-zinc-200 bg-white/95 shadow-chrome-card"
        }`}
      >
        <div className="flex flex-1 items-center gap-2">
          <Terminal className="ml-1 h-4 w-4 shrink-0 opacity-50" />
          <textarea
            rows={2}
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            onKeyDown={(e) => {
              if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
                e.preventDefault();
                handleRun();
              }
            }}
            placeholder="Describe a multi-device task (Ctrl+Enter to run)..."
            className="w-full resize-none bg-transparent text-sm outline-none placeholder:opacity-50"
          />
        </div>

        <div className="flex items-center gap-2">
          {isRunning ? (
            <motion.button
              whileHover={{ scale: 1.03 }}
              whileTap={{ scale: 0.97 }}
              onClick={handleStop}
              className="flex items-center gap-1.5 rounded-xl bg-rose-600 px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-rose-500"
            >
              <Square className="h-3.5 w-3.5" />
              <span>Stop</span>
            </motion.button>
          ) : (
            <motion.button
              whileHover={{ scale: 1.03 }}
              whileTap={{ scale: 0.97 }}
              onClick={handleRun}
              disabled={!prompt.trim()}
              className="flex items-center gap-1.5 rounded-xl bg-blue-600 px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-blue-500 disabled:opacity-40"
            >
              <Play className="h-3.5 w-3.5" />
              <span>Run Loop</span>
            </motion.button>
          )}
        </div>
      </div>

      <div className="mt-1.5 flex items-center justify-between px-1 text-[11px] opacity-55">
        <span className="flex items-center gap-1">
          <Cpu className="h-3 w-3" />
          Multi-turn tool loop · Live stdout/stderr feedback
        </span>
        <span>Ctrl+Enter to execute</span>
      </div>
    </div>
  );
}
