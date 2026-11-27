import sys
import os
sys.path.insert(0, os.path.abspath("."))
import gui_pyqt.qt_compat
from PyQt6.QtWidgets import QApplication, QLabel
from PyQt6.QtGui import QFont, QFontInfo

app = QApplication(sys.argv)
app_font = QFont("Segoe UI Variable Text")
if not app_font.exactMatch():
    app_font = QFont("Segoe UI")
app_font.setPointSize(10)
app.setFont(app_font)

lbl = QLabel("Test Text")
info = QFontInfo(lbl.font())
print("Label family:", info.family())
print("Label pointSize:", info.pointSize())
print("Label pixelSize:", info.pixelSize())
print("Label exactMatch:", info.exactMatch())

# Now load stylesheet
with open("gui_pyqt/styles/fluent_light.qss", "r") as f:
    app.setStyleSheet(f.read())

info2 = QFontInfo(lbl.font())
print("\nAfter stylesheet:")
print("Label family:", info2.family())
print("Label pointSize:", info2.pointSize())
print("Label pixelSize:", info2.pixelSize())

# Now test a label with #telemetryLabel
lbl_tele = QLabel("TELEMETRY")
lbl_tele.setObjectName("telemetryLabel")
lbl_tele.setStyleSheet("") # trigger qss
info3 = QFontInfo(lbl_tele.font())
print("\nTelemetry label:")
print("Telemetry family:", info3.family())
print("Telemetry pointSize:", info3.pointSize())

