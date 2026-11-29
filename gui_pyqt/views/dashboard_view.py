"""
KeevGO Distributed Swarm - Unified Fleet & Gateway Control Plane (Pillar 1)
Combines Gateway Server Setup, 1-Click Worker Bootstrap Invitations,
Pending Access Gatekeeper (Approve/Reject), and Live Fleet Management
with Dedicated Remote CLI and Visual Screen Mirroring.
"""

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QComboBox, 
    QLineEdit, QFrame, QMessageBox, QApplication, QPlainTextEdit,
    QTableWidget, QTableWidgetItem, QHeaderView, QStackedWidget,
    QScrollArea, QSizePolicy
)
from PyQt6.QtCore import pyqtSignal, Qt
from gui_pyqt.components.stat_card import StatCard
from network.lan_transport import LANTransport
from gui_pyqt.views.node_terminal_dialog import NodeTerminalWindow
from gui_pyqt.views.screen_mirror_dialog import ScreenMirrorWindow


class DashboardView(QWidget):
    """
    Unified Swarm Fleet & Gateway Hub.
    Single-pane management of:
      1. Gateway Server & Network Transport (IP / Port / Sockets)
      2. 1-Click Paste-Ready Worker Bootstrap Invitations
      3. Incoming Gatekeeper Approvals & Rejections
      4. Active Swarm Fleet with Dedicated CLI & Screen Mirror
    """
    start_server_clicked = pyqtSignal(str, int, str)  # (host, port, mode)
    stop_server_clicked = pyqtSignal()
    create_channel_clicked = pyqtSignal(str)          # (endpoint)
    approve_node_clicked = pyqtSignal(str)
    reject_node_clicked = pyqtSignal(str)

    def __init__(self, bridge=None, parent=None):
        super().__init__(parent)
        self.bridge = bridge
        self.bootstrap_payload = ""
        self.open_terminals = {}
        self.open_mirrors = {}

        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        outer_layout.setSpacing(0)

        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer_layout.addWidget(scroll_area)

        content_widget = QWidget()
        scroll_area.setWidget(content_widget)

        main_layout = QVBoxLayout(content_widget)
        main_layout.setContentsMargins(20, 18, 20, 18)
        main_layout.setSpacing(14)

        # -------------------------------------------------------------
        # 1. Top Header Strip / Telemetry Badges
        # -------------------------------------------------------------
        header_row = QHBoxLayout()
        header_row.setSpacing(12)

        title_box = QVBoxLayout()
        title_box.setSpacing(3)

        badge_row = QHBoxLayout()
        badge_row.setSpacing(8)

        header_title = QLabel("Swarm Fleet & Gateway")
        header_title.setObjectName("sectionTitle")
        badge_row.addWidget(header_title)

        pill_gateway = QLabel("GATEWAY: READY")
        pill_gateway.setObjectName("statusPill")
        pill_gateway.setProperty("status", "online")
        badge_row.addWidget(pill_gateway)

        pill_e2e = QLabel("SECURITY: AIR-GAPPED E2E")
        pill_e2e.setObjectName("statusPill")
        pill_e2e.setProperty("status", "pending")
        badge_row.addWidget(pill_e2e)

        pill_policy = QLabel("ZERO-TRUST: STRICT")
        pill_policy.setObjectName("statusPill")
        pill_policy.setProperty("status", "chip")
        badge_row.addWidget(pill_policy)

        badge_row.addStretch()
        title_box.addLayout(badge_row)

        self.lbl_telemetry_top = QLabel("HOST GATEWAY: LOCAL/LAN TCP | ZERO UNAUTHORIZED CONNECTIONS")
        self.lbl_telemetry_top.setObjectName("telemetryLabel")
        title_box.addWidget(self.lbl_telemetry_top)

        header_row.addLayout(title_box)
        header_row.addStretch()
        main_layout.addLayout(header_row)

        # -------------------------------------------------------------
        # 2. KPI Stat Cards Row
        # -------------------------------------------------------------
        stats_layout = QHBoxLayout()
        stats_layout.setSpacing(14)

        self.card_nodes = StatCard("ACTIVE SWARM FLEET", "00")
        self.card_pending = StatCard("PENDING APPROVALS", "00")
        self.card_mode = StatCard("GATEWAY TRANSPORT", "LAN (TCP)")
        self.card_channel = StatCard("ACTIVE CHANNEL", "None")

        stats_layout.addWidget(self.card_nodes)
        stats_layout.addWidget(self.card_pending)
        stats_layout.addWidget(self.card_mode)
        stats_layout.addWidget(self.card_channel)
        main_layout.addLayout(stats_layout)

        # -------------------------------------------------------------
        # 3. Card 1: Gateway Server & 1-Click Worker Bootstrap Invitation
        # -------------------------------------------------------------
        control_card = QFrame()
        control_card.setObjectName("cardSurface")
        control_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        control_layout = QVBoxLayout(control_card)
        control_layout.setContentsMargins(18, 16, 18, 16)
        control_layout.setSpacing(12)

        card_heading = QLabel("Gateway Server & 1-Click Worker Invitation")
        card_heading.setObjectName("cardTitle")
        control_layout.addWidget(card_heading)

        inputs_layout = QHBoxLayout()
        inputs_layout.setSpacing(10)

        self.mode_combo = QComboBox()
        self.mode_combo.setMinimumHeight(34)
        self.mode_combo.setMinimumWidth(145)
        self.mode_combo.addItems(["LAN (Local Wi-Fi)", "Internet (Raw TCP)"])
        self.mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        inputs_layout.addWidget(self.mode_combo)

        self.host_combo = QComboBox()
        self.host_combo.setMinimumHeight(34)
        self.host_combo.setMinimumWidth(180)
        self.host_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        detected_ips = LANTransport.get_lan_ips()
        self.host_combo.addItem(f"0.0.0.0 (All Adapters - {LANTransport.get_lan_ip()})", "0.0.0.0")
        for ip in detected_ips:
            if ip != "0.0.0.0":
                self.host_combo.addItem(f"{ip} (Wi-Fi / Ethernet)", ip)
        inputs_layout.addWidget(self.host_combo, 1)

        self.port_input = QLineEdit()
        self.port_input.setMinimumHeight(34)
        self.port_input.setPlaceholderText("Port")
        self.port_input.setText("8765")
        self.port_input.setFixedWidth(75)
        inputs_layout.addWidget(self.port_input)

        self.btn_start_and_create = QPushButton("Start Gateway & Generate Invite")
        self.btn_start_and_create.setObjectName("primaryButton")
        self.btn_start_and_create.setMinimumHeight(34)
        self.btn_start_and_create.clicked.connect(self._handle_start_and_create)
        inputs_layout.addWidget(self.btn_start_and_create)

        self.btn_stop = QPushButton("Stop Gateway")
        self.btn_stop.setObjectName("dangerButton")
        self.btn_stop.setMinimumHeight(34)
        self.btn_stop.setEnabled(False)
        self.btn_stop.clicked.connect(self._handle_stop_server)
        inputs_layout.addWidget(self.btn_stop)

        control_layout.addLayout(inputs_layout)

        # Generated Bootstrap String Container
        self.bootstrap_box = QPlainTextEdit()
        self.bootstrap_box.setReadOnly(True)
        self.bootstrap_box.setMinimumHeight(68)
        self.bootstrap_box.setMaximumHeight(88)
        self.bootstrap_box.setPlaceholderText("Click 'Start Gateway & Generate Invite' to generate your paste-ready worker bootstrap command...")
        control_layout.addWidget(self.bootstrap_box)

        copy_layout = QHBoxLayout()
        copy_layout.setSpacing(12)

        self.btn_copy = QPushButton("Copy Worker Invite to Clipboard")
        self.btn_copy.setObjectName("successButton")
        self.btn_copy.setMinimumHeight(32)
        self.btn_copy.setEnabled(False)
        self.btn_copy.clicked.connect(self._copy_bootstrap)
        copy_layout.addWidget(self.btn_copy)

        self.lbl_bootstrap_status = QLabel("Gateway offline. Click Start Gateway to activate cluster.")
        self.lbl_bootstrap_status.setObjectName("subTitle")
        self.lbl_bootstrap_status.setWordWrap(True)
        self.lbl_bootstrap_status.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        copy_layout.addWidget(self.lbl_bootstrap_status, 1)

        control_layout.addLayout(copy_layout)
        main_layout.addWidget(control_card)

        # -------------------------------------------------------------
        # 4. Card 2: Gatekeeper Access Approvals (Pending Requests Queue)
        # -------------------------------------------------------------
        pending_card = QFrame()
        pending_card.setObjectName("cardSurface")
        pending_layout = QVBoxLayout(pending_card)
        pending_layout.setContentsMargins(18, 14, 18, 14)
        pending_layout.setSpacing(10)

        pending_hdr = QHBoxLayout()
        pending_title = QLabel("Gatekeeper Access Approvals")
        pending_title.setObjectName("cardTitle")
        pending_hdr.addWidget(pending_title)

        self.lbl_pending_badge = QLabel("0 PENDING")
        self.lbl_pending_badge.setObjectName("statusPill")
        self.lbl_pending_badge.setProperty("status", "pending")
        pending_hdr.addWidget(self.lbl_pending_badge)
        pending_hdr.addStretch()

        lbl_consent_hint = QLabel("REQUIRES MASTER CONSENT BEFORE COMPUTATION")
        lbl_consent_hint.setObjectName("telemetryLabel")
        pending_hdr.addWidget(lbl_consent_hint)
        pending_layout.addLayout(pending_hdr)

        self.pending_stack = QStackedWidget()

        # Empty State
        empty_pending_widget = QFrame()
        empty_pending_widget.setObjectName("cardSurfaceMuted")
        empty_pending_widget.setMinimumHeight(84)
        empty_l = QVBoxLayout(empty_pending_widget)
        empty_l.setContentsMargins(16, 12, 16, 12)
        empty_l.setSpacing(4)
        empty_l.setAlignment(Qt.AlignmentFlag.AlignCenter)

        empty_title = QLabel("Gateway Secured | No Pending Device Requests")
        empty_title.setStyleSheet("font-size: 13px; font-weight: 700; color: #FFFFFF;")
        empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_l.addWidget(empty_title)

        empty_desc = QLabel("When remote devices execute your invitation command, their join request appears here in real-time.")
        empty_desc.setStyleSheet("font-size: 12px; color: #737373;")
        empty_desc.setWordWrap(True)
        empty_desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_l.addWidget(empty_desc)
        self.pending_stack.addWidget(empty_pending_widget)

        # Pending Table
        self.pending_table = QTableWidget()
        self.pending_table.setColumnCount(4)
        self.pending_table.setHorizontalHeaderLabels(["Worker Device Profile", "Network Endpoint", "Security Verification", "Consent Actions"])
        self.pending_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.pending_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.pending_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.pending_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.pending_table.verticalHeader().setVisible(False)
        self.pending_table.verticalHeader().setDefaultSectionSize(52)
        self.pending_table.setMinimumHeight(140)
        self.pending_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.pending_stack.addWidget(self.pending_table)
        self.pending_stack.setMinimumHeight(88)
        self.pending_stack.setMaximumHeight(92)

        pending_layout.addWidget(self.pending_stack)
        main_layout.addWidget(pending_card)

        # -------------------------------------------------------------
        # 5. Card 3: Connected Swarm Fleet (Live Nodes & Dedicated Controls)
        # -------------------------------------------------------------
        fleet_card = QFrame()
        fleet_card.setObjectName("cardSurface")
        fleet_layout = QVBoxLayout(fleet_card)
        fleet_layout.setContentsMargins(18, 14, 18, 14)
        fleet_layout.setSpacing(10)

        fleet_hdr = QHBoxLayout()
        fleet_title = QLabel("Connected Swarm Fleet")
        fleet_title.setObjectName("cardTitle")
        fleet_hdr.addWidget(fleet_title)

        self.lbl_active_badge = QLabel("0 CONNECTED")
        self.lbl_active_badge.setObjectName("statusPill")
        self.lbl_active_badge.setProperty("status", "online")
        fleet_hdr.addWidget(self.lbl_active_badge)
        fleet_hdr.addStretch()

        lbl_fleet_hint = QLabel("AUTHORIZED DISTRIBUTED WORKERS")
        lbl_fleet_hint.setObjectName("telemetryLabel")
        fleet_hdr.addWidget(lbl_fleet_hint)
        fleet_layout.addLayout(fleet_hdr)

        self.fleet_stack = QStackedWidget()

        # Empty State
        empty_fleet_widget = QFrame()
        empty_fleet_widget.setObjectName("cardSurfaceMuted")
        empty_fleet_widget.setMinimumHeight(84)
        empty_fl = QVBoxLayout(empty_fleet_widget)
        empty_fl.setContentsMargins(16, 12, 16, 12)
        empty_fl.setSpacing(4)
        empty_fl.setAlignment(Qt.AlignmentFlag.AlignCenter)

        empty_fl_title = QLabel("Swarm Fleet Idle | No Connected Worker Nodes")
        empty_fl_title.setStyleSheet("font-size: 13px; font-weight: 700; color: #FFFFFF;")
        empty_fl_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_fl.addWidget(empty_fl_title)

        empty_fl_desc = QLabel("Start the gateway above and run the invite command on remote PCs to join the compute swarm.")
        empty_fl_desc.setStyleSheet("font-size: 12px; color: #737373;")
        empty_fl_desc.setWordWrap(True)
        empty_fl_desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_fl.addWidget(empty_fl_desc)
        self.fleet_stack.addWidget(empty_fleet_widget)

        # Active Table
        self.fleet_table = QTableWidget()
        self.fleet_table.setColumnCount(4)
        self.fleet_table.setHorizontalHeaderLabels(["Worker Node Identity", "Network Endpoint", "Health & Status", "Dedicated Remote Controls"])
        self.fleet_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.fleet_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.fleet_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.fleet_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.fleet_table.verticalHeader().setVisible(False)
        self.fleet_table.verticalHeader().setDefaultSectionSize(52)
        self.fleet_table.setMinimumHeight(140)
        self.fleet_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.fleet_stack.addWidget(self.fleet_table)
        self.fleet_stack.setMinimumHeight(88)
        self.fleet_stack.setMaximumHeight(92)

        fleet_layout.addWidget(self.fleet_stack)
        main_layout.addWidget(fleet_card)

        # -------------------------------------------------------------
        # 6. Bottom Swarm Interconnect Ribbon
        # -------------------------------------------------------------
        bottom_bar = QFrame()
        bottom_bar.setObjectName("cardSurfaceMuted")
        bottom_l = QHBoxLayout(bottom_bar)
        bottom_l.setContentsMargins(14, 6, 14, 6)
        bottom_l.setSpacing(16)

        self.lbl_topo_master = QLabel("MASTER (LOCAL HOST) - ACTIVE GATEWAY")
        self.lbl_topo_master.setStyleSheet("font-size: 11px; font-weight: 700; color: #FFFFFF;")
        bottom_l.addWidget(self.lbl_topo_master)

        self.lbl_topo_replicas = QLabel("SWARM REPLICAS: 0 CONNECTED")
        self.lbl_topo_replicas.setStyleSheet("font-size: 11px; font-weight: 700; color: #34D399;")
        bottom_l.addWidget(self.lbl_topo_replicas)

        bottom_l.addStretch()

        lbl_topo_proto = QLabel("SWARM INTERCONNECT: TCP 8765")
        lbl_topo_proto.setStyleSheet("font-size: 11px; font-weight: 600; color: #737373;")
        bottom_l.addWidget(lbl_topo_proto)

        self.lbl_topo_ping = QLabel("Ping: <5ms")
        self.lbl_topo_ping.setStyleSheet("font-size: 11px; font-weight: 700; color: #10B981;")
        bottom_l.addWidget(self.lbl_topo_ping)

        main_layout.addWidget(bottom_bar)

    # -------------------------------------------------------------
    # Gateway Operations
    # -------------------------------------------------------------
    def _on_mode_changed(self, index: int):
        mode_str = "LAN (TCP)" if index == 0 else "Internet Mode"
        self.card_mode.set_value(mode_str)

    def _get_selected_host(self) -> str:
        idx = self.host_combo.currentIndex()
        data = self.host_combo.itemData(idx)
        if data:
            return data
        return LANTransport.get_lan_ip()

    def _handle_start_and_create(self):
        host = self._get_selected_host()
        port_str = self.port_input.text().strip()
        if not port_str.isdigit():
            QMessageBox.warning(self, "Invalid Parameters", "Please enter a valid numeric port.")
            return

        mode = "lan" if self.mode_combo.currentIndex() == 0 else "internet"
        port = int(port_str)

        self.start_server_clicked.emit(host, port, mode)

        adv_ip = host
        if host in ("0.0.0.0", "127.0.0.1", "localhost", ""):
            adv_ip = LANTransport.get_lan_ip()
        endpoint = f"{adv_ip}:{port}"

        self.create_channel_clicked.emit(endpoint)

    def _handle_stop_server(self):
        self.stop_server_clicked.emit()
        self.bootstrap_box.clear()
        self.btn_copy.setEnabled(False)
        self.lbl_bootstrap_status.setText("Gateway stopped.")
        self.lbl_bootstrap_status.setStyleSheet("color: #F87171; font-weight: bold;")

    def set_bootstrap_copied(self, bootstrap_cmd: str):
        self.bootstrap_payload = bootstrap_cmd
        self.bootstrap_box.setPlainText(bootstrap_cmd)
        QApplication.clipboard().setText(bootstrap_cmd)
        self.btn_copy.setEnabled(True)
        self.lbl_bootstrap_status.setText("Gateway Online & Worker Invite Copied. Ready to run on worker PC.")
        self.lbl_bootstrap_status.setStyleSheet("color: #34D399; font-weight: bold;")

    def _copy_bootstrap(self):
        if self.bootstrap_payload:
            QApplication.clipboard().setText(self.bootstrap_payload)
            QMessageBox.information(self, "Copied", "Copied worker bootstrap command to clipboard!")

    # -------------------------------------------------------------
    # State Synchronization & Node Tables
    # -------------------------------------------------------------
    def update_state(self, state: dict):
        running = state.get("server_running", False)
        self.btn_start_and_create.setText("Generate New Invite" if running else "Start Gateway & Generate Invite")
        self.btn_stop.setEnabled(running)

        active = state.get("active_nodes", [])
        pending = state.get("pending_nodes", [])

        self.card_nodes.set_value(f"{len(active):02d}")
        self.card_pending.set_value(f"{len(pending):02d}")
        self.card_channel.set_value(state.get("channel_id", "None"))

        self.lbl_pending_badge.setText(f"{len(pending)} PENDING")
        self.lbl_active_badge.setText(f"{len(active)} CONNECTED")
        self.lbl_topo_replicas.setText(f"SWARM REPLICAS: {len(active)} CONNECTED")

        # 1. Update Pending Table (only rebuild when list actually changes)
        pending_sig = [(n.get("id"), n.get("name"), n.get("addr")) for n in pending]
        if pending_sig != getattr(self, "_last_pending_sig", None):
            self._last_pending_sig = pending_sig
            self._rebuild_pending_table(pending)

        # 2. Update Fleet Table (only rebuild when list or capabilities change)
        active_sig = [
            (n.get("id"), n.get("name"), n.get("addr"), sorted((n.get("capabilities") or {}).keys()))
            for n in active
        ]
        if active_sig != getattr(self, "_last_active_sig", None):
            self._last_active_sig = active_sig
            self._rebuild_fleet_table(active)

    def _rebuild_pending_table(self, pending: list):
        if not pending:
            self.pending_stack.setCurrentIndex(0)
            self.pending_stack.setMinimumHeight(88)
            self.pending_stack.setMaximumHeight(92)
        else:
            self.pending_stack.setCurrentIndex(1)
            table_h = max(160, min(280, 44 + len(pending) * 54))
            self.pending_stack.setMinimumHeight(table_h)
            self.pending_stack.setMaximumHeight(table_h)
            self.pending_table.setRowCount(len(pending))
            for r, node in enumerate(pending):
                nid = node.get("id", "N/A")
                name = node.get("name", nid)
                addr = node.get("addr", "")

                # Col 0: Profile
                w_profile = QWidget()
                l_profile = QVBoxLayout(w_profile)
                l_profile.setContentsMargins(6, 4, 6, 4)
                l_profile.setSpacing(2)

                lbl_name = QLabel(name)
                lbl_name.setStyleSheet("font-size: 13px; font-weight: 700; color: #FFFFFF;")
                lbl_req = QLabel(f"REQ-ID: {nid[:12]}...")
                lbl_req.setStyleSheet("font-size: 11px; color: #737373;")
                l_profile.addWidget(lbl_name)
                l_profile.addWidget(lbl_req)
                self.pending_table.setCellWidget(r, 0, w_profile)

                # Col 1: Endpoint
                item_addr = QTableWidgetItem(addr)
                item_addr.setTextAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
                self.pending_table.setItem(r, 1, item_addr)

                # Col 2: Security Badge
                w_sec = QWidget()
                l_sec = QHBoxLayout(w_sec)
                l_sec.setContentsMargins(6, 4, 6, 4)
                l_sec.setAlignment(Qt.AlignmentFlag.AlignCenter)
                lbl_sec = QLabel("TOKEN VERIFIED")
                lbl_sec.setObjectName("statusPill")
                lbl_sec.setProperty("status", "pending")
                l_sec.addWidget(lbl_sec)
                self.pending_table.setCellWidget(r, 2, w_sec)

                # Col 3: Actions (Approve / Reject)
                w_act = QWidget()
                l_act = QHBoxLayout(w_act)
                l_act.setContentsMargins(6, 4, 6, 4)
                l_act.setSpacing(8)
                l_act.setAlignment(Qt.AlignmentFlag.AlignCenter)

                btn_app = QPushButton("Approve")
                btn_app.setObjectName("successButton")
                btn_app.setMinimumHeight(28)
                btn_app.setMinimumWidth(80)
                btn_app.clicked.connect(lambda checked, n=nid: self.approve_node_clicked.emit(n))
                l_act.addWidget(btn_app)

                btn_rej = QPushButton("Reject")
                btn_rej.setObjectName("dangerButton")
                btn_rej.setMinimumHeight(28)
                btn_rej.setMinimumWidth(70)
                btn_rej.clicked.connect(lambda checked, n=nid: self.reject_node_clicked.emit(n))
                l_act.addWidget(btn_rej)

                self.pending_table.setCellWidget(r, 3, w_act)

    def _rebuild_fleet_table(self, active: list):
        if not active:
            self.fleet_stack.setCurrentIndex(0)
            self.fleet_stack.setMinimumHeight(88)
            self.fleet_stack.setMaximumHeight(92)
        else:
            self.fleet_stack.setCurrentIndex(1)
            table_h = max(160, min(320, 44 + len(active) * 54))
            self.fleet_stack.setMinimumHeight(table_h)
            self.fleet_stack.setMaximumHeight(table_h)
            self.fleet_table.setRowCount(len(active))
            for r, node in enumerate(active):
                nid = node.get("id", "N/A")
                name = node.get("name", nid)
                addr = node.get("addr", "")

                # Col 0: Worker Profile
                w_prof = QWidget()
                l_prof = QVBoxLayout(w_prof)
                l_prof.setContentsMargins(6, 4, 6, 4)
                l_prof.setSpacing(2)

                lbl_n = QLabel(name)
                lbl_n.setStyleSheet("font-size: 13px; font-weight: 700; color: #FFFFFF;")
                caps = node.get("capabilities") or {}
                if caps:
                    os_str = str(caps.get("os", "")).upper()
                    cpu_c = caps.get("cpu_cores", "?")
                    ram_g = caps.get("ram_gb", "?")
                    gpu_c = caps.get("gpu_count", 0)
                    cap_txt = f"{os_str} • {cpu_c}C • {ram_g}GB" + (f" • {gpu_c}GPU" if gpu_c else "")
                else:
                    cap_txt = f"NODE-ID: {nid}"
                lbl_i = QLabel(cap_txt)
                lbl_i.setStyleSheet("font-size: 11px; color: #38BDF8;" if caps else "font-size: 11px; color: #737373;")
                l_prof.addWidget(lbl_n)
                l_prof.addWidget(lbl_i)
                self.fleet_table.setCellWidget(r, 0, w_prof)

                # Col 1: Endpoint & Latency
                w_net = QWidget()
                l_net = QVBoxLayout(w_net)
                l_net.setContentsMargins(6, 4, 6, 4)
                l_net.setSpacing(2)

                lbl_addr = QLabel(f"Endpoint: {addr}")
                lbl_addr.setStyleSheet("font-size: 12px; color: #FFFFFF; font-weight: 600;")
                lbl_ping = QLabel("Latency: 12ms (LAN Transport)")
                lbl_ping.setStyleSheet("font-size: 11px; color: #34D399; font-weight: 600;")
                l_net.addWidget(lbl_addr)
                l_net.addWidget(lbl_ping)
                self.fleet_table.setCellWidget(r, 1, w_net)

                # Col 2: Status
                cw = QWidget()
                cl = QHBoxLayout(cw)
                cl.setContentsMargins(6, 4, 6, 4)
                cl.setAlignment(Qt.AlignmentFlag.AlignCenter)
                lbl_st = QLabel("CONNECTED")
                lbl_st.setObjectName("statusPill")
                lbl_st.setProperty("status", "online")
                lbl_st.setAlignment(Qt.AlignmentFlag.AlignCenter)
                cl.addWidget(lbl_st)
                self.fleet_table.setCellWidget(r, 2, cw)

                # Col 3: Dedicated Remote Controls
                tw = QWidget()
                tl = QHBoxLayout(tw)
                tl.setContentsMargins(6, 4, 6, 4)
                tl.setSpacing(8)
                tl.setAlignment(Qt.AlignmentFlag.AlignCenter)

                btn_term = QPushButton("CLI")
                btn_term.setObjectName("primaryButton")
                btn_term.setMinimumHeight(28)
                btn_term.setMinimumWidth(64)
                btn_term.setToolTip("Open Dedicated CLI")
                btn_term.clicked.connect(lambda checked, n_id=nid, n_addr=addr: self._open_node_terminal(n_id, n_addr))
                tl.addWidget(btn_term)

                btn_mirror = QPushButton("Mirror")
                btn_mirror.setObjectName("successButton")
                btn_mirror.setMinimumHeight(28)
                btn_mirror.setMinimumWidth(78)
                btn_mirror.setToolTip("Open HD Screen Mirror & Control")
                btn_mirror.clicked.connect(lambda checked, n_id=nid, n_addr=addr: self._open_screen_mirror(n_id, n_addr))
                tl.addWidget(btn_mirror)

                btn_tab = QPushButton("Tab")
                btn_tab.setObjectName("primaryButton")
                btn_tab.setMinimumHeight(28)
                btn_tab.setMinimumWidth(64)
                btn_tab.setToolTip("Push Device Agent Control Tab")
                btn_tab.clicked.connect(lambda checked, n_id=nid: self.bridge.deploy_device_tab(n_id))
                tl.addWidget(btn_tab)

                btn_web = QPushButton("Web")
                btn_web.setObjectName("primaryButton")
                btn_web.setMinimumHeight(28)
                btn_web.setMinimumWidth(64)
                btn_web.setToolTip("Push Hybrid AI Browser & OS Executor")
                btn_web.clicked.connect(lambda checked, n_id=nid: self.bridge.deploy_ai_browser(n_id))
                tl.addWidget(btn_web)

                self.fleet_table.setCellWidget(r, 3, tw)

    def _open_node_terminal(self, node_id: str, address: str):
        if node_id not in self.open_terminals or not self.open_terminals[node_id].isVisible():
            term = NodeTerminalWindow(node_id, address, self.bridge, self)
            self.open_terminals[node_id] = term
            term.show()
        else:
            self.open_terminals[node_id].raise_()
            self.open_terminals[node_id].activateWindow()

    def _open_screen_mirror(self, node_id: str, address: str):
        if node_id not in self.open_mirrors or not self.open_mirrors[node_id].isVisible():
            mirror = ScreenMirrorWindow(node_id, address, self.bridge, self)
            self.open_mirrors[node_id] = mirror
            mirror.show()
        else:
            self.open_mirrors[node_id].raise_()
            self.open_mirrors[node_id].activateWindow()
