"""
Unified Qt Compatibility Layer (PyQt5 & PyQt6)
Enables seamless execution on systems with either PyQt5 or PyQt6.
"""

import sys
import types

QT_VERSION = None

# Attempt PyQt6 first; fallback to PyQt5 if PyQt6 or its DLLs fail
try:
    import PyQt6.QtCore
    import PyQt6.QtGui
    import PyQt6.QtWidgets
    from PyQt6 import QtCore, QtGui, QtWidgets
    from PyQt6.QtCore import Qt, QThread, pyqtSignal, QTimer
    from PyQt6.QtWidgets import (
        QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
        QLabel, QPushButton, QLineEdit, QComboBox, QFrame, QMessageBox,
        QStackedWidget, QTableWidget, QTableWidgetItem, QHeaderView,
        QPlainTextEdit, QTextEdit, QSplitter, QProgressBar, QFileDialog,
        QDialog, QFormLayout, QSpinBox, QDoubleSpinBox, QInputDialog
    )
    from PyQt6.QtGui import QIcon, QFont
    QT_VERSION = 6
except Exception:
    import PyQt5.QtCore
    import PyQt5.QtGui
    import PyQt5.QtWidgets
    from PyQt5 import QtCore, QtGui, QtWidgets
    from PyQt5.QtCore import Qt, QThread, pyqtSignal, QTimer
    from PyQt5.QtWidgets import (
        QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
        QLabel, QPushButton, QLineEdit, QComboBox, QFrame, QMessageBox,
        QStackedWidget, QTableWidget, QTableWidgetItem, QHeaderView,
        QPlainTextEdit, QTextEdit, QSplitter, QProgressBar, QFileDialog,
        QDialog, QFormLayout, QSpinBox, QDoubleSpinBox, QInputDialog
    )
    from PyQt5.QtGui import QIcon, QFont
    QT_VERSION = 5

    # PyQt6 Enum & Method Compatibility Shims for PyQt5
    if not hasattr(Qt, "AlignmentFlag"):
        Qt.AlignmentFlag = Qt
    if not hasattr(Qt, "ItemDataRole"):
        Qt.ItemDataRole = Qt
    if not hasattr(Qt, "Orientation"):
        Qt.Orientation = Qt
    if not hasattr(Qt, "GlobalColor"):
        Qt.GlobalColor = Qt
    if not hasattr(Qt, "Key"):
        Qt.Key = Qt
    if not hasattr(Qt, "KeyboardModifier"):
        Qt.KeyboardModifier = Qt
    if not hasattr(QLineEdit, "EchoMode"):
        QLineEdit.EchoMode = QLineEdit
    if not hasattr(QHeaderView, "ResizeMode"):
        QHeaderView.ResizeMode = QHeaderView
    if not hasattr(QTableWidget, "SelectionBehavior"):
        QTableWidget.SelectionBehavior = QTableWidget
    if not hasattr(QTableWidget, "SelectionMode"):
        QTableWidget.SelectionMode = QTableWidget
    if not hasattr(QTextEdit, "MoveOperation"):
        class _MoveOp:
            End = QtGui.QTextCursor.End
        QTextEdit.MoveOperation = _MoveOp
    if not hasattr(QApplication, "exec"):
        QApplication.exec = QApplication.exec_

    # Inject into sys.modules so `from PyQt6.QtWidgets import ...` transparently succeeds
    p6 = types.ModuleType("PyQt6")
    p6.QtCore = QtCore
    p6.QtGui = QtGui
    p6.QtWidgets = QtWidgets
    sys.modules["PyQt6"] = p6
    sys.modules["PyQt6.QtCore"] = QtCore
    sys.modules["PyQt6.QtGui"] = QtGui
    sys.modules["PyQt6.QtWidgets"] = QtWidgets
