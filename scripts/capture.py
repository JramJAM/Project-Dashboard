"""Render the manual from the real running UI and disposable synthetic projects."""

import json
import math
import os
import sys
import tempfile
import time
from pathlib import Path

import pygit2
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import QApplication

from dashboard.catalog import Preferences
from dashboard.preview import POOL
from dashboard.theme import theme
from dashboard.theme_library import ROLES
from dashboard.theme_picker import ThemePicker
from dashboard.window import Dashboard, launch_prompt

SAMPLES = [
    (
        "Pulse Monitor",
        "Track server performance, compare response times and review service health.",
        "py",
        5,
    ),
    ("Trail Atlas", "Collect day hikes, save trail notes and plan routes for the weekend.", "ts", 22),
    ("Soundbench", "Trim recordings and mark useful sections on a multitrack timeline.", "rs", 52),
    ("Field Notes", "Keep research notes, sketches and reading lists together in one place.", "cs", 125),
    (
        "Orbit Weather",
        "Follow the weekly forecast and compare conditions across saved cities.",
        "js",
        210,
    ),
    ("Color Studio", "Build accessible color palettes and export swatches for design tools.", "py", 290),
]


def artwork(path, index):
    """Draw synthetic preview files for the sample repositories."""
    image = QImage(840, 430, QImage.Format.Format_RGB32)
    light = index in (1, 3, 5)
    image.fill(QColor("#f9fafc" if light else "#121728"))
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    ink = "#24304b" if light else "#f3f6ff"
    muted = "#79829a" if light else "#9ca8c4"

    def rect(x, y, w, h, color, r=9):
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(color))
        p.drawRoundedRect(QRectF(x, y, w, h), r, r)

    def text(x, y, s, size=18, color=ink):
        font = QFont("Segoe UI")
        font.setPixelSize(size)
        font.setWeight(QFont.Weight.DemiBold)
        p.setFont(font)
        p.setPen(QColor(color))
        p.drawText(x, y, s)

    def wave(x, y, width, height, color, seed):
        line = QPainterPath(QPointF(x, y))
        for i in range(width):
            v = (
                math.sin(i / 38 + seed) * 0.56
                + math.cos(i / 12) * 0.2
                + math.sin(i / 6.1) * 0.12
                - 0.55 * i / width
            )
            line.lineTo(x + i, y + height * v)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(color), 4))
        p.drawPath(line)
        line.lineTo(x + width, y + height)
        line.lineTo(x, y + height)
        g = QLinearGradient(x, y - height, x, y + height)
        g.setColorAt(0, QColor(color))
        g.setColorAt(1, QColor(0, 0, 0, 0))
        p.setOpacity(0.34)
        p.fillPath(line, g)
        p.setOpacity(1)

    if index == 1:
        sky = QLinearGradient(0, 0, 0, 410)
        sky.setColorAt(0, QColor("#f8ac83"))
        sky.setColorAt(1, QColor("#f9e4ae"))
        p.fillRect(image.rect(), sky)
        rect(540, 60, 132, 132, "#ffefba", 66)
        for j, color in enumerate(("#d87755", "#b25046", "#66364b", "#202d42")):
            path_shape = QPainterPath(QPointF(0, 430))
            for x in range(841):
                y = (
                    170
                    + j * 54
                    + math.sin(x / 78 + j) * 46
                    + math.cos(x / 35 + j * 3) * 18
                    + math.sin(x / 8) * 3
                )
                path_shape.lineTo(x, y)
            path_shape.lineTo(840, 430)
            p.fillPath(path_shape, QColor(color))
        text(38, 48, "TRAIL   /   ATLAS", 18, "#4b3440")
        text(40, 321, "Red Canyon", 54, "#ffffff")
        text(42, 362, "8.4 km    /    Loop trail    /    3 hours", 21, "#f9d9cb")
    elif index == 0:
        text(32, 52, "System overview", 28)
        text(656, 48, "●  All online", 20, "#5ae1b2")
        for j, (k, v, col) in enumerate(
            (
                ("Requests", "86.4k", "#888cff"),
                ("Response", "82 ms", "#48debc"),
                ("Uptime", "99.98%", "#64bcff"),
            )
        ):
            x = 30 + 266 * j
            rect(x, 82, 248, 106, "#202740")
            text(x + 18, 116, k, 18, muted)
            text(x + 18, 164, v, 37, col)
        rect(30, 207, 780, 195, "#1c2339")
        text(50, 248, "Request volume", 21)
        for y in range(272, 390, 30):
            rect(48, y, 744, 1, "#303650", 0)
        wave(50, 337, 738, 52, "#78a2ff", 2)
        wave(50, 363, 738, 32, "#4fdfce", 4)
    elif index == 2:
        text(27, 48, "Session  04", 25)
        text(614, 48, "00 : 01 : 32", 24, "#bfa1ff")
        for y, col, name in (
            (95, "#aa83ff", "Lead"),
            (198, "#5ed5d8", "Ambient"),
            (301, "#ff98a5", "Rhythm"),
        ):
            rect(25, y, 790, 90, "#23293f")
            text(40, y + 51, name, 19)
            for j in range(211):
                h = 4 + abs(math.sin(j / 10 + y) * math.cos(j / 4.1) + 0.3) * 27
                rect(155 + j * 3, y + 45 - h, 2, 2 * h, col)
        rect(501, 76, 2, 329, "#ffffff")
    elif index == 3:
        rect(0, 0, 212, 430, "#e8eeef", 0)
        text(26, 49, "Field Notes", 26)
        for j, s in enumerate(("All notes", "Favorites", "Research", "Travel", "Ideas")):
            if j == 2:
                rect(14, 139, 180, 42, "#bfe0db")
            text(29, 95 + j * 36, s, 17)
        text(247, 62, "The fern collection", 34)
        text(248, 97, "BOTANY     /     FIELD JOURNAL", 15, "#45827c")
        for j in range(9):
            rect(248, 130 + j * 26, 300 - (j % 3) * 37, 8, "#ced6de")
        p.translate(692, 239)
        p.rotate(22)
        rect(0, -148, 4, 315, "#367260")
        for k in range(9):
            for sign in (-1, 1):
                p.save()
                p.translate(0, 113 - k * 29)
                p.rotate(sign * 53)
                rad = 43 - k * 2
                rect(-13, -2 * rad, 26, rad * 2, ("#3d8976", "#67ad8d")[k % 2], 13)
                p.restore()
    elif index == 4:
        sky = QLinearGradient(0, 0, 840, 430)
        sky.setColorAt(0, QColor("#306aad"))
        sky.setColorAt(1, QColor("#162c62"))
        p.fillRect(image.rect(), sky)
        text(44, 63, "Lisbon", 35)
        text(42, 186, "23°", 105)
        text(46, 236, "Partly cloudy", 25)
        rect(565, 45, 149, 149, "#ffd375", 75)
        for x, y, r in ((492, 143, 84), (543, 103, 134), (624, 151, 80)):
            rect(x, y, r, r, "#eff7ff", r / 2)
        rect(490, 174, 217, 58, "#eff7ff", 26)
        for j, s in enumerate(("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")):
            x = 35 + j * 111
            rect(x, 290, 99, 109, "#4069a5")
            text(x + 26, 329, s, 16)
            text(x + 24, 374, str(21 + j % 4) + "°", 30)
    else:
        text(30, 57, "Coastal sunrise", 32)
        text(635, 52, "Export colors", 18, muted)
        for j, c in enumerate(("#264653", "#2a9d8f", "#a5d5b5", "#e9c46a", "#f4a261", "#e76f51")):
            rect(28 + 132 * j, 99, 122, 234, c)
            text(38 + 132 * j, 373, c.upper(), 19)
    p.end()
    assert image.save(str(path))


