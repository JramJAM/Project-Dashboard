"""Modeless build queue for the local workstation."""

import os
import re
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QCheckBox, QDialog, QListWidget, QListWidgetItem, QPlainTextEdit

from .builds import Cancelled, build
from .recipes import PLATFORM, commands
from .theme import box, button, label


def unavailable(item):
    if not item.git.revision:
        return "No readable Git commit. Save a local commit and refresh with F5."
    if not item.git.recipe:
        return "No supported local build script for this platform."
    if item.git.conflicts:
        return "Resolve Git conflicts and refresh with F5."
    return ""


class Batch(QThread):
    changed = Signal(int, str, str, object)

    def __init__(self, parent, jobs, output):
        super().__init__(parent)
        self.jobs = jobs
        self.output = output
        self.stop = threading.Event()

    def execute(self, job):
        index, item = job

        def progress(state):
            self.changed.emit(index, state, "", None)

        try:
            if self.stop.is_set():
                raise Cancelled("Cancelled before starting.")
            name = re.sub(r"[^\w .-]", "_", item.path.name)[:40].rstrip(". ")
            path = build(item, self.output / f"{index + 1:03d} {name}".rstrip(), self.stop, progress)
            self.changed.emit(index, "Built", str(path), path)
        except Cancelled as ex:
            self.changed.emit(index, "Cancelled", str(ex), None)
        except Exception as ex:
            self.changed.emit(index, "Failed", str(ex) or type(ex).__name__, None)

    def run(self):
        workers = min(2, os.cpu_count() or 1, len(self.jobs))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            list(pool.map(self.execute, self.jobs))


