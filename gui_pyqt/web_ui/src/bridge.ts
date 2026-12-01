import type {
  LogEntry,
  ModelEntry,
  SkillEntry,
  SwarmState,
  TaskResponse,
  ThemeMode,
  ToolCallRecord,
} from "./types";

export interface AgentLoopEvent {
  event: "turn_started" | "tool_updated" | "loop_finished";
  turn?: number;
  title?: string;
  thought?: string;
  tools?: ToolCallRecord[];
  toolId?: string;
  status?: "running" | "success" | "error" | "repairing";
  durationMs?: number;
  stdout?: string;
  stderr?: string;
  success?: boolean;
  summary?: string;
}

export interface ModelDownloadEvent {
  model_id: string;
  status: "downloading" | "done" | "error";
  percent?: number;
  downloaded_mb?: number;
  total_mb?: number;
  speed?: string;
  error?: string;
}

interface QtWebChannelObject {
  state_json_changed?: { connect: (cb: (jsonStr: string) => void) => void };
  log_json_emitted?: { connect: (cb: (jsonStr: string) => void) => void };
  task_json_received?: { connect: (cb: (jsonStr: string) => void) => void };
  agent_event_json?: { connect: (cb: (jsonStr: string) => void) => void };
  model_download_json?: { connect: (cb: (jsonStr: string) => void) => void };
  get_initial_state?: (cb: (jsonStr: string) => void) => void;
  start_server?: (host: string, port: number, mode: string) => void;
  stop_server?: () => void;
  create_channel?: (endpoint: string, cb: (cmd: string) => void) => void;
  copy_to_clipboard?: (text: string, cb: (ok: boolean) => void) => void;
  approve_node?: (requestId: string) => void;
  reject_node?: (requestId: string) => void;
  send_task?: (target: string, action: string, argsJson: string, cb: (taskId: string) => void) => void;
  deploy_device_tab?: (target: string) => void;
  deploy_ai_browser?: (target: string) => void;
  open_terminal?: (nodeId: string, addr: string) => void;
  open_screen_mirror?: (nodeId: string, addr: string) => void;
  set_theme?: (theme: ThemeMode) => void;
  list_models?: (cb: (jsonStr: string) => void) => void;
  list_skills?: (cb: (jsonStr: string) => void) => void;
  run_agent_loop?: (
    prompt: string,
    targetsJson: string,
    modelId: string,
    mode: string,
    apiConfigJson: string
  ) => void;
  stop_agent_loop?: () => void;
  download_model?: (modelId: string) => void;
  cancel_download?: () => void;
}

declare global {
  interface Window {
    qt?: { webChannelTransport?: unknown };
    QWebChannel?: new (
      transport: unknown,
      callback: (channel: { objects: { keevgoBridge?: QtWebChannelObject } }) => void
    ) => void;
  }
}

type StateListener = (state: SwarmState) => void;
type LogListener = (entry: LogEntry) => void;
type TaskListener = (resp: TaskResponse) => void;
type AgentListener = (evt: AgentLoopEvent) => void;
type DownloadListener = (evt: ModelDownloadEvent) => void;

class KeevGOClientBridge {
  private qtObj: QtWebChannelObject | null = null;
  private stateListeners = new Set<StateListener>();
  private logListeners = new Set<LogListener>();
  private taskListeners = new Set<TaskListener>();
  private agentListeners = new Set<AgentListener>();
  private downloadListeners = new Set<DownloadListener>();
  public isDesktop = false;

  private mockState: SwarmState = {
    server_running: false,
    host: "0.0.0.0",
    port: 8765,
    channel_id: "Ready",
    admin_authenticated: true,
    pending_nodes: [],
    active_nodes: [],
  };

  constructor() {
    this.initQtChannel();
  }

  private initQtChannel() {
    if (window.qt?.webChannelTransport && window.QWebChannel) {
      new window.QWebChannel(window.qt.webChannelTransport, (channel) => {
        const obj = channel.objects.keevgoBridge;
        if (!obj) return;
        this.qtObj = obj;
        this.isDesktop = true;

        obj.state_json_changed?.connect((raw) => {
          try {
            const parsed = JSON.parse(raw) as SwarmState;
            this.stateListeners.forEach((fn) => fn(parsed));
          } catch {
            // ignore
          }
        });

        obj.log_json_emitted?.connect((raw) => {
          try {
            const parsed = JSON.parse(raw) as LogEntry;
            this.logListeners.forEach((fn) => fn(parsed));
          } catch {
            // ignore
          }
        });

        obj.task_json_received?.connect((raw) => {
          try {
            const parsed = JSON.parse(raw) as TaskResponse;
            this.taskListeners.forEach((fn) => fn(parsed));
          } catch {
            // ignore
          }
        });

        obj.agent_event_json?.connect((raw) => {
          try {
            const parsed = JSON.parse(raw) as AgentLoopEvent;
            this.agentListeners.forEach((fn) => fn(parsed));
          } catch {
            // ignore
          }
        });

        obj.model_download_json?.connect((raw) => {
          try {
            const parsed = JSON.parse(raw) as ModelDownloadEvent;
            this.downloadListeners.forEach((fn) => fn(parsed));
          } catch {
            // ignore
          }
        });

        obj.get_initial_state?.((raw) => {
          try {
            const parsed = JSON.parse(raw) as SwarmState;
            this.stateListeners.forEach((fn) => fn(parsed));
          } catch {
            // ignore
          }
        });
      });
    }
  }

