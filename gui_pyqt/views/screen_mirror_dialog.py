import base64
import json
import os
import time
from typing import Dict, Optional, Tuple

from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QComboBox, QFrame, QCheckBox
)
from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QPixmap, QImage, QIcon


class FrameAssembler:
    """Reassembles chunked HD frames (`screen.frame_chunk`) and evicts stale incomplete buffers."""

    def __init__(self, ttl_s: float = 8.0):
        self.ttl_s = ttl_s
        self._buffers: Dict[str, dict] = {}

    def add_chunk(self, chunk_json: str) -> Optional[str]:
        try:
            payload = json.loads(chunk_json)
        except Exception:
            return None

        fid = str(payload.get("frame_id", ""))
        idx = int(payload.get("idx", -1))
        total = int(payload.get("total", 0))
        data = str(payload.get("data", ""))
        if not fid or idx < 0 or total <= 0:
            return None

        now = time.monotonic()
        # Evict stale incomplete frames
        for k in [k for k, v in self._buffers.items() if (now - v["ts"]) > self.ttl_s]:
            del self._buffers[k]

        entry = self._buffers.setdefault(fid, {"total": total, "parts": {}, "ts": now})
        entry["parts"][idx] = data
        entry["ts"] = now

        if len(entry["parts"]) >= entry["total"]:
            ordered = [entry["parts"].get(i, "") for i in range(entry["total"])]
            del self._buffers[fid]
            return "".join(ordered)
        return None


class RemoteScreenCanvas(QLabel):
    """Interactive screen canvas that maps mouse/keyboard events to normalized remote coordinates."""

    mouse_input = pyqtSignal(dict)
    key_input = pyqtSignal(dict)

    def __init__(self, text: str = "", parent=None):
        super().__init__(text, parent)
        self.control_enabled = False
        self.pixmap_size: Tuple[int, int] = (0, 0)
        self._last_move_ts = 0.0
        self._last_move_xy: Tuple[float, float] = (-1.0, -1.0)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def _normalized_coords(self, pos) -> Tuple[float, float]:
        pw, ph = self.pixmap_size
        lw, lh = max(1, self.width()), max(1, self.height())
        if pw <= 0 or ph <= 0:
            return pos.x() / float(lw), pos.y() / float(lh)

        scale = min(lw / float(pw), lh / float(ph))
        rw, rh = pw * scale, ph * scale
        ox, oy = (lw - rw) / 2.0, (lh - rh) / 2.0
        nx = max(0.0, min(1.0, (pos.x() - ox) / max(1.0, rw)))
        ny = max(0.0, min(1.0, (pos.y() - oy) / max(1.0, rh)))
        return nx, ny

    @staticmethod
    def _button_name(btn) -> str:
        if btn == Qt.MouseButton.RightButton:
            return "right"
        if btn == Qt.MouseButton.MiddleButton:
            return "middle"
        return "left"

    def mousePressEvent(self, event):
        if self.control_enabled:
            self.setFocus()
            nx, ny = self._normalized_coords(event.position())
            self.mouse_input.emit({"event": "down", "nx": nx, "ny": ny, "button": self._button_name(event.button())})
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if self.control_enabled:
            nx, ny = self._normalized_coords(event.position())
            self.mouse_input.emit({"event": "up", "nx": nx, "ny": ny, "button": self._button_name(event.button())})
        super().mouseReleaseEvent(event)

    def mouseMoveEvent(self, event):
        if self.control_enabled:
            now = time.monotonic()
            if (now - self._last_move_ts) >= 0.08:
                nx, ny = self._normalized_coords(event.position())
                lx, ly = self._last_move_xy
                if abs(nx - lx) > 0.005 or abs(ny - ly) > 0.005:
                    self._last_move_ts = now
                    self._last_move_xy = (nx, ny)
                    self.mouse_input.emit({"event": "move", "nx": nx, "ny": ny})
        super().mouseMoveEvent(event)

    def wheelEvent(self, event):
        if self.control_enabled:
            nx, ny = self._normalized_coords(event.position())
            self.mouse_input.emit({"event": "wheel", "nx": nx, "ny": ny, "delta": int(event.angleDelta().y())})
        super().wheelEvent(event)

    def keyPressEvent(self, event):
        if self.control_enabled:
            self.key_input.emit({"event": "press", "key": event.text(), "vk": int(event.nativeVirtualKey())})
            event.accept()
            return
        super().keyPressEvent(event)


