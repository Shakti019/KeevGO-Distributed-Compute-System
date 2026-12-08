export type ThemeMode = "light" | "dark";

export type WorkspaceTab = "fleet" | "grid" | "studio" | "screen" | "models";

export interface ScannerDevice {
  node_id: string;
  name: string;
  os: string;
  mac_addr: string;
  stage: "online" | "locked" | "pending" | "sleeping" | "offline";
  dot: "green" | "orange" | "red";
  connected: boolean;
  approved: boolean;
  screen_locked: boolean;
  keep_awake: boolean;
  cpu_pct: number;
  ram_pct: number;
  latency_ms: number;
  last_seen: number;
}

export interface ScannerState {
  channel_id: string;
  counts: { total: number; online: number; locked: number; pending: number; offline: number };
  devices: ScannerDevice[];
  ts: number;
}

export interface GridNodeAllocation {
  node_id: string;
  name: string;
  addr: string;
  os: string;
  pool: "active" | "standby";
  total_cores: number;
  allocated_cores: number;
  locked_cores: number;
  total_ram_gb: number;
  allocated_ram_gb: number;
  locked_ram_gb: number;
  ram_used_gb?: number;
  gpu_count: number;
  gpu_name: string;
  gpu_vram_mb: number;
  gpu_enabled: boolean;
  gpu_locked: boolean;
  cpu_used_pct: number;
  ram_used_pct: number;
  locked_by_job: string;
}

export interface GridShardInfo {
  shard_id: string;
  node_id: string;
  node_name: string;
  cores: number;
  ram_gb: number;
  gpu: boolean;
  status: "running" | "done" | "failed" | "stopped";
  task_id: string;
  output: string;
  elapsed_ms: number;
  target_samples?: number;
  metrics?: {
    samples?: number;
    samples_per_sec?: number;
    elapsed_ms?: number;
    cores_used?: number;
    ops?: number;
    estimate?: number;
  };
}

export interface GridTelemetryPoint {
  ts: number;
  cpu_pct: number;
  ram_pct: number;
  ram_used_gb: number;
  locked_cores: number;
  throughput_sps: number;
}

export interface GridJobInfo {
  job_id: string;
  job_type: string;
  status: "running" | "completed" | "stopped";
  started_at: number;
  finished_at: number | null;
  total_cores: number;
  total_ram_gb: number;
  options?: {
    preset?: string;
    samples?: number;
    seed?: number;
    timeout?: number;
    use_gpu?: boolean;
  };
  aggregated?: {
    kind: string;
    preset?: string;
    estimate?: number;
    std_error?: number;
    error_pct?: number | null;
    total_samples?: number;
    total_hits?: number;
    throughput_sps?: number;
    total_ops?: number;
    cores_used?: number;
    wall_ms?: number;
    ops_per_sec?: number;
    shards_done: number;
    shards_total: number;
  } | null;
  convergence?: Array<{
    step: number;
    samples: number;
    estimate: number;
    std_error: number;
  }>;
  shards: GridShardInfo[];
}

export interface ComputeGridState {
  summary: {
    active_nodes: number;
    standby_nodes: number;
    total_cores: number;
    allocated_cores: number;
    locked_cores: number;
    free_cores: number;
    avg_cpu_pct?: number;
    total_ram_gb: number;
    allocated_ram_gb: number;
    locked_ram_gb: number;
    used_ram_gb?: number;
    avg_ram_pct?: number;
    free_ram_gb: number;
    total_vram_gb: number;
  };
  nodes: GridNodeAllocation[];
  jobs: GridJobInfo[];
  telemetry_history?: GridTelemetryPoint[];
}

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

export interface HardwareGpuInfo {
  index: number;
  name: string;
  vram_used_mb: number;
  vram_total_mb: number;
  util_percent: number;
  mem_util_percent: number;
  temp_c: number;
  power_w: number;
  power_limit_w: number;
  fan_percent: number;
  clock_mhz?: number;
  mem_clock_mhz?: number;
  pstate?: string;
  pcie_gen?: number;
  pcie_width?: number;
  power_min_w?: number;
  power_max_w?: number;
  vendor: string;
}

