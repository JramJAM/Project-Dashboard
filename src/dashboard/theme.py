"""System-derived colors and scalable line icons."""

import ctypes
import os
import sys
from functools import lru_cache

from PySide6.QtCore import QByteArray, QEasingCurve, QEvent, QObject, QSize, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QFontMetrics, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

PATHS = {
    "up": "M5 15l7-7 7 7",
    "down": "M5 9l7 7 7-7",
    "more": "M4 12a1 1 0 1 0 .01 0 M12 12a1 1 0 1 0 .01 0 M20 12a1 1 0 1 0 .01 0",
    "sun": "M12 6.4a5.6 5.6 0 1 0 .01 0 M12 1v2.5 M12 20.5V23 M1 12h2.5 M20.5 12H23 M4.2 4.2 6 6 M18 18l1.8 1.8 M4.2 19.8 6 18 M18 6l1.8-1.8",
    "moon": "M12 2a10 10 0 1 0 10 11.2A7.6 7.6 0 0 1 12 2Z",
    "palette": "M12 2C6.3 2 1.8 6.6 1.8 12.1S6.5 22 12 22c2.2 0 3.2-1.8 2-3.7-.9-1.5-.3-2.8 1.6-2.8H18c2.9 0 4.3-1.9 4.3-4.5C22.3 6 17.4 2 12 2Z",
    "check": "M3 12l6 6L21 6",
    "all": "M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
    "star": "M12 2l3 6.3 7 1-5.1 5 1.3 7-6.2-3.4-6.2 3.4 1.3-7-5.1-5 7-1Z",
    "git": "M6 3a3 3 0 1 0 .01 0 M6 15a3 3 0 1 0 .01 0 M18 4a3 3 0 1 0 .01 0 M6 9v6 M18 10c0 6-12 2-12 7",
    "tasks": "M19 12v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h10 M8 10l4 4 9-10",
    "play": "M6 4l13 8-13 8Z",
    "refresh": "M20.5 10a8.6 8.6 0 1 0-1.9 8 M21 4v6h-6",
    "folder": "M2 7V5a1.5 1.5 0 0 1 1.5-1.5H9l2.8 3H20q2 0 2 2V18q0 2-2 2H4q-2 0-2-2Z M2 10h20",
    "list": "M4 5h1 M4 12h1 M4 19h1 M9 5h12 M9 12h12 M9 19h12",
    "time": "M12 2.5a9.5 9.5 0 1 0 .01 0 M12 7v5l3.5 2",
    "search": "M10.5 3a7.5 7.5 0 1 0 .01 0 M16 16l5 5",
    "add": "M12 5v14 M5 12h14",
    "back": "M20 12H4l7-7 M4 12l7 7",
    "prev": "M15 5l-7 7 7 7",
    "next": "M9 5l7 7-7 7",
    "copy": "M9 8h11v13H9Z M15 5V3H4v13h2",
    "settings": "M3 7h3 M12 7h9 M9 4a3 3 0 1 0 .01 0 M3 17h9 M18 17h3 M15 14a3 3 0 1 0 .01 0",
    "expand": "M4 10V4h6 M14 4h6v6 M20 14v6h-6 M10 20H4v-6",
    "photo": "M3 4h18v16H3Z M3 17l5-6 4 4 3-3 6 6 M15 7a1.4 1.4 0 1 0 .01 0",
    "close": "M6 6l12 12 M18 6L6 18",
    "code": "M7 7l-5 5 5 5 M17 7l5 5-5 5 M14 4l-4 16",
}


@lru_cache(maxsize=256)
def icon(key, color, filled=False):
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path fill="{color if filled else "none"}" stroke="{color}" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" d="{PATHS[key]}"/></svg>'
    if key == "palette":
        svg = svg.replace(
            "</svg>",
            "".join(
                f'<circle cx="{x}" cy="{y}" r="1.5" fill="{color}"/>'
                for x, y in ((6, 11.2), (9, 7.1), (13.6, 6.3), (17.8, 9.3))
            )
            + "</svg>",
        )
    img = QPixmap(72, 72)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    QSvgRenderer(QByteArray(svg.encode())).render(p)
    p.end()
    result = QIcon(img)
    result.addPixmap(img, QIcon.Mode.Active)
    result.addPixmap(img, QIcon.Mode.Selected)
    return result


