from abc import ABC, abstractmethod
import os
import shutil
import subprocess
import threading
from typing import Any, Callable, Dict, Optional


class RemoteInputInterface(ABC):
    """Interface for one-time remote desktop control permission and input injection."""

    @abstractmethod
    def request_permission(self, prompt_fn: Optional[Callable[[], bool]] = None) -> bool:
        pass

    @abstractmethod
    def stop_control(self) -> None:
        pass

    @abstractmethod
    def handle_mouse(self, args: Dict[str, Any]) -> str:
        pass

    @abstractmethod
    def handle_key(self, args: Dict[str, Any]) -> str:
        pass


class RemoteInputController(RemoteInputInterface):
    """
    Thread-safe remote mouse & keyboard controller with one-time consent
    and built-in Windows user32 ctypes injection (zero external dependencies).
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._permission: Optional[bool] = None

    @property
    def is_approved(self) -> Optional[bool]:
        with self._lock:
            return self._permission

    def set_permission(self, approved: bool) -> None:
        with self._lock:
            self._permission = bool(approved)

    def request_permission(self, prompt_fn: Optional[Callable[[], bool]] = None) -> bool:
        with self._lock:
            if self._permission is not None:
                return self._permission
        approved = bool(prompt_fn()) if prompt_fn is not None else True
        with self._lock:
            if self._permission is None:
                self._permission = approved
            return self._permission

    def stop_control(self) -> None:
        with self._lock:
            self._permission = None

    @staticmethod
    def normalized_to_screen(nx: float, ny: float, width: int, height: int) -> tuple[int, int]:
        clamped_x = max(0.0, min(1.0, float(nx)))
        clamped_y = max(0.0, min(1.0, float(ny)))
        return int(round(clamped_x * max(1, width - 1))), int(round(clamped_y * max(1, height - 1)))

    def handle_mouse(self, args: Dict[str, Any]) -> str:
        event_kind = str(args.get("event", "move")).lower()
        nx = float(args.get("nx", 0.5))
        ny = float(args.get("ny", 0.5))
        button = str(args.get("button", "left")).lower()
        delta = int(args.get("delta", 0))

        if os.name == "nt":
            import ctypes

            user32 = ctypes.windll.user32
            sw = int(user32.GetSystemMetrics(0))
            sh = int(user32.GetSystemMetrics(1))
            px, py = self.normalized_to_screen(nx, ny, sw, sh)
            user32.SetCursorPos(px, py)

            # mouse_event flags
            DOWN_FLAGS = {"left": 0x0002, "right": 0x0008, "middle": 0x0020}
            UP_FLAGS = {"left": 0x0004, "right": 0x0010, "middle": 0x0040}

            if event_kind == "down":
                user32.mouse_event(DOWN_FLAGS.get(button, 0x0002), 0, 0, 0, 0)
            elif event_kind == "up":
                user32.mouse_event(UP_FLAGS.get(button, 0x0004), 0, 0, 0, 0)
            elif event_kind == "click":
                user32.mouse_event(DOWN_FLAGS.get(button, 0x0002), 0, 0, 0, 0)
                user32.mouse_event(UP_FLAGS.get(button, 0x0004), 0, 0, 0, 0)
            elif event_kind == "dblclick":
                for _ in range(2):
                    user32.mouse_event(DOWN_FLAGS.get(button, 0x0002), 0, 0, 0, 0)
                    user32.mouse_event(UP_FLAGS.get(button, 0x0004), 0, 0, 0, 0)
            elif event_kind == "wheel":
                user32.mouse_event(0x0800, 0, 0, delta, 0)
            return f"mouse:{event_kind}@{px},{py}"

        if shutil.which("xdotool"):
            res = subprocess.run(["xdotool", "getdisplaygeometry"], capture_output=True, text=True, timeout=2)
            parts = res.stdout.strip().split()
            sw, sh = (int(parts[0]), int(parts[1])) if len(parts) == 2 else (1920, 1080)
            px, py = self.normalized_to_screen(nx, ny, sw, sh)
            subprocess.run(["xdotool", "mousemove", str(px), str(py)], timeout=2)
            btn_id = {"left": "1", "middle": "2", "right": "3"}.get(button, "1")
            if event_kind == "click":
                subprocess.run(["xdotool", "click", btn_id], timeout=2)
            elif event_kind == "down":
                subprocess.run(["xdotool", "mousedown", btn_id], timeout=2)
            elif event_kind == "up":
                subprocess.run(["xdotool", "mouseup", btn_id], timeout=2)
            return f"xdotool:{event_kind}@{px},{py}"

        raise RuntimeError("No supported mouse injection backend on this OS.")

    def handle_key(self, args: Dict[str, Any]) -> str:
        event_kind = str(args.get("event", "press")).lower()
        key_name = str(args.get("key", ""))
        vk = int(args.get("vk", 0))

        if os.name == "nt":
            import ctypes

            user32 = ctypes.windll.user32
            if not vk and len(key_name) == 1:
                vk = user32.VkKeyScanW(ord(key_name)) & 0xFF
            if vk:
                if event_kind in ("down", "press"):
                    user32.keybd_event(vk, 0, 0, 0)
                if event_kind in ("up", "press"):
                    user32.keybd_event(vk, 0, 0x0002, 0)
                return f"key:{event_kind}:{vk}"
            return f"key:ignored:{key_name}"

        if shutil.which("xdotool") and key_name:
            subprocess.run(["xdotool", "key", key_name], timeout=2)
            return f"xdotool:key:{key_name}"

        raise RuntimeError("No supported keyboard injection backend on this OS.")
