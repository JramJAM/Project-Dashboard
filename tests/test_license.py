"""Exercise the actual dashboard's hidden client-area license gesture."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QEvent, QPoint, QRect, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton

from dashboard.catalog import Preferences
from dashboard.license import LicenseDialog
from dashboard.theme import theme
from dashboard.window import Dashboard

LEFT = Qt.MouseButton.LeftButton
SHIFT = Qt.KeyboardModifier.ShiftModifier
CENTER = QPoint(4, 4)


class LicenseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch.dict(os.environ, QT_QPA_PLATFORM="offscreen"):
            cls.app = QApplication.instance() or QApplication([])
        theme.apply(True)

    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        settings = Path(folder) / "settings.json"
        settings.write_text('{"roots":[]}', encoding="utf-8")
        self.window = Dashboard(prefs=Preferences(settings), live_theme=False)
        self.addCleanup(self.shutdown)
        self.window.show()
        self.assertTrue(QTest.qWaitForWindowExposed(self.window, 2000))
        self.handle = self.window.windowHandle()

    def shutdown(self):
        if dialog := self.window.corner.dialog:
            dialog.reject()
        worker = self.window.worker
        self.window.close()
        if worker:
            self.assertTrue(worker.wait(3000))
        self.app.processEvents()
        self.window.deleteLater()
        self.app.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def dialogs(self):
        # Activation is queued until Qt releases the implicit mouse grab.
        QTest.qWait(10)
        return [w for w in self.app.topLevelWidgets() if isinstance(w, LicenseDialog) and w.isVisible()]

    def test_exact_client_area(self):
        target = self.window.corner
        self.assertEqual(target.geometry(), QRect(0, 0, 8, 8))
        self.assertEqual(target.focusPolicy(), Qt.FocusPolicy.NoFocus)
        for x in range(9):
            for y in range(9):
                point = QPoint(x, y)
                expected = x < 8 and y < 8
                self.assertEqual(self.window.childAt(point) is target, expected, point)
                self.assertEqual(
                    self.app.widgetAt(self.window.mapToGlobal(point)) is target, expected, point
                )

        # Use the window handle so Qt must select the recipient for each event.
        for point in (QPoint(8, 4), QPoint(4, 8), QPoint(8, 8)):
            QTest.mouseClick(self.handle, LEFT, SHIFT, point)
            self.assertEqual(self.dialogs(), [])
        for point in (QPoint(0, 1), QPoint(1, 0), QPoint(7, 7)):
            QTest.mouseClick(self.handle, LEFT, SHIFT, point)
            (dialog,) = self.dialogs()
            QTest.keyClick(dialog, Qt.Key.Key_Escape)
            self.assertEqual(self.dialogs(), [])

    def test_requires_shift_alone_and_left_button(self):
        for modifiers in (
            Qt.KeyboardModifier.NoModifier,
            Qt.KeyboardModifier.ControlModifier,
            SHIFT | Qt.KeyboardModifier.ControlModifier,
            SHIFT | Qt.KeyboardModifier.AltModifier,
            SHIFT | Qt.KeyboardModifier.MetaModifier,
        ):
            QTest.mouseClick(self.handle, LEFT, modifiers, CENTER)
            self.assertEqual(self.dialogs(), [], modifiers)
        for button in (Qt.MouseButton.RightButton, Qt.MouseButton.MiddleButton):
            QTest.mouseClick(self.handle, button, SHIFT, CENTER)
            self.assertEqual(self.dialogs(), [], button)

    def test_drag_or_interrupted_press_does_not_activate(self):
        for point in (QPoint(7, 7), QPoint(9, 4)):
            QTest.mousePress(self.handle, LEFT, SHIFT, CENTER)
            QTest.mouseMove(self.handle, point)
            QTest.mouseRelease(self.handle, LEFT, SHIFT, CENTER)
            self.assertEqual(self.dialogs(), [], point)

        QTest.mousePress(self.handle, LEFT, SHIFT, CENTER)
        QTest.mouseRelease(self.handle, LEFT, Qt.KeyboardModifier.NoModifier, CENTER)
        self.assertEqual(self.dialogs(), [])

        for cancel in (
            lambda: QTest.keyRelease(self.window, Qt.Key.Key_Shift),
            lambda: self.app.sendEvent(self.window, QEvent(QEvent.Type.WindowDeactivate)),
            lambda: self.app.sendEvent(self.window.corner, QEvent(QEvent.Type.UngrabMouse)),
        ):
            QTest.mousePress(self.handle, LEFT, SHIFT, CENTER)
            cancel()
            QTest.mouseRelease(self.handle, LEFT, SHIFT, CENTER)
            self.assertEqual(self.dialogs(), [])

    def test_single_owned_dialog_complete_terms_close_and_escape(self):
        QTest.mouseClick(self.handle, LEFT, SHIFT, CENTER)
        QTest.mouseClick(self.handle, LEFT, SHIFT, CENTER)
        (dialog,) = self.dialogs()
        self.assertIs(dialog.parentWidget(), self.window)
        self.assertEqual(dialog.windowModality(), Qt.WindowModality.WindowModal)
        self.assertEqual(dialog.windowTitle(), "JAM Project Dashboard license")
        expected = (Path(__file__).resolve().parents[1] / "LICENSE").read_text("utf-8")
        terms = dialog.terms
        self.assertEqual(terms.toPlainText(), expected)
        self.assertTrue(terms.isReadOnly())
        self.assertEqual(terms.textCursor().position(), 0)
        self.assertEqual(terms.verticalScrollBar().value(), 0)
        self.assertTrue(terms.textInteractionFlags() & Qt.TextInteractionFlag.TextSelectableByMouse)
        QTest.keyClick(terms, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
        self.assertTrue(terms.textCursor().hasSelection())
        QTest.keyClick(terms, Qt.Key.Key_Delete)
        self.assertEqual(terms.toPlainText(), expected)

        (close,) = [b for b in dialog.findChildren(QPushButton) if b.text() == "Close"]
        QTest.mouseClick(close, LEFT)
        self.assertEqual(self.dialogs(), [])
        QTest.mouseClick(self.handle, LEFT, SHIFT, CENTER)
        (reopened,) = self.dialogs()
        QTest.keyClick(reopened.terms, Qt.Key.Key_Escape)
        self.assertEqual(self.dialogs(), [])