def box(parent=None, vertical=False, margin=0, gap=0):
    layout = (QVBoxLayout if vertical else QHBoxLayout)(parent)
    layout.setContentsMargins(margin, margin, margin, margin)
    layout.setSpacing(gap)
    return layout


def label(text, role="", wrap=False):
    w = QLabel(objectName=role)
    w.setTextFormat(Qt.TextFormat.PlainText)
    w.setText(text)
    w.setWordWrap(wrap)
    return w


def button(text, key, callback, tip="", role="", size=17):
    w = QPushButton(text, objectName=role)
    w.setCursor(Qt.CursorShape.PointingHandCursor)
    w.setProperty("glyph", key)
    w.setIconSize(QSize(size, size))
    if not text:
        w.setFixedWidth(34)
        w.setProperty("square", True)
    w.setAccessibleName(tip or text)
    if tip:
        w.setToolTip(tip)
    if callback:
        w.clicked.connect(callback)
    if key:
        w.pressed.connect(theme.update_button)
        w.released.connect(theme.update_button)
    paint_icon(w)
    return w


def paint_icon(w):
    key = w.property("glyph")
    if not key:
        return
    selected = w.isChecked()
    role = w.objectName()
    c = theme.button_text
    if not w.isEnabled():
        c = theme.disabled
    elif selected and key != "star":
        c = theme.selected_text
    elif role == "primary":
        c = theme.on
    elif selected and key == "star":
        c = theme.gold
    elif role in ("flat", "nav"):
        c = theme.muted
    elif role == "appearance":
        c = theme.ink
    elif w.property("square") and not theme.custom:
        c = theme.muted
    if w.isEnabled() and not selected:
        if w.isDown():
            c = theme.pressed_text
        elif theme.custom and w.underMouse():
            c = theme.primary_hover_text if role == "primary" else theme.hover_text
    # Qt ignores pseudo-states on the ancestor in "#nav:checked QLabel".
    # Keep the count and the icon on the same legible foreground.
    if role == "nav" and (badge := w.findChild(QLabel, "small")):
        style = f"color: {c}"
        if badge.styleSheet() != style:
            badge.setStyleSheet(style)
    w.setIcon(icon(key, c, selected and key == "star" or key == "play"))


def mix(a, b, weight):
    left, right = QColor(a), QColor(b)
    return QColor.fromRgbF(
        *(x + (y - x) * weight for x, y in zip(left.getRgbF()[:3], right.getRgbF()[:3]))
    ).name()


def luminance(c):
    def linear(v):
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4

    return sum(linear(v) * k for v, k in zip(QColor(c).getRgbF()[:3], (0.2126, 0.7152, 0.0722)))


def contrast(fg, bg):
    l1, l2 = sorted((luminance(fg), luminance(bg)))
    return (l2 + 0.05) / (l1 + 0.05)


def readable(color, bg):
    other = "#ffffff" if luminance(bg) < 0.179 else "#000000"
    for i in range(11):
        trial = mix(color, other, i / 10)
        if contrast(trial, bg) >= 4.5:
            return trial
    return other


def foreground(palette, role, fill):
    """Use the export unchanged where possible and adapt only rendered colors."""
    if contrast(palette[role], fill) >= 4.5:
        return palette[role]
    best = max(palette.swatches, key=lambda c: contrast(c, fill))
    return (
        best
        if contrast(best, fill) >= 4.5
        else max(("#000000", "#ffffff"), key=lambda c: contrast(c, fill))
    )


