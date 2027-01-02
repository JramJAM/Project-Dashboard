"""End-to-end interactions on a temporary project library."""

import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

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

from dashboard.catalog import RECENT, Preferences, date_label, defaults, query
from dashboard.launch import replacement
from dashboard.launcher import key_parts
from dashboard.models import Details, GitInfo, Issue, Project
from dashboard.preview import POOL, load_image
from dashboard.theme import Fade, contrast, theme
from dashboard.theme_library import ROLES, ThemeLibrary
from dashboard.theme_picker import ThemeManager, ThemePicker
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
            {
                "roots",
                "favorites",
                "launchers",
                "workstation_grid",
                "collapsed",
                "release_sort",
                "release_access",
                "sort",
                "ask_before_launch",
                "launched",
                "quick_key",
                "tray_after",
                "trusted_builds",
            },
        )
        self.file.write_bytes(b"invalid")
        with patch("dashboard.catalog.defaults", return_value=[]):
            self.assertTrue(Preferences(self.file).warning)

    def test_upgrade_starts_with_grid_then_remembers_list(self):
        self.file.write_text(
            json.dumps({"roots": [str(self.root)], "list": True, "ask_before_launch": False})
        )
        prefs = Preferences(self.file)
        self.assertFalse(prefs.list_view)
        self.assertEqual(prefs.roots, [self.root])
        self.assertFalse(prefs.ask_before_launch)
        prefs.list_view = True
        prefs.save()
        self.assertTrue(Preferences(self.file).list_view)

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
        # All picker actions, including default removal, must stay in the disposable tree.
        self.bundle = self.root / "JAM Themes.json"
        self.enterContext(patch("dashboard.theme_library.BUNDLED", self.bundle))
        self.defaults = [
            dict(
                name=name,
                id=f"{name}-{mode}",
                appearance=mode,
                pairedThemeId=f"{name}-{other}",
                swatches=dict(
                    s1="#f8f8f8" if mode == "light" else "#112233",
                    s2="#265588",
                    s3="#445566",
                    s4="#778899",
                    s5="#abcdef",
                ),
                roles=dict.fromkeys(ROLES, "s1"),
            )
            for name in ("Strawberry", "Banana", "Apple")
            for mode, other in (("light", "dark"), ("dark", "light"))
        ]
        self.bundle.write_text(json.dumps({"themes": self.defaults}))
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

    def test_panel_selection_collapse_and_sections(self):
        from dataclasses import replace

        w = self.w
        first = w.records[self.project]
        other = replace(
            first,
            path=self.root / "Second",
            details=replace(first.details, name="Second"),
            git=GitInfo("changes", modified=1),
            launchers=(self.root / "Second" / "Example",),
        )
        w.records[other.path] = other
        w.render()
        self.wait()
        tiles = list(w.tiles.values())
        QTest.mouseClick(tiles[0].preview, Qt.MouseButton.LeftButton)
        QTest.keyClick(tiles[0], Qt.Key.Key_Right)
        self.assertEqual(w.dock.item, tiles[1].item)
        self.assertIsNone(w.detail)
        height = w.scroller.height()
        QTest.mouseClick(w.dock.toggle, Qt.MouseButton.LeftButton)
        self.wait()
        self.assertGreater(w.scroller.height(), height)
        self.assertTrue(Preferences(w.prefs.file).collapsed)
        self.assertIn("Show panel", w.dock.toggle.accessibleName())
        for section in (2, 3, 4, 5):
            w.tabs[section].click()
            self.wait()
            self.assertIn(other.path, w.section_view.rows)
            self.assertTrue(w.dock.body.isHidden())
            self.assertEqual(w.sort.findText("Last GitHub release"), -1)
        w.dock.toggle.click()
        self.assertFalse(Preferences(w.prefs.file).collapsed)

    def test_grid_many_projects_and_keyboard_access(self):
        from dataclasses import replace

        w = self.w
        first = w.records[self.project]
        for i in range(40):
            path = self.root / f"Example {i}"
            w.records[path] = replace(
                first, path=path, details=replace(first.details, name=path.name, images=())
            )
        w.render()
        self.wait()
        self.assertEqual(len(w.tiles), 36)
        QTest.keyClick(w.search, Qt.Key.Key_Down)
        self.assertTrue(w.tiles[w.selected].hasFocus())
        w.page_to(1)
        self.wait()
        self.assertEqual(len(w.tiles), 5)
        selected = w.selected
        w.switch(True)
        self.assertEqual(w.selected, selected)
        self.assertTrue(w.tiles[selected].compact)
        self.assertEqual(w.dock.item.path, selected)

    def test_release_sort_in_both_views_and_cached(self):
        from dataclasses import replace

        from dashboard.views import Excerpt

        w = self.w
        first = w.records[self.project]
        first = replace(first, git=GitInfo("clean", github="example/one"))
        other = replace(first, path=self.root / "Second", git=GitInfo("clean", github="example/two"))
        w.records = {p.path: p for p in (other, first)}
        w.prefs.release_access = "public"
        with patch("dashboard.releases.latest", side_effect=[1700000000, 0]) as fetch:
            w.sort.setCurrentText("Last GitHub release")
            self.wait()
            for view in w.views:
                view.click()
                self.wait()
                self.assertEqual(w.results(), [first, other])
                self.assertTrue(
                    any(
                        label.text().startswith("2023-")
                        for label in w.tiles[first.path].findChildren(Excerpt)
                    )
                )
            self.assertEqual(fetch.call_count, 2)
        self.assertTrue(Preferences(w.prefs.file).release_sort)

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
            run.assert_called_once_with(self.project, target, manual=True)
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

    def test_recent_launches_use_successful_local_handoffs_only(self):
        w = self.w
        program = self.program("Studio")
        w.prefs.selected[self.project] = program
        w.prefs.ask_before_launch = False
        item = self.tile().item
        newer = Project(self.root / "Other", Details("Other", "", "", item.activity + 500), GitInfo())
        w.records[newer.path] = newer
        self.assertEqual(w.results()[0], newer)
        with (
            patch("dashboard.window.run_launcher", side_effect=OSError("failed")),
            patch("dashboard.window.message"),
        ):
            w.launch(item)
        self.assertFalse(w.prefs.launched)
        with patch("dashboard.window.run_launcher"):
            w.launch(item)
        self.assertEqual(w.results()[0], newer)
        w.sort.setCurrentText(RECENT)
        w.prefs = Preferences(w.prefs.file)
        self.assertEqual(w.prefs.sort, RECENT)
        self.assertGreater(w.prefs.launched[self.project], 0)
        for compact in (True, False):
            w.switch(compact)
            self.wait()
            self.assertEqual(self.tile().item, item)
            self.assertTrue(
                any(x.toolTip().startswith("Last launch:") for x in self.tile().findChildren(QLabel))
            )

    def test_switch_rechecks_window_and_another_instance_is_explicit(self):
        w = self.w
        program = self.program("Studio")
        w.prefs.selected[self.project] = program
        w.prefs.ask_before_launch = False
        desktop = Mock()
        desktop.windows.return_value = {program: (10, 20)}
        desktop.switch.return_value = True
        w.launcher.desktop = desktop
        w.launcher.update(desktop.windows.return_value)
        control = self.tile().launch
        self.assertEqual(control.text(), "Switch To")
        with patch("dashboard.window.run_launcher") as run:
            control.click()
            desktop.switch.assert_called_once_with(program, (10, 20))
            self.assertFalse(w.prefs.launched)
            desktop.switch.return_value = False
            with patch("dashboard.window.message") as error:
                control.click()
                error.assert_called_once()
            run.assert_not_called()
            w.launch_menu(self.tile().item, control.mapToGlobal(control.rect().center()))
            menu = self.app.activePopupWidget()
            action = next(a for a in menu.actions() if a.text() == "Launch another instance")
            menu.close()
            action.trigger()
            run.assert_called_once_with(self.project, program, manual=True)
            self.assertIn(self.project, w.prefs.launched)

    def test_missing_manual_file_requires_selection_and_save(self):
        w = self.w
        saved = self.project / "v1" / "Start me.cmd"
        rebuilt = self.project / "v2" / saved.name
        rebuilt.parent.mkdir()
        rebuilt.write_text("fixture")
        w.prefs.selected[self.project] = saved
        w.save()
        choices = []

        def choose():
            dlg = self.app.activeModalWidget()
            try:
                next(b for b in dlg.findChildren(QPushButton) if b.text() == "Select suggestion").click()
                choices.append(dlg.findChild(QPlainTextEdit).toPlainText())
            finally:
                dlg.done(int(len(choices) == 2))

        with patch("dashboard.window.run_launcher") as run:
            for expected in (saved, rebuilt):
                QTimer.singleShot(30, choose)
                w.launch(self.tile().item)
                self.assertEqual(Preferences(w.prefs.file).selected[self.project], expected)
            run.assert_not_called()
        self.assertEqual(choices, [str(rebuilt)] * 2)
        (self.project / saved.name).write_text("ambiguous")
        self.assertIsNone(replacement(self.project, saved))
        self.assertIsNone(replacement(self.project, self.root / saved.name))
        self.assertIsNone(replacement(self.project, self.project / ".." / saved.name))

    def test_quick_launch_keys_conflict_and_tray_fallback(self):
        w = self.w
        self.assertFalse(w.prefs.tray_after)
        self.assertEqual(key_parts(w.prefs.quick_key), (74, True, True, False))
        for key in ("A", "Ctrl+Q", "Ctrl+X, Ctrl+Z", "Shift+J"):
            with self.assertRaises(ValueError):
                key_parts(key)
        launcher = w.launcher
        desktop = Mock()
        desktop.windows.return_value = {}
        launcher.desktop = desktop
        self.assertTrue(launcher.bind("Alt+Shift+Y"))
        old = launcher.shortcut
        desktop.Shortcut.side_effect = OSError()
        self.assertFalse(launcher.bind("Ctrl+Alt+L"))
        self.assertIs(launcher.shortcut, old)
        old.close.assert_not_called()
        self.assertTrue(launcher.bind(""))
        old.close.assert_called_once()
        w.prefs.tray_after = True
        w.prefs.ask_before_launch = False
        w.prefs.selected[self.project] = self.project / "main.py"
        launcher.show()
        with (
            patch("dashboard.window.run_launcher") as run,
            patch("dashboard.launcher.QSystemTrayIcon") as tray,
        ):
            tray.isSystemTrayAvailable.return_value = False
            QTest.keyClicks(launcher.popup.search, "studio")
            QTest.keyClick(launcher.popup.search, Qt.Key_Return)
            run.assert_called_once()
            self.assertTrue(w.isVisible())
            self.assertFalse(launcher.popup.isVisible())
            self.assertEqual(Preferences(w.prefs.file).quick_key, "")
            self.assertTrue(Preferences(w.prefs.file).tray_after)
            tray.isSystemTrayAvailable.return_value = True
            launcher.after_launch()
            self.assertTrue(w.isHidden())
            launcher.restore()
            self.assertTrue(w.isVisible())
            launcher.after_launch()
            tray.isSystemTrayAvailable.return_value = False
            launcher.poll()
            self.assertTrue(w.isVisible())

    def test_build_review_is_explicit_and_all_includes_filtered_projects(self):
        w = self.w
        rev = "a" * 40
        item = Project(
            self.project, self.tile().item.details, GitInfo("clean", recipe="tools", revision=rev)
        )
        other = Project(self.root / "Other", Details("Other", "", "", 0), GitInfo())
        w.records = {p.path: p for p in (item, other)}
        w.search.setText("Studio")
        self.wait()
        tools = next(b for b in w.menus.findChildren(QPushButton) if b.text() == "Tools")
        with patch("dashboard.build_dialog.build", return_value=self.root / "output.zip") as build:
            tools.click()
            menu = self.app.activePopupWidget()
            builds = next(a for a in menu.actions() if a.text() == "Build Distributable").menu()
            self.assertEqual([a.text() for a in builds.actions()], ["Selected Project", "All Projects"])
            builds.actions()[1].trigger()
            menu.hide()
            dialog = w.build_dialog
            self.assertEqual(dialog.states, {0: "Review", 1: "Skipped"})
            self.assertFalse(w.prefs.trusted_builds)
            build.assert_not_called()
            dialog.remember.setChecked(True)
            dialog.start.click()
            self.wait()
            self.assertEqual(dialog.states, {0: "Built", 1: "Skipped"})
            self.assertEqual(Preferences(w.prefs.file).trusted_builds, {self.project: rev})
            self.assertEqual(build.call_count, 1)
            dialog.hide()
            w.build_status.click()
            self.assertTrue(dialog.isVisible())
            w.distribute([item])
            self.wait()
            self.assertEqual(build.call_count, 2)
            w.distribute(
                [Project(item.path, item.details, GitInfo("clean", recipe="tools", revision="b" * 40))]
            )
            self.assertTrue(w.build_dialog.review)
            self.assertEqual(build.call_count, 2)

    def test_custom_file_browse_save_refresh_and_launch(self):
        w = self.w
        file = self.project / "Example files" / "Open this.cmd"
        file.parent.mkdir()
        file.write_text("Fictional test data")

        def choose():
            dialog = self.app.activeModalWidget()
            next(b for b in dialog.findChildren(QPushButton) if b.text() == "Browse").click()
            dialog.accept()

        with (
            patch("dashboard.window.QFileDialog.getOpenFileName", return_value=(str(file), "")) as browse,
            patch("dashboard.window.run_launcher") as run,
        ):
            QTimer.singleShot(50, choose)
            w.configure(self.tile().item)
            self.assertEqual(browse.call_args.args[3], "All files (*)")
            w.prefs = Preferences(w.prefs.file)
            w.refresh()
            self.wait()
            item = self.tile().item
            self.assertEqual(w.prefs.target(item), file)
            self.assertIn(item, query([item], w.prefs, section=4))
            run.assert_not_called()
            w.prefs.ask_before_launch = False
            self.tile().launch.click()
            run.assert_called_once_with(self.project, file, manual=True)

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
            run.assert_called_once_with(self.project, first, manual=False)
            w.prefs = Preferences(w.prefs.file)
            self.assertFalse(w.prefs.ask_before_launch)
            with patch("dashboard.window.launch_prompt") as prompt:
                w.launch(other)
                run.assert_called_with(other.path, second, manual=False)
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
        self.assertIn("switch to dark", w.mode_button.accessibleDescription())
        self.assertEqual(w.palette_button.accessibleName(), "Color themes")
        self.assertIs(w.focusWidget(), w.search)
        self.assertEqual(w.windowTitle(), "JAM Project Dashboard")
        self.assertFalse(w.windowIcon().isNull())
        self.assertFalse(w.header.parentWidget().findChildren(QLabel))
        for width in (740, 1340):
            w.resize(width, 750)
            self.wait()
            mode, palette = w.mode_button.geometry(), w.palette_button.geometry()
            self.assertGreater(mode.left(), w.menus.geometry().right())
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
        self.assertEqual(observed, ["Dark mode selected."])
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
        manager = ThemeManager(picker)
        manager.show()
        with patch(
            "dashboard.theme_picker.QFileDialog.getOpenFileNames", return_value=([str(source)], "")
        ):
            manager.add_button.click()
            self.assertIn("Added 2", manager.status.text())
            manager.add_button.click()
            self.assertIn("Skipped 2", manager.status.text())
        QTest.keyClick(manager, Qt.Key.Key_Escape)
        self.assertFalse(manager.isVisible())
        picker.resize(720, 570)
        self.wait()
        self.assertEqual(picker.columns, 2)
        system = picker.choices[0]
        lake, sand = (picker.card_for[name] for name in ("lake", "sand"))
        self.assertIsNone(lake.variant)
        QTest.keyClick(system, Qt.Key.Key_Down)
        self.assertTrue(picker.choices[1].isChecked())
        QTest.keyClick(lake, Qt.Key.Key_Space)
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
        self.assertTrue(picker.choices[-1].isChecked())
        sand.click()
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
        manager.show()
        row = next(r for r in manager.rows if r.entry.id == "lake")
        row.remove.click()
        self.assertIn("System Default", manager.prompt.text())
        QTest.keyClick(manager, Qt.Key.Key_Escape)
        self.assertTrue(manager.isVisible())
        self.assertEqual(w.library.selected, "theme:lake")
        row.remove.click()
        manager.remove.click()
        self.assertEqual(w.library.selected, "system")
        self.assertIsNone(theme.custom)
        self.assertEqual(len(ThemeLibrary(self.root).themes), len(self.defaults) + 1)
        self.assertNotIn("lake", picker.card_for)
        self.assertEqual(source.read_bytes(), original)
        manager.done_button.click()
        picker.done_button.click()
        self.assertFalse(picker.isVisible())

    def test_pair_previews_reset_and_persist_without_editing_projects(self):
        w = self.w
        before = w.prefs.file.read_bytes()
        picker = ThemePicker(w)
        picker.resize(1056, 730)
        picker.show()
        self.wait()
        self.assertEqual(len(picker.choices), 1 + len(self.defaults) // 2)
        self.assertEqual(picker.columns, 3)
        system, apple, banana = picker.choices[:3]
        self.assertTrue(system.isChecked())
        self.assertEqual(apple.title, "Apple")
        self.assertTrue(all(not c.entry.dark for c in picker.choices[1:]))
        apple.setFocus()
        QTest.keyClick(apple, Qt.Key.Key_Tab)
        self.assertIs(picker.focusWidget(), apple.variant)
        QTest.keyClick(apple.variant, Qt.Key.Key_Space)
        self.assertTrue(apple.entry.dark)
        self.assertFalse(banana.entry.dark)
        self.assertIsNone(theme.custom)
        self.assertEqual(ThemeLibrary(self.root).selected, "system")
        with patch("dashboard.theme.animations_enabled", return_value=True):
            QTest.keyClick(apple, Qt.Key.Key_Return)
            self.assertTrue(w.findChild(Fade).isVisible())
            self.assertTrue(w._scrim.isVisible())
        self.assertTrue(all(c.entry.dark for c in picker.choices[1:]))
        self.assertEqual(theme.custom, apple.entry)
        self.assertIn("Apple (Light)", w.mode_button.toolTip())
        self.assertEqual(ThemeLibrary(self.root).current, apple.entry)
        apple.variant.click()
        self.assertFalse(apple.isChecked())
        self.assertEqual(picker.summary, "Apple (Dark) selected.")
        self.assertTrue(theme.dark)
        w.apply_appearance()
        self.assertFalse(apple.entry.dark)
        QTest.keyClick(picker, Qt.Key.Key_Escape)
        self.assertFalse(w._scrim.isVisible())
        picker.show()
        self.assertTrue(apple.isChecked())
        self.assertTrue(apple.entry.dark)
        picker.accept()
        with patch("dashboard.theme.animations_enabled", return_value=False):
            w.mode_button.click()
            self.assertEqual(w.library.current.name, "Apple")
            self.assertFalse(theme.dark)
            self.assertFalse(any(f.isVisible() for f in w.findChildren(Fade)))
        QTest.mouseClick(w.mode_button, Qt.MouseButton.RightButton)
        self.assertEqual(w.library.selected, "system")
        w.mode_button.click()
        self.assertEqual(w.library.selected, "dark")
        QTest.mouseClick(w.mode_button, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier)
        self.assertEqual(ThemeLibrary(self.root).selected, "system")
        self.assertEqual(before, w.prefs.file.read_bytes())

    def test_picker_reopen_tracks_both_sources_and_active_colors(self):
        w = self.w
        picker = ThemePicker(w)
        picker.show()
        picker.card_for["Apple-light"].click()
        picker.accept()
        apple = dict(
            self.defaults[-2], name="Renamed", swatches=dict(self.defaults[-2]["swatches"], s1="#f9f7e3")
        )
        self.bundle.write_text(json.dumps({"themes": [apple]}))
        picker.show()
        self.wait()
        self.assertEqual([c.title for c in picker.choices], ["System Default", "Renamed"])
        self.assertEqual(theme.card, "#F9F7E3")
        self.assertIsNone(picker.choices[1].variant)
        manager = ThemeManager(picker)
        manager.show()
        manager.rows[0].remove.click()
        self.assertIn("JAM Themes.json", manager.prompt.text())
        manager.cancel.click()
        override = dict(
            apple, id="APPLE-LIGHT", name="Personal", swatches=dict(apple["swatches"], s1="#ddeeff")
        )
        incoming = self.root / "import.json"
        incoming.write_text(json.dumps(override))
        with patch(
            "dashboard.theme_picker.QFileDialog.getOpenFileNames", return_value=([str(incoming)], "")
        ):
            manager.add_button.click()
        self.assertEqual(theme.card, "#DDEEFF")
        self.assertEqual(picker.summary, "Personal selected.")
        manager.rows[0].remove.click()
        self.assertIn("User Themes.json", manager.prompt.text())
        manager.cancel.click()
        manager.accept()
        picker.accept()
        self.bundle.unlink()
        picker.show()
        self.assertEqual(picker.summary, "Personal selected.")
        picker.accept()
        (self.root / "User Themes.json").write_text('{"themes":[]}')
        picker.show()
        self.assertEqual(len(picker.choices), 1)
        self.assertIsNone(theme.custom)
        self.assertEqual(w.library.selected, "system")
        self.assertFalse(self.bundle.exists())
        picker.accept()

    def test_palette_manager_export_actions(self):
        picker = ThemePicker(self.w)
        picker.show()
        manager = ThemeManager(picker)
        manager.show()
        self.assertEqual(len(manager.rows), len(self.defaults))
        self.assertTrue(picker._scrim.isVisible())
        row = next(r for r in manager.rows if r.entry.id == "Strawberry-dark")
        together, separate, _, single = row.export.menu().actions()
        for name, trigger, count in (
            ("one", single.trigger, 1),
            ("both", together.trigger, 2),
            ("all", manager.export_all.click, len(self.defaults)),
        ):
            target = self.root / (name + ".json")
            with patch(
                "dashboard.theme_picker.QFileDialog.getSaveFileName", return_value=(str(target), "")
            ):
                trigger()
            data = json.loads(target.read_bytes())
            self.assertEqual(data["Source"], "https://github.com/JramJAM")
            self.assertEqual(len(data["themes"]), count)
            self.assertEqual(data["themes"][0]["appearance"], "dark" if count == 1 else "light")
        with patch(
            "dashboard.theme_picker.QFileDialog.getExistingDirectory", return_value=str(self.root)
        ):
            separate.trigger()
        for mode in ["Light", "Dark"]:
            split = self.root / ("Strawberry " + mode + ".json")
            self.assertEqual(self.w.library.import_file(split), (0, 1))
        manager.accept()
        picker.accept()

    def test_desktop_changes_preserve_custom_selection_through_high_contrast(self):
        w = self.w
        w.forced = None
        light = (False, "#3366aa", False, 1, False, "#ffffff", "#000000")
        dark = (True, "#3366aa", False, 1, False, "#000000", "#ffffff")
        high = (True, "#3366aa", True, 1, False, "#000000", "#ffffff")
        picker = ThemePicker(w)
        picker.show()

        def desktop(colors):
            with (
                patch("dashboard.theme.system_colors", return_value=colors),
                patch("dashboard.window.system_colors", return_value=colors),
            ):
                w.theme_changed()

        desktop(light)
        self.assertFalse(theme.dark)
        desktop(dark)
        self.assertTrue(all(c.entry.dark for c in picker.choices[1:]))
        card = picker.choices[1]
        card.click()
        active = w.library.current
        desktop(high)
        self.assertIsNone(theme.custom)
        self.assertFalse(any(f.isVisible() for f in w.findChildren(Fade)))
        self.assertEqual(theme.bg, "#000000")
        self.assertEqual(theme.ink, "#ffffff")
        self.assertEqual(w.library.current, active)
        desktop(light)
        self.assertTrue(theme.dark)
        self.assertEqual(theme.custom, active)
        self.assertEqual(theme.field, active["inputBackground"])
        picker.accept()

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
            self.assertIn("High contrast takes priority", w.mode_button.accessibleDescription())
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
        self.assertEqual(self.w.columns, 2)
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
