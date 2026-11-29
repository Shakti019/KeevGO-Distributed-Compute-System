"""
KeevGO Device Agent Tab — Pure Pitch Black (#000000) Floating Control,
Live Monitoring Graph, and Dedicated Logs Sub-Tabs.
"""

from collections import deque
import json
import os
import platform
import sys
import time
import tkinter as tk
from tkinter import ttk
from typing import Callable, Deque, Optional

# Ensure parent package import works when launched standalone from .shac_apps/device_agent/
_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_ROOT_DIR = os.path.abspath(os.path.join(_THIS_DIR, ".."))
if _ROOT_DIR not in sys.path:
    sys.path.insert(0, _ROOT_DIR)

try:
    from worker.os_controller import OSController
except Exception:
    OSController = None  # type: ignore


BG_BLACK = "#000000"
BG_CARD = "#0D0D0D"
BG_WELL = "#050505"
BORDER_SUBTLE = "#1F1F1F"
TEXT_PRIMARY = "#FFFFFF"
TEXT_MUTED = "#737373"
TEXT_SOFT = "#A3A3A3"
ACCENT_BLUE = "#0284C7"
ACCENT_GREEN = "#10B981"
ACCENT_CYAN = "#38BDF8"
ACCENT_AMBER = "#FACC15"
ACCENT_RED = "#DC2626"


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


def write_control_state(state_file: str, full_control: bool, node_name: str = "") -> dict:
    os.makedirs(os.path.dirname(os.path.abspath(state_file)), exist_ok=True)
    payload = {
        "full_control": bool(full_control),
        "screen_mirror": bool(full_control),
        "remote_input": bool(full_control),
        "os_control": bool(full_control),
        "node_name": node_name or platform.node(),
        "updated_at": time.time(),
    }
    tmp = state_file + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2)
    os.replace(tmp, state_file)
    return payload


