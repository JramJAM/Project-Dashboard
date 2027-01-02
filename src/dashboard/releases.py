"""Opt-in release dates. No web requests in project discovery or Git workers."""

import json
import os
import subprocess
from datetime import datetime
from http.client import HTTPException, HTTPSConnection
from pathlib import Path
from threading import Event, Thread
from time import time

from PySide6.QtCore import QObject, Signal

from .git_status import github_slug


def credential():
    """Use an existing login only with explicit consent. Never search project directories."""
    token = os.getenv("GH_TOKEN") or os.getenv("GITHUB_TOKEN")
    if token:
        return token
    locations = (
        [Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "GitHub CLI/gh.exe"]
        if os.name == "nt"
        else [Path("/usr/bin/gh"), Path("/usr/local/bin/gh")]
    )
    for path in locations:
        if path.is_absolute() and path.is_file():
            try:
                return subprocess.check_output(
                    [str(path), "auth", "token", "--hostname", "github.com"],
                    cwd=path.parent,
                    timeout=5,
                    stdin=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    text=True,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                ).strip()
            except (OSError, subprocess.SubprocessError, UnicodeError):
                break
    return ""


class Paused(Exception):
    def __init__(self, note, retry=60):
        super().__init__(note)
        self.retry = retry


def latest(slug, token, stop):
    # /latest uses the GitHub-designated release. Compare actual publication
    # timestamps across pages, including published prereleases but never drafts.
    if github_slug("https://github.com/" + slug) != slug:
        return None
    headers = {"User-Agent": "JAM-Project-Dashboard", "Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    newest = 0
    for page in range(1, 51):
        if stop.is_set():
            return None
        conn = HTTPSConnection("api.github.com", timeout=6)
        try:
            conn.request("GET", f"/repos/{slug}/releases?per_page=100&page={page}", headers=headers)
            response = conn.getresponse()
            if response.status in (403, 429):
                retry = int(response.getheader("Retry-After", "60"))
                if response.getheader("X-RateLimit-Remaining") == "0":
                    retry = max(retry, int(response.getheader("X-RateLimit-Reset", "0")) - int(time()))
                raise Paused("GitHub limited access. Retry later.", max(60, retry))
            if response.status == 401:
                raise Paused("Check your GitHub sign-in.")
            if response.status >= 500:
                raise Paused("GitHub unavailable. Retry later.")
            if response.status != 200:
                return None
            values = json.loads(response.read(16 * 1024 * 1024))
            if not isinstance(values, list):
                return None
            for release in values:
                if not release.get("draft") and release.get("published_at"):
                    newest = max(newest, datetime.fromisoformat(release["published_at"]).timestamp())
            if 'rel="next"' not in response.getheader("Link", ""):
                return newest
        finally:
            conn.close()
    return None


class Releases(QObject):
    """Fetch one repository at a time, retaining results in memory only."""

    ready = Signal(object, object, str, float)

    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.stop = Event()
        self.expires = {}
        self.retry = 0
        self.running = False
        self.note = ""
        self.ready.connect(self.finish)

    def cancel(self):
        self.stop.set()
        self.running = False

    def refresh(self):
        prefs = self.owner.prefs
        if self.running or self.retry > time() or not prefs.release_access:
            return
        repos = {p.git.github for p in self.owner.records.values() if p.git.github}
        pending = sorted(slug for slug in repos if self.expires.get(slug, 0) <= time())
        if not pending:
            self.note = ""
            return
        self.stop = Event()
        self.running = True
        self.note = "Checking GitHub releases…"
        Thread(target=self.fetch, args=(pending, prefs.release_access, self.stop), daemon=True).start()

    def fetch(self, pending, access, stop):
        result = {}
        note = ""
        retry = 0
        try:
            token = credential() if access == "signed" else ""
            if access == "signed" and not token:
                raise Paused("GitHub sign-in unavailable. Check Tools.")
            for slug in pending:
                if stop.is_set():
                    return
                result[slug] = latest(slug, token, stop)
        except Paused as error:
            note, retry = str(error), time() + error.retry
        except (OSError, HTTPException, ValueError, TypeError, AttributeError, OverflowError):
            note, retry = "GitHub unavailable. Showing cached dates.", time() + 60
        if not stop.is_set():
            try:
                self.ready.emit(stop, result, note, retry)
            except RuntimeError:
                pass  # Window destroyed during shutdown.

    def finish(self, stop, result, note, retry):
        if stop.is_set():
            return
        self.running = False
        self.note, self.retry = note, retry
        dates = self.owner.prefs.release_dates
        for slug, stamp in result.items():
            self.expires[slug] = time() + (1800 if stamp is not None else 300)
            dates[slug] = stamp
        self.owner.render()

    def label(self, item):
        slug = item.git.github
        if not slug:
            return "Checking…" if item.git.state == "pending" else "—"
        dates = self.owner.prefs.release_dates
        if slug not in dates and self.running:
            return "Checking…"
        stamp = dates.get(slug)
        if stamp is None:
            return "Unavailable"
        return datetime.fromtimestamp(stamp).strftime("%Y-%m-%d") if stamp else "No release"
