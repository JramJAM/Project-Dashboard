"""Local preferences, first-run folder selection and catalog queries."""

from __future__ import annotations

import json
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from time import time

from . import APP_NAME
from .models import Project

FILTERS = ("All projects", "Favorites", "Git changes", "Open tasks", "Runnable", "Folders")
RELEASE_SORT = "Last GitHub release"
RECENT = "Recently Launched"
DEFAULT_KEY = "Ctrl+Alt+J"
SORTS = ("Last activity", "Name", "Most tasks", "Git changes", RECENT)


def resource(name: str) -> Path:
    base = Path(sys._MEIPASS) if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[2]
    return base / name


def own_project() -> Path | None:
    if getattr(sys, "frozen", False):
        app = Path(sys.executable).resolve().parent
        return app.parents[2] if len(app.parents) >= 3 and app.parent.parent.name == "dist" else None
    return Path(__file__).resolve().parents[2]


def defaults() -> list[Path]:
    home = Path.home()
    folders = []
    project = own_project()
    if project and (project / ".git").exists() and project.parent not in (home, Path(project.anchor)):
        folders.append(project.parent)
    for base in (home, home / "Documents"):
        for name in ("Projects", "Developer", "Code", "repos", "source/repos", "GitHub"):
            candidate = base / name
            if candidate.is_dir() and not candidate.is_symlink() and not candidate.is_junction():
                folders.append(candidate)
    return list(dict.fromkeys(folders))


def profile_path() -> Path:
    if os.name == "nt":
        base = Path(os.getenv("LOCALAPPDATA", Path.home() / "AppData/Local"))
    else:
        base = Path(os.getenv("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / APP_NAME / "settings.json"


class Preferences:
    def __init__(self, file: Path | None = None):
        self.file = file or profile_path()
        self.warning = ""
        data = {}
        try:
            obj = json.loads(self.file.read_text("utf-8"))
            if not isinstance(obj, dict):
                raise ValueError
            data = obj
        except FileNotFoundError:
            pass
        except (ValueError, OSError):
            self.warning = "Could not read settings. Your next change will save a new copy."

        def paths(value):
            if not isinstance(value, list):
                return []
            return [
                Path(s) for s in value if isinstance(s, str) and "\0" not in s and Path(s).is_absolute()
            ]

        self.roots = list(dict.fromkeys(paths(data["roots"]))) if "roots" in data else defaults()
        self.stars = set(paths(data.get("favorites")))
        choices = data.get("launchers")
        self.selected = (
            {
                Path(k): Path(v)
                for k, v in choices.items()
                if isinstance(v, str) and "\0" not in k + v and Path(v).is_absolute()
            }
            if isinstance(choices, dict)
            else {}
        )
        # Start Workstation in Grid once, even when upgrading from legacy List.
        self.list_view = data.get("workstation_grid") is False
        self.collapsed = data.get("collapsed") is True
        access = data.get("release_access")
        self.release_access = access if access in ("public", "signed") else ""
        self.release_sort = bool(self.release_access and data.get("release_sort") is True)
        self.release_dates = {}
        # Only an explicit JSON false opts out. Old or malformed preferences ask.
        self.ask_before_launch = data.get("ask_before_launch") is not False
        launches = data.get("launched")
        self.launched = {
            Path(path): stamp
            for path, stamp in (launches.items() if isinstance(launches, dict) else ())
            if "\0" not in path
            and Path(path).is_absolute()
            and type(stamp) in (int, float)
            and 0 < stamp < 253402300800
        }
        key = data.get("quick_key", DEFAULT_KEY)
        self.quick_key = key if isinstance(key, str) else ""
        approvals = data.get("trusted_builds")
        self.trusted_builds = {
            Path(k): v
            for k, v in (approvals.items() if isinstance(approvals, dict) else ())
            if isinstance(v, str) and "\0" not in k and Path(k).is_absolute()
        }
        self.tray_after = data.get("tray_after") is True
        self.sort = data.get("sort") if data.get("sort") in SORTS else SORTS[0]

    def save(self):
        data = dict(
            roots=list(map(str, self.roots)),
            favorites=sorted(map(str, self.stars)),
            launchers={str(k): str(v) for k, v in self.selected.items()},
            workstation_grid=not self.list_view,
            collapsed=self.collapsed,
            release_sort=self.release_sort,
            release_access=self.release_access,
            ask_before_launch=self.ask_before_launch,
            sort=self.sort,
            launched={str(k): v for k, v in self.launched.items()},
            quick_key=self.quick_key,
            tray_after=self.tray_after,
            trusted_builds={str(k): v for k, v in self.trusted_builds.items()},
        )
        self.file.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            dir=self.file.parent, mode="w", encoding="utf-8", delete=False
        ) as stream:
            temp = Path(stream.name)
            try:
                json.dump(data, stream, indent=2)
                stream.close()
                temp.replace(self.file)
            finally:
                stream.close()
                temp.unlink(missing_ok=True)

    def target(self, item: Project) -> Path | None:
        choice = self.selected.get(item.path)
        if choice:
            return None if choice == item.unavailable else choice
        return next(iter(item.launchers), None)

    def flags(self, item: Project):
        return (
            True,
            item.path in self.stars,
            item.git.state == "changes",
            bool(item.details.issues),
            bool(self.target(item)),
            True,
        )


def query(items, prefs: Preferences, text="", section=0, folder=None):
    tokens = text.casefold().split()
    results = []
    for item in items:
        if folder and not item.path.is_relative_to(folder):
            continue
        if not prefs.flags(item)[section]:
            continue
        d = item.details
        if tokens:
            index = " ".join(
                (
                    d.name,
                    str(item.path),
                    d.description,
                    d.stack,
                    item.git.branch,
                    item.git.summary,
                    *(i.text + " " + i.file for i in d.issues),
                )
            ).casefold()
            if not all(t in index for t in tokens):
                continue
        results.append(item)

    def key(p):
        git = p.git
        if section == 0 and prefs.release_sort:
            stamp = prefs.release_dates.get(git.github) or 0
            return -stamp, p.details.name.casefold(), str(p.path)
        rank = {
            "Last activity": -p.activity,
            "Name": 0,
            RECENT: -prefs.launched.get(p.path, 0),
            "Most tasks": -len(p.details.issues),
            "Git changes": -(git.staged + git.modified + git.untracked + git.conflicts),
        }[prefs.sort]
        return rank, p.details.name.casefold(), str(p.path)

    return sorted(results, key=key)


def date_label(stamp: float, exact=False) -> str:
    if stamp <= 0:
        return "Unknown"
    try:
        dt = datetime.fromtimestamp(stamp)
    except (OverflowError, ValueError, OSError):
        return "Unknown"
    seconds = time() - stamp
    if exact or seconds < -60:
        return dt.strftime("%b %d, %Y  %H:%M")
    if seconds < 60:
        return "Just now"
    if seconds < 3600:
        return f"{int(seconds // 60)}m ago"
    if seconds < 86400:
        return f"{int(seconds // 3600)}h ago"
    if seconds < 604800:
        return f"{int(seconds // 86400)}d ago"
    return dt.strftime("%b %d" if datetime.now().year == dt.year else "%b %Y")
