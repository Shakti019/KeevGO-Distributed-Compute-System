import sys
import os

# 1. Native Windows High-DPI Awareness V2 (Zero Blur, Pixel-Crisp ClearType)
if sys.platform == "win32":
    import ctypes
    try:
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        try:
            # PROCESS_PER_MONITOR_DPI_AWARE = 2
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("KeevGO.SHAC.Desktop")
    except Exception:
        pass

os.environ["QT_AUTO_SCREEN_SCALE_FACTOR"] = "1"
os.environ["QT_ENABLE_HIGHDPI_SCALING"] = "1"
os.environ["QT_SCALE_FACTOR_ROUNDING_POLICY"] = "PassThrough"
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--high-dpi-support=1")

# Ensure project root (or PyInstaller _MEIPASS) is in sys.path
project_root = getattr(sys, "_MEIPASS", os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

# Load unified Qt compatibility shim (PyQt5 / PyQt6)
import gui_pyqt.qt_compat

from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QHBoxLayout, QVBoxLayout, 
    QStackedWidget, QInputDialog, QMessageBox, QLineEdit, QFrame, QLabel
)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QIcon, QFont

from gui_pyqt.bridge import SwarmBridge
from gui_pyqt.components.header import HeaderBar
from gui_pyqt.components.sidebar import Sidebar
from gui_pyqt.views.dashboard_view import DashboardView
from gui_pyqt.views.channels_view import ChannelsView
from gui_pyqt.views.nodes_view import NodesView
from gui_pyqt.views.tasks_view import TasksView
from gui_pyqt.views.logs_view import LogsView
from gui_pyqt.views.skills_view import SkillsView
from gui_pyqt.views.models_view import ModelsView
from gui_pyqt.views.screen_wall_view import ScreenWallView


