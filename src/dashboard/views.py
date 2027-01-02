"""Project surfaces. All fields from scanned folders use plain text."""

from __future__ import annotations

from html import escape

from PySide6.QtCore import QEvent, QSize, Qt
from PySide6.QtGui import QFontMetrics, QShortcut, QTextLayout
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QGridLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QWidget,
)

from .catalog import RECENT, date_label
from .models import Project
from .preview import Gallery, Preview
from .theme import box, button, label, paint_icon, theme


def state(git):
    return {
        "none": ("No Git", "muted"),
        "unknown": ("Unavailable", "muted"),
        "clean": ("Clean", "green"),
        "changes": ("Changes", "gold"),
        "pending": ("Checking", "muted"),
    }[git.state]


class Excerpt(QLabel):
    def __init__(self, text, lines=1, muted=True):
        super().__init__(objectName="muted" if muted else "")
        self.source = " ".join(text.split())
        self.lines = lines
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setFixedHeight((theme.font + 6) * lines + 2)
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.setAccessibleName(self.source)
        self.setToolTip(f"<qt>{escape(self.source)}</qt>")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        layout = QTextLayout(self.source, self.font())
        layout.beginLayout()
        index = 0
        parts = []
        for _ in range(self.lines - 1):
            line = layout.createLine()
            if not line.isValid():
                break
            line.setLineWidth(self.width())
            end = index + line.textLength()
            if line.naturalTextWidth() > self.width():
                break
            parts.append(self.source[index:end].strip())
            index = end
        layout.endLayout()
        last = self.fontMetrics().elidedText(
            self.source[index:], Qt.TextElideMode.ElideRight, self.width()
        )
        if last:
            parts.append(last)
        self.setText("\n".join(parts))


def indicator(key, text, color="muted", tip=""):
    w = QWidget()
    row = box(w, gap=5)
    image = label("")
    image.setProperty("indicator", key)
    image.setProperty("tone", color)
    theme.paint_indicator(image)
    row.addWidget(image)
    if text:
        info = label(text, "small")
        info.setProperty("tone", color)
        theme.paint_indicator(info)
        row.addWidget(info)
    if tip:
        w.setToolTip(tip)
    return w


def favorite(owner, item):
    b = button("", "star", None, "Favorite " + item.details.name, "flat", 18)
    b.setCheckable(True)
    b.setChecked(item.path in owner.prefs.stars)
    paint_icon(b)
    b.clicked.connect(lambda checked: (paint_icon(b), owner.favorite(item.path, checked)))
    return b


class FolderPath(QPushButton):
    """Use the remaining space without letting the path set the card's width."""

    def __init__(self, path):
        super().__init__(objectName="folderPath")
        self.path = str(path)
        self.setToolTip(self.path)
        self.setAccessibleName("Open project folder " + self.path)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setIconSize(QSize(16, 16))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        metrics = self.fontMetrics()
        width = self.width() - 8  # Leave room for the focus border and padding.
        text = self.path
        if self.property("glyph"):
            width -= self.iconSize().width() + 6
            if width < metrics.horizontalAdvance("...abc"):
                self.setText("")
                return
        full_width = metrics.horizontalAdvance(text)
        if full_width > width:
            # Let Qt preserve character clusters, allowing for three literal dots.
            budget = width - metrics.horizontalAdvance("...") + metrics.horizontalAdvance("…")
            tail = metrics.elidedText(
                text, Qt.TextElideMode.ElideLeft, max(0, min(budget, full_width - 1))
            )
            text = "..." + tail.removeprefix("…")
        self.setText(text.replace("&", "&&"))


def actions(owner, item, layout):
    layout.addWidget(button("Folder", "folder", lambda: owner.open_folder(item), "Open project folder"))
    launch_button(owner, item, layout)


def launch_button(owner, item, layout, *, split=False):
    target = owner.prefs.target(item)
    launch = button(
        "Launch" if target else "Set up",
        "play" if target else "settings",
        lambda: owner.launch(item),
        "Launch file · Right-click for launch options" if target else "Choose a local file",
        "primary" if target else "",
        15,
    )
    owner.launcher.describe(launch, item)
    layout.addWidget(launch)
    launch.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)

    def options(point=None):
        if point is None or not launch.rect().contains(point):
            point = launch.rect().bottomLeft()
        owner.launch_menu(item, launch.mapToGlobal(point))

    launch.customContextMenuRequested.connect(options)
    for key in ("Shift+F10", "Menu"):
        shortcut = QShortcut(key, launch, activated=options)
        shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
    if split and target:
        menu = button("", "down", None, "Launch options for " + item.details.name, size=14)
        menu.clicked.connect(lambda: options())
        layout.addWidget(menu)
    return launch


