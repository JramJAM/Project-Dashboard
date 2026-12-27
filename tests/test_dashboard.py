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
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox, QPushButton

from dashboard.catalog import Preferences, date_label, defaults, query
from dashboard.models import Details, GitInfo, Issue, Project
from dashboard.preview import POOL, load_image
from dashboard.theme import theme
from dashboard.views import Tile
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
            set(json.loads(self.file.read_text())), {"roots", "favorites", "launchers", "list", "sort"}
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
        theme.apply(False)

    def setUp(self):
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
