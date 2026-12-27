"""Choose a local color theme or manage imported copies."""

from html import escape
from pathlib import Path

from PySide6.QtCore import QEvent, QRect, Qt
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QWidget,
)

from . import APP_NAME
from .theme import box, button, foreground, icon, label, theme


class Choice(QPushButton):
    """A focusable button with a miniature project card and the five exported swatches."""

    def __init__(self, entry):
        super().__init__(objectName="choice")
        self.entry = entry
        self.key = entry.id if entry else "system"
        self.title = entry.name if entry else "System Default"
        self.mode = ("Dark" if entry.dark else "Light") if entry else "Follow your desktop"
        self.setCheckable(True)
        self.setAutoDefault(False)
        self.setAccessibleName(f"{self.title}, {self.mode}")
        self.setToolTip(escape(self.title))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.refresh()

    def refresh(self):
        self.preview = self.entry is not None and not theme.high
        self.setFixedHeight(round((132 if self.preview else 48) * theme.scale))
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        s = theme.scale
        pad = round(14 * s)
        width = self.width() - 2 * pad
        if self.preview:
            self.paint_preview(p, pad, width, s)

        row = QRect(pad, self.height() - round(46 * s), width, round(44 * s))
        if self.isChecked():
            size = round(19 * s)
            icon("check", theme.accent).paint(
                p, row.right() - size, row.center().y() - size // 2, size, size
            )
            row.adjust(0, 0, -size - round(8 * s), 0)
        font = self.font()
        font.setPixelSize(theme.font)
        p.setFont(font)
        align = Qt.AlignmentFlag
        detail = self.mode
        info_width = p.fontMetrics().horizontalAdvance(detail)
        if row.width() > info_width + round(120 * s):
            p.setPen(QColor(theme.muted))
            p.drawText(row, align.AlignRight | align.AlignVCenter, detail)
            row.adjust(0, 0, -info_width - 12, 0)
        font.setPixelSize(theme.font + 2)
        font.setWeight(QFont.Weight.DemiBold)
        p.setFont(font)
        p.setPen(QColor(theme.ink))
        p.drawText(
            row,
            align.AlignLeft | align.AlignVCenter,
            p.fontMetrics().elidedText(self.title, Qt.TextElideMode.ElideRight, row.width()),
        )
        p.end()

    def paint_preview(self, p, x, width, s):
        t = self.entry

        def rectangle(rect, color, radius=5):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(color))
            p.drawRoundedRect(rect, radius, radius)

        preview = QRect(x, round(12 * s), width, round(52 * s))
        rectangle(preview, t["appBackground"], 7)
        inner = preview.adjusted(round(10 * s), round(10 * s), -round(10 * s), -round(10 * s))
        right = QRect(inner)
        right.setLeft(inner.right() - min(round(88 * s), inner.width() // 2))
        left = QRect(inner)
        left.setRight(right.left() - round(8 * s))
        rectangle(left, t["surface"])
        icon("all", foreground(t, "primaryText", t["surface"])).paint(
            p, left.center().x() - 8, left.center().y() - 8, 16, 16
        )
        rectangle(right, t["primaryAction"])
        p.setPen(QColor(foreground(t, "onPrimaryAction", t["primaryAction"])))
        p.drawText(right, Qt.AlignmentFlag.AlignCenter, "Launch")
        for i, c in enumerate(t.swatches):
            start = i * (width + 4) // 5
            end = (i + 1) * (width + 4) // 5
            rectangle(QRect(x + start, round(72 * s), end - start - 4, round(13 * s)), c, 3)


class ThemePicker(QDialog):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.library = owner.library
        self.setWindowTitle("Color themes  ·  " + APP_NAME)
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.setMinimumSize(360, 290)
        self.managing = False
        self.columns = 0
        self.choices = []
        layout = box(self, True, 20, 12)
        self.heading = label("", "heading")
        self.hint = label("", "muted", True)
        layout.addWidget(self.heading)
        layout.addWidget(self.hint)
        self.scroll = QScrollArea()
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setWidgetResizable(True)
        layout.addWidget(self.scroll, 1)
        self.status = label("", "small")
        self.status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.manage = button("Add/remove themes", "", self.manage_clicked)
        self.done_button = button("Done", "", self.finish, role="primary")
        self.done_button.setMinimumWidth(80)
        self.footer = QGridLayout()
        self.footer.setSpacing(8)
        self.footer.setColumnStretch(0, 1)
        self.footer.addWidget(self.status, 0, 0)
        self.footer.addWidget(self.manage, 0, 1)
        self.footer.addWidget(self.done_button, 0, 2)
        layout.addLayout(self.footer)
        self.stacked = False
        self.default_size()
        self.populate(False)
        self.scroll.viewport().installEventFilter(self)
        owner.appearance_changed.connect(self.refresh)

    def default_size(self):
        available = self.owner.screen().availableSize()
        height = 584 if self.library.themes else 312
        self.resize(
            min(round(720 * theme.scale), available.width() - 30),
            min(round(height * theme.scale), available.height() - 60),
        )

    def populate(self, managing):
        self.managing = managing
        self.heading.setText("Add/remove themes" if managing else "Color themes")
        self.manage.setText("Add themes…" if managing else "Add/remove themes")
        self.done_button.setText("Back" if managing else "Done")
        for b in (self.manage, self.done_button):
            b.setAutoDefault(False)
            b.setAccessibleName(b.text())
        self.choices = []
        self.columns = 0
        page = QWidget(objectName="base")
        self.grid = QGridLayout(page)
        self.grid.setContentsMargins(1, 1, 1, 1)
        self.grid.setSpacing(10)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignTop)
        if managing:
            if not self.library.themes:
                self.grid.addWidget(label("No custom themes yet.", "muted"), 0, 0)
            for i, entry in enumerate(self.library.themes):
                self.grid.addWidget(self.removal_row(entry), i, 0)
        else:
            for entry in (None, *self.library.themes):
                choice = Choice(entry)
                self.choices.append(choice)
                choice.clicked.connect(lambda _, key=choice.key: self.apply_choice(key))
                choice.installEventFilter(self)
            self.reflow()
        self.scroll.setWidget(page)
        self.refresh()
        if managing:
            self.manage.setFocus()
        else:
            self.focus_choice()

    def refresh(self):
        current = self.library.current
        name = (
            current.name
            if current
            else {"system": "System Default", "light": "Light", "dark": "Dark"}[self.library.selected]
        )
        self.summary = f"{name} selected"
        self.status.setToolTip(escape(self.summary))
        self.status.setAccessibleName(self.summary)
        if self.library.warning:
            hint = self.library.warning
        elif self.managing:
            hint = "Add a JAM version 2 JSON theme or collection. Removing a copy leaves the original file alone."
        elif theme.high:
            hint = "High contrast is active. Your choice will appear when it ends."
        elif self.library.themes:
            hint = "Choose a preview to apply and save its colors immediately."
        else:
            hint = "Use Add/remove themes to import a JAM theme or collection."
        self.hint.setText(hint)
        for choice in self.choices:
            choice.setChecked(choice.key == self.library.selected)
            choice.refresh()
        self.reflow()

    def reflow(self):
        stacked = self.width() < round(490 * theme.scale)
        if self.stacked != stacked:
            self.stacked = stacked
            self.footer.addWidget(self.status, 0, 0, 1, 3 if stacked else 1)
            self.footer.addWidget(self.manage, int(stacked), 1)
            self.footer.addWidget(self.done_button, int(stacked), 2)
        if hasattr(self, "summary"):
            width = self.width() - 44
            if not stacked:
                width -= (
                    self.manage.sizeHint().width() + max(80, self.done_button.sizeHint().width()) + 20
                )
            self.status.setText(
                self.status.fontMetrics().elidedText(
                    self.summary, Qt.TextElideMode.ElideRight, max(10, width)
                )
            )
        if not self.choices:
            return
        columns = 2 if self.scroll.viewport().width() >= round(570 * theme.scale) else 1
        if columns == self.columns:
            return
        self.columns = columns
        self.grid.setColumnStretch(0, 1)
        self.grid.setColumnStretch(1, int(columns == 2))
        self.grid.addWidget(self.choices[0], 0, 0, 1, columns)
        for i, choice in enumerate(self.choices[1:]):
            self.grid.addWidget(choice, 1 + i // columns, i % columns)

    def focus_choice(self):
        selected = next((b for b in self.choices if b.isChecked()), self.choices[0])
        selected.setFocus()
        self.scroll.ensureWidgetVisible(selected)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Resize and watched is self.scroll.viewport():
            self.reflow()
        if isinstance(watched, Choice) and watched in self.choices:
            if event.type() == QEvent.Type.FocusIn:
                self.scroll.ensureWidgetVisible(watched)
            if event.type() == QEvent.Type.KeyPress:
                i = self.choices.index(watched)
                key = event.key()
                k = Qt.Key
                last = len(self.choices) - 1
                jumps = {
                    k.Key_Left: i - 1,
                    k.Key_Right: i + 1,
                    k.Key_Down: i + self.columns if i else 1,
                    k.Key_Up: i - self.columns,
                    k.Key_Home: 0,
                    k.Key_End: last,
                    k.Key_Return: i,
                    k.Key_Enter: i,
                }
                if key in jumps:
                    choice = self.choices[max(0, min(last, jumps[key]))]
                    choice.setFocus()
                    choice.click()
                    return True
        return super().eventFilter(watched, event)

    def showEvent(self, event):
        super().showEvent(event)
        if self.choices:
            self.focus_choice()

    def finish(self):
        if self.managing:
            self.populate(False)
        else:
            self.accept()

    def reject(self):
        if self.managing:
            self.populate(False)
        else:
            super().reject()

    def apply_choice(self, key):
        choice = next(b for b in self.choices if b.key == key)
        choice.setFocus()
        try:
            self.library.select(key)
        except ValueError as error:
            self.refresh()
            self.hint.setText(str(error))
            return
        self.owner.apply_appearance()

    def manage_clicked(self):
        if not self.managing:
            self.populate(True)
            return
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Add JAM themes or collections",
            "",
            "JAM theme JSON (*.json *.JSON)",
            options=QFileDialog.Option.DontResolveSymlinks,
        )
        if not paths:
            return
        added = skipped = 0
        errors = []
        for path in paths:
            try:
                a, b = self.library.import_file(Path(path))
                added += a
                skipped += b
            except ValueError as error:
                errors.append(str(error))
        if added and self.height() < round(500 * theme.scale):
            self.default_size()
        self.populate(True)
        parts = []
        if added:
            parts.append(f"Added {added} theme" + ("." if added == 1 else "s."))
        if skipped:
            parts.append(f"Skipped {skipped} already in your library.")
        if errors:
            parts.append((f"{len(errors)} files failed. " if len(errors) > 1 else "") + errors[0])
        self.hint.setText(" ".join(parts))

    def removal_row(self, entry):
        frame = QFrame(objectName="panel")
        row = box(frame, False, 10, 6)
        title = label(entry.name)
        title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        title.setToolTip(escape(entry.name))
        row.addWidget(title, 1)
        cancel = button("Cancel", "", None)
        remove = button("Remove", "", None)
        row.addWidget(cancel)
        row.addWidget(remove)

        def confirm(active):
            cancel.setVisible(active)
            remove.setText("Confirm remove" if active else "Remove")
            remove.setAccessibleName(remove.text() + " " + entry.name)
            (cancel if active else remove).setFocus()

        def request():
            if cancel.isHidden():
                confirm(True)
                return
            try:
                self.library.remove(entry.id)
            except ValueError as error:
                self.hint.setText(str(error))
                return
            self.owner.apply_appearance()
            self.populate(True)

        remove.setAccessibleName("Remove " + entry.name)
        cancel.hide()
        cancel.clicked.connect(lambda: confirm(False))
        remove.clicked.connect(request)
        return frame
