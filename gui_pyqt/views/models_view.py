"""
SHAC Distributed Swarm - AI Compute & Models View
Enterprise management for local GGUF weights, distributed node inference,
custom model registration, and fine-tuning architecture.
"""

import os
import json
import time
from typing import Optional, List, Dict, Any
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QComboBox,
    QPushButton, QFrame, QMessageBox, QTableWidget, QTableWidgetItem,
    QHeaderView, QPlainTextEdit, QSplitter, QProgressBar, QFileDialog,
    QDialog, QFormLayout, QSpinBox, QDoubleSpinBox, QTextEdit, QStackedWidget
)
from PyQt6.QtCore import pyqtSignal, Qt

from models.catalog import ModelCatalog, ModelInfo
from models.downloader import ModelDownloadWorker
from models.runner import LocalInferenceWorker
from models.fine_tune_hook import FineTuneManager
from gui_pyqt.views.swarm_chat_view import SwarmAgentChatView


class ModelsView(QWidget):
    """
    Dedicated AI Compute & Swarm Models View in Fluent Enterprise Style.
    Supports GGUF downloads, custom/fine-tuned weights registration,
    and distributed inference routing across local and remote swarm nodes.
    """
    dispatch_inference_task = pyqtSignal(str, str, dict)  # (target_node, action, payload)

    def __init__(self, bridge, tasks_view=None, skills_view=None, chat_view=None, parent=None):
        super().__init__(parent)
        self.bridge = bridge
        self.catalog = ModelCatalog()
        self.fine_tune_mgr = FineTuneManager()

        self.current_download_worker: Optional[ModelDownloadWorker] = None
        self.current_inference_worker: Optional[LocalInferenceWorker] = None
        self.active_nodes: List[Dict[str, Any]] = []

        self.tasks_view = tasks_view
        self.skills_view = skills_view
        self.chat_view = chat_view or SwarmAgentChatView(self.bridge)

        self.init_ui()
        self.refresh_model_table()

    def init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(20, 20, 20, 20)
        main_layout.setSpacing(14)

        # 1. Top Command Strip / View Navigation Header
        header_row = QHBoxLayout()
        header_row.setSpacing(12)

        # Title & Badges
        title_box = QVBoxLayout()
        title_box.setSpacing(2)

        badge_row = QHBoxLayout()
        badge_row.setSpacing(8)

        header_title = QLabel("Distributed Compute Studio")
        header_title.setObjectName("sectionTitle")
        badge_row.addWidget(header_title)

        pill_cuda = QLabel("SWARM COMPUTE: ACTIVE")
        pill_cuda.setObjectName("statusPill")
        pill_cuda.setProperty("status", "online")
        badge_row.addWidget(pill_cuda)

        pill_gguf = QLabel("DISTRIBUTED ENGINE")
        pill_gguf.setObjectName("statusPill")
        pill_gguf.setProperty("status", "pending")
        badge_row.addWidget(pill_gguf)

        badge_row.addStretch()
        title_box.addLayout(badge_row)

        self.lbl_telemetry_top = QLabel("HOST: AUTO GPU/CPU • SWARM TOPO: 0 NODES SYNCED")
        self.lbl_telemetry_top.setObjectName("telemetryLabel")
        title_box.addWidget(self.lbl_telemetry_top)

        header_row.addLayout(title_box)
        header_row.addStretch()

        btn_finetune = QPushButton("LoRA Fine-Tuning Blueprint")
        btn_finetune.setToolTip("Plan and configure LoRA fine-tuning hyperparameters")
        btn_finetune.clicked.connect(self._open_finetune_dialog)
        header_row.addWidget(btn_finetune)

        btn_register = QPushButton("+ Register Custom Model (.gguf)")
        btn_register.setObjectName("primaryButton")
        btn_register.setToolTip("Register custom GGUF or fine-tuned model weights")
        btn_register.clicked.connect(self._open_register_dialog)
        header_row.addWidget(btn_register)

        main_layout.addLayout(header_row)

        # 2. Status Chips Row
        chips_frame = QFrame()
        chips_frame.setObjectName("cardSurface")
        chips_layout = QHBoxLayout(chips_frame)
        chips_layout.setContentsMargins(14, 8, 14, 8)
        chips_layout.setSpacing(20)

        self.lbl_weights_dir = QLabel(f"Weights Dir: {os.path.basename(self.catalog.weights_dir)}/")
        self.lbl_weights_dir.setObjectName("subTitle")
        chips_layout.addWidget(self.lbl_weights_dir)

        self.lbl_hardware_accel = QLabel("Hardware: Auto GPU/CPU Offload")
        self.lbl_hardware_accel.setObjectName("subTitle")
        chips_layout.addWidget(self.lbl_hardware_accel)

        self.lbl_cluster_nodes = QLabel("Swarm Execution: 0 Remote Nodes")
        self.lbl_cluster_nodes.setObjectName("subTitle")
        chips_layout.addWidget(self.lbl_cluster_nodes)

        chips_layout.addStretch()
        main_layout.addWidget(chips_frame)

        # 3. Workload Engine Selector Bar (Chat & Autonomous Agent | AI Models | Tasks Dispatcher | Automation Skills)
        switcher_row = QHBoxLayout()
        switcher_row.setSpacing(10)

        lbl_engine = QLabel("Workload Engine:")
        lbl_engine.setObjectName("subTitle")
        switcher_row.addWidget(lbl_engine)

        self.btn_mode_chat = QPushButton("Swarm Agent & CoT Chat")
        self.btn_mode_chat.setObjectName("primaryButton")
        self.btn_mode_chat.clicked.connect(lambda: self._switch_workload(0))
        switcher_row.addWidget(self.btn_mode_chat)

        self.btn_mode_ai = QPushButton("AI Model Studio (GGUF)")
        self.btn_mode_ai.clicked.connect(lambda: self._switch_workload(1))
        switcher_row.addWidget(self.btn_mode_ai)

        self.btn_mode_tasks = QPushButton("Consented Task Dispatcher")
        self.btn_mode_tasks.clicked.connect(lambda: self._switch_workload(2))
        switcher_row.addWidget(self.btn_mode_tasks)

        self.btn_mode_skills = QPushButton("200+ Automation Skills")
        self.btn_mode_skills.clicked.connect(lambda: self._switch_workload(3))
        switcher_row.addWidget(self.btn_mode_skills)

        switcher_row.addStretch()
        main_layout.addLayout(switcher_row)

        # 4. Workload Stacked Container
        self.workload_stack = QStackedWidget()

        # Page 0: Swarm Agent & CoT Chat (Autonomous Execution Studio)
        self.workload_stack.addWidget(self.chat_view)

        # Page 1: AI Distributed Models & Inference Splitter
        ai_container = QWidget()
        ai_layout = QVBoxLayout(ai_container)
        ai_layout.setContentsMargins(0, 0, 0, 0)

        splitter = QSplitter(Qt.Orientation.Horizontal)

        # ================= LEFT PANEL: MODEL CATALOG =================
        left_card = QFrame()
        left_card.setObjectName("cardSurface")
        left_layout = QVBoxLayout(left_card)
        left_layout.setContentsMargins(14, 14, 14, 14)
        left_layout.setSpacing(10)

        left_title = QLabel("Available Swarm Models")
        left_title.setObjectName("appTitle")
        left_layout.addWidget(left_title)

        # Model Table
        self.model_table = QTableWidget(0, 5)
        self.model_table.setHorizontalHeaderLabels(["Model", "Params", "Size", "Quant", "Status"])
        self.model_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.model_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.model_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.model_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.model_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self.model_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.model_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.model_table.itemSelectionChanged.connect(self._on_model_selected)
        left_layout.addWidget(self.model_table)

        # Model Details & Download Row
        self.lbl_model_desc = QLabel("Select a model to view details or start inference.")
        self.lbl_model_desc.setObjectName("subTitle")
        self.lbl_model_desc.setWordWrap(True)
        left_layout.addWidget(self.lbl_model_desc)

        dl_row = QHBoxLayout()
        self.btn_download = QPushButton("Download Weights")
        self.btn_download.setObjectName("primaryButton")
        self.btn_download.clicked.connect(self._start_download_selected)
        dl_row.addWidget(self.btn_download)

        self.btn_cancel_dl = QPushButton("Cancel")
        self.btn_cancel_dl.setEnabled(False)
        self.btn_cancel_dl.clicked.connect(self._cancel_download)
        dl_row.addWidget(self.btn_cancel_dl)

        left_layout.addLayout(dl_row)

        self.dl_progress = QProgressBar()
        self.dl_progress.setValue(0)
        self.dl_progress.setVisible(False)
        left_layout.addWidget(self.dl_progress)

        self.lbl_dl_status = QLabel("")
        self.lbl_dl_status.setObjectName("subTitle")
        self.lbl_dl_status.setVisible(False)
        left_layout.addWidget(self.lbl_dl_status)

        splitter.addWidget(left_card)

        # ================= RIGHT PANEL: INFERENCE STUDIO =================
        right_card = QFrame()
        right_card.setObjectName("cardSurface")
        right_layout = QVBoxLayout(right_card)
        right_layout.setContentsMargins(14, 14, 14, 14)
        right_layout.setSpacing(10)

        right_title = QLabel("Distributed Swarm Inference Studio")
        right_title.setObjectName("appTitle")
        right_layout.addWidget(right_title)

        # Controls Grid (Target Device & Active Model)
        ctrl_layout = QHBoxLayout()
        ctrl_layout.setSpacing(10)

        # Execution Target
        target_vbox = QVBoxLayout()
        lbl_target = QLabel("Compute Target:")
        lbl_target.setObjectName("subTitle")
        target_vbox.addWidget(lbl_target)

        self.combo_target = QComboBox()
        self.combo_target.addItem("Local Master Host (This PC)", "local")
        self.combo_target.addItem("All Connected Swarm Nodes (Parallel)", "all")
        target_vbox.addWidget(self.combo_target)
        ctrl_layout.addLayout(target_vbox, stretch=2)

        # Model Selector
        model_vbox = QVBoxLayout()
        lbl_active_model = QLabel("Selected Model:")
        lbl_active_model.setObjectName("subTitle")
        model_vbox.addWidget(lbl_active_model)

        self.combo_model = QComboBox()
        self.combo_model.currentIndexChanged.connect(self._on_combo_model_changed)
        model_vbox.addWidget(self.combo_model)
        ctrl_layout.addLayout(model_vbox, stretch=2)

        right_layout.addLayout(ctrl_layout)

        # Prompts Section
        lbl_prompt = QLabel("Input Prompt / Task:")
        lbl_prompt.setObjectName("subTitle")
        right_layout.addWidget(lbl_prompt)

        self.txt_prompt = QPlainTextEdit()
        self.txt_prompt.setPlaceholderText("Enter prompt, code query, or automated task instruction...")
        self.txt_prompt.setFixedHeight(85)
        right_layout.addWidget(self.txt_prompt)

        # Parameters & Run Buttons
        param_row = QHBoxLayout()
        param_row.setSpacing(12)

        lbl_temp = QLabel("Temp:")
        lbl_temp.setObjectName("subTitle")
        param_row.addWidget(lbl_temp)
        self.spin_temp = QDoubleSpinBox()
        self.spin_temp.setRange(0.0, 1.5)
        self.spin_temp.setSingleStep(0.1)
        self.spin_temp.setValue(0.3)
        self.spin_temp.setFixedWidth(65)
        param_row.addWidget(self.spin_temp)

        lbl_tokens = QLabel("Max Tokens:")
        lbl_tokens.setObjectName("subTitle")
        param_row.addWidget(lbl_tokens)
        self.spin_tokens = QSpinBox()
        self.spin_tokens.setRange(64, 4096)
        self.spin_tokens.setSingleStep(128)
        self.spin_tokens.setValue(1024)
        self.spin_tokens.setFixedWidth(80)
        param_row.addWidget(self.spin_tokens)

        param_row.addStretch()

        self.btn_run = QPushButton("Run Inference")
        self.btn_run.setObjectName("primaryButton")
        self.btn_run.clicked.connect(self._run_inference)
        param_row.addWidget(self.btn_run)

        self.btn_stop = QPushButton("Stop")
        self.btn_stop.setObjectName("dangerButton")
        self.btn_stop.setEnabled(False)
        self.btn_stop.clicked.connect(self._stop_inference)
        param_row.addWidget(self.btn_stop)

        right_layout.addLayout(param_row)

        # Output Canvas
        lbl_output = QLabel("Real-Time Output Stream:")
        lbl_output.setObjectName("subTitle")
        right_layout.addWidget(lbl_output)

        self.txt_output = QTextEdit()
        self.txt_output.setReadOnly(True)
        self.txt_output.setPlaceholderText("Generated output from local or distributed compute node will stream here...")
        right_layout.addWidget(self.txt_output)

        # Telemetry Footer
        telemetry_frame = QFrame()
        telemetry_frame.setStyleSheet("background-color: #080808; border: none; border-radius: 4px; padding: 4px 8px;")
        telemetry_layout = QHBoxLayout(telemetry_frame)
        telemetry_layout.setContentsMargins(6, 2, 6, 2)

        self.lbl_telemetry = QLabel("Metrics: Ready | Tokens: 0 | Speed: 0.0 t/s | Target: Local")
        self.lbl_telemetry.setObjectName("subTitle")
        telemetry_layout.addWidget(self.lbl_telemetry)
        right_layout.addWidget(telemetry_frame)

        splitter.addWidget(right_card)
        splitter.setSizes([460, 620])

        ai_layout.addWidget(splitter)
        self.workload_stack.addWidget(ai_container)

        # Page 1: Consented Task Dispatcher
        if self.tasks_view:
            self.workload_stack.addWidget(self.tasks_view)
        else:
            from gui_pyqt.views.tasks_view import TasksView
            self.tasks_view = TasksView()
            self.workload_stack.addWidget(self.tasks_view)

        # Page 2: 200+ Automation Skills
        if self.skills_view:
            self.workload_stack.addWidget(self.skills_view)
        else:
            from gui_pyqt.views.skills_view import SkillsView
            self.skills_view = SkillsView(self.bridge)
            self.workload_stack.addWidget(self.skills_view)

        main_layout.addWidget(self.workload_stack)
        self._switch_workload(0)
    def _switch_workload(self, index: int):
        self.workload_stack.setCurrentIndex(index)
        self.btn_mode_chat.setObjectName("primaryButton" if index == 0 else "")
        self.btn_mode_ai.setObjectName("primaryButton" if index == 1 else "")
        self.btn_mode_tasks.setObjectName("primaryButton" if index == 2 else "")
        self.btn_mode_skills.setObjectName("primaryButton" if index == 3 else "")
        self.btn_mode_chat.setProperty("active", "true" if index == 0 else "false")
        self.btn_mode_ai.setProperty("active", "true" if index == 1 else "false")
        self.btn_mode_tasks.setProperty("active", "true" if index == 2 else "false")
        self.btn_mode_skills.setProperty("active", "true" if index == 3 else "false")
        for btn in (self.btn_mode_chat, self.btn_mode_ai, self.btn_mode_tasks, self.btn_mode_skills):
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    # ---------------- UI REFRESH & MODEL TABLE ----------------

    def refresh_model_table(self):
        """Populates the model table with status (Downloaded / Available)."""
        self.model_table.setRowCount(0)
        self.combo_model.clear()

        for row_idx, model in enumerate(self.catalog.models):
            self.model_table.insertRow(row_idx)

            is_ready = self.catalog.is_downloaded(model)
            status_text = "Ready" if is_ready else ("Custom" if model.is_custom else "Available")

            name_item = QTableWidgetItem(model.name)
            name_item.setData(Qt.ItemDataRole.UserRole, model.id)
            self.model_table.setItem(row_idx, 0, name_item)
            self.model_table.setItem(row_idx, 1, QTableWidgetItem(model.parameters))
            self.model_table.setItem(row_idx, 2, QTableWidgetItem(model.size_formatted))
            self.model_table.setItem(row_idx, 3, QTableWidgetItem(model.quantization))

            status_item = QTableWidgetItem(status_text)
            if is_ready:
                from PyQt6.QtGui import QColor
                status_item.setForeground(QColor("#34D399"))
            self.model_table.setItem(row_idx, 4, status_item)

            # Add to inference combo if downloaded or custom
            prefix = "[READY] " if is_ready else ""
            self.combo_model.addItem(f"{prefix}{model.name} ({model.parameters})", model.id)

        if self.model_table.rowCount() > 0:
            self.model_table.selectRow(0)

    def _on_model_selected(self):
        selected_rows = self.model_table.selectedItems()
        if not selected_rows:
            return
        row = selected_rows[0].row()
        item = self.model_table.item(row, 0)
        if not item:
            return
        model_id = item.data(Qt.ItemDataRole.UserRole)
        model = self.catalog.get_model(model_id)
        if not model:
            return

        is_downloaded = self.catalog.is_downloaded(model)
        resolved_path = self.catalog.resolve_model_path(model)

        details = f"<b>{model.name}</b> • {model.tagline}<br>"
        details += f"<i>{model.description}</i><br>"
        if is_downloaded:
            details += f"<span style='color: #10B981;'><b>Weights installed:</b> {resolved_path}</span>"
            self.btn_download.setText("Re-Download Weights")
        else:
            details += f"<span style='color: #64748B;'>Weights not downloaded. Total size: {model.size_formatted}</span>"
            self.btn_download.setText(f"Download ({model.size_formatted})")

        self.lbl_model_desc.setText(details)

        # Synchronize combo box
        for i in range(self.combo_model.count()):
            if self.combo_model.itemData(i) == model_id:
                self.combo_model.setCurrentIndex(i)
                break

    def _on_combo_model_changed(self, index: int):
        if index < 0:
            return
        model_id = self.combo_model.itemData(index)
        for row in range(self.model_table.rowCount()):
            item = self.model_table.item(row, 0)
            if item and item.data(Qt.ItemDataRole.UserRole) == model_id:
                self.model_table.selectRow(row)
                break

    # ---------------- DOWNLOAD MANAGEMENT ----------------

    def _start_download_selected(self):
        selected_rows = self.model_table.selectedItems()
        if not selected_rows:
            return
        row = selected_rows[0].row()
        item = self.model_table.item(row, 0)
        model_id = item.data(Qt.ItemDataRole.UserRole)
        model = self.catalog.get_model(model_id)
        if not model or not model.download_url:
            QMessageBox.warning(self, "No Download URL", "This model has no download URL configured.")
            return

        self.btn_download.setEnabled(False)
        self.btn_cancel_dl.setEnabled(True)
        self.dl_progress.setVisible(True)
        self.dl_progress.setValue(0)
        self.lbl_dl_status.setVisible(True)
        self.lbl_dl_status.setText(f"Connecting to Hugging Face repository ({model.hf_repo})...")

        self.current_download_worker = ModelDownloadWorker(model, self.catalog.weights_dir)
        self.current_download_worker.progress.connect(self._on_download_progress)
        self.current_download_worker.finished.connect(self._on_download_finished)
        self.current_download_worker.start()

    def _on_download_progress(self, model_id: str, percent: float, dl_mb: float, tot_mb: float, speed: str):
        self.dl_progress.setValue(int(percent))
        self.lbl_dl_status.setText(f"Downloading: {dl_mb:.1f} MB / {tot_mb:.1f} MB ({percent:.1f}%) @ {speed}")

    def _on_download_finished(self, model_id: str, success: bool, error: str, path: str):
        self.btn_download.setEnabled(True)
        self.btn_cancel_dl.setEnabled(False)
        self.current_download_worker = None

        if success:
            self.lbl_dl_status.setText(f"Weights downloaded successfully: {os.path.basename(path)}")
            QMessageBox.information(self, "Download Complete", f"Model weights installed and ready for inference:\n{path}")
        else:
            self.lbl_dl_status.setText(f"Download failed: {error}")
            if error != "Download cancelled":
                QMessageBox.critical(self, "Download Error", f"Failed to download model weights:\n{error}")

        self.refresh_model_table()

    def _cancel_download(self):
        if self.current_download_worker:
            self.current_download_worker.cancel()
            self.lbl_dl_status.setText("Cancelling download...")

    # ---------------- INFERENCE EXECUTION ----------------

    def _run_inference(self):
        prompt = self.txt_prompt.toPlainText().strip()
        if not prompt:
            QMessageBox.warning(self, "Empty Prompt", "Please enter a prompt or instruction.")
            return

        selected_model_id = self.combo_model.currentData()
        model = self.catalog.get_model(selected_model_id) if selected_model_id else None
        if not model:
            QMessageBox.warning(self, "No Model", "Please select a valid model.")
            return

        target_node = self.combo_target.currentData()

        self.txt_output.clear()
        self.btn_run.setEnabled(False)
        self.btn_stop.setEnabled(True)

        temperature = self.spin_temp.value()
        max_tokens = self.spin_tokens.value()
        system_prompt = "You are a fast, accurate AI assistant running in a distributed compute swarm."

        # Case A: Distributed Task Dispatch to Swarm Node
        if target_node != "local":
            self.lbl_telemetry.setText(f"Metrics: Dispatched to '{target_node}' | Awaiting response...")
            payload = {
                "prompt": prompt,
                "system_prompt": system_prompt,
                "model": model.name,
                "temperature": temperature,
                "max_tokens": max_tokens
            }
            if self.bridge:
                self.bridge.send_task(target_node, "llm.infer", payload)
                self.txt_output.append(f"[SHAC Master] Dispatched LLM inference task to node: '{target_node}'...")
            self.btn_run.setEnabled(True)
            self.btn_stop.setEnabled(False)
            return

        # Case B: Local Master Host Execution
        model_path = self.catalog.resolve_model_path(model)
        if not model_path:
            QMessageBox.warning(
                self,
                "Weights Missing",
                f"Model weights for '{model.name}' are not found locally.\nPlease download them first using the 'Download Weights' button."
            )
            self.btn_run.setEnabled(True)
            self.btn_stop.setEnabled(False)
            return

        self.lbl_telemetry.setText(f"Metrics: Loading weights into RAM/VRAM | Target: Local Master")

        self.current_inference_worker = LocalInferenceWorker(
            model_path=model_path,
            system_prompt=system_prompt,
            user_prompt=prompt,
            temperature=temperature,
            max_tokens=max_tokens
        )
        self.current_inference_worker.token_generated.connect(self._on_token_received)
        self.current_inference_worker.finished.connect(self._on_inference_finished)
        self.current_inference_worker.error.connect(self._on_inference_error)
        self.current_inference_worker.start()

    def _on_token_received(self, token: str):
        cursor = self.txt_output.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        cursor.insertText(token)
        self.txt_output.setTextCursor(cursor)

    def _on_inference_finished(self, full_text: str, metrics: dict):
        self.btn_run.setEnabled(True)
        self.btn_stop.setEnabled(False)
        self.current_inference_worker = None

        elapsed = metrics.get("elapsed_seconds", 0)
        tokens = metrics.get("total_tokens", 0)
        tps = metrics.get("tokens_per_sec", 0.0)

        self.lbl_telemetry.setText(
            f"Metrics: Completed in {elapsed}s | Tokens: {tokens} | Speed: {tps} t/s | Target: Local Master"
        )

    def _on_inference_error(self, err_msg: str):
        self.btn_run.setEnabled(True)
        self.btn_stop.setEnabled(False)
        self.current_inference_worker = None
        self.lbl_telemetry.setText("Metrics: Inference Error")
        self.txt_output.append(f"\n[Error] {err_msg}")

    def _stop_inference(self):
        if self.current_inference_worker:
            self.current_inference_worker.cancel()
            self.lbl_telemetry.setText("Metrics: Generation halted by user.")
        self.btn_run.setEnabled(True)
        self.btn_stop.setEnabled(False)

    # ---------------- SWARM NODE UPDATES & RESPONSES ----------------

    def update_active_nodes(self, nodes: List[Dict[str, Any]]):
        """Called when SwarmBridge emits updated active nodes list."""
        self.active_nodes = nodes
        self.lbl_cluster_nodes.setText(f"Swarm Execution: {len(nodes)} Remote Node(s)")
        if hasattr(self, "lbl_telemetry_top"):
            self.lbl_telemetry_top.setText(f"HOST: AUTO GPU/CPU • SWARM TOPO: {len(nodes)} NODES SYNCED")

        # Forward to SwarmAgentChatView
        if hasattr(self, "chat_view") and self.chat_view:
            self.chat_view.update_active_nodes(nodes)

        # Preserve selection
        current_target = self.combo_target.currentData()

        # Rebuild target combo
        self.combo_target.clear()
        self.combo_target.addItem("Local Master Host (This PC)", "local")
        if nodes:
            self.combo_target.addItem(f"All Swarm Nodes ({len(nodes)} connected)", "all")
            for n in nodes:
                node_id = n.get("id", "Unknown")
                node_addr = n.get("addr", "")
                self.combo_target.addItem(f"Node: {node_id} ({node_addr})", node_id)

        # Restore target if still available
        idx = self.combo_target.findData(current_target)
        if idx >= 0:
            self.combo_target.setCurrentIndex(idx)

    def handle_swarm_task_response(self, response: dict):
        """Called when a swarm node returns a response for an inference task."""
        # Forward to SwarmAgentChatView if subtask response
        if hasattr(self, "chat_view") and self.chat_view:
            node = response.get("from", "Node")
            step_id = response.get("step_id", "")
            stdout = response.get("stdout", response.get("result", ""))
            self.chat_view.on_node_response(node, step_id, stdout)

        action = response.get("action")
        if action in ("llm.infer", "ai.inference"):
            node = response.get("from", "Node")
            output = response.get("stdout", response.get("result", ""))
            self.txt_output.append(f"\n--- [Response from {node}] ---\n{output}\n")
            self.lbl_telemetry.setText(f"Metrics: Received response from {node}")

    # ---------------- DIALOGS: REGISTER & FINE-TUNING ----------------

    def _open_register_dialog(self):
        """Dialog to register custom or fine-tuned GGUF weights."""
        dlg = QDialog(self)
        dlg.setWindowTitle("Register Custom / Fine-Tuned Model")
        dlg.resize(460, 240)
        form = QFormLayout(dlg)

        edit_name = QLineEdit()
        edit_name.setPlaceholderText("e.g. My-FineTuned-Qwen")

        file_row = QHBoxLayout()
        edit_path = QLineEdit()
        edit_path.setPlaceholderText("Path to .gguf weights file...")
        btn_browse = QPushButton("Browse...")

        def _browse():
            fname, _ = QFileDialog.getOpenFileName(dlg, "Select GGUF Model File", "", "GGUF Models (*.gguf);;All Files (*)")
            if fname:
                edit_path.setText(fname)
                if not edit_name.text():
                    base = os.path.splitext(os.path.basename(fname))[0]
                    edit_name.setText(base)

        btn_browse.clicked.connect(_browse)
        file_row.addWidget(edit_path)
        file_row.addWidget(btn_browse)

        edit_base = QLineEdit()
        edit_base.setPlaceholderText("e.g. Qwen 2.5 Coder 1.5B (optional)")

        form.addRow("Model Display Name:", edit_name)
        form.addRow("GGUF Weights File:", file_row)
        form.addRow("Base Architecture:", edit_base)

        btn_box = QHBoxLayout()
        btn_save = QPushButton("Register Model")
        btn_save.setObjectName("primaryButton")
        btn_cancel = QPushButton("Cancel")
        btn_box.addStretch()
        btn_box.addWidget(btn_cancel)
        btn_box.addWidget(btn_save)
        form.addRow(btn_box)

        btn_cancel.clicked.connect(dlg.reject)

        def _save():
            name = edit_name.text().strip()
            path = edit_path.text().strip()
            if not name or not path:
                QMessageBox.warning(dlg, "Missing Information", "Please provide a name and valid file path.")
                return
            if not os.path.exists(path):
                QMessageBox.warning(dlg, "File Not Found", "The specified GGUF file does not exist.")
                return

            model_id = "custom-" + "".join(c if c.isalnum() else "-" for c in name.lower())
            self.catalog.register_custom_model(
                model_id=model_id,
                name=name,
                file_path=path,
                fine_tune_base=edit_base.text().strip() or None,
                description=f"User-registered model from {path}"
            )
            QMessageBox.information(dlg, "Model Registered", f"Successfully registered '{name}' into the catalog.")
            self.refresh_model_table()
            dlg.accept()

        btn_save.clicked.connect(_save)
        dlg.exec()

    def _open_finetune_dialog(self):
        """Displays fine-tuning roadmap and hyperparameter configuration planner."""
        dlg = QDialog(self)
        dlg.setWindowTitle("SHAC Fine-Tuning Blueprint & Architecture")
        dlg.resize(520, 360)
        vbox = QVBoxLayout(dlg)

        title = QLabel("Fine-Tuning Hub (LoRA / QLoRA)")
        title.setObjectName("sectionTitle")
        vbox.addWidget(title)

        info_lbl = QLabel(
            "This section prepares your dataset and LoRA hyperparameters for fine-tuning.\n"
            "Once training is run, converted GGUF weights can be registered directly into the model catalog."
        )
        info_lbl.setObjectName("subTitle")
        vbox.addWidget(info_lbl)

        form = QFormLayout()
        combo_base = QComboBox()
        for m in self.catalog.models:
            combo_base.addItem(f"{m.name} ({m.parameters})", m.id)
        form.addRow("Base Model:", combo_base)

        spin_lora_r = QSpinBox()
        spin_lora_r.setRange(4, 64)
        spin_lora_r.setValue(16)
        form.addRow("LoRA Rank (r):", spin_lora_r)

        spin_epochs = QSpinBox()
        spin_epochs.setRange(1, 10)
        spin_epochs.setValue(3)
        form.addRow("Epochs:", spin_epochs)

        dataset_type = QComboBox()
        dataset_type.addItems(["Alpaca JSON Format (Instruction/Input/Output)", "ChatML JSONL Format (Multi-turn conversations)"])
        form.addRow("Dataset Format:", dataset_type)

        vbox.addLayout(form)

        btn_close = QPushButton("Close")
        btn_close.clicked.connect(dlg.accept)
        vbox.addWidget(btn_close)

        dlg.exec()

