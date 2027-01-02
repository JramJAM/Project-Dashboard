"""Quick Launch, desktop window matching and optional tray behavior."""

from html import escape

from PySide6.QtCore import QEvent, QObject, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QIcon, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QKeySequenceEdit,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QSystemTrayIcon,
)

from .catalog import DEFAULT_KEY, query
from .theme import box, button, label, paint_icon


def backend():
    try:
        if QApplication.platformName() == "windows":
            from . import windows_desktop

            return windows_desktop
        if QApplication.platformName() == "xcb":
            from . import x11_desktop

            return x11_desktop
    except (ImportError, AttributeError, OSError):
        pass
    return None


def key_parts(text):
    sequence = QKeySequence.fromString(text)
    if sequence.count() == 1:
        key = sequence[0].key().value
        mods = sequence[0].keyboardModifiers()
        ctrl, alt, shift = Qt.ControlModifier, Qt.AltModifier, Qt.ShiftModifier
        if (
            mods & (ctrl | alt)
            and not mods & ~(ctrl | alt | shift)
            and (65 <= key <= 90 or 48 <= key <= 57 or key == 32)
            and sequence.toString() not in ("Ctrl+K", "Ctrl+F", "Ctrl+O", "Ctrl+Q")
        ):
            return key, bool(mods & ctrl), bool(mods & alt), bool(mods & shift)
    raise ValueError("Use Ctrl or Alt with a letter, number or Space. Avoid Dashboard shortcuts.")


class QuickLaunch(QDialog):
    def __init__(self, owner):
        super().__init__(owner, Qt.Tool | Qt.WindowStaysOnTopHint)
        self.owner = owner
        self.setWindowTitle("Quick Launch")
        self.setAttribute(Qt.WA_QuitOnClose, False)
        self.resize(510, 330)
        layout = box(self, True, 14, 10)
        self.search = QLineEdit()
        self.search.setAccessibleName("Find a project")
        self.search.setPlaceholderText("Find a project…")
        self.search.installEventFilter(self)
        self.search.textChanged.connect(self.fill)
        self.search.returnPressed.connect(self.choose)
        layout.addWidget(self.search)
        self.results = QListWidget()
        self.results.setStyleSheet("QListWidget::item { padding: 7px 9px; }")
        self.results.setAccessibleName("Matching projects")
        self.results.itemActivated.connect(self.choose)
        layout.addWidget(self.results)
        self.help = label("", "muted", True)
        layout.addWidget(self.help)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.KeyPress and event.key() in (Qt.Key_Up, Qt.Key_Down):
            index = self.results.currentRow() + (1 if event.key() == Qt.Key_Down else -1)
            if 0 <= index < self.results.count():
                self.results.setCurrentRow(index)
            return True
        return super().eventFilter(obj, event)

    def fill(self, *, preserve=False):
        current = self.results.currentItem()
        selected = current.data(Qt.UserRole) if preserve and current else None
        self.results.clear()
        text = self.search.text()
        matches = query(self.owner.records.values(), self.owner.prefs, text)
        matches.sort(key=lambda p: not p.details.name.casefold().startswith(text.strip().casefold()))
        index = 0
        for i, project in enumerate(matches):
            action = self.owner.launcher.action(project)
            row = QListWidgetItem(
                f"{action}    ·    {project.details.name}    —    {project.path.parent.name}"
            )
            row.setToolTip("<qt>" + escape(str(project.path)) + "</qt>")
            row.setData(Qt.UserRole, project.path)
            self.results.addItem(row)
            if project.path == selected:
                index = i
        self.results.setCurrentRow(index)
        self.help.setText(
            "↑ ↓  Select     Enter  Open     Esc  Dismiss" if matches else "No matching projects"
        )

    def choose(self):
        row = self.results.currentItem()
        if row and (item := self.owner.records.get(row.data(Qt.UserRole))):
            self.hide()
            self.owner.launch(item)


