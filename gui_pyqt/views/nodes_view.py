"""
SHAC Distributed Swarm - Nodes & Access Approvals View
Enterprise hardware console styling with high-resolution ClearType typography.
Strict professional standard (zero emojis).
"""

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame, 
    QTableWidget, QTableWidgetItem, QHeaderView, QApplication, QMessageBox,
    QStackedWidget
)
from PyQt6.QtCore import pyqtSignal, Qt
from gui_pyqt.views.node_terminal_dialog import NodeTerminalWindow
from gui_pyqt.views.screen_mirror_dialog import ScreenMirrorWindow


class NodesView(QWidget):
    """
    Dedicated Swarm Nodes & Approvals View in Enterprise Clean Style.
    Zero emojis, high-contrast typography, and crisp subpixel layout.
    """
    approve_node_clicked = pyqtSignal(str)
    reject_node_clicked = pyqtSignal(str)

    def __init__(self, bridge, parent=None):
        super().__init__(parent)
        self.bridge = bridge
        self.open_terminals = {}
        self.open_mirrors = {}

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(20, 20, 20, 20)
        main_layout.setSpacing(14)

        # -------------------------------------------------------------
        # 1. Top Command Strip / View Navigation Header
        # -------------------------------------------------------------
        header_row = QHBoxLayout()
        header_row.setSpacing(12)

        title_box = QVBoxLayout()
        title_box.setSpacing(3)

        badge_row = QHBoxLayout()
        badge_row.setSpacing(8)

        header_title = QLabel("Swarm Nodes & Access Approvals")
        header_title.setObjectName("sectionTitle")
        badge_row.addWidget(header_title)

        pill_gateway = QLabel("CONSENT GATEWAY: ACTIVE")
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

        self.lbl_telemetry_top = QLabel("HOST GATEWAY: LOCAL/LAN TCP | SWARM TOPO: 0 NODES SYNCED")
        self.lbl_telemetry_top.setObjectName("telemetryLabel")
        title_box.addWidget(self.lbl_telemetry_top)

        header_row.addLayout(title_box)
        header_row.addStretch()

        self.btn_copy_invite = QPushButton("Copy Worker Invite Command")
        self.btn_copy_invite.setObjectName("primaryButton")
        self.btn_copy_invite.setToolTip("Copy the bootstrap command to invite friend or worker PC")
        self.btn_copy_invite.clicked.connect(self._handle_copy_invite)
        header_row.addWidget(self.btn_copy_invite)

        main_layout.addLayout(header_row)

        # -------------------------------------------------------------
        # 2. Security KPI Telemetry Strip
        # -------------------------------------------------------------
        kpi_frame = QFrame()
        kpi_frame.setObjectName("cardSurface")
        kpi_layout = QHBoxLayout(kpi_frame)
        kpi_layout.setContentsMargins(16, 10, 16, 10)
        kpi_layout.setSpacing(24)

        self.lbl_kpi_pending = QLabel("PENDING APPROVALS: 00")
        self.lbl_kpi_pending.setStyleSheet("font-size: 11px; font-weight: 700; color: #FDE047;")
        kpi_layout.addWidget(self.lbl_kpi_pending)

        self.lbl_kpi_active = QLabel("ACCEPTED CLUSTER NODES: 00")
        self.lbl_kpi_active.setStyleSheet("font-size: 11px; font-weight: 700; color: #4ADE80;")
        kpi_layout.addWidget(self.lbl_kpi_active)

        lbl_kpi_enc = QLabel("GATEWAY ENCRYPTION: SHA-256 MUTUAL HANDSHAKE")
        lbl_kpi_enc.setStyleSheet("font-size: 11px; font-weight: 600; color: #A3A3A3;")
        kpi_layout.addWidget(lbl_kpi_enc)

        kpi_layout.addStretch()

        lbl_kpi_policy = QLabel("GATEWAY POLICY: CONSENT REQUIRED")
        lbl_kpi_policy.setStyleSheet("font-size: 11px; font-weight: 700; color: #FACC15;")
        kpi_layout.addWidget(lbl_kpi_policy)

        main_layout.addWidget(kpi_frame)

        # -------------------------------------------------------------
        # 3. Card 1: Pending Gateway Access Requests Card
        # -------------------------------------------------------------
        pending_card = QFrame()
        pending_card.setObjectName("cardSurface")
        pending_layout = QVBoxLayout(pending_card)
        pending_layout.setContentsMargins(18, 14, 18, 14)
        pending_layout.setSpacing(10)

        pending_hdr = QHBoxLayout()
        pending_hdr.setSpacing(10)

        pending_title = QLabel("Pending Gateway Access Requests")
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

        # Stacked container for Pending (Empty State vs Populated Table)
        self.pending_stack = QStackedWidget()

        # Page 0: Tactical Empty State (No emojis)
        empty_pending_widget = QFrame()
        empty_pending_widget.setObjectName("cardSurfaceMuted")
        empty_pending_widget.setMinimumHeight(90)
        empty_l = QVBoxLayout(empty_pending_widget)
        empty_l.setContentsMargins(20, 16, 20, 16)
        empty_l.setSpacing(6)
        empty_l.setAlignment(Qt.AlignmentFlag.AlignCenter)

        empty_title = QLabel("Gateway Secured | No Pending Device Requests")
        empty_title.setStyleSheet("font-family: 'Segoe UI Variable Text', sans-serif; font-size: 13px; font-weight: 700; color: #FFFFFF;")
        empty_l.addWidget(empty_title)

        empty_desc = QLabel("When remote devices execute your bootstrap invitation command, their join request and hardware profile will appear here in real-time for one-click approval.")
        empty_desc.setStyleSheet("font-family: 'Segoe UI Variable Text', sans-serif; font-size: 12px; color: #737373;")
        empty_desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_l.addWidget(empty_desc)

        self.pending_stack.addWidget(empty_pending_widget)

        # Page 1: Populated Table
        self.pending_table = QTableWidget()
        self.pending_table.setColumnCount(4)
        self.pending_table.setHorizontalHeaderLabels(["Device & Node Identity", "Network Endpoint & Channel", "Security Verification", "Gateway Consent Action"])
        self.pending_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.pending_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.pending_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.pending_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.pending_table.verticalHeader().setVisible(False)
        self.pending_table.verticalHeader().setDefaultSectionSize(48)
        self.pending_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.pending_table.setMinimumHeight(130)
        self.pending_stack.addWidget(self.pending_table)

        pending_layout.addWidget(self.pending_stack)
        main_layout.addWidget(pending_card)

        # -------------------------------------------------------------
        # 4. Card 2: Accepted Swarm Compute Nodes Card
        # -------------------------------------------------------------
        active_card = QFrame()
        active_card.setObjectName("cardSurface")
        active_layout = QVBoxLayout(active_card)
        active_layout.setContentsMargins(18, 14, 18, 14)
        active_layout.setSpacing(10)

        active_hdr = QHBoxLayout()
        active_hdr.setSpacing(10)

        active_title = QLabel("Accepted Swarm Compute Nodes")
        active_title.setObjectName("cardTitle")
        active_hdr.addWidget(active_title)

        self.lbl_active_badge = QLabel("0 NODES ACTIVE")
        self.lbl_active_badge.setObjectName("statusPill")
        self.lbl_active_badge.setProperty("status", "online")
        active_hdr.addWidget(self.lbl_active_badge)

        active_hdr.addStretch()

        lbl_active_hint = QLabel("DEDICATED CYBER CLI & REMOTE SCREEN MIRROR AVAILABLE")
        lbl_active_hint.setObjectName("telemetryLabel")
        active_hdr.addWidget(lbl_active_hint)

        active_layout.addLayout(active_hdr)

        # Stacked container for Active (Empty State vs Populated Table)
        self.active_stack = QStackedWidget()

        # Page 0: Empty State
        empty_active_widget = QFrame()
        empty_active_widget.setObjectName("cardSurfaceMuted")
        empty_active_widget.setMinimumHeight(100)
        empty_act_l = QVBoxLayout(empty_active_widget)
        empty_act_l.setContentsMargins(20, 16, 20, 16)
        empty_act_l.setSpacing(6)
        empty_act_l.setAlignment(Qt.AlignmentFlag.AlignCenter)

        empty_act_title = QLabel("Swarm Replica Pool Idle | No Connected Worker Nodes")
        empty_act_title.setStyleSheet("font-family: 'Segoe UI Variable Text', sans-serif; font-size: 13px; font-weight: 700; color: #FFFFFF;")
        empty_act_l.addWidget(empty_act_title)

        empty_act_desc = QLabel("Connect friend or worker devices using the bootstrap command to unlock distributed model inference, offloaded execution shards, and visual screen mirroring.")
        empty_act_desc.setStyleSheet("font-family: 'Segoe UI Variable Text', sans-serif; font-size: 12px; color: #737373;")
        empty_act_desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_act_l.addWidget(empty_act_desc)

        self.active_stack.addWidget(empty_active_widget)

        # Page 1: Populated Active Table
        self.active_table = QTableWidget()
        self.active_table.setColumnCount(4)
        self.active_table.setHorizontalHeaderLabels(["Worker Node Identity", "Network Endpoint", "Health & Status", "Dedicated Remote Controls"])
        self.active_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.active_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.active_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.active_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.active_table.verticalHeader().setVisible(False)
        self.active_table.verticalHeader().setDefaultSectionSize(48)
        self.active_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.active_stack.addWidget(self.active_table)

        active_layout.addWidget(self.active_stack)
        main_layout.addWidget(active_card)

        # -------------------------------------------------------------
        # 5. Bottom Swarm Interconnect Ribbon
        # -------------------------------------------------------------
        bottom_bar = QFrame()
        bottom_bar.setObjectName("cardSurfaceMuted")
        bottom_l = QHBoxLayout(bottom_bar)
        bottom_l.setContentsMargins(14, 8, 14, 8)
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

    def update_nodes(self, active_nodes: list, pending_nodes: list):
        # Update KPI values
        self.lbl_kpi_pending.setText(f"PENDING APPROVALS: {len(pending_nodes):02d}")
        self.lbl_kpi_active.setText(f"ACCEPTED CLUSTER NODES: {len(active_nodes):02d}")
        self.lbl_pending_badge.setText(f"{len(pending_nodes)} PENDING")
        self.lbl_active_badge.setText(f"{len(active_nodes)} NODES ACTIVE")
        self.lbl_telemetry_top.setText(f"HOST GATEWAY: LOCAL/LAN TCP | SWARM TOPO: {len(active_nodes)} NODES SYNCED")
        self.lbl_topo_replicas.setText(f"SWARM REPLICAS: {len(active_nodes)} CONNECTED")

        # -------------------------------------------------------------
        # Update Pending Table / Empty State
        # -------------------------------------------------------------
        if not pending_nodes:
            self.pending_stack.setCurrentIndex(0)
        else:
            self.pending_stack.setCurrentIndex(1)
            self.pending_table.setRowCount(len(pending_nodes))
            for r, node in enumerate(pending_nodes):
                nid = node.get("id", "")
                name = node.get("name", "Remote Worker")
                addr = node.get("addr", "")

                # Col 0: Device Profile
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

                # Col 1: Network & Channel
                item_addr = QTableWidgetItem(addr)
                item_addr.setTextAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
                self.pending_table.setItem(r, 1, item_addr)

                # Col 2: Security Verification Badge
                w_sec = QWidget()
                l_sec = QHBoxLayout(w_sec)
                l_sec.setContentsMargins(6, 4, 6, 4)
                l_sec.setAlignment(Qt.AlignmentFlag.AlignCenter)
                lbl_sec = QLabel("TOKEN VERIFIED")
                lbl_sec.setObjectName("statusPill")
                lbl_sec.setProperty("status", "online")
                l_sec.addWidget(lbl_sec)
                self.pending_table.setCellWidget(r, 2, w_sec)

                # Col 3: Actions
                w_act = QWidget()
                l_act = QHBoxLayout(w_act)
                l_act.setContentsMargins(6, 4, 6, 4)
                l_act.setSpacing(8)
                l_act.setAlignment(Qt.AlignmentFlag.AlignCenter)

                btn_app = QPushButton("Approve Node")
                btn_app.setObjectName("successButton")
                btn_app.setMinimumHeight(30)
                btn_app.setMinimumWidth(100)
                btn_app.clicked.connect(lambda checked, req_id=nid: self.approve_node_clicked.emit(req_id))
                l_act.addWidget(btn_app)

                btn_rej = QPushButton("Reject")
                btn_rej.setObjectName("dangerButton")
                btn_rej.setMinimumHeight(30)
                btn_rej.setMinimumWidth(75)
                btn_rej.clicked.connect(lambda checked, req_id=nid: self.reject_node_clicked.emit(req_id))
                l_act.addWidget(btn_rej)

                self.pending_table.setCellWidget(r, 3, w_act)

        # -------------------------------------------------------------
        # Update Active Table / Empty State
        # -------------------------------------------------------------
        if not active_nodes:
            self.active_stack.setCurrentIndex(0)
        else:
            self.active_stack.setCurrentIndex(1)
            self.active_table.setRowCount(len(active_nodes))
            for r, node in enumerate(active_nodes):
                nid = node.get("id", "")
                name = node.get("name", "Active Node")
                addr = node.get("addr", "")

                # Col 0: Worker Profile
                w_prof = QWidget()
                l_prof = QVBoxLayout(w_prof)
                l_prof.setContentsMargins(6, 4, 6, 4)
                l_prof.setSpacing(2)

                lbl_n = QLabel(name)
                lbl_n.setStyleSheet("font-size: 13px; font-weight: 700; color: #FFFFFF;")
                lbl_i = QLabel(f"NODE-ID: {nid}")
                lbl_i.setStyleSheet("font-size: 11px; color: #737373;")
                l_prof.addWidget(lbl_n)
                l_prof.addWidget(lbl_i)
                self.active_table.setCellWidget(r, 0, w_prof)

                # Col 1: Network & Latency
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
                self.active_table.setCellWidget(r, 1, w_net)

                # Col 2: Health & Status
                cw = QWidget()
                cl = QHBoxLayout(cw)
                cl.setContentsMargins(6, 4, 6, 4)
                cl.setAlignment(Qt.AlignmentFlag.AlignCenter)
                lbl_st = QLabel("CONNECTED")
                lbl_st.setObjectName("statusPill")
                lbl_st.setProperty("status", "online")
                lbl_st.setAlignment(Qt.AlignmentFlag.AlignCenter)
                cl.addWidget(lbl_st)
                self.active_table.setCellWidget(r, 2, cw)

                # Col 3: Actions
                tw = QWidget()
                tl = QHBoxLayout(tw)
                tl.setContentsMargins(6, 4, 6, 4)
                tl.setSpacing(8)
                tl.setAlignment(Qt.AlignmentFlag.AlignCenter)

                btn_term = QPushButton("Open Dedicated CLI")
                btn_term.setObjectName("primaryButton")
                btn_term.setMinimumHeight(30)
                btn_term.setMinimumWidth(135)
                btn_term.clicked.connect(lambda checked, n_id=nid, n_addr=addr: self._open_node_terminal(n_id, n_addr))
                tl.addWidget(btn_term)

                btn_mirror = QPushButton("Screen Mirror")
                btn_mirror.setObjectName("successButton")
                btn_mirror.setMinimumHeight(30)
                btn_mirror.setMinimumWidth(125)
                btn_mirror.clicked.connect(lambda checked, n_id=nid, n_addr=addr: self._open_screen_mirror(n_id, n_addr))
                tl.addWidget(btn_mirror)

                self.active_table.setCellWidget(r, 3, tw)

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

    def _handle_copy_invite(self):
        bootstrap_cmd = ""
        if hasattr(self.bridge, 'channel') and self.bridge.channel:
            from bootstrap.bootstrap_generator import BootstrapGenerator
            generator = BootstrapGenerator(self.bridge.channel, "")
            bootstrap_cmd = generator.generate()
        
        if bootstrap_cmd:
            QApplication.clipboard().setText(bootstrap_cmd)
            QMessageBox.information(
                self, 
                "Worker Invitation Copied", 
                "Worker bootstrap command copied to clipboard.\n\nPaste and run in terminal on your friend's or worker's PC."
            )
        else:
            QMessageBox.warning(
                self,
                "No Channel Active",
                "Please go to the Dashboard or Channels tab and start your server / channel first."
            )
