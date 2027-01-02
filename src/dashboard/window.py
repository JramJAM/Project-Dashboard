"""Native desktop shell and user actions."""

from __future__ import annotations

import sys
import time
from pathlib import Path

from PySide6.QtCore import QEvent, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QIcon, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QBoxLayout,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QWidget,
)

from . import APP_NAME
from .build_dialog import BuildDialog
from .catalog import FILTERS, RELEASE_SORT, SORTS, Preferences, query, resource
from .discovery import _safe_root
from .dock import ProjectDock
from .launch import replacement, run_launcher, validate_launcher
from .launcher import Launcher
from .license import LicenseTarget
from .preview import load_image
from .releases import Releases
from .scan import Scan
from .sections import SectionView
from .theme import box, button, icon, label, paint_icon, system_colors, theme
from .theme_library import ThemeLibrary
from .theme_picker import ThemePicker, tooltip
from .views import Detail, Tile, launch_button


def message(owner, title, text):
    dlg = QMessageBox(owner)
    dlg.setWindowTitle(title)
    dlg.setTextFormat(Qt.TextFormat.PlainText)
    dlg.setText(text)
    if body := dlg.findChild(QLabel, "qt_msgbox_label"):
        body.setProperty("notice", "information" if title == "Scan notes" else "error")
    dlg.exec()
    dlg.deleteLater()


