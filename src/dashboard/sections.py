"""Read-only work queues for Git, tasks, launchers and project folders."""

from html import escape

from PySide6.QtCore import QSignalBlocker, QSize, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QHeaderView, QTreeWidget, QTreeWidgetItem, QWidget

from .catalog import date_label
from .theme import box, button, icon, paint_icon, theme
from .views import launch_button, state

# Column widths are minima in logical pixels. The working column absorbs extra space.
COLUMNS = {
    2: (
        ("Project", 192),
        ("Branch", 135),
        ("Staged", 78),
        ("Modified", 90),
        ("Untracked", 100),
        ("Conflicts", 90),
        ("Activity", 104),
        ("", 128),
    ),
    3: (
        ("Project / Task", 280),
        ("Branch / Source", 240),
        ("Git status / Task type", 174),
        ("Activity", 110),
        ("", 48),
    ),
    4: (("Project", 200), ("Launch program", 230), ("Selection", 106), ("Activity", 110), ("", 184)),
    5: (
        ("Folder / Project", 225),
        ("Language", 126),
        ("Git status", 128),
        ("Tasks", 80),
        ("Activity", 110),
        ("", 184),
    ),
}


def status(item):
    git = item.git
    changes = [
        f"{n} {label}"
        for n, label in (
            (git.staged, "staged"),
            (git.modified, "modified"),
            (git.untracked, "untracked"),
            (git.conflicts, "conflicts"),
        )
        if n
    ]
    return ", ".join(changes) or state(git)[0]


