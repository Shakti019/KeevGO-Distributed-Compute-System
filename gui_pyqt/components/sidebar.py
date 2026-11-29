from PyQt6.QtWidgets import QFrame, QVBoxLayout, QHBoxLayout, QPushButton, QLabel
from PyQt6.QtCore import pyqtSignal, Qt


class Sidebar(QFrame):
    """
    Control Plane Navigation Dock with pure enterprise typography (no emojis).
    """
    page_changed = pyqtSignal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("sidebarContainer")
        self.setMinimumWidth(210)
        self.setMaximumWidth(245)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 18, 14, 16)
        layout.setSpacing(5)

        # Category Header (Uppercase Monospace Tracking)
        section_lbl = QLabel("CONTROL PLANE NAVIGATION")
        section_lbl.setObjectName("sidebarSectionTitle")
        section_lbl.setContentsMargins(8, 0, 0, 8)
        layout.addWidget(section_lbl)

        # Pure Enterprise Navigation Buttons (No emojis)
        self.buttons = []
        nav_items = [
            ("Swarm Fleet && Gateway", 0),
            ("Distributed Compute Studio", 1),
            ("Audit && Console Logs", 2),
            ("Multi-Screen Wall", 3),
        ]

        for text, index in nav_items:
            btn = QPushButton(text)
            btn.setObjectName("navButton")
            btn.setCheckable(True)
            btn.clicked.connect(lambda checked, idx=index: self._select_page(idx))
            layout.addWidget(btn)
            self.buttons.append((btn, index))

        layout.addStretch()

        # Bottom System Mode Card
        bottom_card = QFrame()
        bottom_card.setObjectName("cardSurfaceMuted")
        card_layout = QVBoxLayout(bottom_card)
        card_layout.setContentsMargins(12, 10, 12, 10)
        card_layout.setSpacing(6)

        row1 = QHBoxLayout()
        lbl1 = QLabel("SECURITY")
        lbl1.setObjectName("statLabel")
        val1 = QLabel("AIR-GAPPED")
        val1.setStyleSheet("color: #4ADE80; font-size: 11px; font-weight: 700;")
        row1.addWidget(lbl1)
        row1.addStretch()
        row1.addWidget(val1)
        card_layout.addLayout(row1)

        row2 = QHBoxLayout()
        lbl2 = QLabel("ENGINE")
        lbl2.setObjectName("statLabel")
        val2 = QLabel("HYPER-THREAD")
        val2.setStyleSheet("color: #FACC15; font-size: 11px; font-weight: 700;")
        row2.addWidget(lbl2)
        row2.addStretch()
        row2.addWidget(val2)
        card_layout.addLayout(row2)

        layout.addWidget(bottom_card)

        # Default select index 0
        self._select_page(0)

    def _select_page(self, index: int):
        for btn, idx in self.buttons:
            is_active = (idx == index)
            btn.setChecked(is_active)
            btn.setProperty("active", "true" if is_active else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)

        self.page_changed.emit(index)
