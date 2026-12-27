"""The unobtrusive, mouse-only license gesture in the client area."""

from PySide6.QtCore import QEvent, QPointF, Qt, QTimer
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from . import APP_NAME
from .catalog import resource


class LicenseDialog(QDialog):
    def __init__(self, owner):
        super().__init__(owner)
        self.setWindowTitle(APP_NAME + " license")
        self.setMinimumSize(380, 300)
        self.resize(646, 520)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 22, 22, 22)
        layout.setSpacing(14)
        title = QLabel("MIT License with Commons Clause v1.0", objectName="heading")
        title.setWordWrap(True)
        layout.addWidget(title)
        self.terms = QPlainTextEdit()
        self.terms.setAccessibleName("License text")
        self.terms.setReadOnly(True)
        try:
            self.terms.setPlainText(resource("LICENSE").read_text("utf-8"))
        except OSError:
            self.terms.setPlainText(
                "The license file is missing. Please restore the complete application folder."
            )
        self.terms.moveCursor(self.terms.textCursor().MoveOperation.Start)
        layout.addWidget(self.terms, 1)
        bottom = QHBoxLayout()
        info = QLabel(
            f"{APP_NAME} is source-available. Third-party components retain their own licenses. See the notices in the app folder.",
            objectName="muted",
        )
        info.setWordWrap(True)
        bottom.addWidget(info, 1)
        close = QPushButton("Close", objectName="primary")
        close.clicked.connect(self.accept)
        bottom.addWidget(close)
        layout.addLayout(bottom)
        self.setWindowModality(Qt.WindowModality.WindowModal)


class LicenseTarget(QWidget):
    def __init__(self, owner):
        super().__init__(owner)
        self.setGeometry(0, 0, 8, 8)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.raise_()
        self.start = None
        self.dialog = None
        owner.installEventFilter(self)

    def eventFilter(self, watched, event):
        t = event.type()
        if t in (QEvent.Type.WindowDeactivate, QEvent.Type.Hide):
            self.start = None
        elif t == QEvent.Type.KeyRelease and event.key() == Qt.Key.Key_Shift:
            self.start = None
        elif (
            t == QEvent.Type.KeyPress
            and event.key() != Qt.Key.Key_Shift
            and (
                event.modifiers() != Qt.KeyboardModifier.ShiftModifier
                or event.key() in (Qt.Key.Key_Control, Qt.Key.Key_Alt, Qt.Key.Key_Meta)
            )
        ):
            self.start = None
        return False

    def event(self, event):
        if event.type() == QEvent.Type.UngrabMouse:
            self.start = None
        return super().event(event)

    @staticmethod
    def inside(p: QPointF):
        return 0 <= p.x() < 8 and 0 <= p.y() < 8

    def mousePressEvent(self, event: QMouseEvent):
        self.start = None
        if (
            event.button() == Qt.MouseButton.LeftButton
            and event.buttons() == event.button()
            and event.modifiers() == Qt.KeyboardModifier.ShiftModifier
            and event.source() == Qt.MouseEventSource.MouseEventNotSynthesized
            and self.inside(event.position())
        ):
            self.start = event.position()
        event.accept()

    def still_click(self, event):
        return (
            self.start is not None
            and self.inside(event.position())
            and (event.position().x() - self.start.x()) ** 2
            + (event.position().y() - self.start.y()) ** 2
            < 16
        )

    def mouseMoveEvent(self, event):
        if (
            not self.still_click(event)
            or event.buttons() != Qt.MouseButton.LeftButton
            or event.modifiers() & ~Qt.KeyboardModifier.ShiftModifier
        ):
            self.start = None
        event.accept()

    def mouseReleaseEvent(self, event):
        activate = (
            event.button() == Qt.MouseButton.LeftButton
            and not event.buttons()
            and event.modifiers() == Qt.KeyboardModifier.ShiftModifier
            and self.still_click(event)
        )
        self.start = None
        event.accept()
        if activate:
            # Finish the implicit mouse grab before transferring focus.
            QTimer.singleShot(0, self.show_terms)

    def show_terms(self):
        if self.isVisible() and not self.dialog:
            self.dialog = LicenseDialog(self.window())
            self.dialog.finished.connect(self.closed)
            self.dialog.open()

    def closed(self):
        self.dialog.deleteLater()
        self.dialog = None
