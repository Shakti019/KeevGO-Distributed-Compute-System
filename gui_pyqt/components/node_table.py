from PyQt6.QtWidgets import QTableWidget, QTableWidgetItem, QHeaderView, QWidget, QHBoxLayout, QPushButton, QLabel, QVBoxLayout
from PyQt6.QtCore import pyqtSignal, Qt


class NodeTableWidget(QTableWidget):
    """
    Elevated table showing active and pending swarm nodes in Enterprise Clean Style (no emojis).
    """
    approve_requested = pyqtSignal(str)
    reject_requested = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setColumnCount(4)
        self.setHorizontalHeaderLabels(["Node & Device Profile", "Network Endpoint", "Gateway Status", "Consent Actions"])
        
        self.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.verticalHeader().setVisible(False)
        self.verticalHeader().setDefaultSectionSize(48)
        self.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)

    def populate(self, active_nodes: list, pending_nodes: list):
        total = len(active_nodes) + len(pending_nodes)
        self.setRowCount(total)

        row = 0
        for node in pending_nodes:
            self._set_row(row, node["id"], node["addr"], "pending", is_pending=True, display_name=node.get("name", ""))
            row += 1

        for node in active_nodes:
            self._set_row(row, node["id"], node["addr"], "online", is_pending=False, display_name=node.get("name", ""))
            row += 1

    def _set_row(self, row: int, node_id: str, address: str, status_str: str, is_pending: bool, display_name: str = ""):
        # Col 0: Profile
        w_prof = QWidget()
        l_prof = QVBoxLayout(w_prof)
        l_prof.setContentsMargins(6, 4, 6, 4)
        l_prof.setSpacing(2)

        name_str = display_name if display_name else node_id
        lbl_name = QLabel(name_str)
        lbl_name.setStyleSheet("font-size: 13px; font-weight: 700; color: #FFFFFF;")
        
        id_display = f"REQ-ID: {node_id[:12]}..." if is_pending else f"NODE-ID: {node_id}"
        lbl_id = QLabel(id_display)
        lbl_id.setStyleSheet("font-size: 11px; color: #737373;")
        
        l_prof.addWidget(lbl_name)
        l_prof.addWidget(lbl_id)
        self.setCellWidget(row, 0, w_prof)

        # Col 1: Address
        item_addr = QTableWidgetItem(address)
        item_addr.setTextAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        self.setItem(row, 1, item_addr)

        # Col 2: Status Pill
        status_lbl = QLabel("PENDING" if is_pending else "CONNECTED")
        status_lbl.setObjectName("statusPill")
        status_lbl.setProperty("status", "pending" if is_pending else "online")
        status_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        container = QWidget()
        l = QHBoxLayout(container)
        l.setContentsMargins(6, 4, 6, 4)
        l.setAlignment(Qt.AlignmentFlag.AlignCenter)
        l.addWidget(status_lbl)
        self.setCellWidget(row, 2, container)

        # Col 3: Actions
        action_widget = QWidget()
        action_layout = QHBoxLayout(action_widget)
        action_layout.setContentsMargins(6, 4, 6, 4)
        action_layout.setSpacing(8)
        action_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        if is_pending:
            btn_allow = QPushButton("Approve")
            btn_allow.setObjectName("successButton")
            btn_allow.setMinimumHeight(30)
            btn_allow.setMinimumWidth(80)
            btn_allow.clicked.connect(lambda checked, nid=node_id: self.approve_requested.emit(nid))
            action_layout.addWidget(btn_allow)

            btn_reject = QPushButton("Reject")
            btn_reject.setObjectName("dangerButton")
            btn_reject.setMinimumHeight(30)
            btn_reject.setMinimumWidth(70)
            btn_reject.clicked.connect(lambda checked, nid=node_id: self.reject_requested.emit(nid))
            action_layout.addWidget(btn_reject)
        else:
            lbl_accepted = QLabel("Accepted Replicate")
            lbl_accepted.setStyleSheet("color: #10B981; font-weight: 700; font-size: 11px;")
            action_layout.addWidget(lbl_accepted)

        self.setCellWidget(row, 3, action_widget)
