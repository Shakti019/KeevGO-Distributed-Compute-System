"""KeevGO Hybrid AI Browser + Deep OS Executor UI (worker/ai_browser.py).

Borderless Pure Pitch Black (#000000) desktop application deployable to any
connected worker node via AppDeployer. Supports Manual Mode and Autonomous AI Mode
for both web browsing (Playwright -> CDP -> Stdlib fallback) and deep OS / Python /
Shell execution, with chunked SHA-256 file transfers.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from typing import Any, Callable, Dict, Optional

try:
    import tkinter as tk
    from tkinter import filedialog
except Exception:
    tk = None
    filedialog = None

# Ensure sibling imports work whether launched from worker/ or deployed app folder
_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_ROOT_DIR = os.path.abspath(os.path.join(_THIS_DIR, ".."))
for _p in (_THIS_DIR, _ROOT_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from hybrid_executor import HybridExecutor, TaskRequest, TaskResult


BG_PITCH = "#000000"
BG_SUBTLE = "#080808"
FG_PRIMARY = "#F3F4F6"
FG_MUTED = "#737373"
ACCENT_GOLD = "#F59E0B"
ACCENT_GREEN = "#10B981"
ACCENT_RED = "#EF4444"
ACCENT_BLUE = "#3B82F6"


def resolve_logo_paths() -> tuple[str, str]:
    """Locate KeevGO icon.ico and icon.png in deployed dir or repo assets/."""
    candidates = [
        _THIS_DIR,
        os.path.join(_ROOT_DIR, "assets"),
    ]
    ico = ""
    png = ""
    for base in candidates:
        p_ico = os.path.join(base, "icon.ico")
        p_png = os.path.join(base, "icon.png")
        if not ico and os.path.isfile(p_ico):
            ico = p_ico
        if not png and os.path.isfile(p_png):
            png = p_png
    return ico, png


def _default_agent_runner(goal: str, executor: HybridExecutor) -> Dict[str, Any]:
    """Run AI goal via HybridBrowserOSAgent when models/ is available, or built-in goal planner."""
    try:
        from models.hybrid_agent import HybridBrowserOSAgent
        agent = HybridBrowserOSAgent()
        return agent.execute_goal(goal, executor=executor)
    except Exception:
        import re
        clauses = [c.strip() for c in re.split(r"\s*(?:->|;|\bthen\b)\s*", goal) if c.strip()] or [goal]
        results = []
        for idx, clause in enumerate(clauses, start=1):
            low = clause.lower()
            url_m = re.search(r"https?://[^\s\"']+", clause)
            if low.startswith("python:"):
                act, args = "python.exec", {"code": clause.split(":", 1)[1].strip()}
            elif low.startswith("shell:"):
                act, args = "shell.exec", {"command": clause.split(":", 1)[1].strip()}
            elif "telemetry" in low or "cpu" in low or "ram" in low:
                act, args = "os.telemetry", {"use_psutil": True}
            elif url_m:
                act, args = "browser.navigate", {"url": url_m.group(0)}
            else:
                act, args = "browser.search", {"query": clause}
            res = executor.execute(TaskRequest(f"ai_{idx}_{int(time.time() * 1000)}", act, args))
            results.append({"action": act, "status": res.status, "stdout": res.stdout[:400], "stderr": res.stderr[:300]})
        return {"goal": goal, "status": "success" if all(r["status"] == "accepted" for r in results) else "failed", "results": results}


class HybridBrowserApp:
    """Pure Pitch Black borderless AI Browser + Deep OS Executor window."""

    def __init__(
        self,
        endpoint: str = "Local Node",
        executor: Optional[HybridExecutor] = None,
        agent_runner: Optional[Callable[[str, HybridExecutor], Dict[str, Any]]] = None,
        headless: bool = False,
    ):
        self.endpoint = endpoint
        self.executor = executor or HybridExecutor()
        self.agent_runner = agent_runner or _default_agent_runner
        self.headless = headless
        self.mode = "manual"  # "manual" or "ai"
        self.active_tab = "browser"  # "browser" | "os" | "transfers"
        self.history: list[Dict[str, Any]] = []
        self.root: Optional[Any] = None
        self._logo_img: Optional[Any] = None
        self._widgets: Dict[str, Any] = {}

        if not self.headless and tk is not None:
            self._build_ui()

    def _build_ui(self) -> None:
        root = tk.Tk()
        root.title("KeevGO Hybrid AI Browser & OS Executor")
        root.geometry("1120x740")
        root.configure(bg=BG_PITCH, highlightthickness=0, bd=0)
        self.root = root

        ico_path, png_path = resolve_logo_paths()
        if ico_path:
            try:
                root.iconbitmap(ico_path)
            except Exception:
                pass
        if png_path:
            try:
                self._logo_img = tk.PhotoImage(file=png_path).subsample(4, 4)
            except Exception:
                self._logo_img = None

        # Top header bar (borderless, merged into #000000)
        header = tk.Frame(root, bg=BG_PITCH, highlightthickness=0, bd=0)
        header.pack(fill="x", padx=16, pady=(12, 6))

        if self._logo_img is not None:
            lbl_logo = tk.Label(header, image=self._logo_img, bg=BG_PITCH, bd=0)
            lbl_logo.pack(side="left", padx=(0, 10))

        tk.Label(
            header,
            text="KeevGO AI Browser & OS Executor",
            bg=BG_PITCH,
            fg=FG_PRIMARY,
            font=("Segoe UI", 13, "bold"),
            bd=0,
        ).pack(side="left")

        tier_lbl = tk.Label(
            header,
            text=f"  •  {self.endpoint}  •  Tier: {self.executor.browser.active_tier}",
            bg=BG_PITCH,
            fg=ACCENT_GREEN,
            font=("Segoe UI", 10),
            bd=0,
        )
        tier_lbl.pack(side="left", padx=8)
        self._widgets["tier_label"] = tier_lbl

        # Window controls (Minimize & Close)
        tk.Button(
            header,
            text="Close",
            command=self.close,
            bg=BG_PITCH,
            fg=ACCENT_RED,
            activebackground=BG_SUBTLE,
            activeforeground=ACCENT_RED,
            relief="flat",
            bd=0,
            highlightthickness=0,
            font=("Segoe UI", 10, "bold"),
            cursor="hand2",
        ).pack(side="right", padx=(10, 0))

        tk.Button(
            header,
            text="Minimize",
            command=self.minimize,
            bg=BG_PITCH,
            fg=FG_MUTED,
            activebackground=BG_SUBTLE,
            activeforeground=FG_PRIMARY,
            relief="flat",
            bd=0,
            highlightthickness=0,
            font=("Segoe UI", 10),
            cursor="hand2",
        ).pack(side="right", padx=6)

        mode_btn = tk.Button(
            header,
            text="Mode: MANUAL",
            command=self.toggle_mode,
            bg=BG_SUBTLE,
            fg=ACCENT_GOLD,
            activebackground=BG_SUBTLE,
            activeforeground=ACCENT_GOLD,
            relief="flat",
            bd=0,
            highlightthickness=0,
            font=("Segoe UI", 10, "bold"),
            padx=12,
            pady=4,
            cursor="hand2",
        )
        mode_btn.pack(side="right", padx=8)
        self._widgets["mode_btn"] = mode_btn

        self._is_dark = True
        theme_btn = tk.Button(
            header,
            text="White Mode",
            command=self.toggle_theme,
            bg="#18181B",
            fg="#E4E4E7",
            activebackground="#27272A",
            activeforeground="#FFFFFF",
            relief="flat",
            bd=0,
            highlightthickness=0,
            font=("Segoe UI", 9, "bold"),
            padx=10,
            pady=4,
            cursor="hand2",
        )
        theme_btn.pack(side="right", padx=4)
        self._widgets["theme_btn"] = theme_btn

        # Omnibar (URL / Search / AI Goal)
        omni = tk.Frame(root, bg=BG_PITCH, highlightthickness=0, bd=0)
        omni.pack(fill="x", padx=16, pady=6)

        entry = tk.Entry(
            omni,
            bg=BG_SUBTLE,
            fg=FG_PRIMARY,
            insertbackground=ACCENT_GOLD,
            relief="flat",
            bd=0,
            highlightthickness=0,
            font=("Consolas", 11),
        )
        entry.pack(side="left", fill="x", expand=True, ipady=8, padx=(0, 8))
        entry.insert(0, "https://example.com")
        entry.bind("<Return>", lambda _e: self.run_omnibar())
        self._widgets["omnibar"] = entry

        tk.Button(
            omni,
            text="Go / Execute",
            command=self.run_omnibar,
            bg=ACCENT_GOLD,
            fg="#000000",
            relief="flat",
            bd=0,
            highlightthickness=0,
            font=("Segoe UI", 10, "bold"),
            padx=14,
            pady=6,
            cursor="hand2",
        ).pack(side="left", padx=(0, 6))

        tk.Button(
            omni,
            text="Search Web",
            command=lambda: self.run_omnibar(force_search=True),
            bg=BG_SUBTLE,
            fg=ACCENT_BLUE,
            relief="flat",
            bd=0,
            highlightthickness=0,
            font=("Segoe UI", 10, "bold"),
            padx=12,
            pady=6,
            cursor="hand2",
        ).pack(side="left", padx=(0, 6))

        tk.Button(
            omni,
            text="OS Telemetry",
            command=self.refresh_os_telemetry,
            bg=BG_SUBTLE,
            fg=ACCENT_GREEN,
            relief="flat",
            bd=0,
            highlightthickness=0,
            font=("Segoe UI", 10),
            padx=12,
            pady=6,
            cursor="hand2",
        ).pack(side="left")

        # Sub-tab switcher (borderless text tabs)
        tabs = tk.Frame(root, bg=BG_PITCH, highlightthickness=0, bd=0)
        tabs.pack(fill="x", padx=16, pady=(6, 4))
        for tab_id, label in (
            ("browser", "Browser & DOM"),
            ("os", "OS & Code Executor"),
            ("transfers", "Transfers & Logs"),
        ):
            btn = tk.Button(
                tabs,
                text=label,
                command=lambda tid=tab_id: self.switch_tab(tid),
                bg=BG_PITCH,
                fg=ACCENT_GOLD if tab_id == self.active_tab else FG_MUTED,
                activebackground=BG_PITCH,
                activeforeground=FG_PRIMARY,
                relief="flat",
                bd=0,
                highlightthickness=0,
                font=("Segoe UI", 10, "bold"),
                padx=10,
                pady=4,
                cursor="hand2",
            )
            btn.pack(side="left", padx=(0, 12))
            self._widgets[f"tab_{tab_id}"] = btn

        # Action strip for OS / Python / Upload / Download
        actions = tk.Frame(root, bg=BG_PITCH, highlightthickness=0, bd=0)
        actions.pack(fill="x", padx=16, pady=(2, 6))

        tk.Button(
            actions,
            text="Run Python Snippet",
            command=self.run_inline_python,
            bg=BG_SUBTLE,
            fg=FG_PRIMARY,
            relief="flat",
            bd=0,
            highlightthickness=0,
            font=("Segoe UI", 9),
            padx=10,
            pady=4,
            cursor="hand2",
        ).pack(side="left", padx=(0, 6))

        tk.Button(
            actions,
            text="Run Shell Command",
            command=self.run_inline_shell,
            bg=BG_SUBTLE,
            fg=FG_PRIMARY,
            relief="flat",
            bd=0,
            highlightthickness=0,
            font=("Segoe UI", 9),
            padx=10,
            pady=4,
            cursor="hand2",
        ).pack(side="left", padx=(0, 6))

        tk.Button(
            actions,
            text="Upload File",
            command=self.prompt_upload_file,
            bg=BG_SUBTLE,
            fg=FG_PRIMARY,
            relief="flat",
            bd=0,
            highlightthickness=0,
            font=("Segoe UI", 9),
            padx=10,
            pady=4,
            cursor="hand2",
        ).pack(side="left")

        # Main output / viewport area (borderless pitch black)
        output = tk.Text(
            root,
            bg=BG_SUBTLE,
            fg=FG_PRIMARY,
            insertbackground=ACCENT_GOLD,
            relief="flat",
            bd=0,
            highlightthickness=0,
            font=("Consolas", 10),
            wrap="word",
        )
        output.pack(fill="both", expand=True, padx=16, pady=(4, 14))
        self._widgets["output"] = output
        self._append_output(
            f"[KeevGO] Hybrid Browser & OS Executor ready on {self.endpoint} "
            f"(Browser tier: {self.executor.browser.active_tier}).\n"
        )

    def toggle_theme(self) -> None:
        self._is_dark = not getattr(self, "_is_dark", True)
        if not self._root:
            return
        bg = "#09090B" if self._is_dark else "#FFFFFF"
        sub = "#111113" if self._is_dark else "#F4F4F5"
        fg = "#F4F4F5" if self._is_dark else "#18181B"
        btn = self._widgets.get("theme_btn")
        if btn is not None:
            btn.config(text="White Mode" if self._is_dark else "Black Mode", bg=sub, fg=fg)

        def _recolor(widget):
            cls = widget.winfo_class()
            try:
                if cls in ("Tk", "Frame"):
                    widget.config(bg=bg)
                elif cls == "Label":
                    cur_fg = str(widget.cget("fg"))
                    new_fg = fg if cur_fg in ("#F3F4F6", "#F4F4F5", "#18181B", "#FFFFFF") else cur_fg
                    widget.config(bg=bg, fg=new_fg)
                elif cls in ("Entry", "Text"):
                    widget.config(bg=sub, fg=fg, insertbackground=fg)
            except Exception:
                pass
            for child in widget.winfo_children():
                _recolor(child)

        _recolor(self._root)

    def minimize(self) -> None:
        if self.root is not None:
            self.root.iconify()

    def close(self) -> None:
        try:
            self.executor.close()
        finally:
            if self.root is not None:
                self.root.destroy()
                self.root = None

    def toggle_mode(self) -> str:
        self.mode = "ai" if self.mode == "manual" else "manual"
        btn = self._widgets.get("mode_btn")
        if btn is not None:
            btn.configure(
                text=f"Mode: {self.mode.upper()}",
                fg=ACCENT_GREEN if self.mode == "ai" else ACCENT_GOLD,
            )
        return self.mode

    def switch_tab(self, tab_id: str) -> None:
        self.active_tab = tab_id
        for tid in ("browser", "os", "transfers"):
            btn = self._widgets.get(f"tab_{tid}")
            if btn is not None:
                btn.configure(fg=ACCENT_GOLD if tid == tab_id else FG_MUTED)

    def _append_output(self, text: str) -> None:
        widget = self._widgets.get("output")
        if widget is not None:
            widget.insert("end", text + ("\n" if not text.endswith("\n") else ""))
            widget.see("end")

    def execute_action(self, action: str, arguments: Dict[str, Any]) -> TaskResult:
        req = TaskRequest(
            task_id=f"ui-{int(time.time() * 1000)}",
            action=action,
            arguments=arguments,
            approved=True,
        )
        res = self.executor.execute(req)
        self.history.append({"action": action, "status": res.status, "executor": res.executor})
        self._append_output(f"[{res.status.upper()} | {res.action}] {res.stdout or res.stderr or res.result}")
        return res

    def run_omnibar(self, force_search: bool = False) -> None:
        entry = self._widgets.get("omnibar")
        text = entry.get().strip() if entry is not None else ""
        if not text:
            return
        if self.mode == "ai" and self.agent_runner is not None and not force_search:
            threading.Thread(
                target=lambda: self._run_ai_goal(text),
                daemon=True,
            ).start()
            return
        if force_search or (not text.startswith("http://") and not text.startswith("https://")):
            self.execute_action("browser.search", {"query": text, "max_results": 8})
        else:
            self.execute_action("browser.navigate", {"url": text})

    def _run_ai_goal(self, goal: str) -> None:
        try:
            report = self.agent_runner(goal, self.executor) if self.agent_runner else {}
            self._append_output(f"[AI GOAL COMPLETE] {json.dumps(report, indent=2)}")
        except Exception as exc:
            self._append_output(f"[AI GOAL ERROR] {exc}")

    def refresh_os_telemetry(self) -> TaskResult:
        self.switch_tab("os")
        return self.execute_action("os.telemetry", {"use_psutil": True})

    def run_inline_python(self) -> None:
        self.switch_tab("os")
        entry = self._widgets.get("omnibar")
        code = entry.get().strip() if entry is not None else "print('KeevGO Python Ready')"
        self.execute_action("python.exec", {"code": code})

    def run_inline_shell(self) -> None:
        self.switch_tab("os")
        entry = self._widgets.get("omnibar")
        cmd = entry.get().strip() if entry is not None else "echo KeevGO Shell Ready"
        self.execute_action("shell.exec", {"command": cmd})

    def prompt_upload_file(self) -> None:
        if filedialog is None:
            return
        file_path = filedialog.askopenfilename(title="Select file to upload")
        if not file_path:
            return
        entry = self._widgets.get("omnibar")
        target_url = entry.get().strip() if entry is not None else ""
        if target_url.startswith(("http://", "https://")):
            self.execute_action("browser.upload", {"url": target_url, "file_path": file_path})

    def mainloop(self) -> None:
        if self.root is not None:
            self.root.mainloop()


def main() -> None:
    parser = argparse.ArgumentParser(description="KeevGO Hybrid AI Browser & OS Executor")
    parser.add_argument("pos_endpoint", nargs="?", default=None)
    parser.add_argument("pos_state_file", nargs="?", default=None)
    parser.add_argument("--endpoint", default=None)
    parser.add_argument("--state-file", default=None)
    parser.add_argument("--headless", action="store_true")
    args, _unknown = parser.parse_known_args()
    ep = args.endpoint or args.pos_endpoint or "Local Node"
    sf = args.state_file or args.pos_state_file or ""
    ex = HybridExecutor()
    if sf:
        ex.control_state_file = sf
    app = HybridBrowserApp(endpoint=ep, executor=ex, headless=args.headless)
    if not args.headless:
        app.mainloop()


if __name__ == "__main__":
    main()
