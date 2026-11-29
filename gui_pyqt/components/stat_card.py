from PyQt6.QtWidgets import QFrame, QVBoxLayout, QLabel, QSizePolicy


class StatCard(QFrame):
    """
    Tactile KPI metric card widget matching context/DESIGN.md.
    """
    def __init__(self, title: str, initial_value: str = "0", parent=None):
        super().__init__(parent)
        self.setObjectName("cardSurface")
        self.setMinimumHeight(88)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(4)

        self.title_label = QLabel(title.upper())
        self.title_label.setObjectName("statLabel")
        layout.addWidget(self.title_label)

        self.value_label = QLabel(initial_value)
        self.value_label.setObjectName("statValue")
        self.value_label.setWordWrap(False)
        layout.addWidget(self.value_label)

    def set_value(self, value: str):
        self.value_label.setText(value)