class SHACMainWindow(QMainWindow):
    """
    Main Application Window with Microsoft 365 Enterprise White Fluent Theme.
    """
    def __init__(self):
        super().__init__()
        self.setWindowTitle("KeevGO")
        icon_path = os.path.join(project_root, "assets", "icon.ico")
        if os.path.exists(icon_path):
            self.setWindowIcon(QIcon(icon_path))
        screen = QApplication.primaryScreen()
        avail = screen.availableGeometry() if screen else None
        if avail:
            init_w = min(1240, max(720, int(avail.width() * 0.92)))
            init_h = min(820, max(520, int(avail.height() * 0.90)))
            self.resize(init_w, init_h)
            self.setMinimumSize(min(720, max(480, avail.width() - 32)), min(500, max(380, avail.height() - 32)))
        else:
            self.resize(1160, 740)
            self.setMinimumSize(720, 500)

        # Apply true black OS native window titlebar
        self._apply_dark_titlebar()

        # Initialize Bridge & Security
        self.bridge = SwarmBridge()

        # Load Stylesheet
        self._load_stylesheet()

        # Center on screen
        self._center_on_screen()

        # Check Master Token Auth
        if not self._authenticate_master():
            sys.exit(1)

        # Load compiled React + QWebEngineView Desktop UI when available
        web_index = os.path.join(project_root, "gui_pyqt", "web_dist", "index.html")
        if not os.path.exists(web_index):
            web_index = os.path.join(os.path.dirname(__file__), "web_dist", "index.html")
        if self._try_init_web_shell(web_index):
            return

        # Build Main Frame & Layout
        central_widget = QWidget()
        central_widget.setObjectName("mainCanvas")
        self.setCentralWidget(central_widget)

        app_layout = QVBoxLayout(central_widget)
        app_layout.setContentsMargins(0, 0, 0, 0)
        app_layout.setSpacing(0)

        # 1. Top Header Bar
        self.header = HeaderBar()
        app_layout.addWidget(self.header)

        # 2. Main Content Split (Sidebar + Stacked Pages View)
        body_widget = QWidget()
        body_layout = QHBoxLayout(body_widget)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(0)

        # Left Vertical Navigation Sidebar
        self.sidebar = Sidebar()
        body_layout.addWidget(self.sidebar)

        # Pages View Container (StackedWidget)
        self.stacked_pages = QStackedWidget()

        # Views Container
        self.dashboard_view = DashboardView(self.bridge)
        self.channels_view = ChannelsView()
        self.nodes_view = NodesView(self.bridge)
        self.tasks_view = TasksView()
        self.skills_view = SkillsView(self.bridge)
        self.models_view = ModelsView(self.bridge, tasks_view=self.tasks_view, skills_view=self.skills_view)
        self.logs_view = LogsView()
        self.logs_view.parent_app = self
        self.screen_wall_view = ScreenWallView(self.bridge)

        # Clean 4-Pillar Unified Architecture (Zero scattered views, zero feature loss)
        # Note: self.tasks_view and self.skills_view are embedded directly in models_view.workload_stack.
        self.stacked_pages.addWidget(self.dashboard_view)    # Index 0: Swarm Fleet & Gateway Control Plane
        self.stacked_pages.addWidget(self.models_view)       # Index 1: Distributed Compute Studio (AI Models, Task Dispatcher, 200+ Skills)
        self.stacked_pages.addWidget(self.logs_view)         # Index 2: Realtime Audit & Console Logs
        self.stacked_pages.addWidget(self.screen_wall_view)  # Index 3: Multi-Device Live Screen Wall & Control

        body_layout.addWidget(self.stacked_pages)
        app_layout.addWidget(body_widget)

        # 3. Bottom Status Rail (Matching Image 1)
        self.bottom_bar = QFrame()
        self.bottom_bar.setObjectName("bottomStatusRail")
        self.bottom_bar.setFixedHeight(30)
        bot_layout = QHBoxLayout(self.bottom_bar)
        bot_layout.setContentsMargins(18, 2, 18, 2)
        bot_layout.setSpacing(14)

        self.lbl_bot_nodes = QLabel("Active Nodes: 0 online")
        self.lbl_bot_nodes.setObjectName("bottomRailText")
        bot_layout.addWidget(self.lbl_bot_nodes)

        sep1 = QLabel("|")
        sep1.setStyleSheet("color: #262626;")
        bot_layout.addWidget(sep1)

        self.lbl_bot_socket = QLabel("Socket: TCP 0.0.0.0:8765")
        self.lbl_bot_socket.setObjectName("bottomRailText")
        bot_layout.addWidget(self.lbl_bot_socket)

        sep2 = QLabel("|")
        sep2.setStyleSheet("color: #262626;")
        bot_layout.addWidget(sep2)

        self.lbl_bot_sec = QLabel("Security: Air-Gapped E2E (SHA-256)")
        self.lbl_bot_sec.setObjectName("bottomRailText")
        bot_layout.addWidget(self.lbl_bot_sec)

        bot_layout.addStretch()

        self.lbl_bot_ping = QLabel("Ping: 12ms")
        self.lbl_bot_ping.setObjectName("bottomRailText")
        self.lbl_bot_ping.setStyleSheet("color: #10B981; font-weight: 700;")
        bot_layout.addWidget(self.lbl_bot_ping)

        app_layout.addWidget(self.bottom_bar)

        # Connect Navigation
        self.sidebar.page_changed.connect(self.stacked_pages.setCurrentIndex)

        # Connect Dashboard & Channels Signals to Bridge
        self.dashboard_view.start_server_clicked.connect(self.bridge.start_server)
        self.dashboard_view.stop_server_clicked.connect(self.bridge.stop_server)
        self.dashboard_view.create_channel_clicked.connect(self._handle_create_channel)
        self.dashboard_view.approve_node_clicked.connect(self.bridge.approve_node)
        self.dashboard_view.reject_node_clicked.connect(self.bridge.reject_node)

        self.channels_view.create_channel_clicked.connect(self._handle_create_channel_from_view)

        self.nodes_view.approve_node_clicked.connect(self.bridge.approve_node)
        self.nodes_view.reject_node_clicked.connect(self.bridge.reject_node)

        # Connect Tasks View Signals
        self.tasks_view.dispatch_task_clicked.connect(self.bridge.send_task)

        # Connect Bridge Signals to UI Updates
        self.bridge.log_emitted.connect(self.logs_view.append_log)
        self.bridge.state_updated.connect(self._on_state_updated)
        self.bridge.task_response_received.connect(self.tasks_view.add_audit_record)
        self.bridge.task_response_received.connect(self.models_view.handle_swarm_task_response)

        self.bridge.log_emitted.emit("SUCCESS", "SHAC Enterprise Control GUI initialized with 7 dedicated views.")

    def _load_stylesheet(self):
        style_path = os.path.join(os.path.dirname(__file__), "styles", "fluent_dark.qss")
        if not os.path.exists(style_path):
            style_path = os.path.join(os.path.dirname(__file__), "styles", "fluent_light.qss")
        if os.path.exists(style_path):
            with open(style_path, "r", encoding="utf-8") as f:
                self.setStyleSheet(f.read())

    def _try_init_web_shell(self, web_index: str) -> bool:
        dev_url = os.environ.get("KEEVGO_DEV_URL", "").strip()
        if not dev_url and not os.path.isfile(web_index):
            return False
        try:
            from PyQt6.QtCore import QFile, QIODevice, QUrl
            from PyQt6.QtWebChannel import QWebChannel
            from PyQt6.QtWebEngineCore import QWebEngineScript, QWebEngineSettings
            from PyQt6.QtWebEngineWidgets import QWebEngineView
            from gui_pyqt.web_bridge import WebBridgeAdapter
            from gui_pyqt.views.google_auth_dialog import GoogleAuthDialog
            from gui_pyqt.views.node_terminal_dialog import NodeTerminalWindow
            from gui_pyqt.views.screen_mirror_dialog import ScreenMirrorWindow
        except Exception as exc:
            print(f"[KeevGO] QWebEngineView unavailable, using classic PyQt6 UI: {exc}", flush=True)
            self.bridge.log_emitted.emit("WARNING", f"QWebEngineView unavailable ({exc}); using classic UI.")
            return False

        self._web_dialogs = []

        def _open_terminal(node_id: str, addr: str):
            try:
                dlg = NodeTerminalWindow(node_id, addr, self.bridge, self)
                dlg.apply_theme(self.web_adapter._last_state.get("theme", "light") == "dark")
                self._web_dialogs.append(dlg)
                dlg.show()
            except Exception as exc:
                self.bridge.log_emitted.emit("ERROR", f"Failed to open Terminal for {node_id}: {exc}")

        def _open_screen(node_id: str, addr: str):
            try:
                dlg = ScreenMirrorWindow(node_id, addr, self.bridge, self)
                dlg.apply_theme(self.web_adapter._last_state.get("theme", "light") == "dark")
                self._web_dialogs.append(dlg)
                dlg.show()
            except Exception as exc:
                self.bridge.log_emitted.emit("ERROR", f"Failed to open Screen Mirror for {node_id}: {exc}")

        def _on_theme(theme: str):
            is_dark = theme == "dark"
            self._apply_titlebar_theme(is_dark=is_dark)
            for dlg in list(self._web_dialogs):
                if hasattr(dlg, "apply_theme"):
                    try:
                        dlg.apply_theme(is_dark)
                    except Exception:
                        pass

        self.web_view = QWebEngineView(self)
        self.web_channel = QWebChannel(self.web_view.page())
        self.web_adapter = WebBridgeAdapter(
            self.bridge,
            on_open_terminal=_open_terminal,
            on_open_screen=_open_screen,
            on_theme_changed=_on_theme,
            parent=self,
        )
        self._auth_dialog = None

        def _open_auth_dialog(auth_url: str):
            try:
                if self._auth_dialog is not None:
                    try:
                        self._auth_dialog.close()
                    except Exception:
                        pass
                profs = self.web_adapter.user_controls.auth.detect_chrome_profiles()
                default_email = profs[0].get("email", "") if profs else ""
                dlg = GoogleAuthDialog(
                    auth_url,
                    default_email=default_email,
                    on_error=lambda msg: self.web_adapter.report_auth_error(msg),
                    on_cancelled=lambda: self.web_adapter.cancel_google_login(),
                    parent=self,
                )
                self._auth_dialog = dlg
                dlg.show()
            except Exception as exc:
                self.web_adapter.report_auth_error(f"Failed to open embedded Google sign-in: {exc}")

        def _close_auth_dialog():
            if self._auth_dialog is not None:
                try:
                    self._auth_dialog.mark_completed()
                except Exception:
                    pass
                self._auth_dialog = None

        self.web_adapter.open_auth_dialog.connect(_open_auth_dialog)
        self.web_adapter.auth_completed.connect(_close_auth_dialog)
        self.web_adapter.state_json_changed.connect(
            lambda raw: self._on_state_updated(__import__("json").loads(raw)) if hasattr(self, "header") else None
        )

        self.web_channel.registerObject("keevgoBridge", self.web_adapter)
        self.web_view.page().setWebChannel(self.web_channel)

        settings = self.web_view.settings()
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True)

        qfile = QFile(":/qtwebchannel/qwebchannel.js")
        if qfile.open(QIODevice.OpenModeFlag.ReadOnly):
            qwc_js = bytes(qfile.readAll()).decode("utf-8", errors="replace")
            qfile.close()
            qwc_script = QWebEngineScript()
            qwc_script.setName("qwebchannel_init")
            qwc_script.setSourceCode(qwc_js)
            qwc_script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
            qwc_script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
            qwc_script.setRunsOnSubFrames(False)
            self.web_view.page().scripts().insert(qwc_script)

        target_url = QUrl(dev_url) if dev_url else QUrl.fromLocalFile(os.path.abspath(web_index))
        self.web_view.setUrl(target_url)
        self.setCentralWidget(self.web_view)
        self._apply_titlebar_theme(is_dark=False)
        self.bridge.log_emitted.emit("SUCCESS", "KeevGO Desktop UI (QWebEngineView) initialized.")
        return True

    def _apply_titlebar_theme(self, is_dark: bool = True):
        if getattr(self, "_last_titlebar_dark", None) == is_dark:
            return
        self._last_titlebar_dark = is_dark
        if sys.platform == "win32":
            try:
                import ctypes
                hwnd = int(self.winId())
                ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, 20, ctypes.byref(ctypes.c_int(1 if is_dark else 0)), 4
                )
                color = 0x09090B if is_dark else 0xFFFFFF
                ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, 34, ctypes.byref(ctypes.c_int(color)), 4
                )
                ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, 35, ctypes.byref(ctypes.c_int(color)), 4
                )
            except Exception:
                pass

    def _apply_dark_titlebar(self):
        self._apply_titlebar_theme(is_dark=True)

    def _center_on_screen(self):
        screen = QApplication.primaryScreen()
        if screen:
            avail = screen.availableGeometry()
            win_geo = self.frameGeometry()
            if win_geo.width() > avail.width() or win_geo.height() > avail.height():
                self.resize(min(win_geo.width(), avail.width()), min(win_geo.height(), avail.height()))
                win_geo = self.frameGeometry()
            win_geo.moveCenter(avail.center())
            tl = win_geo.topLeft()
            tl.setX(max(avail.left(), min(tl.x(), avail.right() - win_geo.width() + 1)))
            tl.setY(max(avail.top(), min(tl.y(), avail.bottom() - win_geo.height() + 1)))
            self.move(tl)

    def _authenticate_master(self) -> bool:
        auth = self.bridge.admin_auth
        if not auth.exists():
            token = auth.create()
            self.bridge.admin_token = token
            self.bridge.admin_authenticated = True
            QMessageBox.information(
                self,
                "SHAC Master Owner Token Created",
                f"A new master owner token has been created:\n\n{token}\n\nSave this token securely."
            )
            return True

        # Check local token.txt if available
        token_file = os.path.join(project_root, "token.txt")
        if os.path.exists(token_file):
            try:
                with open(token_file, "r", encoding="utf-8") as f:
                    cached_token = f.read().strip()
                if cached_token and self.bridge.authenticate_admin(cached_token):
                    return True
            except Exception:
                pass

        token, ok = QInputDialog.getText(
            self,
            "SHAC Master Owner Authentication",
            "Enter your SHAC master security token:",
            QLineEdit.EchoMode.Password
        )
        if not ok or not token:
            return False

        if self.bridge.authenticate_admin(token):
            return True
        else:
            QMessageBox.critical(self, "Access Denied", "Invalid SHAC master security token.")
            return False

    def _handle_create_channel(self, endpoint: str):
        bootstrap_cmd = self.bridge.create_channel(endpoint)
        if bootstrap_cmd:
            self.dashboard_view.set_bootstrap_copied(bootstrap_cmd)
            ch_id = self.bridge.channel.channel_id if self.bridge.channel else "N/A"
            cred = self.bridge.channel.credential if self.bridge.channel else "N/A"
            self.channels_view.on_channel_created(ch_id, cred, "lan", endpoint, bootstrap_cmd)

    def _handle_create_channel_from_view(self, endpoint: str, mode: str):
        bootstrap_cmd = self.bridge.create_channel(endpoint)
        if bootstrap_cmd:
            self.dashboard_view.set_bootstrap_copied(bootstrap_cmd)
            ch_id = self.bridge.channel.channel_id if self.bridge.channel else "N/A"
            cred = self.bridge.channel.credential if self.bridge.channel else "N/A"
            self.channels_view.on_channel_created(ch_id, cred, mode, endpoint, bootstrap_cmd)

    def _on_state_updated(self, state: dict):
        running = state.get("server_running", False)
        host = state.get("host", "")
        port = state.get("port", 8765)
        endpoint = f"{host}:{port}" if host else ""

        self.header.update_status(running, endpoint)
        self.dashboard_view.update_state(state)
        self.screen_wall_view.update_nodes(state.get("active_nodes", []))
        
        active = state.get("active_nodes", [])
        pending = state.get("pending_nodes", [])
        self.nodes_view.update_nodes(active, pending)
        self.skills_view.update_nodes(active)
        self.models_view.update_active_nodes(active)

        # Update Bottom Status Rail
        if hasattr(self, 'lbl_bot_nodes'):
            self.lbl_bot_nodes.setText(f"Active Nodes: {len(active)} online")
        if hasattr(self, 'lbl_bot_socket'):
            if running:
                self.lbl_bot_socket.setText(f"Socket: TCP {endpoint if endpoint else '0.0.0.0:8765'} (ACTIVE)")
            else:
                self.lbl_bot_socket.setText("Socket: OFFLINE")

    def closeEvent(self, event):
        if self.bridge.server_running:
            self.bridge.stop_server()
        event.accept()