def populate(root):
    now = int(time.time())
    for i, (name, desc, ext, age) in enumerate(SAMPLES):
        project = root / name
        pics = project / "docs/screenshots"
        pics.mkdir(parents=True)
        artwork(pics / "overview.png", i)
        (project / "README.md").write_text(f"# {name}\n\n{desc}\n", encoding="utf-8")
        (project / ".gitignore").write_text("dist/\n", encoding="ascii")
        entry = project / ("monitor." + ext)
        entry.write_text("", encoding="utf-8")
        if i in (0, 1, 3):
            tasks = (
                ["Add a weekly latency report", "Let people pin a service"]
                if i == 0
                else ["Review the onboarding guide"]
            )
            (project / "ROADMAP.md").write_text(
                "# Roadmap\n\n" + "\n".join("- [ ] " + t for t in tasks) + "\n", encoding="utf-8"
            )
        repo = pygit2.init_repository(project, initial_head="main")
        repo.index.add_all()
        repo.index.write()
        timestamp = now - age * 60
        who = pygit2.Signature("Sample", "sample@example.invalid", timestamp - 3600, 0)
        repo.create_commit(
            "HEAD",
            who,
            who,
            "Group response times by service" if i == 0 else "Add project documentation",
            repo.index.write_tree(),
            [],
        )
        repo.free()
        if i in (0, 2):
            entry.write_text(
                "# TODO: Flag missing samples in the chart\n" if i == 0 else "// TODO: Add track mute\n",
                encoding="utf-8",
            )
        if i != 3:
            # Deliberately incomplete, inert binary header. Never launched.
            windows = os.name == "nt"
            folder = project / "dist" / ("windows" if windows else "linux") / name
            folder.mkdir(parents=True)
            program = folder / (name + (".exe" if windows else ""))
            program.write_bytes(
                b"MZ" + bytes(58) + (64).to_bytes(4, "little") + b"PE\0\0" + bytes(18) + b"\x02\0"
                if windows
                else b"\x7fELF\x02\x01" + bytes(10) + b"\x03\x00\x3e\x00"
            )
            program.chmod(0o755)
        for file in project.rglob("*"):
            if file.is_file() and ".git" not in file.parts:
                os.utime(file, (timestamp, timestamp))