def git_status(item):
    status, color = state(item.git)
    if item.git.state == "changes":
        changes = [
            f"{getattr(item.git, key)} {key}"
            for key in ("conflicts", "staged", "modified", "untracked")
            if getattr(item.git, key)
        ]
        if len(changes) == 1:
            status = changes[0]
    field = Excerpt(status)
    field.setProperty("tone", color)
    theme.paint_indicator(field)
    if item.git.note:
        field.setToolTip(f"<qt>{escape(item.git.note)}</qt>")
    return field


class Tile(QFrame):
    def __init__(self, owner, item: Project, compact):
        super().__init__(objectName="tile")
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.item = item
        self.compact = compact
        self.owner = owner
        d = item.details
        self.preview = Preview(item, self.select)
        self.preview.setProperty("thumbnail", True)
        self.preview.installEventFilter(self)
        self.preview.setToolTip(f"<qt>{escape(d.description or d.name)}</qt>")
        self.preview.setAccessibleName("Select " + d.name)
        self.name = button("", "", self.open, "View " + d.name, "name")
        self.name.setProperty("square", False)
        self.name.setMinimumWidth(0)
        self.name.setMaximumWidth(16777215)
        self.name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.more = button("", "more", self.menu, "Project options for " + d.name, "flat")
        star = favorite(owner, item)
        fields = box(vertical=not compact, gap=7 if compact else 4)
        fields.addWidget(Excerpt(d.stack, muted=False), 2)
        branch = box(gap=4)
        branch.addWidget(indicator("git", ""))
        branch.addWidget(Excerpt(item.git.branch or "—"), 1)
        fields.addLayout(branch, 3 if compact else 2)
        fields.addWidget(git_status(item), 2)
        count = len(d.issues)
        fields.addWidget(Excerpt(f"{count} task" + ("" if count == 1 else "s")), 2)
        stamp = date_label(item.activity)
        by_release = owner.section == 0 and owner.prefs.release_sort
        if by_release:
            stamp = owner.release_label(item)
        recent = owner.prefs.sort == RECENT and not by_release
        if recent:
            launched = owner.prefs.launched.get(item.path)
            stamp = date_label(launched) if launched else "Never"
        date = Excerpt(stamp)
        if by_release:
            date.setMinimumWidth(date.fontMetrics().horizontalAdvance("0000-00-00") + 3)
        date.setObjectName("small")
        date.setToolTip(f"{stamp} · Last activity: {date_label(item.activity, True)}")
        if recent:
            date.setToolTip(
                "Last launch: " + date_label(launched, True) if launched else "Never launched"
            )
        folder = FolderPath(item.path)
        folder.setProperty("glyph", "folder")
        paint_icon(folder)
        folder.clicked.connect(lambda: owner.open_folder(item))
        row = box(self, not compact, 8, 7)
        if owner.section == 1 and owner.specialized and owner.width() >= 920 * theme.scale:
            self.preview.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            self.preview.setFixedSize(round(214 * theme.scale), round(120 * theme.scale))
            row.setDirection(row.Direction.LeftToRight)
            row.addWidget(self.preview)
            body = box(vertical=True, gap=6)
            heading = box(gap=5)
            heading.addWidget(star)
            heading.addWidget(self.name, 2)
            heading.addWidget(date, 1)
            body.addLayout(heading)
            body.addWidget(Excerpt(item.git.summary or d.description, muted=False))
            fields.setDirection(fields.Direction.LeftToRight)
            body.addLayout(fields)
            row.addLayout(body, 1)
            controls = box(gap=6)
            controls.addWidget(folder)
            folder.setFixedWidth(42)
            row.addLayout(controls)
        elif compact:
            self.preview.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            self.preview.setFixedSize(round(60 * theme.scale), round(34 * theme.scale))
            row.addWidget(star)
            row.addWidget(self.preview)
            row.addWidget(self.name, 4)
            row.addLayout(fields, 9)
            row.addWidget(date, 2)
            row.addWidget(folder, 2)
            controls = row
        else:
            heading = box(gap=3)
            heading.addWidget(star)
            heading.addWidget(self.name, 1)
            heading.addWidget(self.more)
            row.addLayout(heading)
            body = box(gap=10)
            self.preview.setFixedHeight(round(99 * theme.scale))
            body.addWidget(self.preview, 5)
            body.addLayout(fields, 3)
            row.addLayout(body)
            row.addWidget(divider())
            controls = box(gap=6)
            controls.addWidget(folder, 2 if by_release else 6)
            controls.addWidget(date, 4)
            row.addLayout(controls)
        launch_row = box(gap=2)
        self.launch = launch_button(owner, item, launch_row, split=True)
        if compact:
            # Keep the same column widths for Launch and Set up.
            launch_box = QWidget()
            launch_box.setLayout(launch_row)
            launch_box.setFixedWidth(round(137 * theme.scale))
            controls.addWidget(launch_box)
        else:
            controls.addLayout(launch_row)
        if not self.more.parent():
            row.addWidget(self.more)
        self.set_selected(owner.selected == item.path)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(d.name)

    def set_selected(self, selected):
        if self.property("selected") == selected:
            return
        self.setProperty("selected", selected)
        self.launch.setObjectName("primary" if selected and self.owner.prefs.target(self.item) else "")
        for control in (self, self.launch):
            control.style().unpolish(control)
            control.style().polish(control)
            control.update()
        paint_icon(self.launch)

    def contextMenuEvent(self, event):
        self.owner.project_menu(
            self.item,
            self.mapToGlobal(self.rect().center())
            if event.reason() == event.Reason.Keyboard
            else event.globalPos(),
        )

    def keyPressEvent(self, event):
        key = event.key()
        if key in (Qt.Key_Return, Qt.Key_Enter):
            self.open()
        elif key == Qt.Key_Space:
            self.select()
        elif key in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down):
            step = {
                Qt.Key_Left: -1,
                Qt.Key_Right: 1,
                Qt.Key_Up: -self.owner.columns,
                Qt.Key_Down: self.owner.columns,
            }[key]
            tiles = list(self.owner.tiles.values())
            index = tiles.index(self) + step
            if 0 <= index < len(tiles):
                tile = tiles[index]
                tile.select()
                tile.setFocus()
                self.owner.scroller.ensureWidgetVisible(tile)
        else:
            super().keyPressEvent(event)

    def menu(self):
        self.owner.project_menu(self.item, self.more.mapToGlobal(self.more.rect().bottomLeft()))

    def select(self):
        self.owner.select_project(self.item.path)

    def eventFilter(self, watched, event):
        if watched is self.preview and event.type() == QEvent.Type.MouseButtonDblClick:
            self.mouseDoubleClickEvent(event)
            return True
        return super().eventFilter(watched, event)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.open()
        else:
            super().mouseDoubleClickEvent(event)

    def open(self):
        self.owner.show_project(self.item.path)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.name.setText(
            QFontMetrics(self.name.font())
            .elidedText(
                self.item.details.name, Qt.TextElideMode.ElideRight, max(40, self.name.width() - 5)
            )
            .replace("&", "&&")
        )

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(
            event.position().toPoint()
        ):
            self.select()
        else:
            super().mouseReleaseEvent(event)