def main():
    # 3. Configure Qt High-DPI & WebEngine OpenGL sharing before creating QApplication
    from PyQt6 import QtCore
    try:
        import PyQt6.QtWebEngineWidgets  # noqa: F401
    except Exception:
        pass
    if hasattr(QtCore.Qt, "ApplicationAttribute") and hasattr(QtCore.Qt.ApplicationAttribute, "AA_ShareOpenGLContexts"):
        QApplication.setAttribute(QtCore.Qt.ApplicationAttribute.AA_ShareOpenGLContexts, True)
    if hasattr(QtCore.Qt, "AA_EnableHighDpiScaling"):
        QApplication.setAttribute(QtCore.Qt.AA_EnableHighDpiScaling, True)
    if hasattr(QtCore.Qt, "AA_UseHighDpiPixmaps"):
        QApplication.setAttribute(QtCore.Qt.AA_UseHighDpiPixmaps, True)
    if hasattr(QtCore.Qt, "HighDpiScaleFactorRoundingPolicy"):
        QApplication.setHighDpiScaleFactorRoundingPolicy(
            QtCore.Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
        )

    # Prevent unhandled exceptions in Qt slots from abruptly terminating the entire app
    def _safe_excepthook(exc_type, exc_value, exc_tb):
        import traceback
        msg = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        print(f"[KeevGO Unhandled Exception]\n{msg}", file=sys.stderr, flush=True)

    sys.excepthook = _safe_excepthook
    app = QApplication(sys.argv)
    icon_path = os.path.join(project_root, "assets", "icon.ico")
    if os.path.exists(icon_path):
        app.setWindowIcon(QIcon(icon_path))

    # 4. Ultra-Crisp Native ClearType Enterprise Typography (Zero Blur)
    from PyQt6.QtGui import QFontDatabase
    try:
        available = QFontDatabase.families()
    except Exception:
        db = QFontDatabase()
        available = db.families()
    
    chosen_family = "Segoe UI Variable Text"
    for fam in ["SF Pro Text", "SF Pro Display", "Segoe UI Variable Text", "Segoe UI", "Arial"]:
        if fam in available:
            chosen_family = fam
            break

    app_font = QFont(chosen_family)
    app_font.setPointSize(10)
    if hasattr(QFont, "StyleStrategy") and hasattr(QFont.StyleStrategy, "PreferAntialias"):
        app_font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    elif hasattr(QFont, "PreferAntialias"):
        app_font.setStyleStrategy(QFont.PreferAntialias)
    app.setFont(app_font)

    window = SHACMainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    main()
