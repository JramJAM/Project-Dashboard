"""Preview and apply private JAM color themes. Only card activation changes appearance."""

import sys
from html import escape
from pathlib import Path

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import (
    QAccessible,
    QAccessibleAnnouncementEvent,
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPolygonF,
)
from PySide6.QtWidgets import (
    QBoxLayout,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QWidget,
)

from . import APP_NAME, theme_library
from .theme import box, button, icon, label, paint_icon, theme


def mode(entry):
    return "Dark" if entry.dark else "Light"


def line(text):
    return " ".join(text.splitlines())


def tooltip(text):
    return "<qt>" + escape(text).replace("\n", "<br>") + "</qt>"


def feedback(widget, text, tone=""):
    if widget.property("notice") != tone:
        widget.setProperty("notice", tone)
        widget.style().unpolish(widget)
        widget.style().polish(widget)
    widget.setText(line(text))
    widget.setToolTip(tooltip(text))
    if text and widget.isVisible() and QAccessible.isActive():
        QAccessible.updateAccessibility(QAccessibleAnnouncementEvent(widget, text))


def command(text, callback, role=""):
    control = button(text, "", callback, role=role)
    control.setAutoDefault(False)
    return control


def scroller(title):
    scroll = QScrollArea()
    scroll.setAccessibleName(title)
    scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    scroll.setWidgetResizable(True)
    scroll.setMinimumHeight(72)
    return scroll


def album_sample(p, entry, rect):
    """Draw the fixed Gallery example using authored colors, including low-contrast combinations."""
    p.save()
    p.translate(rect.left(), rect.top())
    p.scale(rect.width() / 288, rect.height() / 116)

    def panel(x, y, w, h, role, radius=4, border=None):
        p.setPen(QColor(entry[border]) if border else Qt.PenStyle.NoPen)
        p.setBrush(QColor(entry[role]))
        p.drawRoundedRect(QRectF(x, y, w, h), radius, radius)

    def text(x, y, title, role, size=10, bold=False):
        font = p.font()
        font.setPixelSize(size)
        font.setBold(bold)
        p.setFont(font)
        p.setPen(QColor(entry[role]))
        p.drawText(x, y, title)

    panel(1, 1, 286, 114, "appBackground", 6, "controlBorder")
    panel(2, 2, 71, 112, "navigationBackground")
    text(10, 21, "Gallery", "navigationText", 13, True)
    text(10, 45, "Library", "navigationText")
    panel(6, 54, 62, 20, "selectedBackground")
    text(10, 68, "Albums", "selectedForeground", 10, True)
    text(10, 91, "Favorites", "navigationText")
    text(81, 19, "Edit album", "primaryText", 12, True)
    panel(219, 6, 60, 16, "successBackground", 8)
    p.setPen(QColor(entry["successForeground"]))
    p.drawLine(225, 14, 227, 16)
    p.drawLine(227, 16, 232, 11)
    text(236, 17, "Synced", "successForeground", 9)
    panel(80, 27, 200, 82, "surface", 4, "decorativeBorder")
    text(183, 46, "Album name", "secondaryText", 10, True)
    panel(183, 52, 91, 19, "inputBackground", 3, "inputBorder")
    text(188, 65, "Weekend away", "inputText")
    panel(183, 79, 45, 19, "secondaryAction", 3, "controlBorder")
    text(189, 92, "Cancel", "onSecondaryAction", 9)
    panel(233, 79, 41, 19, "primaryAction", 3)
    text(242, 92, "Save", "onPrimaryAction", 9, True)

    # A small mountain lake, independent of the user's project screenshots.
    p.translate(85, 32)
    p.setPen(Qt.PenStyle.NoPen)
    sky = QLinearGradient(0, 0, 0, 50)
    sky.setColorAt(0, QColor(entry["alternateSurface"]))
    sky.setColorAt(0.68, QColor(entry.swatches[3]))
    sky.setColorAt(1, QColor(entry["graphicAccent"]))
    p.fillRect(0, 0, 92, 72, sky)
    p.setBrush(QColor(entry["graphicAccent"]))
    p.drawEllipse(QRectF(58, 12, 14, 14))

    def ridge(color, *points):
        p.setBrush(QColor(color))
        p.drawPolygon(QPolygonF([QPointF(x, y) for x, y in points]))

    ridge(
        entry.swatches[3],
        (0, 34),
        (20, 21),
        (38, 30),
        (51, 18),
        (69, 34),
        (86, 15),
        (92, 20),
        (92, 52),
        (0, 52),
    )
    ridge(
        entry.swatches[4],
        (0, 42),
        (17, 26),
        (22, 29),
        (33, 13),
        (42, 23),
        (46, 22),
        (70, 45),
        (92, 35),
        (92, 52),
        (0, 52),
    )
    ridge(
        entry["primaryText"],
        (20, 32),
        (33, 13),
        (42, 23),
        (46, 22),
        (51, 28),
        (40, 25),
        (35, 20),
        (33, 25),
        (30, 22),
    )
    lake = QLinearGradient(0, 48, 0, 72)
    lake.setColorAt(0, QColor(entry.swatches[3]))
    lake.setColorAt(1, QColor(entry.swatches[4]))
    p.fillRect(0, 48, 92, 24, lake)
    for i in range(9):
        p.fillRect(58 + i % 3 * 2, 49 + i * 2, 10 - i, 1, QColor(entry["graphicAccent"]))
    for side in (0, 92):
        p.save()
        p.translate(side, 0)
        p.scale(-1 if side else 1, 1)
        ridge(entry.swatches[1], (0, 42), (33, 49), (0, 52), (0, 55), (40, 72), (0, 72))
        for x in range(2, 27, 3):
            base = 45 + x / 6
            ridge(entry.swatches[1], (x - 2, base), (x, base - 14 + x / 3 - x % 4), (x + 2, base))
        p.restore()
    p.restore()


