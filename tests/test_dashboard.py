"""End-to-end interactions on a temporary project library."""

import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtGui import QContextMenuEvent, QFont, QFontDatabase, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QLabel,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
)

from dashboard.catalog import Preferences, date_label, defaults, query
from dashboard.models import Details, GitInfo, Issue, Project
from dashboard.preview import POOL, load_image
from dashboard.theme import contrast, theme
from dashboard.theme_library import ROLES, ThemeLibrary
from dashboard.theme_picker import ThemePicker
from dashboard.views import FolderPath, Tile
from dashboard.window import Dashboard, Folders


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.file = self.root / "preferences.json"
        self.file.write_text('{"roots":[]}')
        self.prefs = Preferences(self.file)

    def test_sibling_bootstrap_and_explicit_empty_selection(self):
        (self.root / ".git").mkdir()
        app = self.root / "dist/windows/Example/Example.exe"
        with patch.object(sys, "executable", str(app)), patch.object(sys, "frozen", True, create=True):
            self.assertIn(self.root.parent, defaults())
            self.assertEqual(self.prefs.roots, [])

    def test_only_preferences_persist(self):
        p = self.prefs
        p.stars.add(self.root)
        p.selected[self.root] = self.root / "app.exe"
        p.roots = [self.root]
        p.list_view = True
        p.sort = "Most tasks"
        p.save()
        saved = Preferences(self.file)
        self.assertEqual(vars(p), vars(saved))
        self.assertEqual(
            set(json.loads(self.file.read_text())),
            {"roots", "favorites", "launchers", "list", "sort", "ask_before_launch"},
        )
        self.file.write_bytes(b"invalid")
        with patch("dashboard.catalog.defaults", return_value=[]):
            self.assertTrue(Preferences(self.file).warning)

    def test_filters_and_sort(self):
        a = Project(
            self.root / "A",
            Details(
                "A", "Test library", "Rust", 1, issues=(Issue("Fix colors", "plan.md", 12, "Checklist"),)
            ),
            GitInfo("changes", "feature", 1),
        )
        b = Project(self.root / "B", Details("B", "Editor", "Python", 3), GitInfo("clean", "main"))
        self.prefs.stars.add(b.path)
        self.prefs.selected[a.path] = a.path / "bin"
        for index, expected in enumerate(([b, a], [b], [a], [a], [a])):
            self.assertEqual(query([a, b], self.prefs, section=index), expected)
        self.assertEqual(query([b, a], self.prefs, "feature RUST colors"), [a])
        self.assertEqual(query([b, a], self.prefs, folder=b.path), [b])
        self.prefs.sort = "Most tasks"
        self.assertEqual(query([b, a], self.prefs), [a, b])
        self.assertEqual(date_label(0), "Unknown")
        self.assertEqual(date_label(1e200), "Unknown")

    def test_confirmation_defaults_to_on_unless_explicitly_disabled(self):
        self.assertTrue(self.prefs.ask_before_launch)
        for value in (0, None, "false", [], True):
            self.file.write_text(json.dumps({"roots": [], "ask_before_launch": value}))
            self.assertTrue(Preferences(self.file).ask_before_launch)

    def test_bad_images_are_never_executed_or_shown(self):
        for name in ("icon.svg", "overview.png"):
            file = self.root / name
            file.write_bytes(b"<svg><image href='https://example.invalid'/></svg>")
            self.assertTrue(load_image(file, 0).isNull())


class DashboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch.dict(os.environ, QT_QPA_PLATFORM="offscreen"):
            cls.app = QApplication.instance() or QApplication([])
        # The Windows offscreen plugin otherwise measures every character as a square.
        if os.name == "nt":
            font_dir = Path(os.environ["SystemRoot"]) / "Fonts"
            for name in ("segoeui.ttf", "seguisb.ttf", "segoeuib.ttf"):
                handle = QFontDatabase.addApplicationFont(str(font_dir / name))
                if handle >= 0:
                    cls.addClassCleanup(QFontDatabase.removeApplicationFont, handle)
            cls.addClassCleanup(cls.app.setFont, cls.app.font())
            cls.app.setFont(QFont("Segoe UI", 10))
        cls.app.installEventFilter(theme)
        cls.addClassCleanup(cls.app.removeEventFilter, theme)

    def setUp(self):
        theme.apply(False)
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        file = self.root / "settings.json"
        folder = self.root / "Portfolio"
        self.project = folder / "Studio"
        shots = self.project / "docs/screenshots"
        shots.mkdir(parents=True)
        (self.project / "README.md").write_text("# Studio\n\nDesign patterns.\n\n- [ ] Add swatches\n")
        (self.project / "main.py").write_text("# TODO: Improve contrast\n")
        sample = QImage(100, 60, QImage.Format.Format_RGB32)
        sample.fill(Qt.GlobalColor.blue)
        self.assertTrue(sample.save(str(shots / "overview.png")))
        self.assertTrue(sample.save(str(shots / "editor.png")))
        file.write_text(json.dumps({"roots": [str(folder)]}))
        self.w = Dashboard(Preferences(file), live_theme=False)
        self.addCleanup(self.shutdown)
        self.w.resize(1280, 840)
        self.w.show()
        self.wait()

    def wait(self):
        end = time.monotonic() + 10
        idle = 0
        while time.monotonic() < end:
            self.app.processEvents()
            time.sleep(0.01)
            if not self.w.worker and not self.w.debounce.isActive() and not POOL.activeThreadCount():
                # A layout pass schedules painting, which schedules image decoding.
                idle += 1
                if idle >= 5:
                    return
            else:
                idle = 0
        self.fail("Dashboard did not settle")

    def shutdown(self):
        self.w.close()
        self.wait()
        self.w.deleteLater()
        self.app.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def tile(self):
        tile = self.w.grid.itemAt(0).widget()
        self.assertIsInstance(tile, Tile)
        return tile

    def test_browse_search_favorite_gallery_and_refresh(self):
        w = self.w
        self.assertEqual(len(w.records), 1)
        self.assertFalse(self.tile().preview.image.isNull())
        star = self.tile().findChild(QPushButton, "flat")
        star.click()
        self.assertIn(self.project, Preferences(w.prefs.file).stars)
        w.tabs[1].click()
        w.views[1].click()
        self.wait()
        self.assertTrue(self.tile().compact)
        self.assertLess(self.tile().preview.geometry().right(), self.tile().name.geometry().left())
        w.search.setText("missing")
        self.wait()
        self.assertEqual(w.total.text(), "0")
        w.search.setText("swatches")
        self.wait()
        self.tile().name.click()
        self.assertEqual(w.detail.item.details.issues[1].line, 1)
        w.detail.show_image(1)
        self.assertEqual(w.detail.index, 1)
        QTest.keyClick(w, Qt.Key.Key_Escape)
        self.wait()
        self.assertIsNone(w.detail)
        w.select(0)
        w.refresh()
        w.refresh()
        self.wait()
        self.assertEqual(len(w.records), 1)
        self.assertTrue(w.reload.isEnabled())

    def test_folder_removal_does_not_remove_files(self):
        dlg = Folders(self.w)
        dlg.paths.setCurrentRow(0)
        dlg.remove()
        self.assertEqual(dlg.roots, [])
        self.assertTrue((self.project / "main.py").exists())
        dlg.reject()
        with patch("dashboard.window.QDesktopServices.openUrl", return_value=True) as opened:
            self.w.open_folder(self.tile().item)
            self.assertEqual(Path(opened.call_args.args[0].toLocalFile()), self.project)

    def test_folder_path_opens_project_from_cards_and_list(self):
        with patch("dashboard.window.QDesktopServices.openUrl", return_value=True) as opened:
            for view in self.w.views:
                view.click()
                self.wait()
                folder = self.tile().findChild(FolderPath)
                self.assertEqual(folder.toolTip(), str(self.project))
                self.assertIn(str(self.project), folder.accessibleName())
                self.assertTrue(folder.text().endswith("Studio"))
                QTest.mouseClick(folder, Qt.MouseButton.LeftButton)
                self.assertEqual(Path(opened.call_args.args[0].toLocalFile()), self.project)
                self.assertIsNone(self.w.detail)
            self.assertEqual(opened.call_count, 2)

    def test_folder_path_elides_only_the_left_and_expands_again(self):
        path = self.project / "Research & Development" / "A long project folder"
        folder = FolderPath(path)
        self.addCleanup(folder.close)
        folder.show()
        for width in (150, 250, folder.fontMetrics().horizontalAdvance(str(path)) + 20):
            folder.resize(width, folder.height())
            self.app.processEvents()
            visible = folder.text().replace("&&", "&")
            self.assertLessEqual(folder.fontMetrics().horizontalAdvance(visible), width)
            if width <= 250:
                self.assertTrue(visible.startswith("..."))
                self.assertTrue(visible.endswith("folder"))
                self.assertTrue(str(path).endswith(visible[3:]))
            else:
                self.assertEqual(visible, str(path))
                self.assertIn("&&", folder.text())

    def test_launch_confirmation_is_required_and_cancel_is_default(self):
        target = self.project / "safe-example"
        self.w.prefs.selected[self.project] = target
        item = self.tile().item
        dialogs = []

        def respond(allow):
            dialog = self.app.activeModalWidget()
            if isinstance(dialog, QMessageBox):
                dialogs.append(
                    (
                        dialog.text(),
                        dialog.defaultButton() == dialog.button(QMessageBox.StandardButton.Cancel),
                    )
                )
                if allow:
                    next(b for b in dialog.buttons() if b.text() == "Launch").click()
                else:
                    QTest.keyClick(dialog, Qt.Key.Key_Enter)

        with (
            patch("dashboard.window.validate_launcher", return_value=target),
            patch("dashboard.window.run_launcher") as run,
        ):
            QTimer.singleShot(50, lambda: respond(False))
            self.w.launch(item)
            run.assert_not_called()
            QTimer.singleShot(50, lambda: respond(True))
            self.w.launch(item)
            run.assert_called_once_with(self.project, target)
        self.assertTrue(
            all(str(target) in text and str(target.parent) in text and cancel for text, cancel in dialogs)
        )

    def program(self, name, folder=None):
        # Inert header, sufficient for the real path checks. No executable code.
        target = (folder or self.project) / (name + (".exe" if os.name == "nt" else ""))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(
            b"MZ" + bytes(58) + (64).to_bytes(4, "little") + b"PE\0\0" + bytes(18) + b"\x02\0"
            if os.name == "nt"
            else b"\x7fELF\x02\x01" + bytes(10) + b"\x03\0\x3e\0"
        )
        target.chmod(0o755)
        return target

    def options(self, keyboard=False):
        parent = self.w.detail or self.tile()
        control = next(b for b in parent.findChildren(QPushButton) if b.text() == "Launch")
        if keyboard:
            self.w.activateWindow()
            control.setFocus()
            self.app.processEvents()
            self.assertTrue(control.hasFocus())
            QTest.keyClick(control, Qt.Key.Key_F10, Qt.KeyboardModifier.ShiftModifier)
        else:
            QTest.mouseClick(control, Qt.MouseButton.RightButton)
            if not self.app.activePopupWidget():
                # The offscreen backend does not generate native context menu events.
                p = control.rect().center()
                self.app.sendEvent(
                    control, QContextMenuEvent(QContextMenuEvent.Reason.Mouse, p, control.mapToGlobal(p))
                )
        menu = self.app.activePopupWidget()
        self.assertIsInstance(menu, QMenu)
        self.assertEqual(menu.actions()[0].text(), "Edit path…")
        return menu

    def test_edit_launch_path_across_views(self):
        w = self.w
        auto = self.program("Studio")
        alternate = self.program("Other", self.project / "Custom folder")
        w.refresh()
        self.wait()
        seen = []

        def edit(accept):
            dlg = self.app.activeModalWidget()
            path = dlg.findChild(QPlainTextEdit)
            before = path.toPlainText()
            next(b for b in dlg.findChildren(QPushButton) if b.text() == "Browse").click()
            seen.append((before, path.toPlainText()))
            dlg.accept() if accept else dlg.reject()

        with (
            patch("dashboard.window.run_launcher") as run,
            patch("dashboard.window.launch_prompt") as prompt,
            patch(
                "dashboard.window.QFileDialog.getOpenFileName", return_value=(str(alternate), "")
            ) as browse,
        ):
            for view in ("grid", "list", "details"):
                if view == "list":
                    w.views[1].click()
                    self.wait()
                    self.assertTrue(self.tile().compact)
                if view == "details":
                    self.tile().name.click()
                    self.wait()
                menu = self.options(keyboard=view == "list")
                QTimer.singleShot(40, lambda: edit(view == "list"))
                QTest.mouseClick(
                    menu, Qt.MouseButton.LeftButton, pos=menu.actionGeometry(menu.actions()[0]).center()
                )
                self.wait()
                expected = None if view == "grid" else alternate
                self.assertEqual(Preferences(w.prefs.file).selected.get(self.project), expected)
            self.assertEqual(seen, [(str(auto), str(alternate))] * 2 + [(str(alternate), str(alternate))])
            browse.return_value = (str(self.root / "missing"), "")
            with patch("dashboard.window.message") as error:
                QTimer.singleShot(40, lambda: edit(False))
                w.configure(w.detail.item)
                error.assert_called_once()
            self.assertEqual(seen[-1], (str(alternate), str(alternate)))
            self.assertEqual(Preferences(w.prefs.file).selected[self.project], alternate)
            run.assert_not_called()
            prompt.assert_not_called()

    def test_confirmation_opt_out_cancel_restart_and_restore(self):
        w = self.w
        first = self.program("Studio")
        second = self.program("Editor", self.root / "Sibling")
        other = Project(second.parent, Details("Other", "", "Other", 0), GitInfo(), (second,))
        w.refresh()
        self.wait()
        item = self.tile().item
        original = w.prefs.file.read_bytes()
        seen = []

        def respond(choice):
            dlg = self.app.activeModalWidget()
            check = dlg.checkBox()
            seen.append((check.isVisible(), check.isChecked(), check.text()))
            check.click()
            if choice == "close":
                dlg.close()
            else:
                next(b for b in dlg.buttons() if b.text() == choice).click()

        with patch("dashboard.window.run_launcher") as run:
            for action in ("Cancel", "close"):
                QTimer.singleShot(40, lambda: respond(action))
                w.launch(item)
                self.assertTrue(w.prefs.ask_before_launch)
                self.assertEqual(w.prefs.file.read_bytes(), original)
                run.assert_not_called()
            QTimer.singleShot(40, lambda: respond("Launch"))
            w.launch(item)
            self.assertEqual(seen, [(True, False, "Don’t ask again for any project")] * 3)
            run.assert_called_once_with(self.project, first)
            w.prefs = Preferences(w.prefs.file)
            self.assertFalse(w.prefs.ask_before_launch)
            with patch("dashboard.window.launch_prompt") as prompt:
                w.launch(other)
                run.assert_called_with(other.path, second)
                second.unlink()
                with patch("dashboard.window.message") as error:
                    w.launch(other)
                    error.assert_called_once()
                self.assertEqual(run.call_count, 2)
                menu = self.options()
                restore = next(a for a in menu.actions() if a.text() == "Ask before launching")
                QTest.mouseClick(
                    menu, Qt.MouseButton.LeftButton, pos=menu.actionGeometry(restore).center()
                )
                self.assertTrue(Preferences(w.prefs.file).ask_before_launch)
                prompt.assert_not_called()
            QTimer.singleShot(40, lambda: respond("Cancel"))
            w.launch(item)
            self.assertEqual(len(seen), 4)
            self.assertEqual(run.call_count, 2)

    def test_header_appearance_actions_preserve_open_project(self):
        w = self.w
        saved = w.prefs.file.read_bytes()
        self.assertEqual(w.mode_button.property("glyph"), "sun")
        self.assertIn("Switch to dark", w.mode_button.accessibleName())
        self.assertEqual(w.palette_button.accessibleName(), "Color themes")
        self.assertIs(w.focusWidget(), w.search)
        self.assertEqual(w.windowTitle(), "JAM Project Dashboard")
        self.assertFalse(w.windowIcon().isNull())
        self.assertFalse(w.header.parentWidget().findChildren(QLabel))
        for width in (740, 1340):
            w.resize(width, 750)
            self.wait()
            mode, palette = w.mode_button.geometry(), w.palette_button.geometry()
            self.assertEqual(mode.left(), w.header.contentsMargins().left())
            self.assertTrue(0 < palette.left() - mode.right() < 10)
            self.assertEqual(mode.center().y(), palette.center().y())
            self.assertFalse(w.search_group.geometry().intersects(palette))
        w.search.setText("studio")
        self.wait()
        self.tile().name.click()
        w.detail.show_image(1)
        detail = w.detail
        QTest.mouseClick(w.mode_button, Qt.MouseButton.LeftButton)
        self.assertTrue(theme.dark)
        self.assertEqual(w.mode_button.property("glyph"), "moon")
        self.assertEqual(ThemeLibrary(self.root).selected, "dark")
        self.assertEqual(w.search.text(), "studio")
        self.assertIs(w.detail, detail)
        self.assertEqual(w.detail.index, 1)
        observed = []

        def inspect():
            dialog = self.app.activeModalWidget()
            if isinstance(dialog, ThemePicker):
                observed.append(dialog.summary)
                QTest.keyClick(dialog.choices[0], Qt.Key.Key_Return)
            if dialog:
                dialog.reject()

        QTimer.singleShot(60, inspect)
        QTest.keyClick(w.palette_button, Qt.Key.Key_Space)
        self.assertEqual(observed, ["Dark selected"])
        self.assertFalse(theme.dark)
        self.assertEqual(ThemeLibrary(self.root).selected, "system")
        self.assertEqual(saved, w.prefs.file.read_bytes())

    def test_palette_import_preview_keyboard_and_removal(self):
        w = self.w
        source = self.root / "colors.json"
        entry = dict(
            schemaVersion=2,
            id="lake",
            name="Lake",
            appearance="dark",
            swatches={f"s{i}": "#182339" for i in range(1, 6)},
            roles=dict.fromkeys(ROLES, "s1"),
        )
        source.write_text(
            json.dumps(
                dict(
                    schemaVersion=2,
                    themes=[entry, dict(entry, id="sand", name="Sand", appearance="light")],
                )
            )
        )
        original = source.read_bytes()
        picker = ThemePicker(w)
        picker.show()
        picker.manage.click()
        with patch(
            "dashboard.theme_picker.QFileDialog.getOpenFileNames", return_value=([str(source)], "")
        ):
            picker.manage.click()
            self.assertIn("Added 2", picker.hint.text())
            picker.manage.click()
            self.assertIn("Skipped 2", picker.hint.text())
        QTest.keyClick(picker, Qt.Key.Key_Escape)
        self.assertFalse(picker.managing)
        picker.resize(720, 570)
        self.wait()
        self.assertEqual(picker.columns, 2)
        system, lake, sand = picker.choices
        QTest.keyClick(system, Qt.Key.Key_Down)
        self.assertTrue(lake.isChecked())
        self.assertTrue(theme.dark)
        self.assertEqual(theme.card, "#182339")
        self.assertGreaterEqual(contrast(theme.ink, theme.card), 4.5)
        self.assertGreaterEqual(contrast(theme.on, theme.action), 4.5)
        self.assertEqual(ThemeLibrary(self.root).current.id, "lake")
        picker.resize(380, 400)
        self.wait()
        self.assertEqual(picker.columns, 1)
        self.assertTrue(picker.stacked)
        self.assertEqual(picker.scroll.horizontalScrollBar().maximum(), 0)
        QTest.keyClick(lake, Qt.Key.Key_End)
        self.assertTrue(sand.isChecked())
        self.assertFalse(theme.dark)
        QTest.keyClick(sand, Qt.Key.Key_Home)
        self.assertIsNone(theme.custom)
        lake.click()
        picker.done_button.click()
        w.mode_button.click()
        self.assertEqual(w.library.selected, "light")
        self.assertIsNone(theme.custom)
        picker.show()
        lake.click()
        picker.manage.click()
        remove = next(b for b in picker.findChildren(QPushButton) if b.accessibleName() == "Remove Lake")
        remove.click()
        self.assertEqual(remove.text(), "Confirm remove")
        self.assertEqual(w.library.selected, "lake")
        remove.click()
        self.assertEqual(w.library.selected, "system")
        self.assertIsNone(theme.custom)
        self.assertEqual([t.id for t in ThemeLibrary(self.root).themes], ["sand"])
        self.assertEqual(source.read_bytes(), original)
        picker.done_button.click()
        picker.done_button.click()
        self.assertFalse(picker.isVisible())

    def test_accessibility_override_and_scaled_header(self):
        w = self.w
        w.forced = None
        w.library.select("dark")
        w.resize(810, 700)
        w.show_project(self.project)
        w.detail.show_image(1)
        colors = (False, "#3366aa", True, 1.5, False, "#ffffff", "#000000")
        with patch("dashboard.theme.system_colors", return_value=colors):
            w.apply_appearance()
            self.wait()
            self.assertFalse(w.mode_button.isEnabled())
            self.assertEqual(w.library.selected, "dark")
            self.assertTrue(w.header_wrapped)
            self.assertLess(w.palette_button.geometry().bottom(), w.search_group.y())
            self.assertIs(w.childAt(7, 7), w.corner)
            self.assertEqual(w.detail.index, 1)
        with patch("dashboard.theme.system_colors", return_value=(*colors[:2], False, 1, *colors[4:])):
            w.apply_appearance()
            self.wait()
            self.assertTrue(w.mode_button.isEnabled())
            self.assertTrue(theme.dark)
            self.assertEqual(w.detail.index, 1)
        w.back()
        with patch("dashboard.theme.system_colors", return_value=colors):
            w.apply_appearance()
            self.wait()
            self.assertEqual(w.title.text(), "All projects")
            self.assertGreaterEqual(w.title.width(), w.title.sizeHint().width())
            self.assertLess(w.title.geometry().bottom(), w.sort.y())

    def test_preferences_and_theme_rebuild_keep_real_target(self):
        self.w.show_project(self.project)
        with patch("dashboard.window.system_colors", return_value=None):
            self.w.theme_changed()
        self.wait()
        self.assertEqual(self.w.detail.item.path, self.project)
        self.assertIs(self.w.childAt(4, 4), self.w.corner)
        self.w.back()
        self.w.resize(770, 540)
        self.wait()
        self.assertEqual(self.w.columns, 1)
        self.assertEqual(self.w.scroller.horizontalScrollBar().maximum(), 0)

    def test_close_during_refresh_signals_last_window(self):
        from PySide6.QtTest import QSignalSpy

        def slow(roots, cancelled, warn):
            time.sleep(0.12)
            return []

        with patch("dashboard.scan.discover", slow):
            closing = QSignalSpy(self.app.lastWindowClosed)
            self.w.refresh()
            QTimer.singleShot(0, self.w.close)
            timeout = QTimer(singleShot=True)
            timeout.timeout.connect(lambda: self.app.exit(8))
            timeout.start(3000)
            result = self.app.exec()
            timeout.stop()
            self.assertEqual(result, 0)
            self.assertFalse(self.w.isVisible())
            self.assertEqual(closing.count(), 1)

    def test_setup_does_not_launch(self):
        def cancel():
            dlg = self.app.activeModalWidget()
            if isinstance(dlg, QDialog):
                dlg.reject()

        QTimer.singleShot(50, cancel)
        with patch("dashboard.window.run_launcher") as run:
            self.w.launch(self.tile().item)
            run.assert_not_called()
