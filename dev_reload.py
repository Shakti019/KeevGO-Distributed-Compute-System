"""Live Development Hot-Reloader for KeevGO Desktop App.

1. Starts Vite HMR dev server (http://127.0.0.1:5173) if Node.js is available
   so React/Tailwind changes update live inside QWebEngineView without restart.
2. Watches Python source files (.py) and automatically restarts gui_pyqt/app.py
   whenever a Python file is modified.
"""

import os
import shutil
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
WATCH_DIRS = ("gui_pyqt", "network", "models", "worker", "bootstrap", "security", "skills")


def snapshot_py_mtimes():
    mtimes = {}
    for folder in WATCH_DIRS:
        base = os.path.join(ROOT, folder)
        if not os.path.isdir(base):
            continue
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = [d for d in dirnames if d not in ("__pycache__", "node_modules", "web_dist", ".venv")]
            for fn in filenames:
                if fn.endswith(".py"):
                    full = os.path.join(dirpath, fn)
                    try:
                        mtimes[full] = os.path.getmtime(full)
                    except OSError:
                        pass
    return mtimes


def main():
    vite_proc = None
    web_ui_dir = os.path.join(ROOT, "gui_pyqt", "web_ui")
    env = os.environ.copy()

    if shutil.which("npm") and os.path.isdir(os.path.join(web_ui_dir, "node_modules")):
        print("[DEV] Starting Vite HMR server on http://127.0.0.1:5173 ...", flush=True)
        vite_proc = subprocess.Popen(
            ["npm", "run", "dev", "--", "--port", "5173", "--host", "127.0.0.1"],
            cwd=web_ui_dir,
            shell=(os.name == "nt"),
        )
        env["KEEVGO_DEV_URL"] = "http://127.0.0.1:5173"
        time.sleep(1.5)
    else:
        print("[DEV] Vite node_modules not found; using built gui_pyqt/web_dist/.", flush=True)

    app_cmd = [sys.executable, os.path.join(ROOT, "gui_pyqt", "app.py")]
    last_mtimes = snapshot_py_mtimes()
    app_proc = subprocess.Popen(app_cmd, cwd=ROOT, env=env)
    print("[DEV] KeevGO live watcher active. Edit any .py or .tsx/.css file to auto-update.", flush=True)

    try:
        while True:
            time.sleep(0.8)
            if app_proc.poll() is not None:
                print("[DEV] App exited; waiting for next file save (or Ctrl+C to quit)...", flush=True)
            cur_mtimes = snapshot_py_mtimes()
            if cur_mtimes != last_mtimes:
                last_mtimes = cur_mtimes
                print("[DEV] Python change detected -> restarting KeevGO...", flush=True)
                if app_proc.poll() is None:
                    app_proc.terminate()
                    try:
                        app_proc.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        app_proc.kill()
                app_proc = subprocess.Popen(app_cmd, cwd=ROOT, env=env)
    except KeyboardInterrupt:
        pass
    finally:
        if app_proc.poll() is None:
            app_proc.terminate()
        if vite_proc is not None and vite_proc.poll() is None:
            vite_proc.terminate()


if __name__ == "__main__":
    main()