def section(title):
    frame = QFrame(objectName="panel")
    layout = box(frame, True, 18, 11)
    layout.addWidget(label(title, "sub"))
    return frame, layout


def divider():
    return QFrame(objectName="divider")


def selectable(text, role="muted"):
    w = label(text, role, True)
    w.setTextInteractionFlags(
        Qt.TextInteractionFlag.TextSelectableByMouse | Qt.TextInteractionFlag.TextSelectableByKeyboard
    )
    w.setMinimumWidth(0)
    w.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    return w


class Detail(QScrollArea):
    def __init__(self, owner, item):
        super().__init__()
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.owner, self.item = owner, item
        self.index = 0
        d, git = item.details, item.git
        content = QWidget(objectName="base")
        self.setWidget(content)
        layout = box(content, True, 22, 16)
        line = box(gap=8)
        line.addWidget(button("Back", "back", owner.back, "Back to projects (Esc)"))
        line.addStretch()
        line.addWidget(favorite(owner, item))
        actions(owner, item, line)
        line.addWidget(button("", "settings", lambda: owner.configure(item), "Launch settings"))
        layout.addLayout(line)
        layout.addWidget(selectable(d.name, "title"))
        if item.unavailable and owner.prefs.selected.get(item.path) == item.unavailable:
            layout.addWidget(
                label("Your saved launcher is unavailable. Check Launch settings.", "muted", True)
            )
        self.grid = QGridLayout()
        self.grid.setSpacing(16)
        layout.addLayout(self.grid)
        self.left = QWidget()
        left = box(self.left, True, gap=16)
        self.right = QWidget()
        right = box(self.right, True, gap=16)
        self.preview = Preview(item, self.expand if d.images else None, True)
        self.preview.setFixedHeight(300)
        left.addWidget(self.preview)
        if d.images:
            row = box(gap=6)
            self.caption = label("", "muted")
            self.caption.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            row.addWidget(self.caption, 1)
            if len(d.images) > 1:
                row.addWidget(button("", "prev", lambda: self.show_image(-1), "Previous screenshot"))
                row.addWidget(button("", "next", lambda: self.show_image(1), "Next screenshot"))
            row.addWidget(button("", "expand", self.expand, "Enlarge screenshot"))
            left.addLayout(row)
            self.show_image(0)

        frame, info = section("About")
        info.addWidget(selectable(d.description or "No README description found.", ""))
        info.addWidget(divider())
        info.addWidget(label("PROJECT FOLDER", "caps"))
        path = box(gap=8)
        root = next((root for root in owner.prefs.roots if item.path.is_relative_to(root)), item.path)
        relative = item.path.relative_to(root.parent)
        path.addWidget(selectable(str(relative)), 1)
        path.addWidget(
            button(
                "",
                "copy",
                lambda: QApplication.clipboard().setText(str(item.path)),
                "Copy project path",
                "flat",
            )
        )
        info.addLayout(path)
        info.addWidget(label("LAST FILE ACTIVITY", "caps"))
        info.addWidget(
            selectable(
                date_label(d.edited, True) + ("   ·   " + d.activity_file if d.activity_file else "")
            )
        )
        info.addWidget(label("PRIMARY LANGUAGE", "caps"))
        info.addWidget(label(d.stack, "muted"))
        left.addWidget(frame)
        left.addStretch()

        frame, source = section("Git status")
        status, color = state(git)
        line = box(gap=8)
        line.addWidget(indicator("git", status, color))
        line.addWidget(selectable(git.branch, ""), 1)
        source.addLayout(line)
        if git.state in ("changes", "clean"):
            if git.state == "changes":
                source.addWidget(
                    label(
                        f"{git.staged} staged    {git.modified} modified    {git.untracked} untracked    {git.conflicts} conflicts",
                        "muted",
                        True,
                    )
                )
            if git.commit:
                source.addWidget(divider())
                source.addWidget(selectable(git.summary, ""))
                source.addWidget(selectable(f"{git.commit}    ·    {date_label(git.committed, True)}"))
                source.addWidget(
                    selectable(
                        f"{git.upstream}   ·   {git.ahead} ahead, {git.behind} behind (local refs)"
                        if git.upstream
                        else "No upstream comparison"
                    )
                )
        if git.state == "none":
            source.addWidget(label("No Git working tree found in this folder.", "muted", True))
        if git.note:
            source.addWidget(label(git.note, "muted", True))
        right.addWidget(frame)
        frame, tasks = section(f"Open tasks   ·   {len(d.issues)}")
        if not d.issues:
            tasks.addWidget(
                label(
                    "No open checklist items, TODOs or FIXMEs found in the files checked.", "muted", True
                )
            )
        for i, issue in enumerate(d.issues):
            if i:
                tasks.addWidget(divider())
            tasks.addWidget(selectable(issue.text, ""))
            tasks.addWidget(selectable(f"{issue.kind}   ·   {issue.file}:{issue.line}", "small"))
        right.addWidget(frame)
        if d.notes:
            right.addWidget(label(" ".join(d.notes), "muted", True))
        right.addStretch()
        self.wide = None
        self.arrange()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.arrange()

    def arrange(self):
        wide = self.viewport().width() >= 765 * theme.scale
        if self.wide == wide:
            return
        self.wide = wide
        self.grid.addWidget(self.left, 0, 0)
        self.grid.addWidget(self.right, 0 if wide else 1, 1 if wide else 0)
        self.grid.setColumnStretch(0, 6)
        self.grid.setColumnStretch(1, 5 if wide else 0)

    def show_image(self, change):
        images = self.item.details.images
        self.index = (self.index + change) % len(images)
        self.preview.choose(self.index)
        self.caption.setText(f"{self.index + 1} of {len(images)}     {images[self.index].name}")

    def expand(self):
        Gallery(self.owner, self.item, self.index).exec()