export interface HardwareDiskInfo {
  device: string;
  mountpoint: string;
  fstype: string;
  total_gb: number;
  used_gb: number;
  free_gb: number;
  percent: number;
}

export interface HardwareNicInfo {
  name: string;
  is_up: boolean;
  speed_mbps: number;
  ipv4: string;
  mac: string;
  bytes_sent_mb: number;
  bytes_recv_mb: number;
}

export interface HardwareProcessInfo {
  pid: number;
  name: string;
  cpu_percent: number;
  memory_mb: number;
  status: string;
}

export interface HardwareSnapshot {
  node_id?: string;
  error?: string;
  ts: number;
  system: {
    hostname: string;
    os: string;
    release: string;
    arch: string;
    processor: string;
    uptime_sec: number;
    is_admin: boolean;
  };
  cpu: {
    physical_cores: number;
    logical_cores: number;
    total_percent: number;
    per_core: number[];
    per_core_mhz?: number[];
    freq_mhz: number;
    max_freq_mhz: number;
    package_power_w?: number | null;
    boost_mode?: string;
    max_throttle_pct?: number;
    load_avg: number[];
    power_plan: string;
  };
  memory: {
    total_gb: number;
    used_gb: number;
    available_gb: number;
    cached_gb: number;
    percent: number;
    swap_total_gb: number;
    swap_used_gb: number;
    swap_percent: number;
  };
  gpus: HardwareGpuInfo[];
  disks: HardwareDiskInfo[];
  sensors: {
    temps: { label: string; current_c: number }[];
    fans: { label: string; rpm: number }[];
    battery: {
      present: boolean;
      percent: number | null;
      plugged: boolean | null;
      secs_left: number | null;
    };
  };
  network: HardwareNicInfo[];
  display: { supported: boolean; brightness_percent: number | null };
  usb_devices: { name: string; category: string; status: string }[];
  top_processes: HardwareProcessInfo[];
  compute_policy?: {
    execution_state: "accepting" | "paused" | "draining";
    performance_mode: "eco" | "balanced" | "performance";
    max_cpu_percent: number;
    max_ram_mb: number;
    max_concurrent_tasks: number;
    thermal_ceiling_c: number;
    cpu_affinity_cores: number[];
    gpu_device_ids?: number[];
  };
  execution_status?: {
    allowed: boolean;
    reason: string;
  };
  capabilities: {
    can_brightness: boolean;
    can_power_plan: boolean;
    can_gpu_limit: boolean;
    can_fan_control?: boolean;
    has_battery?: boolean;
    has_per_core_mhz?: boolean;
    has_temp_sensors?: boolean;
    has_compute_guard?: boolean;
    is_admin: boolean;
  };
}

export interface HardwareControlResult {
  node_id?: string;
  ok: boolean;
  message?: string;
  error?: string;
}

export interface UserControlPolicy {
  status: "active" | "suspended" | "banned";
  ban_reason: string;
  plan_tier: string;
  max_devices: number;
  daily_task_limit: number;
  daily_agent_runs_limit: number;
  tasks_today: number;
  agent_runs_today: number;
  allow_gateway: boolean;
  allow_add_device: boolean;
  allow_screen_mirror: boolean;
  allow_remote_input: boolean;
  allow_hardware_inspector: boolean;
  allow_hardware_control: boolean;
  allow_agent_studio: boolean;
  allow_terminal: boolean;
  allow_ai_browser: boolean;
  allow_model_download: boolean;
}

export interface AuthState {
  authenticated: boolean;
  user: {
    user_id: string;
    email: string;
    full_name: string;
    avatar_url: string;
  } | null;
  controls: UserControlPolicy;
  ttl_days_remaining: number;
  restricted: boolean;
  restriction_reason: string;
  auth_error?: string;
}

