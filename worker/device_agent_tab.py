"""
KeevGO Device Agent Tab — Seamless Pure Pitch Black (#000000) Borderless UI,
Animated Real-Time Heartbeat Wave, Live Monitoring Graph, and Auto-Close on Disconnect.
"""

from collections import deque
import json
import math
import os
import platform
import sys
import time
import tkinter as tk
from tkinter import ttk
from typing import Callable, Deque, Optional

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_ROOT_DIR = os.path.abspath(os.path.join(_THIS_DIR, ".."))
if _ROOT_DIR not in sys.path:
    sys.path.insert(0, _ROOT_DIR)

try:
    from worker.os_controller import OSController
except Exception:
    OSController = None  # type: ignore


BG_BLACK = "#000000"
BG_SUBTLE = "#080808"
TEXT_PRIMARY = "#FFFFFF"
TEXT_MUTED = "#737373"
TEXT_SOFT = "#A3A3A3"
ACCENT_BLUE = "#0284C7"
ACCENT_GREEN = "#10B981"
ACCENT_CYAN = "#38BDF8"
ACCENT_AMBER = "#FACC15"
ACCENT_RED = "#EF4444"


def read_control_state(state_file: str) -> dict:
    if os.path.isfile(state_file):
        try:
            with open(state_file, "r", encoding="utf-8") as handle:
                data = json.load(handle)
                if isinstance(data, dict):
                    return data
        except Exception:
            pass
    return {"full_control": False, "updated_at": 0.0}


def write_control_state(
    state_file: str,
    full_control: bool,
    node_name: str = "",
    disconnect: bool = False,
) -> dict:
    os.makedirs(os.path.dirname(os.path.abspath(state_file)), exist_ok=True)
    payload = {
        "full_control": bool(full_control),
        "screen_mirror": bool(full_control),
        "remote_input": bool(full_control),
        "os_control": bool(full_control),
        "disconnect": bool(disconnect),
        "node_name": node_name or platform.node(),
        "updated_at": time.time(),
    }
    tmp = state_file + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2)
    os.replace(tmp, state_file)
    return payload