def example_themes():
    """Synthetic Theme Builder exports used only in the disposable manual profile."""
    examples = [
        ("Tidepool", "dark", "11212F 1B3042 34536A 74E1D1 E7F4FA"),
        ("Citrus", "light", "FFFBF1 FFFFFF F1E5BE 627316 253513"),
        ("Amethyst", "dark", "201A30 302640 503F68 CEA6FF F0E9FF"),
        ("Clay", "light", "FFF6ED FFFFFF F0D8C7 A74326 451E1B"),
    ]
    roles = dict.fromkeys(ROLES, "s5")
    for index, names in enumerate(
        (
            "appBackground inputBackground onPrimaryAction onPrimaryPressed onPrimaryHover",
            "surface navigationBackground elevatedSurface secondaryAction",
            "decorativeBorder controlBorder inputBorder selectedBackground alternateSurface",
            "primaryAction primaryPressed primaryHover selectedBorder focusIndicator successForeground",
        ),
        1,
    ):
        roles.update(dict.fromkeys(names.split(), f"s{index}"))
    return {
        "schemaVersion": 2,
        "themes": [
            {
                "schemaVersion": 2,
                "id": name.lower(),
                "name": name,
                "appearance": mode,
                "swatches": {f"s{i}": "#" + c for i, c in enumerate(colors.split(), 1)},
                "roles": roles,
            }
            for name, mode, colors in examples
        ],
    }


def capture(destination):
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    app = QApplication([])
    app.installEventFilter(theme)
    if os.name == "nt":
        for file in ("segoeui.ttf", "seguisb.ttf", "segoeuib.ttf"):
            font = Path(os.environ["SystemRoot"]) / "Fonts" / file
            assert QFontDatabase.addApplicationFont(str(font)) >= 0
        app.setFont(QFont("Segoe UI", 10))
    theme.apply(True)
    with tempfile.TemporaryDirectory() as tmp:
        # Keep any visible path suffix on the cards inside the synthetic library.
        root = Path(tmp).resolve() / "Sample workspace" / "Example projects" / "Portfolio"
        populate(root)
        settings = root.parent / "settings.json"
        settings.write_text(
            json.dumps(
                {
                    "roots": [str(root)],
                    "favorites": [str(root / n) for n in ("Pulse Monitor", "Soundbench")],
                }
            )
        )
        window = Dashboard(Preferences(settings), live_theme=False)
        window.resize(1340, 928)
        window.show()

        def wait():
            until = time.monotonic() + 40
            idle = 0
            while time.monotonic() < until:
                app.processEvents()
                time.sleep(0.02)
                if not window.worker and not window.debounce.isActive() and not POOL.activeThreadCount():
                    idle += 1
                    if idle >= 5:
                        return
                else:
                    idle = 0
            raise RuntimeError("Scan did not complete.")

        wait()
        assert set(window.records) == {root / name for name, *_ in SAMPLES}
        assert sum(item.git.state == "clean" for item in window.records.values()) == 4
        assert sum(item.git.state == "changes" for item in window.records.values()) == 2
        assert len(window.records[root / "Pulse Monitor"].details.issues) == 3
        destination.mkdir(parents=True, exist_ok=True)
        for view in ("overview", "details"):
            if view == "details":
                window.show_project(root / "Pulse Monitor")
            wait()
            assert window.grab().save(str(destination / f"{view}.png"))
        # Illustrate a synthetic path without exposing the temporary profile or starting anything.
        example = Path(
            "C:/Projects/Pulse Monitor/Pulse Monitor.exe"
            if os.name == "nt"
            else "/projects/Pulse Monitor/Pulse Monitor"
        )
        prompt, _ = launch_prompt(window, example)
        prompt.show()
        wait()
        assert prompt.grab().save(str(destination / "launch.png"))
        prompt.reject()
        source = Path(tmp) / "examples.json"
        source.write_text(json.dumps(example_themes()), encoding="utf-8")
        assert window.library.import_file(source) == (4, 0)
        picker = ThemePicker(window)
        picker.show()
        picker.choices[1].click()
        wait()
        assert picker.grab().save(str(destination / "themes.png"))
        picker.accept()
        window.close()


if __name__ == "__main__":
    capture(Path(sys.argv[1]))
