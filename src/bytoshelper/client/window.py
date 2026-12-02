"""Bytos Helper chat window.

The window is the only branded surface. It never names the upstream language
provider. PySide6 is imported inside this module so unit tests can import the
rest of the package without a GUI toolkit.
"""

from __future__ import annotations

import html
import queue

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QAction, QColor, QFont, QIcon, QKeySequence, QPainter, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from bytoshelper import __version__
from bytoshelper.agent.log import ActionLog
from bytoshelper.agent.loop import AgentLoop
from bytoshelper.agent.policy import ApprovalGate
from bytoshelper.agent.stop import StopController
from bytoshelper.client.config import ClientConfig
from bytoshelper.client.planner import HttpPlanner
from bytoshelper.connectors.store import CredentialStore
from bytoshelper.desktop.hotkey import GlobalStopHotkey
from bytoshelper.doctor import collect_capabilities, format_report
from bytoshelper.errors import ProviderError
from bytoshelper.observe import DesktopObserver
from bytoshelper.paths import action_log_path
from bytoshelper.tools import ToolContext, build_registry, default_context

STYLESHEET = """
QMainWindow, QDialog, QWidget { background: #0e1a24; color: #e7eef4; font-size: 14px; }
QTextEdit#transcript, QListWidget#log {
    background: #122433;
    border: 1px solid #1e3a4c;
    border-radius: 10px;
    padding: 8px;
}
QLineEdit, QTextEdit#composer, QComboBox {
    background: #0b1520;
    border: 1px solid #2a4a60;
    border-radius: 8px;
    padding: 8px;
    color: #e7eef4;
    selection-background-color: #1f6f8b;
}
QPushButton {
    background: #1f6f8b;
    color: white;
    border: none;
    border-radius: 8px;
    padding: 8px 16px;
    font-weight: 600;
}
QPushButton:hover { background: #2787a8; }
QPushButton:disabled { background: #3a4d5c; color: #b7c3cc; }
QPushButton#stop { background: #9b2c2c; }
QPushButton#stop:hover { background: #b42323; }
QPushButton#quiet { background: #1a3344; }
QLabel#brand { font-size: 20px; font-weight: 700; }
QLabel#sub { color: #8fb4c8; }
QLabel#banner { background: #3d3418; color: #f3e2b3; border-radius: 8px; padding: 8px; }
QSplitter::handle { background: #1e3a4c; }
"""


class StopOverlay(QWidget):
    """Small always-on-top control so a running task can be halted."""

    def __init__(self, on_stop) -> None:
        super().__init__(None, Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool)
        self.setWindowTitle("Bytos Helper — Stop")
        self.setObjectName("stopOverlay")
        button = QPushButton("Stop")
        button.setObjectName("stop")
        button.clicked.connect(on_stop)
        hint = QLabel("Ctrl+Alt+X")
        hint.setStyleSheet("color: #f3d0d0;")
        layout = QHBoxLayout(self)
        layout.addWidget(button)
        layout.addWidget(hint)
        self.resize(180, 56)
        screen = QApplication.primaryScreen()
        if screen is not None:
            area = screen.availableGeometry()
            self.move(area.right() - 200, area.top() + 20)