class Launcher(QObject):
    ready = Signal(object)

    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.desktop = backend()
        self.running = {}
        self.popup = self.shortcut = self.tray = None
        self.error = ""
        self.busy = self.closed = False
        self.ready.connect(self.update)
        self.timer = QTimer(self, interval=2500)
        self.timer.timeout.connect(self.poll)
        self.timer.start()
        if self.desktop:
            self.bind(owner.prefs.quick_key)

    def bind(self, key):
        if self.shortcut and key == self.owner.prefs.quick_key:
            self.error = ""
            return True
        try:
            new = self.desktop.Shortcut(*key_parts(key), self.show) if key else None
        except ValueError as ex:
            self.error = str(ex)
            return False
        except (OSError, AttributeError):
            self.error = "Shortcut unavailable. Choose another in Tools → Launcher settings."
            return False
        if self.shortcut:
            self.shortcut.close()
        self.shortcut = new
        self.error = ""
        self.owner.prefs.quick_key = key
        return True

    def settings(self):
        dlg = QDialog(self.owner)
        dlg.setWindowTitle("Launcher settings")
        dlg.resize(480, 290)
        layout = box(dlg, True, 20, 12)
        prefs = self.owner.prefs
        enabled = QCheckBox("System-wide Quick Launch shortcut")
        enabled.setChecked(bool(self.desktop and prefs.quick_key))
        enabled.setEnabled(bool(self.desktop))
        layout.addWidget(enabled)
        editor = QKeySequenceEdit(QKeySequence(prefs.quick_key or DEFAULT_KEY))
        editor.setMaximumSequenceLength(1)
        editor.setAccessibleName("Quick Launch shortcut")
        editor.setEnabled(enabled.isChecked())
        enabled.toggled.connect(editor.setEnabled)
        layout.addWidget(editor)
        help_text = (
            "Use Ctrl or Alt with a letter, number or Space. Shift is optional. "
            "Switch To requires a matching desktop window."
            if self.desktop
            else "System shortcuts and window switching are unavailable on this desktop. "
            "Open Quick Launch from Tools."
        )
        if QApplication.platformName() == "xcb" and self.desktop:
            if not self.desktop.resource:
                help_text += " Switch To is unavailable without libxcb-res."
            else:
                help_text += (
                    " On X11 the window manager must support activation and local process identification."
                )
        layout.addWidget(label(help_text, "muted", True))
        tray = QCheckBox("Minimize Dashboard to the tray after launch")
        tray.setChecked(prefs.tray_after)
        layout.addWidget(tray)
        if not self.has_tray():
            layout.addWidget(label("No tray detected. Dashboard will stay visible.", "muted", True))
        warning = label(self.error, "", True)
        layout.addWidget(warning)

        def accept():
            if self.desktop:
                key = editor.keySequence().toString() if enabled.isChecked() else ""
                if enabled.isChecked() and not key:
                    warning.setText("Enter a shortcut or turn the shortcut off.")
                    return
                if not self.bind(key):
                    warning.setText(self.error)
                    return
            prefs.tray_after = tray.isChecked()
            self.owner.save()
            dlg.accept()
            self.owner.render()

        row = box(gap=8)
        row.addStretch()
        row.addWidget(button("Cancel", "", dlg.reject))
        row.addWidget(button("Save", "", accept, role="primary"))
        layout.addLayout(row)
        dlg.exec()
        dlg.deleteLater()

    def show(self):
        if self.closed or self.owner.closing:
            return
        if modal := QApplication.activeModalWidget():
            modal.raise_()
            modal.activateWindow()
            return
        if not self.popup:
            self.popup = QuickLaunch(self.owner)
        self.popup.search.clear()
        self.popup.fill()
        self.popup.show()
        self.popup.raise_()
        self.popup.activateWindow()
        self.popup.search.setFocus()
        self.poll()

    def action(self, item):
        target = self.owner.prefs.target(item)
        return "Switch To" if target in self.running else "Launch" if target else "Set up"

    def lookup(self, targets):
        if self.desktop and targets:
            try:
                return self.desktop.windows(targets)
            except (OSError, AttributeError):
                pass
        return {}

    def poll(self):
        if self.owner.isHidden() and self.tray and (not self.tray.isVisible() or not self.has_tray()):
            self.restore()
        if self.owner.isHidden() and not (self.popup and self.popup.isVisible()):
            return
        if not self.desktop or self.busy or self.closed:
            return
        targets = {self.owner.prefs.target(p) for p in self.owner.records.values()} - {None}
        if not targets:
            self.update({})
            return
        self.busy = True

        def check():
            found = self.lookup(targets)
            if not self.closed:
                self.ready.emit(found)

        QThreadPool.globalInstance().start(check)

    def update(self, found):
        self.busy = False
        if self.closed or self.running == found:
            return
        self.running = found
        for control in self.owner.findChildren(QPushButton):
            if item := getattr(control, "launch_project", None):
                self.describe(control, item)
        if self.popup and self.popup.isVisible():
            self.popup.fill(preserve=True)

    def describe(self, control, item):
        action = self.action(item)
        control.launch_project = item
        control.setText(action)
        if action == "Switch To":
            control.setProperty("glyph", "")
            control.setIcon(QIcon())
        elif not control.property("glyph"):
            control.setProperty("glyph", "play" if action == "Launch" else "settings")
            paint_icon(control)
        control.setAccessibleName(action + " " + item.details.name)
        control.setToolTip(
            {
                "Launch": "Launch file · Right-click for launch options",
                "Switch To": "Activate the running window · Right-click to launch another instance",
                "Set up": "Choose a local file",
            }[action]
        )

    def switch(self, path):
        reference = self.lookup({path}).get(path)
        if reference is None:
            return False if path in self.running else None
        try:
            return self.desktop.switch(path, reference)
        except (OSError, AttributeError):
            return False

    def has_tray(self):
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return False
        if QApplication.platformName() == "windows":
            return bool(self.desktop and self.desktop.tray_window())
        return True

    def after_launch(self):
        if not self.owner.prefs.tray_after or not self.has_tray():
            return
        if not self.tray:
            self.tray = QSystemTrayIcon(self.owner.windowIcon(), self)
            self.tray.setToolTip(self.owner.windowTitle())
            menu = QMenu(self.owner)
            menu.addAction("Restore Dashboard", self.restore)
            menu.addAction("Quick Launch", self.show)
            menu.addSeparator()
            menu.addAction("Quit", self.quit)
            self.tray.setContextMenu(menu)
            self.tray.activated.connect(self.activated)
        self.tray.show()
        if self.tray.isVisible() and self.has_tray():
            self.owner.hide()
        else:
            self.tray.hide()

    def activated(self, reason):
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.restore()

    def restore(self):
        self.tray.hide()
        self.owner.show()
        if self.owner.isMinimized():
            self.owner.showNormal()
        self.owner.raise_()
        self.owner.activateWindow()

    def quit(self):
        self.restore()
        self.owner.close()

    def shutdown(self):
        self.closed = True
        self.timer.stop()
        if self.shortcut:
            self.shortcut.close()
            self.shortcut = None
        if self.tray:
            self.tray.hide()
        if self.popup:
            self.popup.hide()