class Choice(QPushButton):
    """The apply surface and preview button are siblings with independent keyboard focus."""

    def __init__(self, picker, paired):
        self.cell = QWidget()
        super().__init__(self.cell, objectName="choice")
        self.setCheckable(True)
        self.setAutoDefault(False)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.installEventFilter(picker)
        self.clicked.connect(lambda: picker.apply_choice(self))
        layout = QGridLayout(self.cell)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self, 0, 0)
        self.variant = None
        if paired:
            self.variant = button("Light", "sun", lambda: picker.preview(self), size=15)
            self.variant.setParent(self.cell)
            self.variant.setAutoDefault(False)
            self.variant.installEventFilter(picker)

    def refresh(self, entry, partner, selection):
        self.entry = entry
        self.key = "theme:" + entry.id if entry else "system"
        self.title = line(entry.name) if entry else "System Default"
        platform = "Windows" if sys.platform == "win32" else "desktop"
        self.detail = line(entry.description) if entry else f"Follow {platform} colors and appearance."
        name = f"{self.title} ({mode(entry)})" if entry else self.title
        self.setAccessibleName(name)
        self.setAccessibleDescription(self.detail)
        self.setToolTip(tooltip(name + ("\n" + self.detail if self.detail else "")))
        self.setChecked(self.key == selection)
        # Theme Builder keeps the Windows sample visible and hides it in GTK high contrast.
        self.sample = bool(entry and (sys.platform == "win32" or not theme.high))
        self.scale = max(theme.scale, theme.font / 13)
        if partner:
            tip = f"Preview {line(partner.name)} ({mode(partner)}). Select the card to apply it."
            self.variant.setText(mode(entry))
            self.variant.setAccessibleName(tip)
            self.variant.setToolTip(tooltip(tip))
            self.variant.setProperty("glyph", "moon" if entry.dark else "sun")
            self.variant.setIconSize(QSize(15, 15) * self.scale)
            paint_icon(self.variant)
            self.variant.adjustSize()
        height = (156 if self.sample else 0) + (78 if entry else 54)
        self.setFixedHeight(round(height * self.scale))
        self.place_variant()
        self.update()

    def place_variant(self):
        if self.variant:
            self.variant.move(
                self.width() - round(44 * self.scale) - self.variant.width(),
                self.height() - round(49 * self.scale) - self.variant.height() // 2,
            )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.place_variant()

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(self.scale, self.scale)
        w, h = self.width() / self.scale, self.height() / self.scale
        if self.sample:
            width = min(w - 24, 315)
            album_sample(p, self.entry, QRectF((w - width) / 2, 11, width, 122))
            p.setPen(QColor(theme.control_border))
            for index, color in enumerate(self.entry.swatches):
                p.setBrush(QColor(color))
                step = (w - 21) / 5
                p.drawRoundedRect(QRectF(12 + index * step, 142, step - 3, 15), 3, 3)

        cy = h - 49 if self.entry else h / 2
        p.setPen(QColor(theme.ink))
        p.setBrush(QColor(theme.ink) if self.isChecked() else Qt.BrushStyle.NoBrush)
        p.drawEllipse(QPointF(w - 23, cy), 10, 10)
        if self.isChecked():
            icon("check", theme.card).paint(p, round(w - 30), round(cy - 7), 14, 14)
        right = w - 44
        font = self.font()
        font.setPixelSize(13)
        font.setWeight(QFont.Weight.Normal)
        p.setFont(font)
        if self.variant:
            right -= self.variant.width() / self.scale + 6
        elif self.entry:
            right -= 50
            badge = QRectF(right, cy - 11, 48, 22)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QColor(theme.control_border))
            p.drawRoundedRect(badge, 5, 5)
            p.setPen(QColor(theme.ink))
            p.drawText(badge, Qt.AlignmentFlag.AlignCenter, mode(self.entry))
        else:
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(16, cy - 8, 18, 13), 1, 1)
            p.drawLine(25, 32, 25, 36)
            p.drawLine(20, 36, 30, 36)

        def draw(text, x, y, width):
            clipped = p.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, max(0, int(width)))
            p.drawText(
                QRectF(x, y - 12, width, 24),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                clipped,
            )

        font.setPixelSize(15)
        font.setBold(True)
        p.setFont(font)
        left = 12 if self.entry else 46
        split = not self.entry and w < 460
        draw(self.title, left, cy - 9 if split else cy, right - left)
        detail_left = left + p.fontMetrics().horizontalAdvance(self.title) + 12
        font.setPixelSize(13)
        font.setBold(False)
        p.setFont(font)
        p.setPen(QColor(theme.muted))
        if self.entry:
            draw(self.detail, left, h - 19, w - 24)
        elif split:
            draw(self.detail, left, cy + 11, right - left)
        else:
            draw(self.detail, detail_left, cy, right - detail_left)
        p.end()