class ApprovalDialog(QDialog):
    def __init__(self, summary: str, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Approve action")
        self.setModal(True)
        self.resize(480, 220)
        title = QLabel("This action can change data")
        title.setStyleSheet("font-size: 16px; font-weight: 700;")
        detail = QLabel(summary)
        detail.setWordWrap(True)
        detail.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        note = QLabel("Nothing runs until you approve it. Deny leaves the screen unchanged.")
        note.setWordWrap(True)
        note.setStyleSheet("color: #8fb4c8;")
        buttons = QDialogButtonBox()
        approve = buttons.addButton("Approve", QDialogButtonBox.ButtonRole.AcceptRole)
        deny = buttons.addButton("Deny", QDialogButtonBox.ButtonRole.RejectRole)
        approve.setObjectName("stop")
        deny.setObjectName("quiet")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(title)
        layout.addWidget(detail)
        layout.addWidget(note)
        layout.addStretch(1)
        layout.addWidget(buttons)


class SettingsDialog(QDialog):
    def __init__(self, config: ClientConfig, credentials: CredentialStore, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.resize(520, 460)
        self._credentials = credentials
        stored = credentials.configured()
        self.url = QLineEdit(config.backend_url)
        self.model = QComboBox()
        self.model.addItem("Bytos Standard", "standard")
        self.model.addItem("Bytos Vision", "vision")
        index = 1 if config.model == "vision" else 0
        self.model.setCurrentIndex(index)
        self.token = QLineEdit()
        self.token.setEchoMode(QLineEdit.EchoMode.Password)
        self.token.setPlaceholderText("Stored" if stored.get("backend-token") else "Access token from the service")
        self.jira_site = QLineEdit()
        self.jira_email = QLineEdit()
        self.jira_token = QLineEdit()
        self.jira_token.setEchoMode(QLineEdit.EchoMode.Password)
        self.jira_token.setPlaceholderText("Stored" if stored.get("jira") else "Jira API token")
        self.snow_instance = QLineEdit()
        self.snow_user = QLineEdit()
        self.snow_password = QLineEdit()
        self.snow_password.setEchoMode(QLineEdit.EchoMode.Password)
        self.snow_password.setPlaceholderText("Stored" if stored.get("servicenow") else "ServiceNow password")
        jira = credentials.load("jira") or {}
        snow = credentials.load("servicenow") or {}
        self.jira_site.setText(str(jira.get("site") or ""))
        self.jira_email.setText(str(jira.get("email") or ""))
        self.snow_instance.setText(str(snow.get("instance") or ""))
        self.snow_user.setText(str(snow.get("username") or ""))

        form = QFormLayout()
        form.addRow("Service URL", self.url)
        form.addRow("Model", self.model)
        form.addRow("Access token", self.token)
        form.addRow("Jira site", self.jira_site)
        form.addRow("Jira email", self.jira_email)
        form.addRow("Jira API token", self.jira_token)
        form.addRow("ServiceNow instance", self.snow_instance)
        form.addRow("ServiceNow user", self.snow_user)
        form.addRow("ServiceNow password", self.snow_password)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        intro = QLabel("Credentials stay on this computer. Leave a secret blank to keep the stored value.")
        intro.setWordWrap(True)
        layout.addWidget(intro)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def apply(self, config: ClientConfig) -> None:
        config.backend_url = self.url.text().strip() or config.backend_url
        config.model = str(self.model.currentData() or "standard")
        config.save()
        token = self.token.text().strip()
        if token:
            self._credentials.save("backend-token", {"token": token})
        self._save_partial(
            "jira",
            {
                "site": self.jira_site.text().strip(),
                "email": self.jira_email.text().strip(),
                "api_token": self.jira_token.text().strip(),
            },
            secret_key="api_token",
        )
        self._save_partial(
            "servicenow",
            {
                "instance": self.snow_instance.text().strip(),
                "username": self.snow_user.text().strip(),
                "password": self.snow_password.text().strip(),
            },
            secret_key="password",
        )

    def _save_partial(self, name: str, fields: dict[str, str], secret_key: str) -> None:
        existing = self._credentials.load(name) or {}
        merged = dict(existing)
        for key, value in fields.items():
            if key == secret_key and not value:
                continue
            if value:
                merged[key] = value
        if merged.get(secret_key) and any(merged.get(key) for key in merged if key != secret_key):
            self._credentials.save(name, merged)


class CountingPlanner:
    def __init__(self, inner: HttpPlanner) -> None:
        self.inner = inner
        self.prompt_tokens = 0
        self.completion_tokens = 0

    def complete(self, messages, tools):
        message = self.inner.complete(messages, tools)
        usage = message.get("usage") or {}
        self.prompt_tokens += int(usage.get("prompt_tokens") or 0)
        self.completion_tokens += int(usage.get("completion_tokens") or 0)
        return message


class AgentWorker(QThread):
    approval_needed = Signal(str)
    log_line = Signal(str)
    finished_ok = Signal(str, bool, int, int)
    failed = Signal(str)

    def __init__(
        self,
        user_text: str,
        history: list[dict],
        config: ClientConfig,
        token: str,
        credentials: CredentialStore,
        stop: StopController,
    ) -> None:
        super().__init__()
        self.user_text = user_text
        self.history = history
        self.config = config
        self.token = token
        self.credentials = credentials
        self.stop = stop
        self._answers: queue.Queue[bool] = queue.Queue()

    def submit_approval(self, approved: bool) -> None:
        self._answers.put(approved)

    def _approve(self, proposal) -> bool:
        if self.stop.is_stopped():
            return False
        self.approval_needed.emit(proposal.summary)
        try:
            return bool(self._answers.get(timeout=600))
        except queue.Empty:
            return False

    def run(self) -> None:
        planner: HttpPlanner | None = None
        try:
            while not self._answers.empty():
                self._answers.get_nowait()
            planner = HttpPlanner(self.config.backend_url, self.token, self.config.model)
            counting = CountingPlanner(planner)
            context = default_context(self.credentials, vision=self.config.model == "vision")
            # default_context opens its own store if given None. We passed the window store.
            registry = build_registry(
                ToolContext(
                    credentials=self.credentials,
                    sap=context.sap,
                    inputs=context.inputs,
                    vision=context.vision,
                )
            )
            log = _SignalLog(self.log_line.emit)
            loop = AgentLoop(
                planner=counting,
                tools=registry,
                observer=DesktopObserver(context.sap),
                approver=ApprovalGate(self._approve),
                stop=self.stop,
                action_log=log,
                vision=context.vision,
            )
            result = loop.run(self.user_text, self.history)
            self.finished_ok.emit(
                result.text,
                result.degraded,
                counting.prompt_tokens,
                counting.completion_tokens,
            )
        except ProviderError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(f"{exc.__class__.__name__}: {exc}")
        finally:
            if planner is not None:
                planner.close()


class _SignalLog(ActionLog):
    def __init__(self, emit) -> None:
        super().__init__(action_log_path())
        self._emit = emit

    def add(self, **kwargs):
        entry = super().add(**kwargs)
        self._emit(entry.line())
        return entry


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Bytos Helper")
        self.resize(1100, 720)
        self.config = ClientConfig.load()
        self.credentials = CredentialStore()
        self.stop = StopController()
        self.history: list[dict] = []
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.worker: AgentWorker | None = None
        self._approval: ApprovalDialog | None = None
        self._build()
        self.overlay = StopOverlay(self.request_stop)
        self.setWindowIcon(QIcon(_logo()))
        self.overlay.show()
        self._hotkey = GlobalStopHotkey(self.request_stop)
        self._hotkey.start()
        self._shortcut = QAction(self)
        self._shortcut.setShortcut(QKeySequence("Ctrl+Alt+X"))
        self._shortcut.triggered.connect(self.request_stop)
        self.addAction(self._shortcut)
        self._refresh_health()
        self._append("assistant", "Bytos Helper is ready. Describe a SAP task, or ask me to read an Excel, Word, or PDF file.")

    def _build(self) -> None:
        brand_box = QHBoxLayout()
        mark = QLabel()
        mark.setPixmap(_logo())
        names = QVBoxLayout()
        title = QLabel("Bytos Helper")
        title.setObjectName("brand")
        sub = QLabel("Bytosis Consulting")
        sub.setObjectName("sub")
        names.addWidget(title)
        names.addWidget(sub)
        brand_box.addWidget(mark)
        brand_box.addLayout(names)
        brand_box.addStretch(1)
        self.connection = QLabel("Service: checking")
        brand_box.addWidget(self.connection)

        self.banner = QLabel("")
        self.banner.setObjectName("banner")
        self.banner.setWordWrap(True)
        self.banner.hide()

        self.transcript = QTextEdit()
        self.transcript.setObjectName("transcript")
        self.transcript.setReadOnly(True)

        self.log = QListWidget()
        self.log.setObjectName("log")
        log_title = QLabel("Action log")
        log_title.setStyleSheet("font-weight: 700;")
        log_panel = QVBoxLayout()
        log_panel.addWidget(log_title)
        log_panel.addWidget(self.log)
        log_wrap = QWidget()
        log_wrap.setLayout(log_panel)

        splitter = QSplitter()
        splitter.addWidget(self.transcript)
        splitter.addWidget(log_wrap)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 1)

        self.composer = QTextEdit()
        self.composer.setObjectName("composer")
        self.composer.setFixedHeight(72)
        self.composer.setPlaceholderText("Describe the SAP task. Ctrl+Enter sends. Shift+Enter inserts a line.")
        self._send_shortcut = QShortcut(QKeySequence("Ctrl+Return"), self.composer)
        self._send_shortcut.activated.connect(self.send)
        self.send_button = QPushButton("Send")
        self.send_button.clicked.connect(self.send)
        self.stop_button = QPushButton("Stop")
        self.stop_button.setObjectName("stop")
        self.stop_button.clicked.connect(self.request_stop)
        composer_row = QHBoxLayout()
        composer_row.addWidget(self.composer, 1)
        buttons = QVBoxLayout()
        buttons.addWidget(self.send_button)
        buttons.addWidget(self.stop_button)
        composer_row.addLayout(buttons)

        root = QWidget()
        layout = QVBoxLayout(root)
        layout.addLayout(brand_box)
        layout.addWidget(self.banner)
        layout.addWidget(splitter, 1)
        layout.addLayout(composer_row)
        self.setCentralWidget(root)
        self.statusBar().showMessage("Session tokens: 0")

        settings_action = QAction("Settings", self)
        settings_action.triggered.connect(self.open_settings)
        quit_action = QAction("Quit", self)
        quit_action.triggered.connect(self.close)
        doctor_action = QAction("Capability check", self)
        doctor_action.triggered.connect(self.open_doctor)
        about_action = QAction("About", self)
        about_action.triggered.connect(self.open_about)
        stop_action = QAction("Stop", self)
        stop_action.triggered.connect(self.request_stop)
        show_stop = QAction("Show stop button", self)
        show_stop.triggered.connect(self.show_stop_overlay)
        self.menuBar().addMenu("File").addActions([settings_action, quit_action])
        run_menu = self.menuBar().addMenu("Run")
        run_menu.addAction(stop_action)
        run_menu.addAction(show_stop)
        help_menu = self.menuBar().addMenu("Help")
        help_menu.addAction(doctor_action)
        help_menu.addAction(about_action)

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt override
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier and event.key() in {Qt.Key.Key_Return, Qt.Key.Key_Enter}:
            self.send()
            return
        super().keyPressEvent(event)

    def send(self) -> None:
        text = self.composer.toPlainText().strip()
        if not text or (self.worker is not None and self.worker.isRunning()):
            return
        token_payload = self.credentials.load("backend-token") or {}
        token = str(token_payload.get("token") or "")
        if not token:
            QMessageBox.information(self, "Bytos Helper", "Add the service access token in Settings first.")
            self.open_settings()
            return
        self.composer.clear()
        self._append("user", text)
        self.stop.reset()
        self.send_button.setEnabled(False)
        self.worker = AgentWorker(text, list(self.history), self.config, token, self.credentials, self.stop)
        self.worker.approval_needed.connect(self._on_approval)
        self.worker.log_line.connect(self.log.addItem)
        self.worker.finished_ok.connect(self._on_finished)
        self.worker.failed.connect(self._on_failed)
        self.history.append({"role": "user", "content": text})
        self.worker.start()

    def show_stop_overlay(self) -> None:
        self.overlay.show()

    def request_stop(self) -> None:
        self.stop.request_stop()
        self.log.addItem("Stop requested")
        if self._approval is not None and self._approval.isVisible():
            self._approval.reject()
        if self.worker is not None and self.worker.isRunning():
            self.worker.submit_approval(False)

    def _on_approval(self, summary: str) -> None:
        self._approval = ApprovalDialog(summary, self)
        approved = self._approval.exec() == QDialog.DialogCode.Accepted
        self._approval = None
        if self.worker is not None:
            self.worker.submit_approval(approved)

    def _on_finished(self, text: str, degraded: bool, prompt: int, completion: int) -> None:
        self.send_button.setEnabled(True)
        self.prompt_tokens += prompt
        self.completion_tokens += completion
        self.statusBar().showMessage(
            f"Session tokens: prompt {self.prompt_tokens} · completion {self.completion_tokens}"
        )
        if degraded:
            self._show_banner(
                "Demonstration mode: the language service is not configured, so planning is limited."
            )
        self._append("assistant", text)
        self.history.append({"role": "assistant", "content": text})

    def _on_failed(self, message: str) -> None:
        self.send_button.setEnabled(True)
        self._append("system", message)

    def _append(self, role: str, text: str) -> None:
        labels = {"user": "You", "assistant": "Bytos Helper", "system": "Notice"}
        colors = {"user": "#9ad7ff", "assistant": "#e7eef4", "system": "#f0c674"}
        safe = html.escape(text).replace("\n", "<br>")
        self.transcript.append(
            f"<p><b style='color:{colors[role]}'>{labels[role]}</b><br>{safe}</p>"
        )

    def _show_banner(self, text: str) -> None:
        self.banner.setText(text)
        self.banner.show()

    def _refresh_health(self) -> None:
        token = ""
        payload = self.credentials.load("backend-token") or {}
        token = str(payload.get("token") or "")
        planner = HttpPlanner(self.config.backend_url, token or "none")
        try:
            health = planner.health()
        finally:
            planner.close()
        if health.get("status") != "ok":
            self.connection.setText("Service: offline")
            self._show_banner("The Bytos Helper service is not running. Start it, then open Settings and check the URL.")
            return
        self.connection.setText("Service: connected")
        if health.get("llm") == "degraded":
            self._show_banner(
                "Demonstration mode: the language service is not configured, so planning is limited."
            )

    def open_settings(self) -> None:
        dialog = SettingsDialog(self.config, self.credentials, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            try:
                dialog.apply(self.config)
            except Exception as exc:  # noqa: BLE001 - show a dialog instead of a traceback
                QMessageBox.warning(self, "Bytos Helper", f"Could not save settings ({exc}).")
                return
            self._refresh_health()

    def open_doctor(self) -> None:
        report = format_report(collect_capabilities())
        QMessageBox.information(self, "Capability check", report)

    def open_about(self) -> None:
        QMessageBox.information(
            self,
            "About Bytos Helper",
            f"Bytos Helper {__version__}\nBytosis Consulting\nbytosbots.com\n\n"
            "Desktop assistant for SAP GUI and SAP Fiori.\n"
            "Actions that change data wait for your approval.\n"
            "Stop is always available with the red button or Ctrl+Alt+X.",
        )

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt override
        self.request_stop()
        self._hotkey.stop()
        self.overlay.close()
        super().closeEvent(event)


def _logo() -> QPixmap:
    pixmap = QPixmap(42, 42)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QColor("#1f6f8b"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawRoundedRect(0, 0, 42, 42, 10, 10)
    painter.setPen(QColor("#ffffff"))
    font = QFont("Segoe UI", 18)
    font.setBold(True)
    painter.setFont(font)
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, "B")
    painter.end()
    return pixmap


def run() -> None:
    app = QApplication([])
    app.setApplicationName("Bytos Helper")
    app.setOrganizationName("Bytosis Consulting")
    app.setStyleSheet(STYLESHEET)
    window = MainWindow()
    window.show()
    app.exec()