def launch_prompt(owner, program):
    dlg = QMessageBox(owner)
    dlg.setWindowTitle("Launch file?")
    dlg.setTextFormat(Qt.TextFormat.PlainText)
    dlg.setText(
        "Open or run this file? Only continue if you trust it and its associated application."
        f"\n\nFile\n{program}\n\nFile location\n{program.parent}"
    )
    dlg.setIcon(QMessageBox.Icon.Warning)
    if body := dlg.findChild(QLabel, "qt_msgbox_label"):
        body.setProperty("notice", "warning")
    dlg.setStandardButtons(QMessageBox.StandardButton.Cancel)
    launch = dlg.addButton("Launch", QMessageBox.ButtonRole.AcceptRole)
    dlg.setDefaultButton(QMessageBox.StandardButton.Cancel)
    dlg.setCheckBox(QCheckBox("Don’t ask again for any project", dlg))
    return dlg, launch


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
    appearance_changed = Signal()

    def __init__(self, prefs=None, *, live_theme=True):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(QIcon(str(resource("assets/dashboard.svg"))))
        self.prefs = prefs or Preferences()
        self.library = ThemeLibrary(self.prefs.file.parent)
        self.forced = None if live_theme else getattr(theme, "forced", None)
        theme.apply(self.forced, self.library)
        self.records = {}
        self.selected = None
        self.section_list = False
        self.releases = Releases(self)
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
        self.build_dialog = None
        self.launcher = Launcher(self)
        self.build()
        self.search.setFocus()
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
        theme.native_style(self)

    def theme_changed(self):
        if system_colors() != theme.signature:
            self.apply_appearance()

    def eventFilter(self, watched, event):
        if (
            watched is getattr(self, "search", None)
            and event.type() == QEvent.Type.KeyPress
            and event.key() == Qt.Key_Down
            and not self.detail
        ):
            if self.debounce.isActive():
                self.render()
            if self.section_view:
                self.section_view.setFocus()
                return True
            if tile := self.tiles.get(self.selected):
                tile.setFocus()
                self.scroller.ensureWidgetVisible(tile)
                return True
        if watched is self.mode_button:
            if (
                event.type() == QEvent.Type.MouseButtonPress
                and event.button() == Qt.MouseButton.RightButton
            ):
                self.toggle_mode(reset=True)
                return True
            if event.type() == QEvent.Type.ContextMenu:
                return True
        return super().eventFilter(watched, event)

    def opposite(self):
        current = self.library.current
        return self.library.partner(current) if current else None

    def toggle_mode(self, *, reset=False):
        other = self.opposite()
        if reset or QApplication.keyboardModifiers() & Qt.KeyboardModifier.ShiftModifier:
            key = "system"
        elif other:
            key = "theme:" + other.id
        else:
            key = "light" if theme.dark else "dark"
        try:
            self.library.select(key)
        except ValueError as error:
            message(self, "Appearance unavailable", str(error))
            return
        self.apply_appearance()

    def show_themes(self):
        picker = ThemePicker(self)
        picker.exec()
        picker.deleteLater()
        self.palette_button.setFocus()

    def sync_appearance(self):
        self.mode_button.setProperty("glyph", "moon" if theme.dark else "sun")
        source = "System Default" if self.library.selected == "system" else "Manual"
        if theme.custom:
            source = theme.custom.name
        if theme.high:
            source = "High contrast"
        state = f"App appearance: {'Dark' if theme.dark else 'Light'} ({source})"
        other = self.opposite()
        target = "light mode" if theme.dark else "dark mode"
        if other:
            target = f"{other.name} ({'Dark' if other.dark else 'Light'})"
        help_text = f"Click to switch to {target}. Right-click or Shift-click to restore System Default."
        if theme.high:
            help_text += " High contrast takes priority."
        self.mode_button.setToolTip(tooltip(state + "\n" + help_text))
        self.mode_button.setAccessibleName(state)
        self.mode_button.setAccessibleDescription(help_text)
        paint_icon(self.mode_button)
        self.search_icon.setIcon(icon("search", theme.placeholder))

    def apply_appearance(self):
        # Recolor in place to keep focus, search selection, scroll and gallery position.
        previous = theme.scale, theme.font
        theme.apply(self.forced, self.library, transition=True)
        if previous != (theme.scale, theme.font):
            path = self.detail.item.path if self.detail else None
            index = self.detail.index if self.detail else 0
            text = self.search.text()
            pos = (
                self.stack.currentWidget().verticalScrollBar().value()
                if path
                else self.scroller.verticalScrollBar().value()
            )
            status = self.status.text()
            self.detail = None
            self.build()
            self.status.setText(status)
            self.reload.setEnabled(not self.worker)
            self.search.blockSignals(True)
            self.search.setText(text)
            self.search.blockSignals(False)
            self.render()
            if path:
                self.show_project(path)
                if index and self.detail:
                    self.detail.show_image(index)
            (self.detail or self.scroller).verticalScrollBar().setValue(pos)
            self.corner.raise_()
        if self.section_view:
            self.render()
        self.sync_appearance()
        self.appearance_changed.emit()

    def build(self):
        main = QWidget(objectName="base")
        self.setCentralWidget(main)
        layout = box(main, True)
        bar = QFrame(objectName="bar")
        header = self.header = QGridLayout(bar)
        header.setSpacing(10)
        header.setContentsMargins(10, 6, 10, 6)
        pair = box(gap=3)
        self.mode_button = button("", "moon", self.toggle_mode, role="appearance", size=20)
        self.mode_button.installEventFilter(self)
        self.palette_button = button(
            "", "palette", self.show_themes, "Color themes and System Default", "appearance", 20
        )
        self.palette_button.setAccessibleName("Color themes")
        for b in (self.mode_button, self.palette_button):
            b.setFixedSize(round(35 * theme.scale), round(35 * theme.scale))
            b.setIconSize(QSize(20, 20) * theme.scale)
            pair.addWidget(b)
        header.addLayout(pair, 0, 3)
        self.menus = QWidget()
        menu_row = box(self.menus, gap=1)
        for name in ("File", "Project", "View", "Tools"):
            control = button(name, "", None, role="flat")
            control.clicked.connect(lambda _, title=name, b=control: self.commands(title, b))
            menu_row.addWidget(control)
        header.addWidget(self.menus, 0, 0)
        header.setColumnStretch(1, 1)
        self.context = QWidget()
        self.quick = box(self.context, gap=4)
        header.addWidget(self.context, 0, 2)
        self.section_view = None
        self.tiles = {}
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search projects, branches, tasks…    Ctrl+K")
        self.search.setAccessibleName("Search projects")
        self.search_icon = self.search.addAction(
            icon("search", theme.placeholder), QLineEdit.ActionPosition.LeadingPosition
        )
        self.search.setClearButtonEnabled(True)
        self.search.setMaximumWidth(round(390 * theme.scale))
        self.search.setMinimumWidth(140)
        self.search.textChanged.connect(self.search_changed)
        self.search.returnPressed.connect(self.first_result)
        self.search.installEventFilter(self)
        self.reload = button("F5", "refresh", self.refresh, "Scan again (F5)")
        self.search_group = QWidget()
        tools = box(self.search_group, gap=10)
        tools.addWidget(self.search, 3)
        self.reload.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        tools.addWidget(self.reload)
        tools.addStretch(1)
        self.header_wrapped = None
        self.arrange_header()
        self.sync_appearance()
        layout.addWidget(bar)
        body = box()
        layout.addLayout(body, 1)
        self.sidebar = QFrame(objectName="side")
        self.sidebar.setFixedWidth(round(54 * theme.scale))
        sidebar = box(self.sidebar, True, 5, 6)
        self.tabs = []
        for i, key in enumerate(("all", "star", "git", "tasks", "play", "folder")):
            b = button("", key, lambda _, n=i: self.select(n), FILTERS[i], "nav", 20)
            b.setFixedWidth(round(42 * theme.scale))
            b.setCheckable(True)
            self.tabs.append(b)
            sidebar.addWidget(b)
        sidebar.addStretch()
        sidebar.addWidget(button("", "settings", self.folders, "Manage folders (Ctrl+O)", "flat"))
        body.addWidget(self.sidebar)
        self.stack = QStackedWidget()
        body.addWidget(self.stack, 1)
        home = QWidget(objectName="base")
        self.stack.addWidget(home)
        page = box(home, True, gap=2)
        top = self.project_header = box(gap=8)
        top.setContentsMargins(16, 5, 16, 5)
        caption = box(gap=8)
        self.title = label("", "title")
        self.title.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        self.total = label("", "count")
        caption.addWidget(self.title)
        caption.addWidget(self.total)
        caption.addStretch()
        top.addLayout(caption, 1)
        controls = self.view_controls = box(gap=8)
        controls.addStretch()
        top.addLayout(controls)
        self.folder_button = button("All folders", "folder", self.folder_menu, "Filter by folder", "flat")
        controls.addWidget(self.folder_button)
        self.sort = QComboBox()
        self.sort.setAccessibleName("Sort projects by")
        self.sort.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.sort.addItems(SORTS)
        self.sort.setCurrentText(self.prefs.sort)
        self.sort.currentTextChanged.connect(self.sort_changed)
        controls.addWidget(self.sort)
        self.views = []
        for idx, name in enumerate(("all", "list")):
            b = button("", name, lambda _, i=idx: self.switch(bool(i)), ("Grid view", "List view")[idx])
            b.setCheckable(True)
            self.views.append(b)
            controls.addWidget(b)
        self.special = button("Tasks", "list", self.toggle_special, "Switch section layout")
        controls.addWidget(self.special)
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
        self.grid.setSpacing(12)
        self.grid.setContentsMargins(14, 10, 14, 10)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.pager = box(gap=10)
        page.addLayout(self.pager)

        self.page_layout = page
        self.dock = ProjectDock(self)
        page.addWidget(self.dock)
        self.status = label("", "small")
        self.status.setContentsMargins(16, 6, 12, 7)
        self.status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        footer = box(gap=10)
        footer.addWidget(self.status, 1)
        self.build_status = button("Build results", "", self.show_builds, role="flat")
        self.build_status.setVisible(self.build_dialog is not None)
        footer.addWidget(self.build_status)
        self.hints = label("↑ ↓   Move       Enter   Details       Shift+F10   Options    ", "small")
        footer.addWidget(self.hints)
        layout.addLayout(footer)
        self.specialized = self.section >= 1

    def popup(self, control):
        menu = QMenu(self)
        menu.aboutToHide.connect(menu.deleteLater)
        menu.origin = control.mapToGlobal(control.rect().bottomLeft())
        return menu

    def folder_menu(self):
        menu = self.popup(self.folder_button)
        for root in [None, *self.prefs.roots]:
            action = menu.addAction(str(root).replace("&", "&&") if root else "All folders")
            action.setCheckable(True)
            action.setChecked(root == self.folder)
            action.triggered.connect(lambda _, path=root: self.select(self.section, path))
        menu.addSeparator()
        menu.addAction("Manage folders…", self.folders)
        menu.popup(menu.origin)

    def commands(self, name, control):
        menu = self.popup(control)
        if name == "File":
            menu.addAction("Manage folders…", self.folders)
            menu.addAction("Refresh", self.refresh)
            menu.addAction("Quit", self.close)
        elif name == "Project":
            if item := self.current_project():
                self.project_menu(item, menu.origin)
                menu.deleteLater()
                return
            menu.addAction("No project selected").setEnabled(False)
        elif name == "View":
            for index, title in enumerate(FILTERS):
                menu.addAction(title).triggered.connect(lambda _, i=index: self.select(i))
            menu.addSeparator()
            menu.addAction("Grid", lambda: self.switch(False))
            menu.addAction("List", lambda: self.switch(True))
            menu.addAction(self.dock.toggle.text(), self.dock.toggle.click)
        else:
            builds = menu.addMenu("Build Distributable")
            active = self.build_dialog and self.build_dialog.batch
            current = self.current_project()
            selected = builds.addAction("Selected Project", lambda: self.distribute([current]))
            selected.setEnabled(bool(current and not self.worker and not active))
            all_projects = builds.addAction(
                "All Projects", lambda: self.distribute(list(self.records.values()))
            )
            all_projects.setEnabled(bool(self.records and not self.worker and not active))
            if self.build_dialog:
                builds.addSeparator()
                builds.addAction("Build results", self.show_builds)
            if self.worker:
                builds.addAction("Waiting for scan…").setEnabled(False)
            menu.addSeparator()
            key = self.prefs.quick_key if self.launcher.shortcut else ""
            menu.addAction("Quick Launch…" + ("\t" + key if key else ""), self.launcher.show)
            menu.addAction("Launcher settings…", self.launcher.settings)
            menu.addSeparator()
            menu.addAction("Color themes…", self.show_themes)
            menu.addAction("GitHub release access…", self.release_options)
            menu.addAction("Scan notes", self.notes).setEnabled(bool(self.warnings))
        menu.popup(menu.origin)

    def show_builds(self):
        self.build_dialog.showNormal()
        self.build_dialog.raise_()
        self.build_dialog.activateWindow()

    def distribute(self, items):
        if self.build_dialog:
            if self.build_dialog.batch:
                self.show_builds()
                return
            self.build_dialog.hide()
            self.build_dialog.deleteLater()
        self.build_dialog = BuildDialog(self, items)
        self.build_status.setText("Building…" if self.build_dialog.batch else "Build results")
        self.build_status.show()

    def project_menu(self, item, position):
        menu = QMenu(self)
        menu.aboutToHide.connect(menu.deleteLater)
        menu.addAction("Project details", lambda: self.show_project(item.path))
        menu.addAction("Open folder", lambda: self.open_folder(item))
        starred = item.path in self.prefs.stars
        menu.addAction(
            "Remove from favorites" if starred else "Add to favorites",
            lambda: self.favorite(item.path, not starred),
        )
        menu.addAction(self.launcher.action(item), lambda: self.launch(item))
        self.instance_option(menu, item)
        menu.addAction("Edit path…", lambda: self.configure(item))
        if not self.prefs.ask_before_launch:
            menu.addAction("Ask before launching", self.restore_confirmation)
        menu.popup(position)

    def current_project(self):
        return self.detail.item if self.detail else self.records.get(self.selected)

    def select_project(self, path):
        old = self.tiles.get(self.selected)
        self.selected = path
        if old:
            old.set_selected(False)
        if path in self.tiles:
            self.tiles[path].set_selected(True)
        self.dock.update_project(self.records.get(path))
        self.dock.arrange()
        if self.section_view:
            self.section_view.select_path(path)
        self.sync_project()

    def sync_project(self):
        clear(self.quick)
        if item := self.current_project():
            name = button(
                item.details.name.replace("&", "&&"),
                "folder",
                lambda: self.open_folder(item),
                "Open project folder",
                "flat",
            )
            name.setMaximumWidth(round(178 * theme.scale))
            name.setText(
                name.fontMetrics()
                .elidedText(item.details.name, Qt.ElideRight, round(120 * theme.scale))
                .replace("&", "&&")
            )
            self.quick.addWidget(name)
            if item.git.branch:
                branch = button(
                    item.git.branch.replace("&", "&&"),
                    "git",
                    lambda: self.show_project(item.path),
                    "Show project details",
                    "flat",
                )
                branch.setText(
                    branch.fontMetrics()
                    .elidedText(item.git.branch, Qt.ElideRight, round(86 * theme.scale))
                    .replace("&", "&&")
                )
                self.quick.addWidget(branch)
            launch_button(self, item, self.quick, split=True)

    def release_label(self, item):
        return self.releases.label(item)

    def release_options(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("GitHub release access")
        body = box(dialog, True, 18, 12)
        body.addWidget(label("Last GitHub release", "heading"))
        body.addWidget(
            label(
                "While this sort is active, send GitHub origin owner and repository names "
                "(including private names) to api.github.com for release dates. Published prereleases count. "
                "Dates are cached in memory for 30 minutes. No project files are uploaded.",
                "muted",
                True,
            )
        )
        choice = QComboBox()
        choice.setAccessibleName("GitHub access")
        choice.addItems(["Off — stay offline", "Public releases only", "Use existing GitHub sign-in"])
        modes = ["", "public", "signed"]
        choice.setCurrentIndex(modes.index(self.prefs.release_access or "public"))
        body.addWidget(choice)
        body.addWidget(
            label(
                "Signed access uses GH_TOKEN, GITHUB_TOKEN or the installed GitHub CLI. "
                "Dashboard never saves the token.",
                "muted",
                True,
            )
        )
        row = box(gap=8)
        row.addStretch()
        row.addWidget(button("Cancel", "", dialog.reject))
        row.addWidget(button("Apply", "", dialog.accept, role="primary"))
        body.addLayout(row)
        dialog.resize(470, 300)
        accepted = dialog.exec()
        access = modes[choice.currentIndex()]
        dialog.deleteLater()
        if accepted:
            self.releases.cancel()
            self.releases.expires.clear()
            self.releases.retry = 0
            self.releases.note = ""
            self.prefs.release_dates.clear()
            self.prefs.release_access = access
            if not access:
                self.prefs.release_sort = False
            self.save()
            self.render()
        return accepted and bool(access)

    def folders(self):
        dialog = Folders(self)
        if dialog.exec() and self.prefs.roots != dialog.roots:
            self.prefs.roots = dialog.roots
            self.save()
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
        if sort == RELEASE_SORT:
            if not self.prefs.release_access and not self.release_options():
                self.render()
                return
            self.prefs.release_sort = True
        else:
            if self.section == 0:
                self.prefs.release_sort = False
            self.prefs.sort = sort
        self.save()
        self.page_to(0)

    def toggle_special(self):
        menu = self.popup(self.special)
        menu.addAction("Grid", lambda: self.switch(False))
        menu.addAction("List", lambda: self.switch(True))
        menu.addAction("Section view", lambda: self.select(self.section, self.folder))
        menu.popup(menu.origin)

    def select(self, section, folder=None):
        self.section, self.folder = section, folder
        self.specialized = section >= 1
        self.search.clear()
        self.back()
        self.page_to(0)

    def switch(self, compact):
        self.back()
        self.specialized = False
        if self.section:
            self.section_list = compact
        else:
            self.prefs.list_view = compact
            self.save()
        self.render()
        if tile := self.tiles.get(self.selected):
            self.scroller.ensureWidgetVisible(tile)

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
        self.warnings = [note for note in (self.prefs.warning, self.library.warning) if note]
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
        self.launcher.poll()
        if self.launcher.popup and self.launcher.popup.isVisible():
            self.launcher.popup.fill(preserve=True)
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
            self.arrange_header()
            self.debounce.start()

    def arrange_header(self):
        wrapped = self.width() < round(810 * theme.scale)
        self.context.setVisible(self.width() >= round(1130 * theme.scale))
        if wrapped == self.header_wrapped:
            return
        self.header_wrapped = wrapped
        self.header.addWidget(
            self.search_group, int(wrapped), 0 if wrapped else 1, 1, 4 if wrapped else 1
        )
        self.search_group.layout().setStretch(2, 0 if wrapped else 1)
        self.search.setMaximumWidth(16777215 if wrapped else round(390 * theme.scale))

    def page_to(self, number):
        self.page = number
        self.location = 0
        self.scroller.verticalScrollBar().setValue(0)
        self.render()

    def render(self):
        self.debounce.stop()
        pos = self.scroller.verticalScrollBar().value()
        by_release = self.section == 0 and self.prefs.release_sort
        self.hints.setVisible(self.width() > 1000 * theme.scale and not by_release)
        self.sort.blockSignals(True)
        if self.section == 0 and self.sort.count() == len(SORTS):
            self.sort.addItem(RELEASE_SORT)
        elif self.section and self.sort.count() > len(SORTS):
            self.sort.removeItem(len(SORTS))
        self.sort.setCurrentText(RELEASE_SORT if by_release else self.prefs.sort)
        self.sort.blockSignals(False)
        if not by_release:
            self.releases.cancel()
        if not self.worker:
            if by_release:
                self.releases.refresh()
            text = f"Scan complete    ·    {len(self.records)} local projects"
            if by_release:
                text += "    ·    GitHub publication date    " + self.releases.note
            if self.launcher.error and not self.launcher.shortcut:
                text += "    ·    " + self.launcher.error
            self.status.setText(text)
        matches = self.results()
        self.folder_button.setText("Folder filter" if self.folder else "All folders")
        self.folder_button.setToolTip(tooltip(str(self.folder) if self.folder else "Filter by folder"))
        self.special.setVisible(self.section >= 1)
        if self.section >= 1:
            self.special.setText(["Previews", "Status", "Tasks", "Builds", "Tree"][self.section - 1])
            self.special.setCheckable(True)
            self.special.setChecked(self.specialized)
            paint_icon(self.special)
        for b in self.views:
            b.setVisible(not self.specialized)
        self.total.setText(str(len(matches)))
        if self.section == 3 and matches:
            self.total.setText(
                f"{sum(len(item.details.issues) for item in matches)} tasks in {len(matches)} projects"
            )
        self.title.ensurePolished()
        self.total.ensurePolished()
        title = (self.folder.name or str(self.folder)) if self.folder else FILTERS[self.section]
        available = self.width() - self.sidebar.width() - 44
        tools = self.view_controls.sizeHint().width() + 8
        space = available - self.total.sizeHint().width() - 12
        wrap = space - tools < round(190 * theme.scale)
        direction = QBoxLayout.Direction
        self.project_header.setDirection(direction.TopToBottom if wrap else direction.LeftToRight)
        self.title.setAccessibleName(title)
        self.title.setText(
            self.title.fontMetrics().elidedText(
                title, Qt.TextElideMode.ElideRight, max(40, space if wrap else space - tools)
            )
        )
        self.alert.setVisible(bool(self.warnings))
        for i, b in enumerate(self.tabs):
            b.setChecked(i == self.section)
            paint_icon(b)
            count = sum(self.prefs.flags(item)[i] for item in self.records.values())
            b.setToolTip(f"{FILTERS[i]} ({count})")
        width = self.width() - self.sidebar.width() - 40
        allow_list = width >= (900 * theme.scale)
        compact = (
            (self.section_list if self.section else self.prefs.list_view)
            and allow_list
            and not self.specialized
        )
        previews = self.section == 1 and self.specialized and self.width() >= 920 * theme.scale
        for i, b in enumerate(self.views):
            b.setEnabled(i == 0 or allow_list)
            b.setChecked(i == int(compact))
            paint_icon(b)
        if self.section_view:
            self.page_layout.removeWidget(self.section_view)
            self.section_view.hide()
            self.section_view.deleteLater()
            self.section_view = None
        tree = self.specialized and self.section >= 2
        self.scroller.setVisible(not (tree and bool(matches)))
        self.tiles.clear()
        clear(self.grid)
        clear(self.pager)
        for i in range(self.columns):
            self.grid.setColumnStretch(i, 0)
        self.grid.setVerticalSpacing(2 if compact else 12)
        self.columns = 1 if compact or previews else max(1, min(6, int(width / (301 * theme.scale))))
        for i in range(self.columns):
            self.grid.setColumnStretch(i, 1)
        size = 36
        self.page = min(max(0, (len(matches) - 1) // size), self.page)
        visible = matches if tree else matches[self.page * size : (self.page + 1) * size]
        if not any(item.path == self.selected for item in visible):
            self.selected = visible[0].path if visible else None
        self.select_project(self.selected)
        if tree and matches:
            self.section_view = SectionView(self, self.section, matches)
            self.page_layout.insertWidget(self.page_layout.indexOf(self.scroller), self.section_view, 1)
            return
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
        for i, item in enumerate(visible):
            tile = Tile(self, item, compact)
            self.tiles[item.path] = tile
            self.grid.addWidget(tile, i // self.columns, i % self.columns)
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
        self.sync_project()

    def back(self):
        if self.detail:
            self.stack.removeWidget(self.detail)
            self.detail.deleteLater()
            self.detail = None
            self.stack.setCurrentIndex(0)
            self.sync_project()
            self.scroller.verticalScrollBar().setValue(self.location)

    def open_folder(self, item):
        if not _safe_root(item.path) or not QDesktopServices.openUrl(QUrl.fromLocalFile(str(item.path))):
            message(
                self,
                "Folder unavailable",
                "The project folder could not be opened. Refresh to check its location.",
            )

    def launch_menu(self, item, position):
        menu = QMenu(self)
        menu.setAccessibleName("Launch options")
        edit = menu.addAction("Edit path…")
        edit.triggered.connect(lambda: self.configure(item))
        self.instance_option(menu, item)
        if not self.prefs.ask_before_launch:
            restore = menu.addAction("Ask before launching")
            restore.triggered.connect(self.restore_confirmation)
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(position)

    def instance_option(self, menu, item):
        if self.prefs.target(item) in self.launcher.running:
            menu.addAction("Launch another instance", lambda: self.launch(item, another=True))

    def restore_confirmation(self):
        self.prefs.ask_before_launch = True
        self.save()

    def configure(self, item):
        dlg = QDialog(self)
        dlg.setWindowTitle("Launch settings")
        layout = box(dlg, True, 22, 15)
        dlg.resize(540, 290)
        layout.addWidget(label("Launch settings", "heading"))
        layout.addWidget(
            label(
                "Choose any file inside this project. Only open or run files you trust.",
                "muted",
                True,
            )
        )
        items = QComboBox()
        items.setAccessibleName("Launch file")
        items.addItem("Automatic detection", None)
        choices = list(item.launchers)
        target = self.prefs.selected.get(item.path)
        suggestion = replacement(item.path, target) if target else None
        if suggestion:
            if suggestion not in choices:
                choices.append(suggestion)
            layout.addWidget(
                label(f"Saved file missing. Suggested replacement:\n{suggestion}", "muted", True)
            )
            layout.addWidget(
                button(
                    "Select suggestion",
                    "",
                    lambda: items.setCurrentIndex(choices.index(suggestion) + 1),
                    "Review the new path, then Save to use it",
                )
            )
        if target and target not in choices:
            choices.append(target)
        for choice in choices:
            items.addItem(choice.name, choice)
        items.setCurrentIndex(choices.index(target) + 1 if target else 0)
        info = QPlainTextEdit()
        info.setReadOnly(True)
        info.setAccessibleName("File path")
        info.setMinimumHeight(info.fontMetrics().height() * 3 + 32)
        layout.addWidget(items)
        layout.addWidget(info, 1)

        def update():
            path = items.currentData() or next(iter(item.launchers), None)
            info.setPlainText(str(path) if path else "No compatible build detected.")

        def browse():
            path, _ = QFileDialog.getOpenFileName(
                dlg,
                "Choose file",
                str(item.path),
                "All files (*)",
                options=QFileDialog.Option.DontResolveSymlinks,
            )
            if path:
                try:
                    program = validate_launcher(item.path, Path(path), manual=True)
                except ValueError as ex:
                    message(dlg, "Cannot use this file", str(ex))
                    return
                if program not in choices:
                    choices.append(program)
                    items.addItem(program.name, program)
                items.setCurrentIndex(choices.index(program) + 1)

        items.currentIndexChanged.connect(update)
        update()
        row = box(gap=8)
        row.addWidget(button("Browse", "folder", browse))
        row.addStretch()
        row.addWidget(button("Cancel", "", dlg.reject))
        row.addWidget(button("Save", "", dlg.accept, role="primary"))
        layout.addLayout(row)
        accepted = dlg.exec()
        choice = items.currentData()
        dlg.deleteLater()
        if accepted:
            if choice:
                try:
                    self.prefs.selected[item.path] = validate_launcher(item.path, choice, manual=True)
                except ValueError as ex:
                    message(self, "File unavailable", str(ex))
                    return
            else:
                self.prefs.selected.pop(item.path, None)
            self.save()
            if item.unavailable:
                self.refresh()
            self.render()
            if self.detail:
                self.show_project(item.path)

    def launch(self, item, *, another=False):
        target = self.prefs.target(item)
        if not target:
            self.configure(item)
            return
        try:
            manual = self.prefs.selected.get(item.path) == target
            try:
                program = validate_launcher(item.path, target, manual=manual)
            except ValueError as ex:
                if manual and isinstance(ex.__cause__, FileNotFoundError):
                    self.configure(item)
                    return
                raise
            if not another:
                switched = self.launcher.switch(program)
                if switched is not None:
                    if not switched:
                        self.launcher.poll()
                        message(
                            self,
                            "Cannot switch windows",
                            "The window closed or the desktop refused activation. Check the app or use Launch another instance.",
                        )
                    return
            if self.prefs.ask_before_launch:
                dlg, launch = launch_prompt(self, program)
                dlg.exec()
                confirmed = dlg.clickedButton() == launch
                remember = dlg.checkBox().isChecked()
                dlg.deleteLater()
                if not confirmed:
                    return
                if remember:
                    self.prefs.ask_before_launch = False
                    self.save()
            run_launcher(item.path, program, manual=manual)
            self.prefs.launched[item.path] = time.time()
            self.save()
            self.render()
            self.launcher.after_launch()
        except (ValueError, OSError) as ex:
            message(self, "Launch failed", str(ex) + "\n\nCheck Launch settings in the project details.")

    def closeEvent(self, event):
        if self.build_dialog and self.build_dialog.batch:
            self.show_builds()
            self.build_dialog.info.setText(
                "Wait for the builds to finish or cancel them before closing Dashboard."
            )
            event.ignore()
            return
        self.releases.cancel()
        if self.worker:
            self.closing = True
            self.worker.stop.set()
            # Closing a hidden last window never emits lastWindowClosed.
            # Keep it visible until the active readers have returned.
            self.status.setText("Finishing scan…")
            self.setEnabled(False)
            event.ignore()
        else:
            self.launcher.shutdown()
            event.accept()


def main():
    app = QApplication([sys.argv[0]])
    app.setApplicationName(APP_NAME)
    app.setOrganizationName("JramJAM")
    app.installEventFilter(theme)
    window = Dashboard()
    window.show()
    return app.exec()