class DeviceAgentTabApp:
    """Pure Black Enterprise Device Agent with Control, Monitor+Graph, and Logs sub-tabs."""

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
        self.events_log_file = os.path.join(os.path.dirname(os.path.abspath(self.state_file)), "agent_events.log")
        self._log_offset = 0
        self.on_disconnect = on_disconnect
        self._always_on_top = True
        self._logo_photo = None
        self._os_ctrl = OSController() if OSController else None
        self.cpu_history: Deque[float] = deque([0.0] * 48, maxlen=48)
        self.ram_history: Deque[float] = deque([0.0] * 48, maxlen=48)

        self.root = tk.Tk()
        self.root.title(f"KeevGO // {self.node_name}")
        self.root.configure(bg=BG_BLACK)
        self.root.geometry("430x530")
        self.root.resizable(False, False)
        self.root.attributes("-topmost", True)
        self._apply_logo_and_dark_bar()
        self._configure_ttk_theme()
        self._build_ui()
        self._append_log(f"Agent initialized for {self.node_name} ({platform.system()})")
        self._sync_control_badge()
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
            background=BG_CARD,
            foreground=TEXT_MUTED,
            padding=[14, 7],
            borderwidth=0,
            font=("Segoe UI", 9, "bold"),
        )
        style.map(
            "Keev.TNotebook.Tab",
            background=[("selected", "#141414"), ("active", "#181818")],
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
        outer = tk.Frame(self.root, bg=BG_BLACK, padx=14, pady=12)
        outer.pack(fill="both", expand=True)

        # Header Rail (Pure Black + KeevGO Logo)
        hdr = tk.Frame(outer, bg=BG_BLACK)
        hdr.pack(fill="x", pady=(0, 10))

        self._logo_photo = self._load_header_logo()
        if self._logo_photo is not None:
            tk.Label(hdr, image=self._logo_photo, bg=BG_BLACK).pack(side="left", padx=(0, 8))

        tk.Label(
            hdr, text="KeevGO", bg=BG_BLACK, fg=TEXT_PRIMARY,
            font=("Segoe UI", 13, "bold"),
        ).pack(side="left")
        tk.Label(
            hdr, text="DEVICE AGENT", bg=BG_BLACK, fg=ACCENT_CYAN,
            font=("Segoe UI", 8, "bold"), padx=6,
        ).pack(side="left", pady=(2, 0))

        self.lbl_conn = tk.Label(
            hdr, text="● SYNCED", bg="#052E16", fg=ACCENT_GREEN,
            font=("Segoe UI", 8, "bold"), padx=8, pady=2,
        )
        self.lbl_conn.pack(side="right")

        # Sub-Tabs inside Device Agent Tab
        self.notebook = ttk.Notebook(outer, style="Keev.TNotebook")
        self.notebook.pack(fill="both", expand=True, pady=(0, 10))

        self.tab_control = tk.Frame(self.notebook, bg=BG_BLACK, padx=2, pady=8)
        self.tab_monitor = tk.Frame(self.notebook, bg=BG_BLACK, padx=2, pady=8)
        self.tab_logs = tk.Frame(self.notebook, bg=BG_BLACK, padx=2, pady=8)

        self.notebook.add(self.tab_control, text="Control")
        self.notebook.add(self.tab_monitor, text="Monitor & Graph")
        self.notebook.add(self.tab_logs, text="Logs")

        self._build_control_tab()
        self._build_monitor_tab()
        self._build_logs_tab()

        # Bottom Action Rail
        ftr = tk.Frame(outer, bg=BG_BLACK)
        ftr.pack(fill="x")
        self.btn_pin = tk.Button(
            ftr, text="Pinned: ON", bg=BG_CARD, fg=TEXT_SOFT, relief="flat", bd=0,
            padx=10, pady=5, font=("Segoe UI", 8, "bold"), cursor="hand2", command=self._toggle_pin,
        )
        self.btn_pin.pack(side="left")

        self.btn_min = tk.Button(
            ftr, text="Minimize", bg=BG_CARD, fg=TEXT_SOFT, relief="flat", bd=0,
            padx=10, pady=5, font=("Segoe UI", 8, "bold"), cursor="hand2", command=self.minimize,
        )
        self.btn_min.pack(side="left", padx=(8, 0))

        tk.Button(
            ftr, text="Disconnect", bg="#450A0A", fg="#FCA5A5", relief="flat", bd=0,
            padx=12, pady=5, font=("Segoe UI", 8, "bold"), cursor="hand2", command=self._disconnect,
        ).pack(side="right")

    def _build_control_tab(self):
        # Node Identity Card
        id_card = tk.Frame(self.tab_control, bg=BG_CARD, highlightbackground=BORDER_SUBTLE, highlightthickness=1, padx=12, pady=10)
        id_card.pack(fill="x", pady=(0, 10))
        tk.Label(
            id_card, text=f"{self.node_name}  •  {platform.system()} {platform.release()}",
            bg=BG_CARD, fg=TEXT_PRIMARY, font=("Segoe UI", 10, "bold"), anchor="w",
        ).pack(fill="x")
        tk.Label(
            id_card, text=f"Gateway: {self.endpoint}",
            bg=BG_CARD, fg=TEXT_MUTED, font=("Segoe UI", 8), anchor="w",
        ).pack(fill="x", pady=(2, 0))

        # Master Trust & Full OS Control Card
        ctrl_card = tk.Frame(self.tab_control, bg=BG_CARD, highlightbackground=BORDER_SUBTLE, highlightthickness=1, padx=12, pady=12)
        ctrl_card.pack(fill="x", pady=(0, 10))

        row_top = tk.Frame(ctrl_card, bg=BG_CARD)
        row_top.pack(fill="x")
        tk.Label(
            row_top, text="MASTER OS & SWARM CONTROL", bg=BG_CARD, fg=TEXT_MUTED,
            font=("Segoe UI", 8, "bold"),
        ).pack(side="left")
        self.lbl_ctrl_state = tk.Label(
            row_top, text="PROMPT MODE", bg="#422006", fg=ACCENT_AMBER,
            font=("Segoe UI", 8, "bold"), padx=7, pady=1,
        )
        self.lbl_ctrl_state.pack(side="right")

        tk.Label(
            ctrl_card,
            text="Grant once for Full HD Screen Mirror, Mouse/Keyboard, OS Control & Parallel Tasks.",
            bg=BG_CARD, fg=TEXT_SOFT, font=("Segoe UI", 8), anchor="w", wraplength=360, justify="left",
        ).pack(fill="x", pady=(6, 10))

        self.btn_grant = tk.Button(
            ctrl_card, text="Grant Full OS & Swarm Control",
            bg=ACCENT_BLUE, fg="#FFFFFF", activebackground="#0369A1", activeforeground="#FFFFFF",
            relief="flat", bd=0, pady=9, cursor="hand2", font=("Segoe UI", 9, "bold"),
            command=self._toggle_full_control,
        )
        self.btn_grant.pack(fill="x")

        # Worker Pools Card
        pool_card = tk.Frame(self.tab_control, bg=BG_CARD, highlightbackground=BORDER_SUBTLE, highlightthickness=1, padx=12, pady=10)
        pool_card.pack(fill="x")
        tk.Label(
            pool_card, text="ISOLATED WORKER THREAD POOLS", bg=BG_CARD, fg=TEXT_MUTED,
            font=("Segoe UI", 8, "bold"), anchor="w",
        ).pack(fill="x", pady=(0, 6))
        cpu_n = max(2, min(32, (os.cpu_count() or 2) * 2))
        tk.Label(
            pool_card, text=f"CPU ({cpu_n})   •   GPU (1)   •   IO (8)   •   MEDIA (4)",
            bg=BG_CARD, fg=ACCENT_CYAN, font=("Consolas", 9, "bold"), anchor="w",
        ).pack(fill="x")
        tk.Label(
            pool_card, text="Sandbox: .shac_workspaces/<task_id>/ (Isolated TMP/HOME)",
            bg=BG_CARD, fg=TEXT_MUTED, font=("Consolas", 8), anchor="w",
        ).pack(fill="x", pady=(3, 0))

    def _build_monitor_tab(self):
        # Live Telemetry Header
        top_card = tk.Frame(self.tab_monitor, bg=BG_CARD, highlightbackground=BORDER_SUBTLE, highlightthickness=1, padx=10, pady=8)
        top_card.pack(fill="x", pady=(0, 8))
        self.lbl_cpu = tk.Label(
            top_card, text="CPU: --%   |   RAM: --%   |   DISK FREE: -- GB",
            bg=BG_CARD, fg=TEXT_PRIMARY, font=("Consolas", 9, "bold"), anchor="w",
        )
        self.lbl_cpu.pack(fill="x")

        # Live Dual-Line Graph Canvas
        graph_card = tk.Frame(self.tab_monitor, bg=BG_CARD, highlightbackground=BORDER_SUBTLE, highlightthickness=1, padx=8, pady=8)
        graph_card.pack(fill="x", pady=(0, 8))

        legend = tk.Frame(graph_card, bg=BG_CARD)
        legend.pack(fill="x", pady=(0, 4))
        tk.Label(legend, text="LIVE TELEMETRY GRAPH", bg=BG_CARD, fg=TEXT_MUTED, font=("Segoe UI", 8, "bold")).pack(side="left")
        tk.Label(legend, text="● RAM%", bg=BG_CARD, fg=ACCENT_GREEN, font=("Segoe UI", 8, "bold")).pack(side="right", padx=(8, 0))
        tk.Label(legend, text="● CPU%", bg=BG_CARD, fg=ACCENT_CYAN, font=("Segoe UI", 8, "bold")).pack(side="right")

        self.graph_canvas = tk.Canvas(graph_card, width=370, height=130, bg=BG_WELL, highlightthickness=0)
        self.graph_canvas.pack(fill="x")

        # Top Processes Card
        proc_card = tk.Frame(self.tab_monitor, bg=BG_CARD, highlightbackground=BORDER_SUBTLE, highlightthickness=1, padx=10, pady=8)
        proc_card.pack(fill="both", expand=True)
        proc_hdr = tk.Frame(proc_card, bg=BG_CARD)
        proc_hdr.pack(fill="x", pady=(0, 4))
        tk.Label(proc_hdr, text="TOP PROCESSES", bg=BG_CARD, fg=TEXT_MUTED, font=("Segoe UI", 8, "bold")).pack(side="left")
        tk.Button(
            proc_hdr, text="Refresh", bg="#171717", fg=TEXT_SOFT, relief="flat", bd=0,
            padx=8, pady=1, font=("Segoe UI", 8), cursor="hand2", command=self._refresh_processes,
        ).pack(side="right")

        self.lbl_procs = tk.Label(
            proc_card, text="Loading processes...", bg=BG_WELL, fg=TEXT_SOFT,
            font=("Consolas", 8), anchor="nw", justify="left", padx=6, pady=4,
        )
        self.lbl_procs.pack(fill="both", expand=True)

    def _build_logs_tab(self):
        bar = tk.Frame(self.tab_logs, bg=BG_BLACK)
        bar.pack(fill="x", pady=(0, 6))
        tk.Label(bar, text="DEVICE AGENT AUDIT LOG", bg=BG_BLACK, fg=TEXT_MUTED, font=("Segoe UI", 8, "bold")).pack(side="left")
        tk.Button(
            bar, text="Clear", bg=BG_CARD, fg=TEXT_SOFT, relief="flat", bd=0,
            padx=8, pady=2, font=("Segoe UI", 8), cursor="hand2", command=self._clear_logs,
        ).pack(side="right")

        log_frame = tk.Frame(self.tab_logs, bg=BG_WELL, highlightbackground=BORDER_SUBTLE, highlightthickness=1)
        log_frame.pack(fill="both", expand=True)
        self.txt_logs = tk.Text(
            log_frame, bg=BG_WELL, fg=TEXT_SOFT, insertbackground=TEXT_PRIMARY,
            font=("Consolas", 8), relief="flat", bd=6, state="disabled", wrap="word",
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
            self.lbl_ctrl_state.config(text="FULL CONTROL ACTIVE", bg="#052E16", fg=ACCENT_GREEN)
            self.btn_grant.config(text="Revoke Full OS Control", bg=ACCENT_RED, activebackground="#B91C1C")
        else:
            self.lbl_ctrl_state.config(text="PROMPT MODE", bg="#422006", fg=ACCENT_AMBER)
            self.btn_grant.config(text="Grant Full OS & Swarm Control", bg=ACCENT_BLUE, activebackground="#0369A1")

    def _draw_graph(self):
        c = self.graph_canvas
        c.delete("all")
        w = max(200, int(c.winfo_width() or 370))
        h = max(80, int(c.winfo_height() or 130))

        for pct in (25, 50, 75):
            y = h - (pct / 100.0) * (h - 10) - 5
            c.create_line(0, y, w, y, fill="#171717", dash=(2, 4))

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
        self._poll_events_log()
        self.root.after(500, self._refresh_telemetry)

    def _disconnect(self):
        write_control_state(self.state_file, False, self.node_name)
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