class BuildDialog(QDialog):
    def __init__(self, owner, items):
        super().__init__(owner)
        self.owner = owner
        self.items = items
        self.batch = self.output = None
        self.messages = {}
        self.paths = {}
        self.states = {}
        self.setWindowTitle("Build Distributable")
        self.resize(780, 540)
        layout = box(self, True, 18, 10)
        self.header = label(f"Local builds  ·  {PLATFORM.title()}", "heading")
        layout.addWidget(self.header)
        self.info = label(
            "Builds run project code with your permissions and may download dependencies. "
            "Only approve projects you trust. Each build uses the listed Git commit and your local "
            "JAM Themes.json. Other uncommitted changes are excluded. Nothing is published.",
            "muted",
            True,
        )
        layout.addWidget(self.info)
        self.listing = QListWidget()
        self.listing.setAccessibleName("Build queue")
        layout.addWidget(self.listing, 2)
        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setAccessibleName("Project path, commands and build result")
        layout.addWidget(self.detail, 1)
        self.remember = QCheckBox("Remember approval for these exact commits on this computer")
        layout.addWidget(self.remember)
        row = box(gap=8)
        self.folder = button("Open output", "folder", self.open_output)
        self.all_outputs = button("Open batch", "", self.open_batch)
        self.all_outputs.hide()
        row.addWidget(self.folder)
        row.addWidget(self.all_outputs)
        row.addStretch()
        self.dismiss = button("Close", "", self.reject)
        row.addWidget(self.dismiss)
        self.start = button("Trust and build", "", self.begin, role="primary")
        self.start.setAutoDefault(False)
        row.addWidget(self.start)
        self.cancel = button("Cancel builds", "", self.cancel_all)
        self.cancel.hide()
        row.addWidget(self.cancel)
        layout.addLayout(row)
        self.review = False
        eligible = 0
        for i, item in enumerate(items):
            row = QListWidgetItem(self.listing)
            issue = unavailable(item)
            if issue:
                self.update_row(i, "Skipped", issue, None)
            else:
                eligible += 1
                trusted = owner.prefs.trusted_builds.get(item.path) == item.git.revision
                self.review |= not trusted
                row.setCheckState(Qt.Checked)
                self.update_row(i, "Approved" if trusted else "Review", "", None)
        self.start.setVisible(bool(eligible))
        self.remember.setVisible(self.review)
        if not self.review:
            self.start.setText("Build")
        self.listing.currentRowChanged.connect(self.details)
        self.listing.setCurrentRow(0)
        self.details()
        self.show()
        if eligible and not self.review:
            self.begin()
        elif not eligible:
            self.complete()

    def update_row(self, i, state, message, path):
        self.states[i] = state
        self.messages[i] = message
        if path:
            self.paths[i] = path
        item = self.items[i]
        row = self.listing.item(i)
        row.setText(f"{state}     ·     {item.path.name}     {item.git.commit}")
        row.setToolTip(str(item.path))
        if self.batch:
            done = sum(s in ("Failed", "Cancelled", "Built", "Skipped") for s in self.states.values())
            self.owner.build_status.setText(f"Building {done}/{len(self.items)}…")
            self.header.setText(
                f"Building for {PLATFORM.title()}    ·    {done} of {len(self.items)} finished"
            )
            if self.listing.currentRow() == i or path:
                self.details()

    def details(self):
        i = self.listing.currentRow()
        self.folder.setEnabled(i in self.paths)
        self.all_outputs.setVisible(bool(self.paths) and len(self.items) > 1)
        if i < 0:
            return
        item = self.items[i]
        lines = [str(item.path)]
        if item.git.revision:
            lines.append(f"Commit {item.git.revision}")
        if item.git.recipe:
            lines.extend(" ".join(step) for step in commands(item.git.recipe))
        if self.messages.get(i):
            lines.append(self.messages[i])
        self.detail.setPlainText("\n".join(lines))

    def open_batch(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.output)))

    def open_output(self):
        path = self.paths.get(self.listing.currentRow())
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent if path else self.output)))

    def begin(self):
        jobs = []
        for i, item in enumerate(self.items):
            if self.states[i] != "Skipped" and self.listing.item(i).checkState() == Qt.Checked:
                jobs.append((i, item))
        if not jobs:
            self.header.setText("Select at least one supported project")
            return
        try:
            parent = self.owner.prefs.file.parent / "Distributables"
            parent.mkdir(parents=True, exist_ok=True)
            self.output = Path(
                tempfile.mkdtemp(prefix=datetime.now().strftime("%Y%m%d-%H%M%S-"), dir=parent)
            )
        except OSError as ex:
            self.header.setText("Cannot create output folder")
            self.detail.setPlainText(str(ex))
            return
        if self.remember.isChecked():
            for _, item in jobs:
                self.owner.prefs.trusted_builds[item.path] = item.git.revision
            self.owner.save()
        for i in range(len(self.items)):
            row = self.listing.item(i)
            row.setFlags(row.flags() & ~Qt.ItemIsUserCheckable)
            if self.states[i] != "Skipped":
                included = row.checkState() == Qt.Checked
                row.setData(Qt.CheckStateRole, None)
                self.update_row(
                    i, "Queued" if included else "Skipped", "" if included else "Not selected.", None
                )
        self.start.hide()
        self.remember.hide()
        self.cancel.show()
        self.dismiss.setText("Hide")
        self.info.setText(
            "You can keep working. Return here from Tools → Build Distributable → Build results."
        )
        self.owner.build_status.setText("Building…")
        self.batch = Batch(self, jobs, self.output)
        self.batch.changed.connect(self.update_row)
        self.batch.finished.connect(self.complete)
        self.batch.start()

    def cancel_all(self):
        self.batch.stop.set()
        self.cancel.setEnabled(False)
        self.info.setText("Stopping builds. Completed archives will be kept.")

    def complete(self):
        self.batch = None
        counts = [
            f"{list(self.states.values()).count(s)} {s.lower()}"
            for s in ("Built", "Failed", "Skipped", "Cancelled")
            if s in self.states.values()
        ]
        self.header.setText("    ·    ".join(counts))
        self.info.setText(
            "Select a project for details." + (f"   Output folder: {self.output}" if self.paths else "")
        )
        self.owner.build_status.setText("Build results")
        self.cancel.hide()
        self.dismiss.setText("Close")
        self.details()

    def reject(self):
        self.hide()