class ScreenMirrorWindow(QDialog):
    """
    Dedicated Remote Visual Screen Mirroring & Control Window for HD streaming
    and optional one-time-consented mouse/keyboard control.
    """

    def __init__(self, node_id: str, address: str, bridge, parent=None):
        super().__init__(parent)
        self.node_id = node_id
        self.address = address
        self.bridge = bridge
        self.frame_count = 0
        self.last_frame_time = time.time()
        self.current_pixmap = None
        self.is_mirroring = False
        self._permission_granted = False
        self._control_granted = False
        self._frame_in_flight = False
        self._last_request_ts = 0.0
        self.assembler = FrameAssembler()

        self.setWindowTitle(f"KeevGO Screen Mirror · {node_id} ({address})")
        icon_path = os.path.abspath(
            os.path.join(os.path.dirname(__file__), "..", "..", "assets", "icon.ico")
        )
        if os.path.exists(icon_path):
            self.setWindowIcon(QIcon(icon_path))
        self.resize(1024, 660)
        self.setMinimumSize(680, 440)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(12)

        top_bar = QHBoxLayout()
        header = QLabel(f"Screen Control · {node_id} ({address})")
        header.setObjectName("mirrorHeader")
        top_bar.addWidget(header)
        top_bar.addStretch()

        self.chk_hd = QCheckBox("Full HD 1080p")
        self.chk_hd.setChecked(False)
        top_bar.addWidget(self.chk_hd)

        lbl_rate = QLabel("Rate:")
        lbl_rate.setObjectName("mirrorSub")
        top_bar.addWidget(lbl_rate)
        self.fps_combo = QComboBox()
        self.fps_combo.addItem("1 FPS", 1000)
        self.fps_combo.addItem("3 FPS", 333)
        self.fps_combo.addItem("5 FPS", 200)
        self.fps_combo.addItem("10 FPS", 100)
        self.fps_combo.setCurrentIndex(1)
        self.fps_combo.currentIndexChanged.connect(self._update_timer_interval)
        top_bar.addWidget(self.fps_combo)

        self.btn_control = QPushButton("Take Control")
        self.btn_control.setObjectName("btnCtrl")
        self.btn_control.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_control.clicked.connect(self._toggle_control)
        top_bar.addWidget(self.btn_control)

        self.btn_toggle = QPushButton("Start Screen Mirroring")
        self.btn_toggle.setObjectName("btnStart")
        self.btn_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_toggle.clicked.connect(self._toggle_mirroring)
        top_bar.addWidget(self.btn_toggle)
        layout.addLayout(top_bar)

        self.canvas_frame = QFrame()
        self.canvas_frame.setObjectName("canvasBorder")
        canvas_layout = QVBoxLayout(self.canvas_frame)
        canvas_layout.setContentsMargins(6, 6, 6, 6)

        self.image_label = RemoteScreenCanvas("Click 'Start Screen Mirroring' to request one-time screen permission.")
        self.image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image_label.setObjectName("mirrorPlaceholder")
        self.image_label.mouse_input.connect(self._send_mouse)
        self.image_label.key_input.connect(self._send_key)
        canvas_layout.addWidget(self.image_label)
        layout.addWidget(self.canvas_frame, stretch=1)

        footer = QHBoxLayout()
        self.lbl_stats = QLabel("Status: Standby  ·  Frames: 0  ·  Control: OFF")
        self.lbl_stats.setObjectName("mirrorSub")
        footer.addWidget(self.lbl_stats)
        layout.addLayout(footer)

        self.poll_timer = QTimer(self)
        self.poll_timer.setInterval(333)
        self.poll_timer.timeout.connect(self._request_frame)

        if self.bridge:
            self.bridge.task_response_received.connect(self.on_task_response)

        self.apply_theme(True)

    def apply_theme(self, is_dark: bool = True):
        bg = "#09090B" if is_dark else "#FFFFFF"
        surface = "#111113" if is_dark else "#F4F4F5"
        canvas_bg = "#050507" if is_dark else "#09090B"
        border = "#27272A" if is_dark else "#E4E4E7"
        fg = "#F4F4F5" if is_dark else "#18181B"
        muted = "#A1A1AA" if is_dark else "#52525B"
        btn_ctrl_hover = "#27272A" if is_dark else "#E4E4E7"
        self.setStyleSheet(f"""
            QDialog {{ background-color: {bg}; color: {fg}; }}
            QLabel#mirrorHeader {{ color: {fg}; font-family: 'Segoe UI Variable Text', 'Segoe UI', sans-serif; font-weight: 700; font-size: 13px; }}
            QLabel#mirrorSub {{ color: {muted}; font-family: 'Segoe UI Variable Text', 'Segoe UI', sans-serif; font-size: 12px; }}
            QLabel#mirrorPlaceholder {{ color: #71717A; font-size: 13px; }}
            QFrame#canvasBorder {{ background-color: {canvas_bg}; border: 1px solid {border}; border-radius: 12px; }}
            QComboBox, QCheckBox {{ background-color: {surface}; color: {fg}; border: 1px solid {border}; border-radius: 8px; padding: 5px 10px; font-size: 12px; }}
            QPushButton#btnStart {{ background-color: #2563EB; color: #FFFFFF; border: none; border-radius: 10px; padding: 8px 16px; font-weight: 600; font-size: 12px; }}
            QPushButton#btnStart:hover {{ background-color: #3B82F6; }}
            QPushButton#btnStop {{ background-color: #DC2626; color: #FFFFFF; border: none; border-radius: 10px; padding: 8px 16px; font-weight: 600; font-size: 12px; }}
            QPushButton#btnStop:hover {{ background-color: #EF4444; }}
            QPushButton#btnCtrl {{ background-color: {surface}; color: {fg}; border: 1px solid {border}; border-radius: 10px; padding: 8px 14px; font-weight: 600; font-size: 12px; }}
            QPushButton#btnCtrl:hover {{ background-color: {btn_ctrl_hover}; }}
            QPushButton#btnCtrlActive {{ background-color: #D97706; color: #FFFFFF; border: none; border-radius: 10px; padding: 8px 14px; font-weight: 600; font-size: 12px; }}
        """)
        if os.name == "nt":
            try:
                import ctypes
                hwnd = int(self.winId())
                ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(ctypes.c_int(1 if is_dark else 0)), 4)
                col = 0x09090B if is_dark else 0xFFFFFF
                ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 34, ctypes.byref(ctypes.c_int(col)), 4)
                ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(ctypes.c_int(col)), 4)
            except Exception:
                pass

    def _toggle_mirroring(self):
        if not self.is_mirroring:
            self.is_mirroring = True
            self._permission_granted = False
            self._frame_in_flight = False
            self.btn_toggle.setText("Stop Mirroring")
            self.btn_toggle.setObjectName("btnStop")
            self.btn_toggle.style().unpolish(self.btn_toggle)
            self.btn_toggle.style().polish(self.btn_toggle)
            self.image_label.setText("Waiting for one-time screen mirror permission on remote node...")
            self.lbl_stats.setText("Status: Requesting one-time permission...")
            if self.bridge:
                self._last_request_ts = time.time()
                self.bridge.send_task(self.node_id, "screen.start", self._stream_params())
        else:
            self._stop_mirroring_ui("Stopped")
            if self.bridge:
                self.bridge.send_task(self.node_id, "screen.stop", {})

    def _toggle_control(self):
        if not self.bridge:
            return
        if not self._control_granted:
            self.btn_control.setText("Requesting...")
            self.bridge.send_task(self.node_id, "input.start", {})
        else:
            self._set_control_active(False)
            self.bridge.send_task(self.node_id, "input.stop", {})

    def _set_control_active(self, active: bool):
        self._control_granted = active
        self.image_label.control_enabled = active
        self.btn_control.setText("Release Control" if active else "Take Control")
        self.btn_control.setObjectName("btnCtrlActive" if active else "btnCtrl")
        self.btn_control.style().unpolish(self.btn_control)
        self.btn_control.style().polish(self.btn_control)

    def _send_mouse(self, payload: dict):
        if self._control_granted and self.bridge:
            self.bridge.send_task(self.node_id, "input.mouse", payload)

    def _send_key(self, payload: dict):
        if self._control_granted and self.bridge:
            self.bridge.send_task(self.node_id, "input.key", payload)

    def _stop_mirroring_ui(self, reason: str):
        self.is_mirroring = False
        self._permission_granted = False
        self._frame_in_flight = False
        self.poll_timer.stop()
        self.btn_toggle.setText("Start Screen Mirroring")
        self.btn_toggle.setObjectName("btnStart")
        self.btn_toggle.style().unpolish(self.btn_toggle)
        self.btn_toggle.style().polish(self.btn_toggle)
        self.lbl_stats.setText(f"Status: {reason} | Total Frames: {self.frame_count}")

    def _stream_params(self) -> dict:
        interval = self.fps_combo.currentData() or 125
        fps = min(8.0, round(1000.0 / max(100, int(interval)), 1))
        is_hd = self.chk_hd.isChecked()
        return {
            "fps": fps,
            "max_width": 1440 if is_hd else 960,
            "quality": 72 if is_hd else 54,
        }

    def _update_timer_interval(self, index: int):
        interval = self.fps_combo.itemData(index)
        if interval:
            self.poll_timer.setInterval(interval)
        if self.is_mirroring and self._permission_granted and self.bridge:
            self.bridge.send_task(self.node_id, "screen.start", self._stream_params())

    def _request_frame(self):
        if not self.is_mirroring or not self._permission_granted or not self.bridge:
            return
        now = time.time()
        # Skip polling when worker push-stream is actively delivering frames
        if (now - self.last_frame_time) < 1.2:
            return
        if self._frame_in_flight and (now - self._last_request_ts) < 2.5:
            return
        self._frame_in_flight = True
        self._last_request_ts = now
        is_hd = self.chk_hd.isChecked()
        self.bridge.send_task(
            self.node_id,
            "screen.frame",
            {"hd": True, "max_width": 1920 if is_hd else 1280, "quality": 80 if is_hd else 58},
        )

    def _render_b64_frame(self, b64_data: str):
        try:
            image_bytes = base64.b64decode(b64_data)
            qimg = QImage()
            if qimg.loadFromData(image_bytes):
                pixmap = QPixmap.fromImage(qimg)
                self.current_pixmap = pixmap
                self.image_label.pixmap_size = (pixmap.width(), pixmap.height())
                self.frame_count += 1
                scaled = pixmap.scaled(
                    self.image_label.size(),
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.FastTransformation,
                )
                self.image_label.setPixmap(scaled)
                now = time.time()
                latency = int((now - self.last_frame_time) * 1000)
                self.last_frame_time = now
                ctrl_lbl = "ON" if self._control_granted else "OFF"
                self.lbl_stats.setText(
                    f"Status: LIVE | Frames: {self.frame_count} | "
                    f"{pixmap.width()}x{pixmap.height()} | {latency}ms | Control: {ctrl_lbl}"
                )
        except Exception:
            pass

    def on_task_response(self, resp: dict):
        nid = resp.get("node_id", "")
        action = resp.get("action", "")
        if nid != self.node_id:
            return

        status = resp.get("status", "")
        if action == "input.start":
            if status == "accepted":
                self._set_control_active(True)
            else:
                self._set_control_active(False)
                err = resp.get("stderr") or "Remote control denied by node"
                self.lbl_stats.setText(f"Status: {err}")
            return

        if not self.is_mirroring or action not in ("screen.start", "screen.frame", "screen.mirror", "screen.frame_chunk"):
            return

        if status == "rejected":
            err = resp.get("stderr") or resp.get("result") or "Permission denied by remote node"
            self.image_label.setText(f"Screen mirroring rejected: {err}")
            self._stop_mirroring_ui(f"Rejected ({err})")
            return

        if action == "screen.start":
            self._permission_granted = True
            self._frame_in_flight = False
            self.image_label.setText("Permission granted. Streaming live frames...")
            self.poll_timer.start()
            self._request_frame()
            return

        if action == "screen.frame_chunk":
            assembled = self.assembler.add_chunk(resp.get("stdout", ""))
            if assembled:
                self._frame_in_flight = False
                self._render_b64_frame(assembled)
            return

        self._frame_in_flight = False
        b64_data = resp.get("stdout", "").strip()
        if b64_data.startswith("{"):
            try:
                parsed = json.loads(b64_data)
                b64_data = str(parsed.get("b64_jpeg") or "").strip()
            except Exception:
                pass
        if b64_data:
            self._render_b64_frame(b64_data)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.current_pixmap and not self.current_pixmap.isNull():
            scaled = self.current_pixmap.scaled(
                self.image_label.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            self.image_label.setPixmap(scaled)

    def closeEvent(self, event):
        self.is_mirroring = False
        self._permission_granted = False
        self._frame_in_flight = False
        self.poll_timer.stop()
        if self.bridge:
            try:
                self.bridge.task_response_received.disconnect(self.on_task_response)
            except Exception:
                pass
            if self._control_granted:
                self.bridge.send_task(self.node_id, "input.stop", {})
            self.bridge.send_task(self.node_id, "screen.stop", {})
        event.accept()