class SectionView(QTreeWidget):
    """Keep the selected project in sync even when moving between its child rows."""

    def __init__(self, owner, section, items):
        super().__init__()
        self.owner = owner
        self.section = section
        self.rows = {}
        self.setAccessibleName({2: "Git changes", 3: "Open tasks", 4: "Runnable", 5: "Folders"}[section])
        self.setRootIsDecorated(section != 4)
        self.setExpandsOnDoubleClick(False)
        self.setHorizontalScrollMode(self.ScrollMode.ScrollPerPixel)
        self.setVerticalScrollMode(self.ScrollMode.ScrollPerPixel)
        self.setIconSize(QSize(theme.font + 2, theme.font + 2))
        self.setIndentation(theme.font + 8)
        self.setStyleSheet(f"""
            QTreeWidget {{ background: {theme.bg}; color: {theme.ink}; border: 0;
                selection-background-color: {theme.soft}; selection-color: {theme.selected_text}; }}
            QTreeWidget::item {{ padding: 1px 6px; }}
            QTreeWidget::item:selected {{ background: {theme.soft}; color: {theme.selected_text}; }}
            QTreeWidget::item:selected:focus {{ border-bottom: 1px solid {theme.focus}; }}
            QHeaderView::section {{ background: {theme.panel}; color: {theme.muted};
                padding: 6px; border: 0; border-bottom: 1px solid {theme.line}; font-weight: 600; }}
        """)
        columns = COLUMNS[section]
        self.setHeaderLabels([name for name, _ in columns])
        header = self.header()
        header.setStretchLastSection(False)
        header.setSectionsMovable(False)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        for i, (_, width) in enumerate(columns):
            self.setColumnWidth(i, round(width * theme.font / 13))
        self.flex = 1 if section == 4 else 0
        header.setSectionResizeMode(self.flex, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(len(columns) - 1, QHeaderView.ResizeMode.Fixed)
        header.sectionResized.connect(self.fit_columns)
        if section == 5:
            self.add_folders(items)
        else:
            for item in items:
                self.add_project(item, self)
        self.expandAll()
        self.select_path(owner.selected)
        self.currentItemChanged.connect(self.changed)
        self.itemActivated.connect(self.activate)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit_columns()

    def fit_columns(self):
        # Preserve an intelligible name or path and allow horizontal scrolling on small windows.
        fixed = sum(self.columnWidth(i) for i in range(self.columnCount()) if i != self.flex)
        minimum = round(COLUMNS[self.section][self.flex][1] * theme.font / 13)
        self.setColumnWidth(self.flex, max(minimum, self.viewport().width() - fixed))

    def add_folders(self, items):
        # A nested scan location takes precedence over its parent.
        roots = sorted(self.owner.prefs.roots, key=lambda path: len(path.parts), reverse=True)
        folders = {}
        for item in items:
            root = next((path for path in roots if item.path.is_relative_to(path)), item.path.parent)
            folders.setdefault(root, []).append(item)
        for root, projects in folders.items():
            count = len(projects)
            group = self.row(self, None, [f"{root}    ·    {count} project{'s' if count != 1 else ''}"])
            group.setIcon(0, icon("folder", theme.accent))
            group.setFirstColumnSpanned(True)
            for item in projects:
                self.add_project(item, group)

    def row(self, parent, item, cells):
        row = QTreeWidgetItem(parent, cells)
        row.project = item
        height = {2: 42, 3: 30, 4: 58, 5: 44}[self.section]
        row.setSizeHint(0, QSize(0, round(height * theme.font / 13)))
        for col, text in enumerate(cells):
            if text:
                row.setToolTip(col, f"<qt>{escape(text)}</qt>")
        return row

    def add_project(self, item, parent):
        d, git = item.details, item.git
        if self.section == 2:
            cells = [
                git.branch,
                str(git.staged),
                str(git.modified),
                str(git.untracked),
                str(git.conflicts),
            ]
        elif self.section == 3:
            cells = [git.branch, status(item)]
        elif self.section == 4:
            target = self.owner.prefs.target(item)
            program = (
                str(target.relative_to(item.path)) if target.is_relative_to(item.path) else str(target)
            )
            cells = [program, "Manual" if item.path in self.owner.prefs.selected else "Automatic"]
        else:
            cells = [d.stack, status(item), str(len(d.issues))]
        stamp = date_label(item.activity)
        row = self.row(parent, item, [d.name, *cells, stamp])
        self.rows[item.path] = row
        row.setToolTip(0, f"<qt>{escape(str(item.path))}</qt>")
        starred = item.path in self.owner.prefs.stars
        row.setIcon(0, icon("star", theme.gold if starred else theme.muted, starred))
        font = row.font(0)
        font.setBold(True)
        row.setFont(0, font)
        if self.section == 2:
            for col in range(2, 6):
                if row.text(col) != "0":
                    row.setForeground(col, QColor(theme.gold))
            upstream = (
                f"{git.upstream}   ·   {git.ahead} ahead, {git.behind} behind (local refs)"
                if git.upstream
                else "No upstream comparison"
            )
            for name, text in (("Latest commit", git.summary or "Unavailable"), ("Upstream", upstream)):
                detail = self.row(row, item, [f"{name}     {text}"])
                detail.setFirstColumnSpanned(True)
                detail.setForeground(0, QColor(theme.muted))
        if self.section == 3:
            for col in range(self.columnCount()):
                row.setBackground(col, QColor(theme.panel))
            for issue in d.issues:
                child = self.row(row, item, [issue.text, f"{issue.file}:{issue.line}", issue.kind])
                child.setIcon(0, icon("tasks" if issue.kind == "Checklist" else "code", theme.muted))
                child.setForeground(1, QColor(theme.muted))
                child.setForeground(2, QColor(theme.muted))
        if self.section in (3, 5) and git.state == "changes":
            row.setForeground(2, QColor(theme.gold))
        self.add_controls(row, item)

    def add_controls(self, row, item):
        controls = QWidget()
        bar = box(controls, gap=4)
        bar.addStretch()
        if self.section == 2:
            bar.addWidget(button("Details", "", lambda: self.owner.show_project(item.path)))
        if self.section in (4, 5):
            if self.section == 4:
                edit = button(
                    "", "settings", lambda: self.owner.configure(item), "Launch settings", "flat"
                )
                bar.addWidget(edit)
            else:
                bar.addWidget(
                    button("", "folder", lambda: self.owner.open_folder(item), "Open folder", "flat")
                )
            launch = launch_button(self.owner, item, bar)
            launch.setObjectName("")
            paint_icon(launch)
        more = button("", "more", None, "Options for " + item.details.name, "flat")
        more.clicked.connect(
            lambda: self.owner.project_menu(item, more.mapToGlobal(more.rect().bottomLeft()))
        )
        bar.addWidget(more)
        self.setItemWidget(row, self.columnCount() - 1, controls)

    def select_path(self, path):
        row = self.rows.get(path)
        if row is not None and getattr(self.currentItem(), "project", None) != row.project:
            with QSignalBlocker(self):
                self.setCurrentItem(row)

    def changed(self, row, previous):
        if row and row.project:
            self.owner.select_project(row.project.path)

    def activate(self, row, column):
        if row.project:
            self.owner.show_project(row.project.path)
        else:
            row.setExpanded(not row.isExpanded())

    def contextMenuEvent(self, event):
        if event.reason() == event.Reason.Keyboard:
            row = self.currentItem()
            pos = self.viewport().mapToGlobal(self.visualItemRect(row).center()) if row else None
        else:
            pos = event.globalPos()
            row = self.itemAt(self.viewport().mapFromGlobal(pos))
        if row and row.project:
            self.owner.project_menu(row.project, pos)
        else:
            super().contextMenuEvent(event)