class DeviceAgentTabApp:
    """Seamless Borderless Pitch-Black Device Agent with Animated Heartbeat Wave."""

    def __init__(
        self,
        node_name: str = "",
        endpoint: str = "Master Gateway",
        state_file: str = "",
        on_disconnect: Optional[Callable[[], None]] = None,
    ):
        self.node_name = node_name or f"node-{platform.node()}"
        self.endpoint = endpoint
        self.state_file = state_file or os.path.join(os.getcwd(), ".shac_apps", "control_state.json")
        app_dir = os.path.dirname(os.path.abspath(self.state_file))
        self.events_log_file = os.path.join(app_dir, "agent_events.log")
        self.status_file = os.path.join(app_dir, "worker_status.json")
        self._log_offset = 0
        self.on_disconnect = on_disconnect
        self._always_on_top = True
        self._logo_photo = None
        self._os_ctrl = OSController() if OSController else None
        self.cpu_history: Deque[float] = deque([0.0] * 48, maxlen=48)
        self.ram_history: Deque[float] = deque([0.0] * 48, maxlen=48)

        # Heartbeat animation state
        self.is_connected = True
        self._ever_connected = False
        self._closing_scheduled = False
        self._wave_phase = 0.0

        self.root = tk.Tk()
        self.root.title(f"KeevGO // {self.node_name}")
        self.root.configure(bg=BG_BLACK)
        self.root.geometry("430x555")
        self.root.resizable(False, False)
        self.root.attributes("-topmost", True)
        self._apply_logo_and_dark_bar()
        self._configure_ttk_theme()
        self._build_ui()
        self._append_log(f"Agent initialized for {self.node_name} ({platform.system()})")
        self._sync_control_badge()
        self._animate_heartbeat()
        self._refresh_telemetry()

    def _find_asset(self, filename: str) -> Optional[str]:
        candidates = [
            os.path.join(_THIS_DIR, filename),
            os.path.join(_THIS_DIR, "assets", filename),
            os.path.join(_ROOT_DIR, "assets", filename),
        ]
        for path in candidates:
            if os.path.isfile(path):
                return path
        return None

    def _apply_logo_and_dark_bar(self):
        ico = self._find_asset("icon.ico")
        if ico and os.name == "nt":
            try:
                self.root.iconbitmap(ico)
            except Exception:
                pass
        if os.name == "nt":
            try:
                import ctypes

                self.root.update_idletasks()
                hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id())
                ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(ctypes.c_int(1)), 4)
                ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(ctypes.c_int(0x000000)), 4)
            except Exception:
                pass

    def _configure_ttk_theme(self):
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure("Keev.TNotebook", background=BG_BLACK, borderwidth=0, tabmargins=[0, 0, 0, 0])
        style.configure(
            "Keev.TNotebook.Tab",
            background=BG_BLACK,
            foreground=TEXT_MUTED,
            padding=[14, 7],
            borderwidth=0,
            font=("Segoe UI", 9, "bold"),
        )
        style.map(
            "Keev.TNotebook.Tab",
            background=[("selected", BG_SUBTLE), ("active", "#121212")],
            foreground=[("selected", TEXT_PRIMARY), ("active", TEXT_PRIMARY)],
        )

    def _load_header_logo(self):
        png = self._find_asset("icon.png")
        if not png:
            return None
        try:
            from PIL import Image, ImageTk  # type: ignore

            img = Image.open(png).resize((22, 22), Image.Resampling.LANCZOS)
            return ImageTk.PhotoImage(img)
        except Exception:
            try:
                raw = tk.PhotoImage(file=png)
                factor = max(1, raw.width() // 22)
                return raw.subsample(factor, factor)
            except Exception:
                return None

    def _build_ui(self):
        outer = tk.Frame(self.root, bg=BG_BLACK, padx=16, pady=12, bd=0, highlightthickness=0)
        outer.pack(fill="both", expand=True)

        # Header Rail (Seamless Pure Black + KeevGO Logo)
        hdr = tk.Frame(outer, bg=BG_BLACK, bd=0, highlightthickness=0)
        hdr.pack(fill="x", pady=(0, 6))

        self._logo_photo = self._load_header_logo()
        if self._logo_photo is not None:
            tk.Label(hdr, image=self._logo_photo, bg=BG_BLACK, bd=0).pack(side="left", padx=(0, 8))

        tk.Label(
            hdr, text="KeevGO", bg=BG_BLACK, fg=TEXT_PRIMARY,
            font=("Segoe UI", 13, "bold"), bd=0,
        ).pack(side="left")
        tk.Label(
            hdr, text="DEVICE AGENT", bg=BG_BLACK, fg=ACCENT_CYAN,
            font=("Segoe UI", 8, "bold"), padx=6, bd=0,
        ).pack(side="left", pady=(2, 0))

        self.lbl_conn = tk.Label(
            hdr, text="● SYNCED", bg=BG_BLACK, fg=ACCENT_GREEN,
            font=("Segoe UI", 8, "bold"), padx=6, pady=2, bd=0,
        )
        self.lbl_conn.pack(side="right")

        self._is_dark = True
        self.btn_theme = tk.Button(
            hdr, text="White", command=self.toggle_theme,
            bg="#18181B", fg="#E4E4E7", activebackground="#27272A", activeforeground="#FFFFFF",
            relief="flat", bd=0, highlightthickness=0, font=("Segoe UI", 8, "bold"),
            padx=8, pady=2, cursor="hand2",
        )
        self.btn_theme.pack(side="right", padx=(0, 6))

        # Animated Real-Time Heartbeat Wave (Merged directly into #000000)
        self.wave_canvas = tk.Canvas(
            outer, width=396, height=34, bg=BG_BLACK, bd=0, highlightthickness=0
        )
        self.wave_canvas.pack(fill="x", pady=(0, 8))

        # Sub-Tabs inside Device Agent Tab (Zero Borders)
        self.notebook = ttk.Notebook(outer, style="Keev.TNotebook")
        self.notebook.pack(fill="both", expand=True, pady=(0, 10))

        self.tab_control = tk.Frame(self.notebook, bg=BG_BLACK, padx=2, pady=8, bd=0, highlightthickness=0)
        self.tab_monitor = tk.Frame(self.notebook, bg=BG_BLACK, padx=2, pady=8, bd=0, highlightthickness=0)
        self.tab_logs = tk.Frame(self.notebook, bg=BG_BLACK, padx=2, pady=8, bd=0, highlightthickness=0)

        self.notebook.add(self.tab_control, text="Control")
        self.notebook.add(self.tab_monitor, text="Monitor & Graph")
        self.notebook.add(self.tab_logs, text="Logs")

        self._build_control_tab()
        self._build_monitor_tab()
        self._build_logs_tab()

        # Bottom Action Rail
        ftr = tk.Frame(outer, bg=BG_BLACK, bd=0, highlightthickness=0)
        ftr.pack(fill="x")
        self.btn_pin = tk.Button(
            ftr, text="Pinned: ON", bg=BG_SUBTLE, fg=TEXT_SOFT, relief="flat", bd=0,
            padx=10, pady=5, font=("Segoe UI", 8, "bold"), cursor="hand2", command=self._toggle_pin,
        )
        self.btn_pin.pack(side="left")

        self.btn_min = tk.Button(
            ftr, text="Minimize", bg=BG_SUBTLE, fg=TEXT_SOFT, relief="flat", bd=0,
            padx=10, pady=5, font=("Segoe UI", 8, "bold"), cursor="hand2", command=self.minimize,
        )
        self.btn_min.pack(side="left", padx=(8, 0))

        tk.Button(
            ftr, text="Disconnect", bg="#2A0808", fg="#FCA5A5", relief="flat", bd=0,
            padx=12, pady=5, font=("Segoe UI", 8, "bold"), cursor="hand2", command=self._disconnect,
        ).pack(side="right")

    def _build_control_tab(self):
        # Seamless Node Identity Section (No Box/Border)
        id_sec = tk.Frame(self.tab_control, bg=BG_BLACK, pady=6, bd=0, highlightthickness=0)
        id_sec.pack(fill="x", pady=(0, 12))
        tk.Label(
            id_sec, text=f"{self.node_name}  •  {platform.system()} {platform.release()}",
            bg=BG_BLACK, fg=TEXT_PRIMARY, font=("Segoe UI", 10, "bold"), anchor="w",
        ).pack(fill="x")
        tk.Label(
            id_sec, text=f"Gateway: {self.endpoint}",
            bg=BG_BLACK, fg=TEXT_MUTED, font=("Segoe UI", 8), anchor="w",
        ).pack(fill="x", pady=(2, 0))

        # Seamless Master Trust & Full OS Control Section
        ctrl_sec = tk.Frame(self.tab_control, bg=BG_BLACK, pady=6, bd=0, highlightthickness=0)
        ctrl_sec.pack(fill="x", pady=(0, 14))

        row_top = tk.Frame(ctrl_sec, bg=BG_BLACK, bd=0, highlightthickness=0)
        row_top.pack(fill="x")
        tk.Label(
            row_top, text="MASTER OS & SWARM CONTROL", bg=BG_BLACK, fg=TEXT_MUTED,
            font=("Segoe UI", 8, "bold"),
        ).pack(side="left")
        self.lbl_ctrl_state = tk.Label(
            row_top, text="PROMPT MODE", bg=BG_BLACK, fg=ACCENT_AMBER,
            font=("Segoe UI", 8, "bold"), padx=4, pady=1,
        )
        self.lbl_ctrl_state.pack(side="right")

        tk.Label(
            ctrl_sec,
            text="Grant once for Full HD Screen Mirror, Mouse/Keyboard, OS Control & Parallel Tasks.",
            bg=BG_BLACK, fg=TEXT_SOFT, font=("Segoe UI", 8), anchor="w", wraplength=370, justify="left",
        ).pack(fill="x", pady=(6, 10))

        self.btn_grant = tk.Button(
            ctrl_sec, text="Grant Full OS & Swarm Control",
            bg=ACCENT_BLUE, fg="#FFFFFF", activebackground="#0369A1", activeforeground="#FFFFFF",
            relief="flat", bd=0, pady=9, cursor="hand2", font=("Segoe UI", 9, "bold"),
            command=self._toggle_full_control,
        )
        self.btn_grant.pack(fill="x")

        # Seamless Worker Pools Section
        pool_sec = tk.Frame(self.tab_control, bg=BG_BLACK, pady=6, bd=0, highlightthickness=0)
        pool_sec.pack(fill="x")
        tk.Label(
            pool_sec, text="ISOLATED WORKER THREAD POOLS", bg=BG_BLACK, fg=TEXT_MUTED,
            font=("Segoe UI", 8, "bold"), anchor="w",
        ).pack(fill="x", pady=(0, 4))
        cpu_n = max(2, min(32, (os.cpu_count() or 2) * 2))
        tk.Label(
            pool_sec, text=f"CPU ({cpu_n})   •   GPU (1)   •   IO (8)   •   MEDIA (4)",
            bg=BG_BLACK, fg=ACCENT_CYAN, font=("Consolas", 9, "bold"), anchor="w",
        ).pack(fill="x")
        tk.Label(
            pool_sec, text="Sandbox: .shac_workspaces/<task_id>/ (Isolated TMP/HOME)",
            bg=BG_BLACK, fg=TEXT_MUTED, font=("Consolas", 8), anchor="w",
        ).pack(fill="x", pady=(3, 0))

    def _build_monitor_tab(self):
        self.lbl_cpu = tk.Label(
            self.tab_monitor, text="CPU: --%   |   RAM: --%   |   DISK FREE: -- GB",
            bg=BG_BLACK, fg=TEXT_PRIMARY, font=("Consolas", 9, "bold"), anchor="w",
        )
        self.lbl_cpu.pack(fill="x", pady=(0, 8))

        legend = tk.Frame(self.tab_monitor, bg=BG_BLACK, bd=0, highlightthickness=0)
        legend.pack(fill="x", pady=(0, 4))
        tk.Label(legend, text="LIVE TELEMETRY GRAPH", bg=BG_BLACK, fg=TEXT_MUTED, font=("Segoe UI", 8, "bold")).pack(side="left")
        tk.Label(legend, text="● RAM%", bg=BG_BLACK, fg=ACCENT_GREEN, font=("Segoe UI", 8, "bold")).pack(side="right", padx=(8, 0))
        tk.Label(legend, text="● CPU%", bg=BG_BLACK, fg=ACCENT_CYAN, font=("Segoe UI", 8, "bold")).pack(side="right")

        self.graph_canvas = tk.Canvas(self.tab_monitor, width=386, height=130, bg=BG_BLACK, highlightthickness=0, bd=0)
        self.graph_canvas.pack(fill="x", pady=(0, 10))

        proc_hdr = tk.Frame(self.tab_monitor, bg=BG_BLACK, bd=0, highlightthickness=0)
        proc_hdr.pack(fill="x", pady=(0, 4))
        tk.Label(proc_hdr, text="TOP PROCESSES", bg=BG_BLACK, fg=TEXT_MUTED, font=("Segoe UI", 8, "bold")).pack(side="left")
        tk.Button(
            proc_hdr, text="Refresh", bg=BG_SUBTLE, fg=TEXT_SOFT, relief="flat", bd=0,
            padx=8, pady=1, font=("Segoe UI", 8), cursor="hand2", command=self._refresh_processes,
        ).pack(side="right")

        self.lbl_procs = tk.Label(
            self.tab_monitor, text="Loading processes...", bg=BG_BLACK, fg=TEXT_SOFT,
            font=("Consolas", 8), anchor="nw", justify="left", padx=2, pady=4, bd=0,
        )
        self.lbl_procs.pack(fill="both", expand=True)

    def _build_logs_tab(self):
        bar = tk.Frame(self.tab_logs, bg=BG_BLACK, bd=0, highlightthickness=0)
        bar.pack(fill="x", pady=(0, 6))
        tk.Label(bar, text="DEVICE AGENT AUDIT LOG", bg=BG_BLACK, fg=TEXT_MUTED, font=("Segoe UI", 8, "bold")).pack(side="left")
        tk.Button(
            bar, text="Clear", bg=BG_SUBTLE, fg=TEXT_SOFT, relief="flat", bd=0,
            padx=8, pady=2, font=("Segoe UI", 8), cursor="hand2", command=self._clear_logs,
        ).pack(side="right")

        self.txt_logs = tk.Text(
            self.tab_logs, bg=BG_BLACK, fg=TEXT_SOFT, insertbackground=TEXT_PRIMARY,
            font=("Consolas", 8), relief="flat", bd=0, highlightthickness=0, state="disabled", wrap="word",
        )
        self.txt_logs.pack(fill="both", expand=True)

    def _append_log(self, message: str):
        ts = time.strftime("%H:%M:%S")
        line = f"[{ts}] {message}\n"
        self.txt_logs.configure(state="normal")
        self.txt_logs.insert("end", line)
        self.txt_logs.see("end")
        self.txt_logs.configure(state="disabled")

    def _clear_logs(self):
        self.txt_logs.configure(state="normal")
        self.txt_logs.delete("1.0", "end")
        self.txt_logs.configure(state="disabled")

    def toggle_theme(self):
        self._is_dark = not getattr(self, "_is_dark", True)
        bg = "#09090B" if self._is_dark else "#FFFFFF"
        sub = "#111113" if self._is_dark else "#F4F4F5"
        fg = "#F4F4F5" if self._is_dark else "#18181B"
        muted = "#71717A" if self._is_dark else "#52525B"
        if hasattr(self, "btn_theme"):
            self.btn_theme.config(
                text="White" if self._is_dark else "Black",
                bg=sub, fg=fg,
            )
        style = ttk.Style(self.root)
        style.configure("Keev.TNotebook", background=bg)
        style.configure("Keev.TNotebook.Tab", background=bg, foreground=muted)
        style.map("Keev.TNotebook.Tab", background=[("selected", sub)], foreground=[("selected", fg)])

        def _recolor(widget):
            cls = widget.winfo_class()
            try:
                if cls in ("Tk", "Frame", "Labelframe", "Canvas"):
                    widget.config(bg=bg)
                elif cls == "Label":
                    cur_fg = str(widget.cget("fg"))
                    new_fg = fg if cur_fg in ("#FFFFFF", "#F4F4F5", "#18181B", "#A3A3A3") else cur_fg
                    widget.config(bg=bg, fg=new_fg)
                elif cls == "Text":
                    widget.config(bg=sub, fg=fg, insertbackground=fg)
            except Exception:
                pass
            for child in widget.winfo_children():
                _recolor(child)

        _recolor(self.root)
        if os.name == "nt":
            try:
                import ctypes
                hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id())
                ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, 20, ctypes.byref(ctypes.c_int(1 if self._is_dark else 0)), 4
                )
            except Exception:
                pass

    def minimize(self):
        self.root.iconify()

    def _toggle_pin(self):
        self._always_on_top = not self._always_on_top
        self.root.attributes("-topmost", self._always_on_top)
        self.btn_pin.config(text=f"Pinned: {'ON' if self._always_on_top else 'OFF'}")

    def _toggle_full_control(self):
        cur = read_control_state(self.state_file).get("full_control", False)
        new_val = not cur
        write_control_state(self.state_file, new_val, self.node_name)
        self._sync_control_badge()
        self._append_log("Full OS & Swarm Control GRANTED (zero prompts)." if new_val else "Full OS Control REVOKED.")

    def _sync_control_badge(self):
        granted = read_control_state(self.state_file).get("full_control", False)
        if granted:
            self.lbl_ctrl_state.config(text="● FULL CONTROL ACTIVE", bg=BG_BLACK, fg=ACCENT_GREEN)
            self.btn_grant.config(text="Revoke Full OS Control", bg="#7F1D1D", activebackground="#991B1B")
        else:
            self.lbl_ctrl_state.config(text="● PROMPT MODE", bg=BG_BLACK, fg=ACCENT_AMBER)
            self.btn_grant.config(text="Grant Full OS & Swarm Control", bg=ACCENT_BLUE, activebackground="#0369A1")

    def _draw_heartbeat_frame(self):
        c = self.wave_canvas
        c.delete("all")
        w = max(200, int(c.winfo_width() or 396))
        h = max(24, int(c.winfo_height() or 34))
        mid = h / 2.0

        if not self.is_connected:
            c.create_line(0, mid, w, mid, fill=ACCENT_RED, width=2)
            return

        pts = []
        step = 4
        for x in range(0, w + step, step):
            # Up-down animated pulse wave modulated by traveling envelope
            norm = x / float(w)
            pulse = math.sin((norm * 14.0) - self._wave_phase)
            beat = 0.5 + 0.5 * math.sin((norm * 4.5) - self._wave_phase * 0.7)
            y = mid - pulse * beat * (mid - 4.0)
            pts.extend((x, y))
        if len(pts) >= 4:
            c.create_line(*pts, fill=ACCENT_GREEN, width=2, smooth=True)

    def _animate_heartbeat(self):
        self._draw_heartbeat_frame()
        if self.is_connected:
            self._wave_phase += 0.28
            self.root.after(50, self._animate_heartbeat)

    def _draw_graph(self):
        c = self.graph_canvas
        c.delete("all")
        w = max(200, int(c.winfo_width() or 386))
        h = max(80, int(c.winfo_height() or 130))

        for pct in (25, 50, 75):
            y = h - (pct / 100.0) * (h - 10) - 5
            c.create_line(0, y, w, y, fill="#141414", dash=(2, 4))

        def _plot(series, color):
            pts = []
            n = len(series)
            for idx, val in enumerate(series):
                x = (idx / max(1, n - 1)) * (w - 8) + 4
                y = h - (max(0.0, min(100.0, val)) / 100.0) * (h - 12) - 6
                pts.extend((x, y))
            if len(pts) >= 4:
                c.create_line(*pts, fill=color, width=2, smooth=True)

        _plot(self.cpu_history, ACCENT_CYAN)
        _plot(self.ram_history, ACCENT_GREEN)

    def _refresh_processes(self):
        if not self._os_ctrl:
            return
        procs = self._os_ctrl.list_processes(limit=5)
        if not procs:
            self.lbl_procs.config(text="No process data available.")
            return
        lines = [f"{p['pid']:>6}  {p['name'][:22]:<22}  {p['mem_mb']:>6.1f} MB" for p in procs]
        self.lbl_procs.config(text="\n".join(lines))

    def _poll_events_log(self):
        if os.path.isfile(self.events_log_file):
            try:
                with open(self.events_log_file, "r", encoding="utf-8", errors="replace") as handle:
                    handle.seek(self._log_offset)
                    chunk = handle.read()
                    self._log_offset = handle.tell()
                if chunk:
                    self.txt_logs.configure(state="normal")
                    self.txt_logs.insert("end", chunk)
                    self.txt_logs.see("end")
                    self.txt_logs.configure(state="disabled")
            except Exception:
                pass

    def _poll_worker_status(self):
        if os.path.isfile(self.status_file):
            try:
                with open(self.status_file, "r", encoding="utf-8") as handle:
                    st = json.load(handle)
                conn = bool(st.get("connected", False))
                act = str(st.get("last_action", "")).strip()
                stage = str(st.get("current_stage", "")).strip()
                stage_st = str(st.get("stage_status", "")).strip()
                if conn:
                    self._ever_connected = True
                    self.is_connected = True
                    if stage:
                        txt = f"● SYNCED | {stage}:{stage_st or 'active'}"
                    elif act and act != "connected":
                        txt = f"● SYNCED ({act})"
                    else:
                        txt = "● SYNCED"
                    self.lbl_conn.config(text=txt[:34], bg=BG_BLACK, fg=ACCENT_GREEN)
                else:
                    self.is_connected = False
                    self.lbl_conn.config(text="● DISCONNECTED", bg=BG_BLACK, fg=ACCENT_RED)
                    self._draw_heartbeat_frame()
                    if not self._closing_scheduled:
                        self._closing_scheduled = True
                        self._append_log("Connection lost — closing Device Agent Tab.")
                        self.root.after(900, self.root.destroy)
            except Exception:
                pass

    def _refresh_telemetry(self):
        tel = self._os_ctrl.get_telemetry() if self._os_ctrl else {}
        cpu_v = float(tel.get("cpu_percent", 0.0))
        ram_v = float(tel.get("ram_percent", 0.0))
        disk_v = float(tel.get("disk_free_gb", 0.0))

        self.cpu_history.append(cpu_v)
        self.ram_history.append(ram_v)
        self.lbl_cpu.config(text=f"CPU: {cpu_v:.0f}%   |   RAM: {ram_v:.0f}%   |   DISK FREE: {disk_v:.1f} GB")
        self._draw_graph()
        self._refresh_processes()
        self._sync_control_badge()
        self._poll_worker_status()
        self._poll_events_log()
        if not self._closing_scheduled:
            self.root.after(400, self._refresh_telemetry)

    def _disconnect(self):
        self.is_connected = False
        self._draw_heartbeat_frame()
        write_control_state(self.state_file, False, self.node_name, disconnect=True)
        self._append_log("Disconnected by user.")
        if self.on_disconnect:
            self.on_disconnect()
        self.root.destroy()

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    ep = sys.argv[1] if len(sys.argv) > 1 else "Master Gateway"
    sf = sys.argv[2] if len(sys.argv) > 2 else ""
    DeviceAgentTabApp(endpoint=ep, state_file=sf).run()
