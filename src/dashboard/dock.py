"""Persistent selection summary below the project workspace."""

from html import escape

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QFrame, QLabel, QSizePolicy

from .catalog import date_label
from .models import Project
from .preview import Gallery, Preview
from .theme import box, button, label, paint_icon, theme
from .views import state


class DockText(QLabel):
    """Keep long data on one line and preserve the full value for assistive technology."""

    def __init__(self, role=""):
        super().__init__(objectName=role)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def display(self, value):
        self.setAccessibleName(" ".join(value.split()))
        self.setToolTip("<qt>" + escape(value) + "</qt>")
        self.elide()

    def elide(self):
        text = self.fontMetrics().elidedText(
            self.accessibleName(), Qt.TextElideMode.ElideRight, self.width()
        )
        self.setText(text)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.elide()


class ProjectDock(QFrame):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.item = None
        self.preview = None
        self.setAccessibleName("Selected project")
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        layout = box(self, vertical=True)

        header = QFrame(objectName="bar")
        row = box(header, gap=6)
        row.setContentsMargins(18, 3, 12, 3)
        self.name = DockText()
        self.name.setMaximumWidth(round(150 * theme.scale))
        row.addWidget(self.name, 1)
        self.overview = button(
            "Overview", "expand", lambda: owner.show_project(self.item.path), "Open full details", "flat"
        )
        self.shots = button("Screenshots", "photo", self.gallery, "Browse screenshots", "flat")
        self.settings = button(
            "Launch settings", "settings", lambda: owner.configure(self.item), "Launch settings", "flat"
        )
        for control in (self.overview, self.shots, self.settings):
            row.addWidget(control)
        row.addStretch(1)
        self.toggle = button("Collapse panel", "down", self.toggle_panel)
        row.addWidget(self.toggle)
        layout.addWidget(header)

        self.body = QFrame(objectName="dockBody")
        self.contents = box(self.body, gap=24)
        self.contents.setContentsMargins(18, 12, 18, 12)
        self.body.setMinimumHeight(180)
        info = box(vertical=True, gap=4)
        info.addWidget(label("Latest commit", "muted"))
        self.summary = DockText("sub")
        self.revision = DockText("muted")
        self.changes = DockText()
        info.addWidget(self.summary, 1)
        info.addWidget(self.revision)
        info.addStretch(1)
        info.addWidget(self.changes)
        self.contents.addLayout(info, 5)

        files = box(vertical=True, gap=4)
        files.addWidget(label("Project folder", "muted"))
        line = box(gap=4)
        self.folder = button("Folder", "folder", lambda: owner.open_folder(self.item), role="flat")
        self.folder.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        line.addWidget(self.folder, 1)
        line.addWidget(button("", "copy", self.copy_path, "Copy project path", "flat"))
        files.addLayout(line)
        files.addStretch(1)
        files.addWidget(label("Last file activity", "muted"))
        self.activity = DockText()
        files.addWidget(self.activity)
        self.contents.addLayout(files, 4)
        layout.addWidget(self.body)
        self.sync_panel()

    def toggle_panel(self):
        self.owner.prefs.collapsed = not self.owner.prefs.collapsed
        self.sync_panel()
        self.owner.save()

    def sync_panel(self):
        collapsed = self.owner.prefs.collapsed
        self.toggle.setProperty("glyph", "up" if collapsed else "down")
        self.toggle.setText("Show panel" if collapsed else "Collapse panel")
        self.toggle.setAccessibleName(self.toggle.text() + " for selected project")
        paint_icon(self.toggle)
        self.body.setVisible(not collapsed)
        self.setVisible(self.item is not None)
        self.arrange()

    def update_project(self, item: Project | None):
        if item is self.item:
            return
        self.item = item
        if self.preview:
            self.contents.removeWidget(self.preview)
            self.preview.hide()
            self.preview.deleteLater()
            self.preview = None
        if item is None:
            self.name.display("")
            self.sync_panel()
            return

        d, git = item.details, item.git
        self.name.display(d.name)
        self.shots.setEnabled(bool(d.images))
        self.shots.setAccessibleName(f"Browse screenshots ({len(d.images)})")
        if d.images:
            self.preview = Preview(item, self.gallery)
            self.preview.setProperty("thumbnail", True)
            self.preview.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
            self.preview.setFixedWidth(280)
            self.contents.insertWidget(0, self.preview)
        known = git.state in ("changes", "clean")
        self.summary.display(git.summary or ("No commits yet" if known else state(git)[0]))
        self.revision.display(f"{git.commit}   ·   {date_label(git.committed)}" if git.commit else "")
        self.changes.display(
            f"{git.staged} staged    {git.modified} modified    "
            f"{git.untracked} untracked    {git.conflicts} conflicts"
            if known
            else git.note
        )
        self.folder.setToolTip("<qt>" + escape(str(item.path)) + "</qt>")
        self.folder.setAccessibleName("Open project folder " + str(item.path))
        self.activity.display(
            (d.activity_file + "   ·   " if d.activity_file else "") + date_label(d.edited)
        )
        self.sync_panel()

    def arrange(self):
        if not self.item:
            return
        self.body.setMinimumHeight(114 if self.owner.height() < 640 else 180)
        compact = self.width() < 810 * theme.scale
        if self.preview:
            self.preview.setVisible(self.width() >= 1020 * theme.scale)
        self.shots.setText("" if compact else f"Screenshots  {len(self.item.details.images)}")
        self.settings.setText("" if compact else "Launch settings")
        self.overview.setText("" if compact else "Overview")
        path = self.item.path
        root = next((r for r in self.owner.prefs.roots if path.is_relative_to(r)), path)
        text = str(path.relative_to(root.parent))
        tail = self.folder.fontMetrics().elidedText(
            text, Qt.TextElideMode.ElideLeft, max(40, self.width() // 4 - 52)
        )
        self.folder.setText(tail.replace("&", "&&"))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.arrange()

    def copy_path(self):
        QApplication.clipboard().setText(str(self.item.path))

    def gallery(self):
        if self.item and self.item.details.images:
            Gallery(self.owner, self.item, 0).exec()
