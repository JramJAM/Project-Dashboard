"""Decode local previews on demand without fetching external media."""

from __future__ import annotations

import hashlib
import stat
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QObject, QRectF, QRunnable, QSize, Qt, QThreadPool, Signal, Slot
from PySide6.QtGui import QColor, QImage, QImageReader, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QAbstractButton, QDialog, QSizePolicy

from .models import Project
from .theme import box, button, icon, label, theme


@lru_cache(maxsize=44)
def load_image(path: Path, revision, big=False):
    try:
        for p in (*reversed(path.parents), path):
            info = p.lstat()
            if (
                stat.S_ISLNK(info.st_mode)
                or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            ):
                return QImage()
        if info.st_size > 16 * 1024**2 or not stat.S_ISREG(info.st_mode):
            return QImage()
        file_type = path.suffix.lower().lstrip(".").replace("jpg", "jpeg")
        if file_type not in {"png", "jpeg", "webp"}:
            return QImage()
        reader = QImageReader(str(path), file_type.encode())
        reader.setAutoDetectImageFormat(False)
        size = reader.size()
        if (
            not size.isValid()
            or size.width() * size.height() > 22_000_000
            or max(size.width(), size.height()) > 12000
        ):
            return QImage()
        limit = QSize(2000, 1600) if big else QSize(840, 520)
        if size.width() > limit.width() or size.height() > limit.height():
            reader.setScaledSize(size.scaled(limit, Qt.AspectRatioMode.KeepAspectRatio))
        return reader.read()
    except (OSError, ValueError):
        return QImage()


class Signals(QObject):
    ready = Signal(object, QImage)


class Reader(QRunnable):
    def __init__(self, key):
        super().__init__()
        self.key = key
        self.signals = Signals()

    def run(self):
        self.signals.ready.emit(self.key, load_image(*self.key))


POOL = QThreadPool()
POOL.setMaxThreadCount(2)
COLORS = [
    ("#17295b", "#6854bb"),
    ("#084350", "#167888"),
    ("#302759", "#9c558e"),
    ("#162c56", "#2474b9"),
    ("#234259", "#448f86"),
    ("#512f44", "#c4694c"),
]


class Preview(QAbstractButton):
    def __init__(self, project: Project, action=None, big=False):
        super().__init__()
        self.project = project
        self.big = big
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        self.setMinimumHeight(100)
        if action:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.clicked.connect(action)
        else:
            self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAccessibleName("Preview " + project.details.name)
        self.colors = COLORS[
            hashlib.sha256(project.details.name.encode("utf-8", "replace")).digest()[0] % len(COLORS)
        ]
        self.choose(0)

    def sizeHint(self):
        # A plain QAbstractButton has an invalid hint. Box layouts need a
        # concrete width for the miniature beside a list row's text.
        return QSize(148, 102)

    def choose(self, index):
        self.index, self.image, self.key = index, QImage(), None
        self.update()

    @Slot(object, QImage)
    def loaded(self, key, image):
        if key == self.key:
            self.image = image
            self.update()

    def paintEvent(self, _):
        d = self.project.details
        if d.images and self.key is None:
            path = d.images[self.index]
            self.key = (path, d.edited, self.big)
            task = Reader(self.key)
            task.signals.ready.connect(self.loaded)
            POOL.start(task)
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        w, h = self.width(), self.height()
        frame = QRectF(0, 0, w, h)
        thumbnail = self.property("thumbnail")
        radius = 3 if thumbnail else 9
        clip = QPainterPath()
        clip.addRoundedRect(frame, radius, radius)
        p.setClipPath(clip)
        a, b = self.colors
        gradient = QLinearGradient(0, 0, w, h)
        gradient.setColorAt(0, QColor(a))
        gradient.setColorAt(1, QColor(b))
        p.fillRect(frame, gradient if not (theme.high or thumbnail) else QColor(theme.bg))
        if not self.image.isNull():
            iw, ih = self.image.width(), self.image.height()
            ratio = min(w / iw, h / ih) if thumbnail else min((w - 20) / iw, (h - 18) / ih)
            dest = QRectF((w - iw * ratio) / 2, (h - ih * ratio) / 2, iw * ratio, ih * ratio)
            if self.big:
                p.fillRect(frame, QColor(theme.canvas))
            if not thumbnail:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(0, 0, 0, 45))
                p.drawRoundedRect(dest.adjusted(-2, 0, 2, 4), 6, 6)
                image_clip = QPainterPath()
                image_clip.addRoundedRect(dest, 5, 5)
                p.setClipPath(image_clip)
            p.drawImage(dest, self.image)
        elif thumbnail:
            size = min(w, h, 40) // 2
            icon("code", theme.muted).paint(p, (w - size) // 2, (h - size) // 2, size, size)
        else:
            p.setPen(QPen(QColor(255, 255, 255, 29), 1))
            for i in range(12):
                r = w * (0.32 + i * 0.055)
                p.drawEllipse(QRectF(w * 0.13 - r, h * 1.63 - r, 2 * r, 2 * r))
            color = theme.ink if theme.high else "#ffffff"
            mark = icon("code", color)
            mark.paint(p, (w - 38) // 2, (h - 62) // 2, 38, 38)
            p.setPen(QColor(color))
            p.drawText(
                frame.translated(0, 22),
                Qt.AlignmentFlag.AlignCenter,
                "No preview"
                if w < 235 * theme.scale
                else ("Preview unavailable" if d.images else d.stack + "  ·  No screenshot"),
            )
        if self.hasFocus():
            p.setClipping(False)
            p.setPen(QPen(QColor(theme.accent), 3))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(frame.adjusted(1, 1, -1, -1), radius, radius)
        p.end()


class Gallery(QDialog):
    def __init__(self, owner, project, index):
        super().__init__(owner)
        self.setWindowTitle(project.details.name)
        self.resize(
            round(owner.screen().availableSize().width() * 0.83),
            round(owner.screen().availableSize().height() * 0.83),
        )
        self.images = project.details.images
        layout = box(self, True, 16, 12)
        self.image = Preview(project, big=True)
        layout.addWidget(self.image, 1)
        row = box(gap=10)
        self.caption = label("", "muted")
        row.addWidget(self.caption, 1)
        if len(self.images) > 1:
            for amount, name, key in ((-1, "prev", "Left"), (1, "next", "Right")):
                b = button(
                    "",
                    name,
                    lambda _, step=amount: self.show_image(self.image.index + step),
                    "Previous" if amount < 0 else "Next",
                )
                b.setShortcut(key)
                row.addWidget(b)
        row.addWidget(button("Close", "", self.accept))
        layout.addLayout(row)
        self.show_image(index)

    def show_image(self, index):
        index %= len(self.images)
        self.image.choose(index)
        self.caption.setText(f"{index + 1} / {len(self.images)}    {self.images[index].name}")
