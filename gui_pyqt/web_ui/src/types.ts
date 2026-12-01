export type ThemeMode = "light" | "dark";

export type WorkspaceTab = "fleet" | "studio" | "screen" | "models";

export interface NodeCapabilities {
  os?: string;
  cpu_cores?: number;
  gpu_count?: number;
  gpu_names?: string[];
  ram_gb?: number;
  tools?: string[];
  tags?: string[];
  telemetry?: {
    cpu_percent?: number;
    ram_percent?: number;
    disk_free_gb?: number;
  };
}

export interface ActiveNode {
  id: string;
  name: string;
  addr: string;
  status: string;
  capabilities?: NodeCapabilities;
}

export interface PendingNode {
  id: string;
  name: string;
  addr: string;
  status: string;
}

export interface SwarmState {
  server_running: boolean;
  host: string;
  port: number;
  channel_id: string;
  active_nodes: ActiveNode[];
  pending_nodes: PendingNode[];
  admin_authenticated: boolean;
  theme?: ThemeMode;
}

export interface LogEntry {
  id: string;
  ts: string;
  level: "INFO" | "SUCCESS" | "WARNING" | "ERROR" | "CHAT" | string;
  message: string;
}

export interface TaskResponse {
  task_id: string;
  step_id?: string;
  node_id: string;
  node_name?: string;
  status: string;
  stdout: string;
  stderr: string;
  result: string;
  action: string;
}

export interface ModelEntry {
  id: string;
  name: string;
  tagline: string;
  parameters: string;
  size_formatted: string;
  category: string;
  quantization: string;
  downloaded: boolean;
}

export interface SkillEntry {
  id: string;
  name: string;
  description: string;
  category: string;
  action: string;
}

export interface ToolCallRecord {
  id: string;
  nodeId: string;
  nodeName: string;
  action: string;
  detail: string;
  status: "running" | "success" | "error" | "repairing";
  durationMs?: number;
  stdout?: string;
  stderr?: string;
}

export interface TurnRecord {
  turn: number;
  title: string;
  thought: string;
  status: "running" | "done" | "error";
  tools: ToolCallRecord[];
}

