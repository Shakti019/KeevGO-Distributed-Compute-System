import base64
import time
from typing import Dict

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel,
    QPushButton, QFrame, QScrollArea, QCheckBox
)
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QImage, QPixmap

from gui_pyqt.views.screen_mirror_dialog import FrameAssembler, RemoteScreenCanvas


class DeviceScreenTile(QFrame):
    """Live HD screen tile + optional mouse/keyboard control for one connected device."""

    def __init__(self, node_id: str, node_name: str, addr: str, bridge, parent=None):
        super().__init__(parent)
        self.node_id = node_id
        self.node_name = node_name
        self.addr = addr
        self.bridge = bridge
        self.is_streaming = False
        self.permission_granted = False
        self.control_granted = False
        self.frame_in_flight = False
        self.last_request_ts = 0.0
        self.frame_count = 0
        self.assembler = FrameAssembler()
        self.current_pixmap = None

        self.setObjectName("cardSurface")
        self.setMinimumSize(420, 310)
        self.setStyleSheet(
            "QFrame#cardSurface { background-color: #0D1321; border: 1px solid #1E293B; border-radius: 8px; }"
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(6)

        hdr = QHBoxLayout()
        self.lbl_title = QLabel(f"{node_name} [{node_id}]")
        self.lbl_title.setStyleSheet("color: #38BDF8; font-weight: 700; font-size: 12px;")
        hdr.addWidget(self.lbl_title)
        hdr.addStretch()

        self.chk_hd = QCheckBox("HD")
        self.chk_hd.setChecked(True)
        self.chk_hd.setStyleSheet("color: #CBD5E1; font-size: 11px;")
        hdr.addWidget(self.chk_hd)

        self.btn_ctrl = QPushButton("Control")
        self.btn_ctrl.setFixedHeight(26)
        self.btn_ctrl.clicked.connect(self._toggle_control)
        hdr.addWidget(self.btn_ctrl)

        self.btn_stream = QPushButton("Start")
        self.btn_stream.setFixedHeight(26)
        self.btn_stream.clicked.connect(self._toggle_stream)
        hdr.addWidget(self.btn_stream)
        layout.addLayout(hdr)

        self.canvas = RemoteScreenCanvas("Standby — Click Start to mirror")
        self.canvas.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.canvas.setMinimumHeight(210)
        self.canvas.setStyleSheet("background-color: #050810; color: #64748B; border-radius: 6px;")
        self.canvas.mouse_input.connect(lambda p: self._send_input("input.mouse", p))
        self.canvas.key_input.connect(lambda p: self._send_input("input.key", p))
        layout.addWidget(self.canvas, stretch=1)

        self.lbl_status = QLabel("Status: Standby | Frames: 0")
        self.lbl_status.setStyleSheet("color: #94A3B8; font-size: 11px;")
        layout.addWidget(self.lbl_status)

        self.timer = QTimer(self)
        self.timer.setInterval(450)
        self.timer.timeout.connect(self._request_frame)

    def _toggle_stream(self):
        if not self.is_streaming:
            self.is_streaming = True
            self.permission_granted = False
            self.frame_in_flight = False
            self.btn_stream.setText("Stop")
            self.canvas.setText("Requesting one-time permission...")
            self.bridge.send_task(self.node_id, "screen.start", {})
        else:
            self.stop_stream()

    def stop_stream(self):
        if self.is_streaming:
            self.bridge.send_task(self.node_id, "screen.stop", {})
        self.is_streaming = False
        self.permission_granted = False
        self.frame_in_flight = False
        self.timer.stop()
        self.btn_stream.setText("Start")
        self.lbl_status.setText(f"Status: Stopped | Frames: {self.frame_count}")

    def _toggle_control(self):
        if not self.control_granted:
            self.btn_ctrl.setText("...")
            self.bridge.send_task(self.node_id, "input.start", {})
        else:
            self.control_granted = False
            self.canvas.control_enabled = False
            self.btn_ctrl.setText("Control")
            self.bridge.send_task(self.node_id, "input.stop", {})

    def _send_input(self, action: str, payload: dict):
        if self.control_granted:
            self.bridge.send_task(self.node_id, action, payload)

    def _request_frame(self):
        if not self.is_streaming or not self.permission_granted:
            return
        now = time.time()
        if self.frame_in_flight and (now - self.last_request_ts) < 2.5:
            return
        self.frame_in_flight = True
        self.last_request_ts = now
        is_hd = self.chk_hd.isChecked()
        self.bridge.send_task(
            self.node_id,
            "screen.frame",
            {"hd": True, "max_width": 1920 if is_hd else 1280, "quality": 80 if is_hd else 62},
        )

    def handle_response(self, resp: dict):
        action = resp.get("action", "")
        status = resp.get("status", "")

        if action == "input.start":
            self.control_granted = (status == "accepted")
            self.canvas.control_enabled = self.control_granted
            self.btn_ctrl.setText("Release" if self.control_granted else "Control")
            self.lbl_status.setText(
                "Control: ACTIVE" if self.control_granted else "Control: Denied"
            )
            return

        if not self.is_streaming or action not in ("screen.start", "screen.frame", "screen.mirror", "screen.frame_chunk"):
            return

        if status == "rejected":
            self.stop_stream()
            err = resp.get("stderr") or resp.get("result") or "Denied"
            self.canvas.setText(f"Rejected: {err}")
            return

        if action == "screen.start":
            self.permission_granted = True
            self.frame_in_flight = False
            self.timer.start()
            self._request_frame()
            return

        if action == "screen.frame_chunk":
            assembled = self.assembler.add_chunk(resp.get("stdout", ""))
            if assembled:
                self.frame_in_flight = False
                self._render_b64(assembled)
            return

        self.frame_in_flight = False
        b64 = resp.get("stdout", "").strip()
        if b64:
            self._render_b64(b64)

    def _render_b64(self, b64: str):
        try:
            qimg = QImage()
            if qimg.loadFromData(base64.b64decode(b64)):
                pix = QPixmap.fromImage(qimg)
                self.current_pixmap = pix
                self.canvas.pixmap_size = (pix.width(), pix.height())
                self.frame_count += 1
                self.canvas.setPixmap(
                    pix.scaled(
                        self.canvas.size(),
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
                self.lbl_status.setText(
                    f"LIVE | {pix.width()}x{pix.height()} | Frames: {self.frame_count}"
                )
        except Exception:
            pass


class ScreenWallView(QWidget):
    """Unified multi-device live screen wall for parallel viewing and remote control."""

    def __init__(self, bridge, parent=None):
        super().__init__(parent)
        self.bridge = bridge
        self.tiles: Dict[str, DeviceScreenTile] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 18)
        root.setSpacing(12)

        top = QHBoxLayout()
        title = QLabel("Multi-Device Live Screen Wall & Remote Desktop Control")
        title.setStyleSheet("font-size: 16px; font-weight: 800; color: #F8FAFC;")
        top.addWidget(title)
        top.addStretch()

        self.btn_start_all = QPushButton("Start All Screens")
        self.btn_start_all.clicked.connect(self._start_all)
        top.addWidget(self.btn_start_all)

        self.btn_stop_all = QPushButton("Stop All")
        self.btn_stop_all.clicked.connect(self._stop_all)
        top.addWidget(self.btn_stop_all)
        root.addLayout(top)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.grid_host = QWidget()
        self.grid = QGridLayout(self.grid_host)
        self.grid.setSpacing(12)
        self.scroll.setWidget(self.grid_host)
        root.addWidget(self.scroll, stretch=1)

        if self.bridge:
            self.bridge.task_response_received.connect(self._on_task_response)

    def update_nodes(self, active_nodes: list):
        active_ids = {str(n.get("id")) for n in active_nodes}
        changed = False

        for nid in list(self.tiles.keys()):
            if nid not in active_ids:
                tile = self.tiles.pop(nid)
                tile.stop_stream()
                tile.setParent(None)
                tile.deleteLater()
                changed = True

        for n in active_nodes:
            nid = str(n.get("id"))
            if nid not in self.tiles:
                tile = DeviceScreenTile(
                    node_id=nid,
                    node_name=str(n.get("name", nid)),
                    addr=str(n.get("addr", "")),
                    bridge=self.bridge,
                )
                self.tiles[nid] = tile
                changed = True

        if changed:
            for idx, tile in enumerate(self.tiles.values()):
                self.grid.addWidget(tile, idx // 2, idx % 2)

    def _start_all(self):
        for tile in self.tiles.values():
            if not tile.is_streaming:
                tile._toggle_stream()

    def _stop_all(self):
        for tile in self.tiles.values():
            tile.stop_stream()

    def _on_task_response(self, resp: dict):
        nid = str(resp.get("node_id", ""))
        tile = self.tiles.get(nid)
        if tile is not None:
            tile.handle_response(resp)
