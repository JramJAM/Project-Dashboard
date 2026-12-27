"""System-derived colors and scalable line icons."""

import ctypes
import sys
from functools import lru_cache

from PySide6.QtCore import QByteArray, QSize, Qt
from PySide6.QtGui import QColor, QFontMetrics, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

PATHS = {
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
    paint_icon(w)
    return w


def paint_icon(w):
    key = w.property("glyph")
    if not key:
        return
    selected = w.isChecked()
    c = theme.ink
    if w.objectName() == "primary":
        c = theme.on
    elif selected:
        c = theme.gold if key == "star" else theme.accent
    elif w.property("square") or w.objectName() == "nav":
        c = theme.muted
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


def system_colors():
    app = QApplication.instance()
    palette = app.palette()
    dark = palette.window().color().lightnessF() < 0.5
    accent = palette.color(QPalette.ColorRole.Accent).name()
    high, scale, effects = False, 1.0, False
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
            high = bool(hc[1] & 1)
    return (
        dark,
        accent,
        high,
        scale,
        effects,
        palette.window().color().name(),
        palette.windowText().color().name(),
    )


class Theme:
    def apply(self, force_dark=None):
        app = QApplication.instance()
        self.signature = system_colors()
        dark, accent, high, scale, effects, background, text = self.signature
        if force_dark is not None:
            dark, high, scale, accent = force_dark, False, 1, "#62b3ff"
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
        self.font = max(round(13 * scale), QFontMetrics(app.font()).height() - 4)
        self.style = self.css()
        app.setStyleSheet(self.style)
        for w in app.allWidgets():
            if isinstance(w, QPushButton):
                paint_icon(w)

    def css(self):
        def px(n):
            return round(n * self.font / 13)

        return f"""
        QWidget {{ color: {self.ink}; font-size: {self.font}px; }}
        QMainWindow, QDialog, QMessageBox, QWidget#base, QScrollArea, QScrollArea > QWidget > QWidget {{ background: {self.bg}; }}
        QFrame#bar, QFrame#side {{ background: {self.panel}; border: 0; }}
        QFrame#bar {{ border-bottom: 1px solid {self.line}; }}
        QFrame#side {{ border-right: 1px solid {self.line}; }}
        QFrame#panel, QFrame#tile {{ background: {self.card}; border: 1px solid {self.line}; border-radius: 13px; }}
        QFrame#tile:hover {{ border-color: {mix(self.line, self.accent, 0.45)}; }}
        QFrame#divider {{ background: {self.line}; max-height: 1px; min-height: 1px; }}
        QLabel {{ background: transparent; border: 0; }}
        QLabel#brand {{ font-size: {px(18)}px; font-weight: 650; }}
        QLabel#title {{ font-size: {px(25)}px; font-weight: 650; }}
        QLabel#heading {{ font-size: {px(20)}px; font-weight: 600; }}
        QLabel#sub {{ font-size: {px(16)}px; font-weight: 600; }}
        QLabel#muted {{ color: {self.muted}; }}
        QLabel#small, QLabel#count, QLabel#caps {{ color: {self.muted}; font-size: {px(12)}px; }}
        QLabel#caps {{ font-weight: 600; letter-spacing: 1px; font-size: {px(11)}px; }}
        QLabel#count {{ background: {self.field}; border-radius: 9px; padding: 3px 8px; font-weight: 600; }}
        QPushButton, QLineEdit, QComboBox, QPlainTextEdit, QListWidget {{
          background: {self.card}; border: 1px solid {self.line}; border-radius: 7px;
          padding: 0 11px; min-height: {px(32)}px; selection-background-color: {self.accent}; selection-color: {self.on};
        }}
        QLineEdit, QPlainTextEdit, QListWidget {{ background: {self.field}; padding: 2px 10px; }}
        QPlainTextEdit {{ padding: 12px; }}
        QListWidget::item {{ padding: 9px 2px; }}
        QComboBox {{ padding-right: 18px; }}
        QComboBox QAbstractItemView {{ background: {self.card}; color: {self.ink}; selection-background-color: {self.accent}; selection-color: {self.on}; }}
        QPushButton {{ font-weight: 500; }}
        QPushButton[square="true"] {{ padding: 0; }}
        QPushButton#flat, QPushButton#nav, QPushButton#name {{ background: transparent; border-color: transparent; }}
        QPushButton#nav {{ text-align: left; padding: 0 10px; min-height: {px(37)}px; }}
        QPushButton#name {{ text-align: left; font-size: {px(17)}px; font-weight: 600; padding: 0; }}
        QPushButton:hover, QPushButton#flat:hover, QPushButton#nav:hover {{ background: {self.hover}; }}
        QPushButton#name:hover {{ color: {self.accent}; }}
        QPushButton:checked, QPushButton#nav:checked {{ background: {self.soft}; color: {self.accent}; font-weight: 600; }}
        QPushButton#primary {{ background: {self.accent}; border-color: {self.accent}; color: {self.on}; font-weight: 600; }}
        QPushButton#primary:hover {{ background: {mix(self.accent, self.card, 0.12)}; }}
        QPushButton:disabled {{ color: {self.muted}; }}
        QPushButton:focus, QPushButton#name:focus, QPushButton#flat:focus, QPushButton#nav:focus, QLineEdit:focus, QComboBox:focus, QListWidget:focus, QPlainTextEdit:focus {{ border: 1px solid {self.accent}; }}
        QPushButton#primary:focus {{ border: 2px solid {self.ink}; }}
        QScrollArea {{ border: 0; }}
        QScrollBar:vertical {{ background: transparent; width: 12px; margin: 0; }}
        QScrollBar::handle:vertical {{ background: {mix(self.muted, self.bg, 0.45)}; min-height: 32px; border-radius: 4px; margin: 0 2px; }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
        QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
        QToolTip {{ background: {self.card}; color: {self.ink}; border: 1px solid {self.line}; padding: 5px; }}
        """


theme = Theme()