class PaletteDialog(QDialog):
    def __init__(self, owner):
        super().__init__(owner)
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.library = owner.library

    def size_to_screen(self, width, height):
        available = self.parentWidget().screen().availableSize()
        self.resize(
            min(round(width * theme.scale), available.width() - 30),
            min(round(height * theme.scale), available.height() - 60),
        )

    def keyPressEvent(self, event):
        # No implicit default button should apply a card or confirm removal.
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and isinstance(
            self.focusWidget(), QPushButton
        ):
            self.focusWidget().click()
            return
        super().keyPressEvent(event)


class ThemePicker(PaletteDialog):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.setWindowTitle("Color themes  ·  " + APP_NAME)
        self.setMinimumSize(330, 300)
        self.manager = None
        self.choices = []
        self.columns = 0
        self.dark = theme.dark
        self.previews = {}
        self.catalog = None
        self.compact = not self.library.themes
        self.size_to_screen(*((640, 310) if self.compact else (1056, 730)))
        layout = box(self, True, 20, 12)
        self.header = box(gap=16)
        self.header.addWidget(label("Color themes", "heading"))
        self.hint = label("", "muted", True)
        self.header.addWidget(self.hint, 1)
        layout.addLayout(self.header)
        self.warning = label("", "", True)
        layout.addWidget(self.warning)
        self.scroll = scroller("Color themes")
        layout.addWidget(self.scroll, 1)
        self.footer = box(gap=8)
        self.status = label("", "small")
        self.status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.footer.addWidget(self.status, 1)
        actions = box(gap=8)
        self.manage = command("Add/remove themes", self.manage_clicked)
        self.done_button = command("Done", self.accept, "primary")
        self.done_button.setMinimumWidth(80)
        actions.addStretch()
        actions.addWidget(self.manage)
        actions.addWidget(self.done_button)
        self.footer.addLayout(actions)
        layout.addLayout(self.footer)
        self.refresh()
        self.scroll.viewport().installEventFilter(self)
        owner.appearance_changed.connect(self.refresh)

    def refresh(self):
        if self.dark != theme.dark:
            self.dark = theme.dark
            self.previews.clear()
        entries = self.library.cards(self.dark, self.previews)
        if self.catalog is not self.library.themes:
            self.catalog = self.library.themes
            if self.compact and entries:
                self.compact = False
                self.size_to_screen(1056, 730)
            page = QWidget(objectName="base")
            self.grid = QGridLayout(page)
            self.grid.setContentsMargins(1, 1, 5, 1)
            self.grid.setSpacing(14)
            self.grid.setAlignment(Qt.AlignmentFlag.AlignTop)
            self.choices = [Choice(self, False)]
            self.card_for = {}
            for entry in entries:
                partner = self.library.partner(entry)
                card = Choice(self, bool(partner))
                self.card_for[entry.id] = card
                if partner:
                    self.card_for[partner.id] = card
            self.previews = {
                key: value
                for key, value in self.previews.items()
                if key in self.card_for and self.card_for[key].variant
            }
            self.columns = 0
            self.scroll.setWidget(page)
        # Preserve both buttons when a differently named variant moves to a new position.
        ordered = [self.choices[0]] + [self.card_for[entry.id] for entry in entries]
        if ordered != self.choices:
            self.choices = ordered
            self.columns = 0
        for choice, entry in zip(self.choices, [None, *entries]):
            choice.refresh(entry, self.library.partner(entry) if entry else None, self.library.selected)
        if theme.high:
            hint = "High contrast is active. Your choice will apply when it ends."
        elif not entries:
            hint = "Use Add/remove themes to import a JSON theme or collection."
        elif any(c.variant for c in self.choices):
            hint = "Use the sun or moon to preview. Select a card to apply it."
        else:
            hint = "Choose a theme to apply it immediately."
        self.hint.setText(hint)
        self.show_warning(self.library.warning)
        active = self.library.current
        if active:
            name = line(active.name)
            if self.library.partner(active):
                name += f" ({mode(active)})"
        else:
            name = {"system": "System Default", "light": "Light mode", "dark": "Dark mode"}[
                self.library.selected
            ]
        summary = f"{name} selected."
        if self.status.accessibleName() != summary:
            self.status.setAccessibleName(summary)
            feedback(self.status, summary)
        self.summary = summary
        self.reflow()

    def show_warning(self, message):
        feedback(self.warning, message, "warning")
        self.warning.setVisible(bool(message))

    def reflow(self):
        scale = max(theme.scale, theme.font / 13)
        self.stacked = self.width() < round(540 * scale)
        direction = QBoxLayout.Direction.TopToBottom if self.stacked else QBoxLayout.Direction.LeftToRight
        self.footer.setDirection(direction)
        self.header.setDirection(direction)
        self.header.setSpacing(4 if self.stacked else 16)
        room = self.width() - 44
        if not self.stacked:
            room -= self.manage.sizeHint().width() + max(80, self.done_button.sizeHint().width()) + 20
        self.status.setText(
            self.status.fontMetrics().elidedText(self.summary, Qt.TextElideMode.ElideRight, max(10, room))
        )
        count = min(3, max(1, int(self.scroll.viewport().width() / (300 * scale))))
        if count != self.columns:
            self.columns = count
            for col in range(3):
                self.grid.setColumnStretch(col, int(col < count))
            self.grid.addWidget(self.choices[0].cell, 0, 0, 1, count)
            tab_order = [self.choices[0]]
            for i, choice in enumerate(self.choices[1:]):
                self.grid.addWidget(choice.cell, 1 + i // count, i % count)
                tab_order.append(choice)
                if choice.variant:
                    tab_order.append(choice.variant)
            tab_order.extend([self.manage, self.done_button])
            for current, following in zip(tab_order, tab_order[1:]):
                QWidget.setTabOrder(current, following)
        QTimer.singleShot(0, self, self.reveal_focus)

    def reveal_focus(self):
        focus = self.focusWidget()
        if focus and self.scroll.isAncestorOf(focus):
            self.scroll.ensureWidgetVisible(focus.parentWidget(), 0, 4)

    def showEvent(self, event):
        super().showEvent(event)
        self.previews.clear()
        self.refresh()
        selected = next((c for c in self.choices if c.isChecked()), self.choices[0])
        selected.setFocus()

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Resize and watched is self.scroll.viewport():
            self.reflow()
        if event.type() == QEvent.Type.FocusIn and isinstance(watched, QPushButton):
            self.scroll.ensureWidgetVisible(watched.parentWidget(), 0, 4)
        if event.type() == QEvent.Type.KeyPress and isinstance(watched, Choice):
            i = self.choices.index(watched)
            last = len(self.choices) - 1
            k = Qt.Key
            down = 1 if not i else i + self.columns
            if i and (i - 1) // self.columns == (last - 1) // self.columns:
                down = i
            jumps = {
                k.Key_Left: i - 1,
                k.Key_Right: i + 1,
                k.Key_Up: i - self.columns,
                k.Key_Down: down,
                k.Key_Home: 0,
                k.Key_End: last,
                k.Key_Return: i,
                k.Key_Enter: i,
            }
            if event.key() in jumps:
                target = jumps[event.key()]
                if (
                    sys.platform == "win32"
                    and event.key() in (k.Key_Left, k.Key_Right)
                    and not 0 <= target <= last
                ):
                    return True
                self.apply_choice(self.choices[max(0, min(last, target))])
                return True
        return super().eventFilter(watched, event)

    def preview(self, choice):
        entry = choice.entry
        partner = self.library.partner(entry)
        self.previews[entry.id] = self.previews[partner.id] = partner.id
        choice.variant.setFocus()
        self.refresh()

    def apply_choice(self, choice):
        choice.setFocus()
        if self.library.selected == choice.key and not self.library.warning:
            choice.setChecked(True)
            return
        try:
            self.library.select(choice.key)
        except ValueError as error:
            self.refresh()
            self.show_warning(str(error))
            return
        self.owner.apply_appearance()

    def manage_clicked(self):
        self.manager = ThemeManager(self)
        self.manager.exec()
        self.manager.deleteLater()
        self.manager = None
        self.manage.setFocus()


class ThemeRow(QFrame):
    def __init__(self, manager, entry):
        super().__init__(objectName="panel")
        self.entry = entry
        row = box(self, False, 10, 6)
        captions = box(vertical=True, gap=2)
        title = line(entry.name)
        detail = f"{mode(entry)} · {line(entry.id)}"
        for text, role in ((title, ""), (detail, "small")):
            caption = label(text, role)
            caption.setToolTip(tooltip(text))
            caption.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            captions.addWidget(caption)
        row.addLayout(captions, 1)
        self.export = command("…", None)
        self.remove = command("Remove…", lambda: manager.request_removal(entry))
        for control, verb in ((self.export, "Export"), (self.remove, "Remove")):
            name = f"{verb} {title}, {mode(entry)} ({line(entry.id)})"
            control.setAccessibleName(name)
            control.setToolTip(tooltip(name))
            row.addWidget(control)
        menu = QMenu(self)
        partner = manager.library.partner(entry)
        if partner:
            menu.addAction("Export light and dark together…", lambda: manager.export_file(entry, partner))
            menu.addAction("Export light and dark separately…", lambda: manager.export_separate(entry))
            menu.addSeparator()
        menu.addAction("Export theme…", lambda: manager.export_file(entry))
        self.export.setMenu(menu)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(lambda point: menu.popup(self.mapToGlobal(point)))


class ThemeManager(PaletteDialog):
    """Manage each variant independently in collection order, preserving the original files."""

    def __init__(self, picker):
        super().__init__(picker)
        self.picker = picker
        self.setWindowTitle("Add/remove themes")
        self.setMinimumSize(340, 380)
        self.size_to_screen(560, 560)
        layout = box(self, True, 20, 12)
        layout.addWidget(label("Your themes", "heading"))
        layout.addWidget(
            label(
                "Add a JSON theme or collection. Dashboard skips existing IDs and leaves the original file unchanged.",
                "muted",
                True,
            )
        )
        actions = box(gap=8)
        self.add_button = command("Add themes…", self.add_themes, "primary")
        self.export_all = command("Export collection…", self.export_file)
        actions.addWidget(self.add_button)
        actions.addWidget(self.export_all)
        actions.addStretch()
        layout.addLayout(actions)
        self.scroll = scroller("Imported themes")
        layout.addWidget(self.scroll, 1)
        self.confirm = QWidget()
        confirm = box(self.confirm, True, gap=8)
        self.prompt = label("", "", True)
        confirm.addWidget(self.prompt)
        controls = box(gap=8)
        self.cancel = command("Cancel", self.reset)
        self.remove = command("Remove", self.confirm_removal)
        controls.addStretch()
        controls.addWidget(self.cancel)
        controls.addWidget(self.remove)
        confirm.addLayout(controls)
        layout.addWidget(self.confirm)
        self.status = label("", "muted", True)
        for message in (self.prompt, self.status):
            message.setMaximumHeight(round(70 * theme.scale))
            message.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        layout.addWidget(self.status)
        self.done_button = command("Close", self.accept)
        self.done_button.setMinimumWidth(88)
        layout.addWidget(self.done_button, 0, Qt.AlignmentFlag.AlignRight)
        self.populate()
        self.reset(self.library.warning, "warning" if self.library.warning else "")

    def populate(self):
        page = QWidget(objectName="base")
        rows = box(page, True, gap=6)
        rows.setContentsMargins(0, 0, 6, 0)
        self.rows = [ThemeRow(self, entry) for entry in self.library.themes]
        for row in self.rows:
            rows.addWidget(row)
        rows.addStretch()
        self.scroll.setWidget(page)
        self.export_all.setEnabled(bool(self.rows))
        previous = self.export_all
        for row in self.rows:
            QWidget.setTabOrder(previous, row.export)
            QWidget.setTabOrder(row.export, row.remove)
            previous = row.remove
        QWidget.setTabOrder(previous, self.done_button)

    def reset(self, message="", tone=""):
        self.pending = None
        self.confirm.hide()
        self.scroll.setEnabled(True)
        self.add_button.setEnabled(True)
        self.export_all.setEnabled(bool(self.rows))
        feedback(self.status, message or ("" if self.rows else "No themes added yet."), tone)
        self.add_button.setFocus()

    def reject(self):
        if self.pending:
            self.reset()
        else:
            super().reject()

    def request_removal(self, entry):
        self.pending = entry
        self.confirm.show()
        prompt = f"Remove “{line(entry.name)}” ({mode(entry)}) from your color themes?"
        if entry is self.library.current:
            prompt += " This will restore System Default."
        feedback(self.prompt, prompt, "warning")
        self.status.clear()
        self.scroll.setEnabled(False)
        self.add_button.setEnabled(False)
        self.export_all.setEnabled(False)
        self.cancel.setFocus()

    def confirm_removal(self):
        if not self.pending:
            return
        active = self.pending is self.library.current
        try:
            self.library.remove(self.pending.id)
        except ValueError as error:
            self.reset(str(error), "error")
            return
        if active:
            self.picker.owner.apply_appearance()
        else:
            self.picker.owner.sync_appearance()
            self.picker.refresh()
        self.populate()
        self.reset("Theme removed. System Default selected." if active else "Theme removed.", "success")

    def add_themes(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Add themes",
            "",
            "JSON files (*.json *.JSON)",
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
        parts = []
        if added:
            self.picker.owner.sync_appearance()
            self.picker.refresh()
            self.populate()
            parts.append(f"Added {added} theme" + ("." if added == 1 else "s."))
        if skipped:
            parts.append(f"Skipped {skipped} existing ID" + ("." if skipped == 1 else "s."))
        if errors:
            parts.append((f"{len(errors)} files failed. " if len(errors) > 1 else "") + errors[0])
        self.reset(" ".join(parts), "error" if errors else "success" if added else "information")

    def export_file(self, entry=None, partner=None):
        entries = self.library.themes
        name = "JAM Themes"
        if entry:
            entries = [entry, partner] if partner else [entry]
            name = entry.name
            if not partner and any(
                t.name.casefold() == name.casefold() and t.dark != entry.dark for t in self.library.themes
            ):
                name += " " + mode(entry)
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export theme" if entry else "Export collection",
            theme_library.default_filename(name),
            "JSON files (*.json)",
            options=QFileDialog.Option.DontResolveSymlinks | QFileDialog.Option.DontConfirmOverwrite,
        )
        if not path:
            return
        target = Path(path)
        if not target.suffix:
            target = target.with_suffix(".json")
        try:
            self.library.export_file(target, entries)
            feedback(
                self.status,
                f"Exported {len(entries)} theme" + ("." if len(entries) == 1 else "s."),
                "success",
            )
        except ValueError as error:
            feedback(self.status, str(error), "error")

    def export_separate(self, entry):
        folder = QFileDialog.getExistingDirectory(self, "Export light and dark as two JSON files")
        if not folder:
            return
        try:
            self.library.export_separate(Path(folder), entry)
            feedback(self.status, "Exported 2 themes in separate files.", "success")
        except ValueError as error:
            feedback(self.status, str(error), "error")
