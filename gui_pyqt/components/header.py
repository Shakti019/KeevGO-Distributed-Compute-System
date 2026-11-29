import os
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QIcon


class HeaderBar(QFrame):
    """
    Top Navigation & Telemetry Rail with clean enterprise standards (no emojis).
    """
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("headerContainer")
        self.setFixedHeight(50)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(18, 6, 18, 6)
        layout.setSpacing(12)

        # 1. App Brand Icon & Title (Clean KeevGO)
        icon_path = os.path.abspath(
            os.path.join(os.path.dirname(__file__), "..", "..", "assets", "icon.ico")
        )
        if os.path.exists(icon_path):
            self.brand_icon = QLabel()
            self.brand_icon.setFixedSize(24, 24)
            self.brand_icon.setPixmap(QIcon(icon_path).pixmap(24, 24))
            layout.addWidget(self.brand_icon)

        self.title_label = QLabel()
        self.title_label.setObjectName("appTitle")
        self.title_label.setTextFormat(Qt.TextFormat.RichText)
        self.title_label.setText(
            '<span style="color: #FFFFFF; font-weight: 800; font-size: 17px; letter-spacing: -0.02em;">KeevGO</span>'
        )
        layout.addWidget(self.title_label)

        # 2. Live Socket Transport Pill
        self.status_badge = QLabel("LAN: OFFLINE")
        self.status_badge.setObjectName("statusPill")
        self.status_badge.setProperty("status", "offline")
        layout.addWidget(self.status_badge)

        # 3. Master Token Auth Badge
        self.auth_badge = QLabel("TOKEN: VERIFIED SHA-256")
        self.auth_badge.setObjectName("statusPill")
        self.auth_badge.setProperty("status", "online")
        layout.addWidget(self.auth_badge)

        layout.addStretch()

        # 4. Telemetry Search Bar
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search cluster nodes, channels, logs...")
        self.search_input.setFixedWidth(280)
        layout.addWidget(self.search_input)

        # 5. Professional Enterprise Master Admin Avatar Badge (No emoji)
        self.user_avatar = QLabel("ADMIN")
        self.user_avatar.setObjectName("avatarBadge")
        self.user_avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.user_avatar.setToolTip("SHAC Swarm Master Administrator")
        layout.addWidget(self.user_avatar)

    def update_status(self, is_running: bool, endpoint: str = ""):
        if is_running:
            ep_text = endpoint if endpoint else "0.0.0.0:8765"
            self.status_badge.setText(f"LAN: {ep_text} | TCP ACTIVE")
            self.status_badge.setProperty("status", "online")
        else:
            self.status_badge.setText("LAN: OFFLINE")
            self.status_badge.setProperty("status", "offline")
        
        self.status_badge.style().unpolish(self.status_badge)
        self.status_badge.style().polish(self.status_badge)
