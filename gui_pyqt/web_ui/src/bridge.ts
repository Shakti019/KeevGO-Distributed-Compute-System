import type {
  AuthState,
  ComputeGridState,
  HardwareControlResult,
  HardwareSnapshot,
  LogEntry,
  ModelEntry,
  ScannerState,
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
  hardware_snapshot_json?: { connect: (cb: (jsonStr: string) => void) => void };
  grid_state_json?: { connect: (cb: (jsonStr: string) => void) => void };
  scanner_state_json?: { connect: (cb: (jsonStr: string) => void) => void };
  trigger_scanner_scan?: () => void;
  wake_scanner_device?: (nodeId: string, macAddr: string) => void;
  set_keep_awake?: (nodeId: string, enabled: boolean) => void;
  close_device_tab?: (target: string) => void;
  close_ai_browser?: (target: string) => void;
  get_grid_state?: (cb: (jsonStr: string) => void) => void;
  update_grid_allocation?: (nodeId: string, pool: string, cores: number, ramGb: number, gpuEnabled: boolean) => void;
  submit_grid_job?: (jobType: string, payload: string, requestedCores: number, useGpu: boolean, cb: (jsonStr: string) => void) => void;
  submit_grid_job_with_options?: (jobType: string, payload: string, requestedCores: number, useGpu: boolean, optionsJson: string, cb: (jsonStr: string) => void) => void;
  retry_grid_shard?: (jobId: string, shardId: string, cb: (ok: boolean) => void) => void;
  refresh_grid_telemetry?: () => void;
  stop_grid_job?: (jobId: string) => void;
  clean_grid_jobs?: () => void;
  hardware_control_json?: { connect: (cb: (jsonStr: string) => void) => void };
  auth_state_json?: { connect: (cb: (jsonStr: string) => void) => void };
  update_state_json?: { connect: (cb: (jsonStr: string) => void) => void };
  get_desktop_update_state?: (cb: (jsonStr: string) => void) => void;
  check_desktop_update?: () => void;
  install_desktop_update?: () => void;
  get_initial_state?: (cb: (jsonStr: string) => void) => void;
  get_auth_state?: (cb: (jsonStr: string) => void) => void;
  start_google_login?: () => void;
  sign_out?: () => void;
  sync_user_controls?: () => void;
  start_server?: (host: string, port: number, mode: string) => void;
  stop_server?: () => void;
  create_channel?: (endpoint: string, cb: (cmd: string) => void) => void;
  create_global_join_code?: (relayUrl: string, cb: (jsonStr: string) => void) => void;
  copy_to_clipboard?: (text: string, cb: (ok: boolean) => void) => void;
  approve_node?: (requestId: string) => void;
  reject_node?: (requestId: string) => void;
  disconnect_node?: (nodeId: string) => void;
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
  request_hardware_snapshot?: (nodeId: string) => void;
  send_hardware_control?: (nodeId: string, command: string, paramsJson: string) => void;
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

export interface DesktopUpdateState {
  available: boolean;
  installing: boolean;
  progress: number;
  current_version: string;
  latest_version: string;
  url?: string;
  sha256?: string;
  notes?: string;
  error?: string;
}

type StateListener = (state: SwarmState) => void;
type LogListener = (entry: LogEntry) => void;
type TaskListener = (resp: TaskResponse) => void;
type AgentListener = (evt: AgentLoopEvent) => void;
type DownloadListener = (evt: ModelDownloadEvent) => void;
type HardwareListener = (snap: HardwareSnapshot) => void;
type HardwareCtrlListener = (res: HardwareControlResult) => void;
type AuthListener = (auth: AuthState) => void;
type ScannerListener = (state: ScannerState) => void;

class KeevGOClientBridge {
  private qtObj: QtWebChannelObject | null = null;
  private stateListeners = new Set<StateListener>();
  private logListeners = new Set<LogListener>();
  private taskListeners = new Set<TaskListener>();
  private agentListeners = new Set<AgentListener>();
  private downloadListeners = new Set<DownloadListener>();
  private hardwareListeners = new Set<HardwareListener>();
  private hardwareCtrlListeners = new Set<HardwareCtrlListener>();
  private authListeners = new Set<AuthListener>();
  private scannerListeners = new Set<ScannerListener>();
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
    this.initQtChannel(0);
  }

  private initQtChannel(attempt = 0) {
    if (this.qtObj) return;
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

        obj.scanner_state_json?.connect((raw) => {
          try {
            const parsed = JSON.parse(raw) as ScannerState;
            this.scannerListeners.forEach((fn) => fn(parsed));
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

        obj.hardware_snapshot_json?.connect((raw) => {
          try {
            const parsed = JSON.parse(raw) as HardwareSnapshot;
            this.hardwareListeners.forEach((fn) => fn(parsed));
          } catch {
            // ignore
          }
        });

        obj.hardware_control_json?.connect((raw) => {
          try {
            const parsed = JSON.parse(raw) as HardwareControlResult;
            this.hardwareCtrlListeners.forEach((fn) => fn(parsed));
          } catch {
            // ignore
          }
        });

        obj.auth_state_json?.connect((raw) => {
          try {
            const parsed = JSON.parse(raw) as AuthState;
            this.authListeners.forEach((fn) => fn(parsed));
          } catch {
            // ignore
          }
        });

        obj.update_state_json?.connect((raw) => {
          try {
            const parsed = JSON.parse(raw) as DesktopUpdateState;
            this.updateListeners.forEach((fn) => fn(parsed));
          } catch {
            // ignore
          }
        });

        obj.get_desktop_update_state?.((raw) => {
          try {
            const parsed = JSON.parse(raw) as DesktopUpdateState;
            this.updateListeners.forEach((fn) => fn(parsed));
          } catch {
            // ignore
          }
        });

        obj.grid_state_json?.connect((raw) => {
          try {
            const parsed = JSON.parse(raw) as ComputeGridState;
            this.gridListeners.forEach((fn) => fn(parsed));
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

        obj.get_auth_state?.((raw) => {
          try {
            const parsed = JSON.parse(raw) as AuthState;
            this.authListeners.forEach((fn) => fn(parsed));
          } catch {
            // ignore
          }
        });
      });
    } else if (attempt < 50) {
      setTimeout(() => this.initQtChannel(attempt + 1), 100);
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

  onHardwareSnapshot(cb: HardwareListener) {
    this.hardwareListeners.add(cb);
    return () => this.hardwareListeners.delete(cb);
  }

  private gridListeners = new Set<(grid: ComputeGridState) => void>();

  onGridState(cb: (grid: ComputeGridState) => void) {
    this.gridListeners.add(cb);
    return () => this.gridListeners.delete(cb);
  }

  getGridState(): Promise<ComputeGridState | null> {
    return new Promise((resolve) => {
      if (this.qtObj?.get_grid_state) {
        this.qtObj.get_grid_state((raw) => {
          try {
            resolve(JSON.parse(raw) as ComputeGridState);
          } catch {
            resolve(null);
          }
        });
        return;
      }
      resolve(null);
    });
  }

  updateGridAllocation(nodeId: string, pool: "active" | "standby", cores: number, ramGb: number, gpuEnabled: boolean) {
    this.qtObj?.update_grid_allocation?.(nodeId, pool, cores, ramGb, gpuEnabled);
  }

  submitGridJob(jobType: string, payload: string, requestedCores: number, useGpu: boolean, options?: Record<string, unknown>): Promise<{ ok: boolean; error?: string; job_id?: string }> {
    return new Promise((resolve) => {
      if (options && this.qtObj?.submit_grid_job_with_options) {
        this.qtObj.submit_grid_job_with_options(jobType, payload, requestedCores, useGpu, JSON.stringify(options), (raw) => {
          try {
            resolve(JSON.parse(raw));
          } catch {
            resolve({ ok: false, error: "Invalid response" });
          }
        });
        return;
      }
      if (this.qtObj?.submit_grid_job) {
        this.qtObj.submit_grid_job(jobType, payload, requestedCores, useGpu, (raw) => {
          try {
            resolve(JSON.parse(raw));
          } catch {
            resolve({ ok: false, error: "Invalid response" });
          }
        });
        return;
      }
      resolve({ ok: false, error: "Compute Grid bridge unavailable" });
    });
  }

  retryGridShard(jobId: string, shardId: string): Promise<boolean> {
    return new Promise((resolve) => {
      if (this.qtObj?.retry_grid_shard) {
        this.qtObj.retry_grid_shard(jobId, shardId, (ok) => resolve(Boolean(ok)));
        return;
      }
      resolve(false);
    });
  }

  refreshGridTelemetry() {
    this.qtObj?.refresh_grid_telemetry?.();
  }

  stopGridJob(jobId: string) {
    this.qtObj?.stop_grid_job?.(jobId);
  }

  cleanGridJobs() {
    this.qtObj?.clean_grid_jobs?.();
  }

  private updateListeners = new Set<(u: DesktopUpdateState) => void>();

  onDesktopUpdate(cb: (u: DesktopUpdateState) => void) {
    this.updateListeners.add(cb);
    if (this.qtObj?.get_desktop_update_state) {
      this.qtObj.get_desktop_update_state((raw) => {
        try {
          cb(JSON.parse(raw) as DesktopUpdateState);
        } catch {
          // ignore
        }
      });
    }
    return () => this.updateListeners.delete(cb);
  }

  checkDesktopUpdate() {
    this.qtObj?.check_desktop_update?.();
  }

  installDesktopUpdate() {
    this.qtObj?.install_desktop_update?.();
  }

  onHardwareControl(cb: HardwareCtrlListener) {
    this.hardwareCtrlListeners.add(cb);
    return () => this.hardwareCtrlListeners.delete(cb);
  }

  onAuthState(cb: AuthListener) {
    this.authListeners.add(cb);
    if (this.qtObj?.get_auth_state) {
      this.qtObj.get_auth_state((raw) => {
        try {
          cb(JSON.parse(raw) as AuthState);
        } catch {
          // ignore
        }
      });
    }
    return () => this.authListeners.delete(cb);
  }

  startGoogleLogin() {
    this.qtObj?.start_google_login?.();
  }

  signOut() {
    this.qtObj?.sign_out?.();
  }

  syncUserControls() {
    this.qtObj?.sync_user_controls?.();
  }

  createGlobalJoinCode(relayUrl = ""): Promise<{
    code: string;
    username?: string;
    channel_id: string;
    relay_url: string;
    connect_cmd?: string;
    linux_cmd: string;
    windows_cmd: string;
    cli_cmd: string;
  } | null> {
    if (!this.qtObj?.create_global_join_code) {
      const base = (relayUrl || "http://127.0.0.1:8080").replace(/\/+$/, "");
      return Promise.resolve({
        code: "KV-DEMO",
        channel_id: "SWARM-DEMO",
        relay_url: base,
        linux_cmd: `curl -sL ${base}/join/KV-DEMO | python3 -`,
        windows_cmd: `irm ${base}/ps/KV-DEMO | iex`,
        cli_cmd: `python -m vps.node_runner join KV-DEMO --relay ${base}`,
      });
    }
    return new Promise((resolve) => {
      this.qtObj?.create_global_join_code?.(relayUrl, (raw) => {
        try {
          resolve(raw ? JSON.parse(raw) : null);
        } catch {
          resolve(null);
        }
      });
    });
  }

  requestHardwareSnapshot(nodeId: string) {
    this.qtObj?.request_hardware_snapshot?.(nodeId);
  }

  sendHardwareControl(nodeId: string, command: string, params: Record<string, unknown> = {}) {
    this.qtObj?.send_hardware_control?.(nodeId, command, JSON.stringify(params));
  }

  startServer(host = "0.0.0.0", port = 8765, mode = "lan") {
    if (this.qtObj?.start_server) {
      this.qtObj.start_server(host, port, mode);
      return;
    }
    this.emitMockLog("ERROR", "Desktop bridge not connected yet. Retry in a moment.");
  }

  stopServer() {
    if (this.qtObj?.stop_server) {
      this.qtObj.stop_server();
      return;
    }
    this.emitMockLog("ERROR", "Desktop bridge not connected yet.");
  }

  private emitMockLog(level: string, message: string) {
    this.logListeners.forEach((fn) =>
      fn({
        id: `${Date.now()}`,
        ts: new Date().toLocaleTimeString([], { hour12: false }),
        level,
        message,
      })
    );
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

  disconnectNode(nodeId: string) {
    this.qtObj?.disconnect_node?.(nodeId);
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

  onScannerState(fn: ScannerListener): () => void {
    this.scannerListeners.add(fn);
    return () => this.scannerListeners.delete(fn);
  }

  triggerScannerScan() {
    this.qtObj?.trigger_scanner_scan?.();
  }

  wakeScannerDevice(nodeId: string, macAddr = "") {
    this.qtObj?.wake_scanner_device?.(nodeId, macAddr);
  }

  setKeepAwake(nodeId: string, enabled: boolean) {
    this.qtObj?.set_keep_awake?.(nodeId, enabled);
  }

  closeDeviceTab(target: string) {
    this.qtObj?.close_device_tab?.(target);
  }

  closeAiBrowser(target: string) {
    this.qtObj?.close_ai_browser?.(target);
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