  onState(cb: StateListener) {
    this.stateListeners.add(cb);
    if (!this.isDesktop) cb(this.mockState);
    return () => this.stateListeners.delete(cb);
  }

  onLog(cb: LogListener) {
    this.logListeners.add(cb);
    return () => this.logListeners.delete(cb);
  }

  onTaskResponse(cb: TaskListener) {
    this.taskListeners.add(cb);
    return () => this.taskListeners.delete(cb);
  }

  onAgentEvent(cb: AgentListener) {
    this.agentListeners.add(cb);
    return () => this.agentListeners.delete(cb);
  }

  onModelDownload(cb: DownloadListener) {
    this.downloadListeners.add(cb);
    return () => this.downloadListeners.delete(cb);
  }

  startServer(host = "0.0.0.0", port = 8765, mode = "lan") {
    this.qtObj?.start_server?.(host, port, mode);
  }

  stopServer() {
    this.qtObj?.stop_server?.();
  }

  createChannel(endpoint: string): Promise<string> {
    return new Promise((resolve) => {
      if (this.qtObj?.create_channel) {
        this.qtObj.create_channel(endpoint, (cmd) => resolve(cmd || ""));
        return;
      }
      resolve("");
    });
  }

  copyToClipboard(text: string): Promise<boolean> {
    return new Promise((resolve) => {
      if (this.qtObj?.copy_to_clipboard) {
        this.qtObj.copy_to_clipboard(text, (ok) => resolve(Boolean(ok)));
        return;
      }
      try {
        const ta = document.createElement("textarea");
        ta.value = text;
        ta.style.position = "fixed";
        ta.style.opacity = "0";
        document.body.appendChild(ta);
        ta.select();
        const ok = document.execCommand("copy");
        document.body.removeChild(ta);
        if (ok) {
          resolve(true);
          return;
        }
      } catch {
        // fallback below
      }
      if (navigator.clipboard?.writeText) {
        navigator.clipboard.writeText(text).then(() => resolve(true)).catch(() => resolve(false));
        return;
      }
      resolve(false);
    });
  }

  approveNode(requestId: string) {
    this.qtObj?.approve_node?.(requestId);
  }

  rejectNode(requestId: string) {
    this.qtObj?.reject_node?.(requestId);
  }

  sendTask(target: string, action: string, args: Record<string, unknown>): Promise<string> {
    return new Promise((resolve) => {
      if (this.qtObj?.send_task) {
        this.qtObj.send_task(target, action, JSON.stringify(args), (tid) => resolve(tid));
        return;
      }
      resolve("");
    });
  }

  runAgentLoop(
    prompt: string,
    targets: string[],
    modelId: string,
    mode: string,
    apiConfig: { api_url?: string; api_model?: string; api_key?: string } = {}
  ) {
    this.qtObj?.run_agent_loop?.(
      prompt,
      JSON.stringify(targets),
      modelId,
      mode,
      JSON.stringify(apiConfig)
    );
  }

  stopAgentLoop() {
    this.qtObj?.stop_agent_loop?.();
  }

  downloadModel(modelId: string) {
    this.qtObj?.download_model?.(modelId);
  }

  cancelDownload() {
    this.qtObj?.cancel_download?.();
  }

  deployDeviceTab(target: string) {
    this.qtObj?.deploy_device_tab?.(target);
  }

  deployAiBrowser(target: string) {
    this.qtObj?.deploy_ai_browser?.(target);
  }

  openTerminal(nodeId: string, addr: string) {
    this.qtObj?.open_terminal?.(nodeId, addr);
  }

  openScreenMirror(nodeId: string, addr: string) {
    this.qtObj?.open_screen_mirror?.(nodeId, addr);
  }

  setTheme(theme: ThemeMode) {
    this.qtObj?.set_theme?.(theme);
  }

  listModels(): Promise<ModelEntry[]> {
    return new Promise((resolve) => {
      if (this.qtObj?.list_models) {
        this.qtObj.list_models((raw) => {
          try {
            resolve(JSON.parse(raw) as ModelEntry[]);
          } catch {
            resolve([]);
          }
        });
        return;
      }
      resolve([]);
    });
  }

  listSkills(): Promise<SkillEntry[]> {
    return new Promise((resolve) => {
      if (this.qtObj?.list_skills) {
        this.qtObj.list_skills((raw) => {
          try {
            resolve(JSON.parse(raw) as SkillEntry[]);
          } catch {
            resolve([]);
          }
        });
        return;
      }
      resolve([]);
    });
  }
}

export const keevgoBridge = new KeevGOClientBridge();
