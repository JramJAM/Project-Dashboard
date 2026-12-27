"""Native desktop shell and user actions."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QIcon, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QWidget,
)

from . import APP_NAME
from .catalog import FILTERS, SORTS, Preferences, query, resource
from .discovery import _safe_root
from .launch import run_launcher, validate_launcher
from .license import LicenseTarget
from .preview import load_image
from .scan import Scan
from .theme import box, button, icon, label, paint_icon, system_colors, theme
from .views import Detail, Tile, divider, selectable


def message(owner, title, text, ask=False):
    dlg = QMessageBox(owner)
    dlg.setWindowTitle(title)
    dlg.setTextFormat(Qt.TextFormat.PlainText)
    dlg.setText(text)
    if ask:
        dlg.setIcon(QMessageBox.Icon.Warning)
        dlg.setStandardButtons(QMessageBox.StandardButton.Cancel)
        launch = dlg.addButton("Launch", QMessageBox.ButtonRole.AcceptRole)
        dlg.setDefaultButton(QMessageBox.StandardButton.Cancel)
        dlg.exec()
        return dlg.clickedButton() == launch
    dlg.exec()


def clear(layout):
    while layout.count():
        item = layout.takeAt(0)
        if widget := item.widget():
            widget.hide()
            widget.deleteLater()
        elif item.layout():
            clear(item.layout())


class Folders(QDialog):
    def __init__(self, owner):
        super().__init__(owner)
        self.setWindowTitle("Project folders")
        self.resize(620, 420)
        layout = box(self, True, 22, 14)
        layout.addWidget(label("Project folders", "heading"))
        layout.addWidget(
            label(
                "Add a project or a folder containing projects. Searches go up to four levels deep. Removing a folder only stops scanning it.",
                "muted",
                True,
            )
        )
        self.paths = QListWidget()
        self.paths.setAccessibleName("Folders to scan")
        self.paths.addItems(list(map(str, owner.prefs.roots)))
        layout.addWidget(self.paths, 1)
        row = box(gap=8)
        row.addWidget(button("Add folder", "add", self.add))
        remove = button("Remove", "close", self.remove)
        remove.setEnabled(False)
        self.paths.currentRowChanged.connect(lambda row: remove.setEnabled(row >= 0))
        row.addWidget(remove)
        row.addStretch()
        row.addWidget(button("Cancel", "", self.reject))
        save = button("Apply", "", self.accept, role="primary")
        save.setDefault(True)
        row.addWidget(save)
        layout.addLayout(row)

    @property
    def roots(self):
        return [Path(self.paths.item(i).text()) for i in range(self.paths.count())]

    def remove(self):
        if self.paths.currentRow() >= 0:
            self.paths.takeItem(self.paths.currentRow())

    def add(self):
        path = QFileDialog.getExistingDirectory(
            self, "Add project folder", str(Path.home()), QFileDialog.Option.DontResolveSymlinks
        )
        if not path:
            return
        root = Path(path)
        if not _safe_root(root):
            message(
                self, "Folder unavailable", "Choose a readable local folder without links or junctions."
            )
        elif root not in self.roots:
            self.paths.addItem(str(root))


class Dashboard(QMainWindow):
    def __init__(self, prefs=None, *, live_theme=True):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(QIcon(str(resource("assets/dashboard.svg"))))
        self.prefs = prefs or Preferences()
        self.records = {}
        self.worker = self.detail = self.folder = None
        self.section = 0
        self.page = 0
        self.warnings = []
        self.location = 0
        self.closing = self.again = False
        self.columns = 0
        self.setMinimumSize(740, 490)
        available = self.screen().availableSize()
        self.resize(min(1340, available.width() - 36), min(900, available.height() - 52))
        self.debounce = QTimer(self, singleShot=True, interval=100)
        self.debounce.timeout.connect(self.render)
        self.watch = QTimer(self, interval=1800)
        self.watch.timeout.connect(self.theme_changed)
        if live_theme:
            self.watch.start()
        self.build()
        self.corner = LicenseTarget(self)
        for key, callback in (
            ("Ctrl+K", self.focus_search),
            ("Ctrl+F", self.focus_search),
            ("F5", self.refresh),
            ("Esc", self.escape),
            ("Ctrl+O", self.folders),
            ("Ctrl+Q", self.close),
        ):
            QShortcut(key, self, activated=callback)
        self.refresh()
        self.native_style()

    def native_style(self):
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes

            # Standard non-extended frame preserves native client hit testing.
            handle = wintypes.HWND(int(self.winId()))
            for key, number in (
                (20, int(theme.dark and not theme.high)),
                (38, 2 if theme.effects and not theme.high else 1),
            ):
                value = ctypes.c_int(number)
                ctypes.windll.dwmapi.DwmSetWindowAttribute(handle, key, ctypes.byref(value), 4)

    def theme_changed(self):
        if system_colors() == theme.signature:
            return
        path = self.detail.item.path if self.detail else None
        text = self.search.text()
        theme.apply()
        self.detail = None
        self.build()
        self.search.setText(text)
        self.render()
        if path:
            self.show_project(path)
        self.corner.raise_()
        self.native_style()

    def build(self):
        main = QWidget(objectName="base")
        self.setCentralWidget(main)
        layout = box(main, True)
        bar = QFrame(objectName="bar")
        header = box(bar, gap=10)
        header.setContentsMargins(21, 13, 21, 13)
        brand = label("")
        brand.setPixmap(self.windowIcon().pixmap(QSize(31, 31)))
        header.addWidget(brand)
        header.addWidget(label(APP_NAME, "brand"))
        header.addStretch()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search projects, branches, tasks…    Ctrl+K")
        self.search.setAccessibleName("Search projects")
        self.search.addAction(icon("search", theme.muted), QLineEdit.ActionPosition.LeadingPosition)
        self.search.setClearButtonEnabled(True)
        self.search.setMaximumWidth(round(390 * theme.scale))
        self.search.setMinimumWidth(140)
        self.search.textChanged.connect(self.search_changed)
        self.search.returnPressed.connect(self.first_result)
        header.addWidget(self.search, 3)
        self.reload = button("Refresh", "refresh", self.refresh, "Scan again (F5)")
        header.addWidget(self.reload)
        layout.addWidget(bar)
        body = box()
        layout.addLayout(body, 1)
        self.sidebar = QFrame(objectName="side")
        self.sidebar.setFixedWidth(round(206 * theme.scale))
        sidebar = box(self.sidebar, True, 13, 6)
        sidebar.addSpacing(12)
        self.caption(sidebar, "LIBRARY")
        self.tabs, self.totals = [], []
        for i, key in enumerate(("all", "star", "git", "tasks", "play")):
            b = button(" " + FILTERS[i], key, lambda _, n=i: self.select(n), role="nav")
            b.setCheckable(True)
            holder = box(b)
            holder.setContentsMargins(0, 0, 11, 0)
            holder.addStretch()
            badge = label("", "small")
            badge.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            holder.addWidget(badge)
            self.totals.append(badge)
            self.tabs.append(b)
            sidebar.addWidget(b)
        sidebar.addSpacing(14)
        sidebar.addWidget(divider())
        sidebar.addSpacing(14)
        self.caption(sidebar, "FOLDERS")
        self.root_area = QScrollArea()
        self.root_area.setWidgetResizable(True)
        self.root_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.root_area.setStyleSheet(
            "QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }"
        )
        sidebar.addWidget(self.root_area, 1)
        self.root_buttons()
        sidebar.addWidget(
            button(" Manage folders", "settings", self.folders, "Manage folders (Ctrl+O)", "nav")
        )
        sidebar.addWidget(divider())
        self.status = label("", "small", True)
        self.status.setContentsMargins(10, 7, 4, 5)
        sidebar.addWidget(self.status)
        body.addWidget(self.sidebar)
        self.stack = QStackedWidget()
        body.addWidget(self.stack, 1)
        home = QWidget(objectName="base")
        self.stack.addWidget(home)
        page = box(home, True, gap=2)
        top = box(gap=8)
        top.setContentsMargins(22, 20, 22, 16)
        self.title = label("", "title")
        self.title.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        self.total = label("", "count")
        top.addWidget(self.title)
        top.addWidget(self.total)
        top.addStretch()
        self.sort = QComboBox()
        self.sort.setAccessibleName("Sort projects by")
        self.sort.addItems(SORTS)
        self.sort.setCurrentText(self.prefs.sort)
        self.sort.currentTextChanged.connect(self.sort_changed)
        top.addWidget(self.sort)
        self.views = []
        for idx, name in enumerate(("all", "list")):
            b = button("", name, lambda _, i=idx: self.switch(bool(i)), ("Grid view", "List view")[idx])
            b.setCheckable(True)
            self.views.append(b)
            top.addWidget(b)
        page.addLayout(top)
        self.alert = button("Scan notes", "", self.notes)
        self.alert.hide()
        page.addWidget(self.alert)
        self.scroller = QScrollArea()
        self.scroller.setWidgetResizable(True)
        self.scroller.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        page.addWidget(self.scroller, 1)
        self.container = QWidget(objectName="base")
        self.scroller.setWidget(self.container)
        self.grid = QGridLayout(self.container)
        self.grid.setSpacing(16)
        self.grid.setContentsMargins(22, 2, 22, 22)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.pager = box(gap=10)
        page.addLayout(self.pager)

    def caption(self, layout, text):
        heading = label(text, "caps")
        heading.setContentsMargins(11, 0, 0, 7)
        layout.addWidget(heading)

    def root_buttons(self):
        content = QWidget()
        layout = box(content, True, gap=4)
        self.roots = {}
        for root in self.prefs.roots:
            b = button(
                " " + (root.name or str(root)).replace("&", "&&"),
                "folder",
                lambda _, path=root: self.select(0, path),
                role="nav",
            )
            b.setCheckable(True)
            b.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            b.setText(
                " "
                + b.fontMetrics()
                .elidedText(
                    root.name or str(root), Qt.TextElideMode.ElideMiddle, self.sidebar.width() - 86
                )
                .replace("&", "&&")
            )
            self.roots[root] = b
            layout.addWidget(b)
        layout.addStretch()
        self.root_area.setWidget(content)

    def folders(self):
        dialog = Folders(self)
        if dialog.exec() and self.prefs.roots != dialog.roots:
            self.prefs.roots = dialog.roots
            self.save()
            self.root_buttons()
            self.records.clear()
            self.select(0)
            self.refresh()

    def save(self):
        try:
            self.prefs.save()
            self.prefs.warning = ""
        except OSError:
            message(
                self,
                "Settings unavailable",
                "Your selection works for this session. Check write access to your local settings folder.",
            )

    def focus_search(self):
        self.search.setFocus()
        self.search.selectAll()

    def search_changed(self):
        self.back()
        self.page = 0
        self.location = 0
        self.debounce.start()

    def first_result(self):
        if results := self.results():
            self.show_project(results[0].path)

    def escape(self):
        if self.detail:
            self.back()
        elif self.search.text():
            self.search.clear()
        else:
            self.select(0)

    def sort_changed(self, sort):
        self.prefs.sort = sort
        self.save()
        self.page_to(0)

    def select(self, section, folder=None):
        self.section, self.folder = section, folder
        self.search.clear()
        self.back()
        self.page_to(0)

    def switch(self, compact):
        self.prefs.list_view = compact
        self.save()
        self.page_to(0)

    def favorite(self, path, checked):
        (self.prefs.stars.add if checked else self.prefs.stars.discard)(path)
        self.save()
        self.render()

    def results(self):
        return query(self.records.values(), self.prefs, self.search.text(), self.section, self.folder)

    def refresh(self):
        if self.worker:
            self.again = True
            self.worker.stop.set()
            return
        load_image.cache_clear()
        self.warnings = [self.prefs.warning] if self.prefs.warning else []
        self.worker = Scan(self.prefs.roots.copy(), self.prefs.selected.copy())
        self.worker.initial.connect(self.receive)
        self.worker.updated.connect(self.update_item)
        self.worker.warning.connect(self.warnings.append)
        self.worker.finished.connect(self.finished)
        self.reload.setEnabled(False)
        self.status.setText("Scanning folders…")
        self.render()
        self.worker.start()

    def receive(self, items):
        if self.again:
            return
        self.records = {p.path: p for p in items}
        self.checked = 0
        self.status.setText(f"Checking Git · {len(items)} projects")
        self.render()

    def update_item(self, item):
        if not self.again:
            self.records[item.path] = item
            self.checked += 1
            self.status.setText(f"Checking Git · {self.checked} of {len(self.records)}")
            if self.checked % 12 == 0:
                self.debounce.start()

    def finished(self):
        self.worker.deleteLater()
        self.worker = None
        if self.closing:
            self.close()
            return
        if self.again:
            self.again = False
            self.refresh()
            return
        self.reload.setEnabled(True)
        self.status.setText(
            f"{len(self.records)} local project" + ("" if len(self.records) == 1 else "s")
        )
        self.render()
        if self.detail:
            path = self.detail.item.path
            if path in self.records:
                self.show_project(path)
            else:
                self.back()

    def notes(self):
        message(self, "Scan notes", "\n".join(self.warnings[:12]))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "grid"):
            self.debounce.start()

    def page_to(self, number):
        self.page = number
        self.location = 0
        self.scroller.verticalScrollBar().setValue(0)
        self.render()

    def render(self):
        self.debounce.stop()
        pos = self.scroller.verticalScrollBar().value()
        matches = self.results()
        self.title.setText(
            (self.folder.name or str(self.folder)) if self.folder else FILTERS[self.section]
        )
        self.title.setMaximumWidth(
            max(135, self.width() - self.sidebar.width() - round(360 * theme.scale))
        )
        self.total.setText(str(len(matches)))
        self.alert.setVisible(bool(self.warnings))
        for i, b in enumerate(self.tabs):
            b.setChecked(i == self.section and self.folder is None)
            paint_icon(b)
            self.totals[i].setText(str(sum(self.prefs.flags(item)[i] for item in self.records.values())))
        for root, b in self.roots.items():
            b.setChecked(self.folder == root)
            paint_icon(b)
        width = self.width() - self.sidebar.width() - 40
        allow_list = width >= (625 * theme.scale)
        compact = self.prefs.list_view and allow_list
        for i, b in enumerate(self.views):
            b.setEnabled(i == 0 or allow_list)
            b.setChecked(i == int(compact))
            paint_icon(b)
        clear(self.grid)
        clear(self.pager)
        for i in range(self.columns):
            self.grid.setColumnStretch(i, 0)
        self.columns = 1 if compact else max(1, min(6, int(width / (330 * theme.scale))))
        for i in range(self.columns):
            self.grid.setColumnStretch(i, 1)
        if not matches:
            empty = QWidget()
            detail = box(empty, True, 32, 12)
            detail.addSpacing(46)
            scanning = bool(self.worker) and not self.records
            if scanning:
                title, desc = (
                    "Scanning project folders…",
                    "You can keep using the dashboard while the scan runs.",
                )
            elif not self.records:
                title, desc = (
                    "Choose a project folder",
                    "Add a folder with a Git repository, a README or a project manifest.",
                )
            elif self.section == 1 and not self.search.text():
                title, desc = "No favorites yet", "Select a star on a project to keep it here."
            else:
                title, desc = "No matching projects", "Try a different search or return to all projects."
            for s, k in ((title, "heading"), (desc, "muted")):
                caption = label(s, k, True)
                caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
                detail.addWidget(caption)
            if not scanning:
                detail.addWidget(
                    button(
                        "All projects" if self.records else "Manage folders",
                        "all" if self.records else "folder",
                        (lambda: self.select(0)) if self.records else self.folders,
                        role="primary",
                    ),
                    0,
                    Qt.AlignmentFlag.AlignCenter,
                )
            self.grid.addWidget(empty, 0, 0, 1, self.columns)
            return
        size = 36
        self.page = min((len(matches) - 1) // size, self.page)
        for i, item in enumerate(matches[self.page * size : (self.page + 1) * size]):
            self.grid.addWidget(Tile(self, item, compact), i // self.columns, i % self.columns)
        if len(matches) > size:
            self.pager.addStretch()
            for offset, name, key in ((-1, "Previous", "prev"), (1, "Next", "next")):
                b = button(name, key, lambda _, n=offset: self.page_to(self.page + n))
                b.setEnabled(0 <= self.page + offset <= (len(matches) - 1) // size)
                self.pager.addWidget(b)
                if offset == -1:
                    self.pager.addWidget(
                        label(f"Page {self.page + 1} of {(len(matches) - 1) // size + 1}")
                    )
            self.pager.addStretch()
        if pos:
            self.scroller.verticalScrollBar().setValue(pos)

    def show_project(self, path):
        if path not in self.records:
            return
        if not self.detail:
            self.location = self.scroller.verticalScrollBar().value()
        else:
            self.stack.removeWidget(self.detail)
            self.detail.deleteLater()
        self.detail = Detail(self, self.records[path])
        self.stack.addWidget(self.detail)
        self.stack.setCurrentWidget(self.detail)

    def back(self):
        if self.detail:
            self.stack.removeWidget(self.detail)
            self.detail.deleteLater()
            self.detail = None
            self.stack.setCurrentIndex(0)
            self.scroller.verticalScrollBar().setValue(self.location)

    def open_folder(self, item):
        if not _safe_root(item.path) or not QDesktopServices.openUrl(QUrl.fromLocalFile(str(item.path))):
            message(
                self,
                "Folder unavailable",
                "The project folder could not be opened. Refresh to check its location.",
            )

    def configure(self, item):
        dlg = QDialog(self)
        dlg.setWindowTitle("Launch settings")
        layout = box(dlg, True, 22, 15)
        dlg.resize(540, 290)
        layout.addWidget(label("Launch settings", "heading"))
        layout.addWidget(
            label(
                "Choose a program inside this project. Each launch requires confirmation. Only run software you trust.",
                "muted",
                True,
            )
        )
        items = QComboBox()
        items.setAccessibleName("Launch program")
        items.addItem("Automatic detection", None)
        choices = list(item.launchers)
        target = self.prefs.selected.get(item.path)
        if target and target not in choices:
            choices.append(target)
        for choice in choices:
            items.addItem(choice.name, choice)
        items.setCurrentIndex(choices.index(target) + 1 if target else 0)
        info = selectable("")
        layout.addWidget(items)
        layout.addWidget(info, 1)

        def update():
            path = items.currentData() or next(iter(item.launchers), None)
            info.setText(str(path) if path else "No compatible build detected.")

        def browse():
            path, _ = QFileDialog.getOpenFileName(
                dlg,
                "Choose program",
                str(item.path),
                "Programs (*.exe)" if os.name == "nt" else "Programs (*)",
                options=QFileDialog.Option.DontResolveSymlinks,
            )
            if path:
                try:
                    program = validate_launcher(item.path, Path(path))
                except ValueError as ex:
                    message(dlg, "Cannot use this file", str(ex))
                    return
                items.addItem(program.name, program)
                items.setCurrentIndex(items.count() - 1)

        items.currentIndexChanged.connect(update)
        update()
        row = box(gap=8)
        row.addWidget(button("Browse", "folder", browse))
        row.addStretch()
        row.addWidget(button("Cancel", "", dlg.reject))
        row.addWidget(button("Save", "", dlg.accept, role="primary"))
        layout.addLayout(row)
        if dlg.exec():
            if choice := items.currentData():
                try:
                    self.prefs.selected[item.path] = validate_launcher(item.path, choice)
                except ValueError as ex:
                    message(self, "Program unavailable", str(ex))
                    return
            else:
                self.prefs.selected.pop(item.path, None)
            self.save()
            if item.unavailable:
                self.refresh()
            self.render()
            if self.detail:
                self.show_project(item.path)

    def launch(self, item):
        target = self.prefs.target(item)
        if not target:
            self.configure(item)
            return
        try:
            program = validate_launcher(item.path, target)
            if message(
                self,
                "Launch program?",
                f"Run this local program? Only continue if you trust the project and its files.\n\nProgram\n{program}\n\nWorking folder\n{program.parent}",
                True,
            ):
                run_launcher(item.path, program)
        except (ValueError, OSError) as ex:
            message(self, "Launch failed", str(ex) + "\n\nCheck Launch settings in the project details.")

    def closeEvent(self, event):
        if self.worker:
            self.closing = True
            self.worker.stop.set()
            # Closing a hidden last window never emits lastWindowClosed.
            # Keep it visible until the active readers have returned.
            self.status.setText("Finishing scan…")
            self.setEnabled(False)
            event.ignore()
        else:
            event.accept()


def main():
    app = QApplication([sys.argv[0]])
    app.setApplicationName(APP_NAME)
    app.setOrganizationName("JramJAM")
    theme.apply()
    window = Dashboard()
    window.show()
    return app.exec()