def system_colors():
    app = QApplication.instance()
    palette = app.palette()
    dark = palette.window().color().lightnessF() < 0.5
    accent = palette.color(QPalette.ColorRole.Accent).name()
    hints = app.styleHints()
    if hints.colorScheme() != Qt.ColorScheme.Unknown:
        dark = hints.colorScheme() == Qt.ColorScheme.Dark
    high = hints.accessibility().contrastPreference() == Qt.ContrastPreference.HighContrast
    scale, effects = 1.0, False
    if sys.platform == "linux":
        high |= "highcontrast" in os.getenv("GTK_THEME", "").lower()
    if sys.platform == "win32":
        import winreg

        def value(location, key, default):
            try:
                with winreg.OpenKey(
                    winreg.HKEY_CURRENT_USER, "Software\\Microsoft\\" + location
                ) as handle:
                    return winreg.QueryValueEx(handle, key)[0]
            except OSError:
                return default

        personal = r"Windows\CurrentVersion\Themes\Personalize"
        dark = not value(personal, "AppsUseLightTheme", not dark)
        effects = bool(value(personal, "EnableTransparency", 0))
        scale = max(1, min(2.25, value("Accessibility", "TextScaleFactor", 100) / 100))
        abgr = value(r"Windows\DWM", "AccentColor", None)
        if isinstance(abgr, int):
            accent = QColor(abgr & 255, (abgr >> 8) & 255, (abgr >> 16) & 255).name()
        hc = (ctypes.c_uint32 * 4)(16)
        if ctypes.windll.user32.SystemParametersInfoW(0x42, 16, ctypes.byref(hc), 0):
            high |= bool(hc[1] & 1)
    if high:
        dark = palette.window().color().lightnessF() < 0.5
    return (
        dark,
        accent,
        high,
        scale,
        effects,
        palette.window().color().name(),
        palette.windowText().color().name(),
    )


def animations_enabled():
    hints = QApplication.styleHints()
    if hints.accessibility().motionPreference() == Qt.MotionPreference.ReducedMotion:
        return False
    if sys.platform == "win32":
        enabled = ctypes.c_int()
        if ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(enabled), 0):
            return bool(enabled.value)
    # Qt's legacy UI_General flag is off even on an animated X11 desktop.
    return True


class Scrim(QWidget):
    """Dim only the parent of an open dialog, without intercepting input."""

    def __init__(self, owner):
        super().__init__(owner)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def paintEvent(self, event):
        if theme.custom:
            painter = QPainter(self)
            painter.setOpacity(theme.custom.opacity)
            painter.fillRect(self.rect(), QColor(theme.custom["modalScrim"]))
            painter.end()


class Fade(QWidget):
    """Fade out the last frame over live, fully interactive controls."""

    def __init__(self, owner):
        frame = owner.grab()
        super().__init__(owner)
        self.frame = frame
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setGeometry(owner.rect())
        self.animation = QVariantAnimation(self)
        self.animation.setStartValue(1.0)
        self.animation.setEndValue(0.0)
        self.animation.setDuration(200)
        self.animation.setEasingCurve(QEasingCurve.Type.OutQuad)
        self.animation.valueChanged.connect(self.update_frame)
        self.animation.finished.connect(self.dismiss)

    def update_frame(self, opacity):
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setOpacity(self.animation.currentValue())
        painter.drawPixmap(0, 0, self.frame)
        painter.end()

    def dismiss(self):
        self.hide()
        self.deleteLater()


