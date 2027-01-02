"""Scan off the GUI thread, with at most three active Git workers."""

from __future__ import annotations

import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import replace
from pathlib import Path
from threading import Event

from PySide6.QtCore import QThread, Signal

from .catalog import own_project
from .discovery import discover, inspect_project
from .git_status import read_git
from .launch import detect_launchers, validate_launcher
from .models import Details, GitInfo, Project


def inspect(path, cancelled, chosen):
    try:
        details = inspect_project(path, cancelled)
        launchers = detect_launchers(path) if not cancelled() else ()
        if chosen and chosen not in launchers:
            try:
                validate_launcher(path, chosen, manual=True)
            except ValueError:
                return Project(path, details, GitInfo("pending"), launchers, chosen)
        return Project(path, details, GitInfo("pending"), launchers)
    except (OSError, ValueError, RuntimeError):
        return Project(
            path,
            Details(path.name, "", "Other", 0, notes=("Some project files could not be read.",)),
            GitInfo("pending"),
        )


class Scan(QThread):
    initial = Signal(list)
    updated = Signal(object)
    warning = Signal(str)

    def __init__(self, roots: list[Path], choices: dict[Path, Path]):
        super().__init__()
        self.roots = roots
        self.choices = choices
        self.stop = Event()

    def run(self):
        cancel = self.stop.is_set
        try:
            checkout = own_project()
            # A portable copy can also look like a project via its bundled app/README.md.
            bundle = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else None
            folders = [
                path
                for path in discover(self.roots, cancel, self.warning.emit)
                if path != checkout
                and path != bundle
                and (bundle is None or not path.is_relative_to(bundle / "app"))
            ]
            projects = []
            with ThreadPoolExecutor(max_workers=3) as pool:
                files = [pool.submit(inspect, path, cancel, self.choices.get(path)) for path in folders]
                for future in as_completed(files):
                    if cancel():
                        for task in files:
                            task.cancel()
                        return
                    projects.append(future.result())
                self.initial.emit(projects)

                def update(p):
                    if not cancel():
                        return replace(p, git=read_git(p.path))

                pending = [pool.submit(update, p) for p in projects]
                for future in as_completed(pending):
                    if cancel():
                        for task in pending:
                            task.cancel()
                        return
                    if item := future.result():
                        self.updated.emit(item)
        except Exception:
            self.warning.emit("Some projects could not be checked. Try a smaller search folder.")