class Theme(QObject):
    def update_button(self):
        paint_icon(self.sender())

    def eventFilter(self, widget, event):
        kind = event.type()
        if kind == QEvent.Type.Show and isinstance(widget, QDialog):
            self.native_style(widget)
            if parent := widget.parentWidget():
                owner = parent.window()
                if not hasattr(owner, "_scrim"):
                    owner._scrim = Scrim(owner)
                owner._scrim.setGeometry(owner.rect())
                owner._scrim.show()
                owner._scrim.raise_()
        elif kind == QEvent.Type.Hide and isinstance(widget, QDialog):
            parent = widget.parentWidget()
            if parent and hasattr(parent.window(), "_scrim"):
                parent.window()._scrim.hide()
        elif kind == QEvent.Type.Resize and hasattr(widget, "_scrim"):
            widget._scrim.setGeometry(widget.rect())
        elif kind in (
            QEvent.Type.HoverEnter,
            QEvent.Type.HoverLeave,
            QEvent.Type.EnabledChange,
        ) and isinstance(widget, QPushButton):
            paint_icon(widget)
        return False

    def native_style(self, window):
        if sys.platform != "win32":
            return
        from ctypes import wintypes

        # Keep standard client hit testing. Custom color themes use opaque surfaces.
        handle = wintypes.HWND(int(window.winId()))

        def caption(color):
            if not self.custom:
                return -1
            c = QColor(color)
            return c.red() | c.green() << 8 | c.blue() << 16

        for key, number in (
            (20, int(self.dark and not self.high)),
            (34, caption(self.line)),
            (35, caption(self.panel)),
            (36, caption(self.nav_text)),
            (38, 2 if self.effects and not self.high and not self.custom else 1),
        ):
            value = ctypes.c_int(number)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(handle, key, ctypes.byref(value), 4)

    def apply(self, force_dark=None, library=None, *, transition=False):
        app = QApplication.instance()
        self.forced = force_dark
        self.signature = system_colors()
        dark, accent, high, scale, effects, background, text = self.signature
        if force_dark is not None:
            dark, high, scale, accent = force_dark, False, 1, "#62b3ff"
        custom = library.current if library and not high else None
        if not high and library and library.selected != "system":
            dark = custom.dark if custom else library.selected == "dark"
        frames = []
        if transition:
            animate = not high and not self.high and animations_enabled()
            changed = (self.dark, self.custom, self.selection) != (dark, custom, library.selected)
            for window in app.topLevelWidgets():
                if not isinstance(window, (QMainWindow, QDialog)) or not window.isVisible():
                    continue
                if not animate or changed:
                    for previous in window.findChildren(
                        Fade, options=Qt.FindChildOption.FindDirectChildrenOnly
                    ):
                        previous.dismiss()
                if changed and animate and not window.isMinimized():
                    frames.append(Fade(window))
        self.selection = library.selected if library else "system"
        self.custom = custom
        self.dark, self.high, self.scale, self.effects = dark, high, scale, effects
        if high:
            self.bg = self.panel = self.card = self.field = background
            self.ink = self.muted = self.line = text
            accent = app.palette().highlight().color().name()
        elif dark:
            self.bg, self.panel, self.card, self.field = "#101319", "#161a22", "#1b2029", "#202632"
            self.ink, self.muted, self.line = "#f1f5fc", "#a4b0c1", "#303744"
        else:
            self.bg, self.panel, self.card, self.field = "#f4f6fa", "#fcfdff", "#ffffff", "#f3f5f9"
            self.ink, self.muted, self.line = "#192130", "#536176", "#dce1e9"
        self.accent = readable(accent, self.card)
        self.on = readable("#111620" if luminance(self.accent) > 0.18 else "#ffffff", self.accent)
        self.hover = mix(self.card, self.ink, 0.07) if not high else self.bg
        self.soft = mix(self.panel, self.accent, 0.15 if dark else 0.11) if not high else self.bg
        self.gold = self.ink if high else ("#ffc365" if dark else "#935000")
        self.green = self.ink if high else ("#5cdbad" if dark else "#087554")
        self.action, self.focus = self.accent, self.accent
        self.nav_focus = self.focus
        self.canvas = self.field
        self.selected_text = readable(self.accent, self.soft)
        self.control, self.button_text = self.card, self.ink
        self.control_border = self.input_border = self.line
        self.input_text, self.placeholder = self.ink, self.muted
        self.hover_text, self.pressed_text = self.ink, self.ink
        self.pressed = self.hover
        self.disabled = self.muted
        self.popup, self.popup_text = self.card, self.ink
        self.nav_text = self.ink
        self.primary_hover = mix(self.action, self.card, 0.07)
        self.primary_hover_text = self.on
        self.link = self.link_hover = readable(self.accent, self.card)
        self.thumb = mix(self.muted, self.bg, 0.45)
        if custom:
            self.apply_palette(custom)
        self.font = max(round(13 * scale), QFontMetrics(app.font()).height() - 4)
        self.style = self.css()
        app.setStyleSheet(self.style)
        for w in app.allWidgets():
            if isinstance(w, QPushButton):
                paint_icon(w)
            elif isinstance(w, QLabel) and w.property("tone"):
                self.paint_indicator(w)
            elif isinstance(w, (QDialog, QMainWindow)) and w.isVisible():
                self.native_style(w)
            elif isinstance(w, Scrim):
                w.update()
        for frame in frames:
            frame.show()
            frame.raise_()
            frame.animation.start()

    def paint_indicator(self, label):
        color = getattr(self, label.property("tone"))
        if key := label.property("indicator"):
            size = max(14, self.font + 1)
            label.setPixmap(icon(key, color).pixmap(QSize(size, size)))
        else:
            label.setStyleSheet(f"color: {color}")

    def apply_palette(self, t):
        self.card = t["surface"]
        self.ink = foreground(t, "primaryText", self.card)

        def paper(role):
            return t[role] if contrast(self.ink, t[role]) >= 4.5 else self.card

        self.bg, self.panel = paper("appBackground"), paper("navigationBackground")
        self.nav_text = foreground(t, "navigationText", self.panel)
        self.line = t["decorativeBorder"]
        self.field, self.control = t["inputBackground"], t["secondaryAction"]
        self.canvas = t["alternateSurface"]
        self.input_border, self.control_border = t["inputBorder"], t["controlBorder"]
        self.input_text = foreground(t, "inputText", self.field)
        self.placeholder = foreground(t, "placeholder", self.field)
        self.button_text = foreground(t, "onSecondaryAction", self.control)
        self.action, self.on = t["primaryAction"], foreground(t, "onPrimaryAction", t["primaryAction"])
        self.soft, self.selected_text = (
            t["selectedBackground"],
            foreground(t, "selectedForeground", t["selectedBackground"]),
        )
        self.hover, self.hover_text = self.canvas, foreground(t, "primaryText", self.canvas)
        self.primary_hover, self.primary_hover_text = (
            t["primaryHover"],
            foreground(t, "onPrimaryHover", t["primaryHover"]),
        )
        self.pressed, self.pressed_text = (
            t["primaryPressed"],
            foreground(t, "onPrimaryPressed", t["primaryPressed"]),
        )
        self.popup, self.popup_text = (
            t["elevatedSurface"],
            foreground(t, "primaryText", t["elevatedSurface"]),
        )

        def detail(role, minimum=4.5):
            return (
                t[role]
                if all(contrast(t[role], bg) >= minimum for bg in (self.bg, self.card, self.panel))
                else self.ink
            )

        self.accent, self.focus = detail("selectedBorder", 3), detail("focusIndicator", 3)
        self.nav_focus = detail("navigationFocus", 3)
        self.muted, self.disabled = detail("secondaryText"), detail("disabledText")
        self.gold, self.green = detail("warningForeground"), detail("successForeground")
        self.link = foreground(t, "linkText", self.card)
        self.link_hover = foreground(t, "linkHover", self.card)
        self.thumb = detail("graphicAccent", 3)

    def css(self):
        def px(n):
            return round(n * self.font / 13)

        notices = ""
        if self.custom:
            for tone in ("warning", "success", "error", "information"):
                fill = self.custom[tone + "Background"]
                text = foreground(self.custom, tone + "Foreground", fill)
                notices += (
                    f'QLabel[notice="{tone}"] {{ color: {text}; background: {fill}; '
                    "padding: 3px 6px; border-radius: 4px; }\n"
                )

        return f"""
        QWidget {{ color: {self.ink}; font-size: {self.font}px; }}
        QMainWindow, QDialog, QMessageBox, QWidget#base, QScrollArea, QScrollArea > QWidget > QWidget {{ background: {self.bg}; }}
        QFrame#bar, QFrame#side {{ background: {self.panel}; border: 0; }}
        QFrame#bar {{ border-bottom: 1px solid {self.line}; }}
        QFrame#side {{ border-right: 1px solid {self.line}; }}
        QFrame#panel, QFrame#tile {{ background: {self.card}; border: 1px solid {self.line}; border-radius: 13px; }}
        QFrame#tile:hover {{ border-color: {mix(self.line, self.accent, 0.45)}; }}
        QFrame#dockBody {{ background: {self.card}; }}
        QFrame#tile {{ border-radius: 5px; }}
        QFrame#tile:focus, QFrame#tile[selected="true"] {{ border: 2px solid {self.focus}; background: {mix(self.card, self.soft, .26)}; }}
        QFrame#divider {{ background: {self.line}; max-height: 1px; min-height: 1px; }}
        QLabel {{ background: transparent; border: 0; }}
        QLabel#title {{ font-size: {px(19)}px; font-weight: 650; }}
        QLabel#heading {{ font-size: {px(20)}px; font-weight: 600; }}
        QLabel#sub {{ font-size: {px(16)}px; font-weight: 600; }}
        QLabel#muted {{ color: {self.muted}; }}
        QLabel#small, QLabel#count, QLabel#caps {{ color: {self.muted}; font-size: {px(12)}px; }}
        QLabel#caps {{ font-weight: 600; letter-spacing: 1px; font-size: {px(11)}px; }}
        QLabel#count {{ background: {self.field}; color: {self.placeholder}; border-radius: 9px; padding: 3px 8px; font-weight: 600; }}
        QPushButton, QLineEdit, QComboBox, QPlainTextEdit, QListWidget {{
          background: {self.control}; color: {self.button_text}; border: 1px solid {self.control_border}; border-radius: 7px;
          padding: 0 11px; min-height: {px(32)}px; selection-background-color: {self.soft}; selection-color: {self.selected_text};
        }}
        QLineEdit, QPlainTextEdit, QListWidget, QComboBox {{
            background: {self.field}; color: {self.input_text}; border-color: {self.input_border};
            placeholder-text-color: {self.placeholder}; padding: 2px 10px;
        }}
        QPlainTextEdit {{ padding: 12px; }}
        QListWidget::item {{ padding: 9px 2px; }}
        QComboBox {{ padding-right: 18px; }}
        QComboBox QAbstractItemView {{ background: {self.popup}; color: {self.popup_text}; selection-background-color: {self.action}; selection-color: {self.on}; }}
        QPushButton {{ font-weight: 500; }}
        QPushButton[square="true"] {{ padding: 0; }}
        QPushButton#flat, QPushButton#nav, QPushButton#name, QPushButton#appearance {{ background: transparent; color: {self.ink}; border-color: transparent; }}
        QPushButton#nav {{ color: {self.nav_text}; text-align: center; padding: 0; min-height: {px(37)}px; }}
        QPushButton#name {{ text-align: left; font-size: {px(17)}px; font-weight: 600; padding: 0; }}
        QPushButton#folderPath {{ text-align: right; font-size: {px(12)}px; padding: 0 2px; background: transparent; border-color: transparent; color: {self.link}; }}
        QPushButton#folderPath:hover {{ text-decoration: underline; color: {self.link_hover}; }}
        QPushButton#folderPath:focus {{ border: 2px solid {self.focus}; }}
        QPushButton:hover, QPushButton#flat:hover, QPushButton#nav:hover, QPushButton#appearance:hover {{ background: {self.hover}; color: {self.hover_text}; }}
        QPushButton#name:hover {{ color: {readable(self.accent, self.card)}; }}
        QPushButton#primary {{ background: {self.action}; border-color: {self.action}; color: {self.on}; font-weight: 600; }}
        QPushButton#primary:hover {{ background: {self.primary_hover}; color: {self.primary_hover_text}; }}
        QPushButton:pressed, QPushButton#primary:pressed, QPushButton#appearance:pressed, QPushButton#nav:pressed, QPushButton#flat:pressed {{ background: {self.pressed}; color: {self.pressed_text}; }}
        QPushButton:checked, QPushButton#nav:checked {{ background: {self.soft}; color: {self.selected_text}; font-weight: 600; }}
        QPushButton:disabled {{ background: {self.card}; color: {self.disabled}; }}
        QPushButton:focus, QPushButton#name:focus, QPushButton#flat:focus, QPushButton#nav:focus, QPushButton#appearance:focus, QLineEdit:focus, QComboBox:focus, QListWidget:focus, QPlainTextEdit:focus {{ border: 2px solid {self.focus}; }}
        QPushButton#primary:focus {{ border: 2px solid {self.on}; }}
        QPushButton#nav:focus {{ border: 2px solid {self.nav_focus}; }}
        QScrollArea {{ border: 0; }}
        QScrollBar:vertical {{ background: transparent; width: 12px; margin: 0; }}
        QScrollBar::handle:vertical {{ background: {self.thumb}; min-height: 32px; border-radius: 4px; margin: 0 2px; }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
        QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
        QToolTip, QMenu {{ background: {self.popup}; color: {self.popup_text}; border: 1px solid {self.control_border}; padding: 5px; }}
        QMenu::item {{ padding: 7px 16px; border-radius: 4px; }}
        QMenu::item:selected {{ background: {self.soft}; color: {self.selected_text}; }}
        QCheckBox {{ color: {self.ink}; spacing: 7px; }}
        QCheckBox:focus {{ outline: 2px solid {self.focus}; }}
        QPushButton#choice {{ background: {self.card}; border: 1px solid {self.line}; border-radius: 9px; padding: 0; }}
        QPushButton#choice:checked {{ border: 2px solid {self.accent}; }}
        QPushButton#choice:hover, QPushButton#choice:focus {{ border: 2px solid {self.focus}; }}
        {notices}
        """


theme = Theme()
