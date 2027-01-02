"""Only synthetic local projects and inert launcher fixtures."""

import os
import shutil
import tarfile
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path

import pygit2

from dashboard.builds import BuildError, Cancelled, build, environment, inventory, local_themes
from dashboard.git_status import read_git
from dashboard.models import Details, Project
from dashboard.recipes import commands

SCRIPT = """
# add_argument("system", choices=("windows", "linux"))
from pathlib import Path
import sys
out = Path("dist") / sys.argv[1] / "Sample Project"
(out/"app/assets").mkdir(parents=True)
(out/"app/assets/JAM Themes.json").write_bytes(Path("assets/JAM Themes.json").read_bytes())
program = out / ("Sample.exe" if sys.platform=="win32" else "Sample")
program.write_bytes(b"not executable content")
program.chmod(0o755)
"""


class BuildTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.project = self.root / "Sample & Project"
        self.stop = threading.Event()
        self.dest = self.root / "packages"

    def fixture(self, script=SCRIPT):
        self.repo = pygit2.init_repository(self.project, initial_head="main")
        self.addCleanup(self.repo.free)
        (self.project / "scripts").mkdir()
        (self.project / "assets").mkdir()
        (self.project / "scripts/build.py").write_text(script)
        self.collection = self.project / "assets/JAM Themes.json"
        self.collection.write_bytes(b'{"themes":[]}')
        self.repo.index.add_all()
        self.repo.index.write()
        author = pygit2.Signature("Example", "example@example.org", 1700000000, 0)
        self.repo.create_commit("HEAD", author, author, "Test", self.repo.index.write_tree(), [])
        return Project(self.project, Details("Example", "", "", 0), read_git(self.project))

    @unittest.skipUnless(shutil.which("git"), "Git required for local distribution builds")
    def test_real_archive_uses_approved_code_and_exact_current_theme(self):
        item = self.fixture()
        self.assertEqual(item.git.recipe, "python-platform")
        (self.project / "scripts/build.py").write_text("raise RuntimeError('uncommitted')")
        data = b'{"themes": [ ]}\r\n'
        self.collection.write_bytes(data)
        progress = []
        result = build(item, self.dest, self.stop, progress.append)
        self.assertEqual(progress, ["Preparing", "Building", "Packaging"])
        self.assertFalse((self.project / "dist").exists())
        self.assertEqual(self.collection.read_bytes(), data)
        theme = "Sample Project/app/assets/JAM Themes.json"
        if os.name == "nt":
            with zipfile.ZipFile(result) as z:
                self.assertEqual(z.read(theme), data)
                self.assertIn("Sample Project/Sample.exe", z.namelist())
        else:
            with tarfile.open(result) as tar:
                self.assertEqual(tar.extractfile(theme).read(), data)
                self.assertTrue(tar.getmember("Sample Project/Sample").mode & 0o111)

    @unittest.skipUnless(shutil.which("git"), "Git required")
    def test_stale_approval_cannot_run_a_changed_commit(self):
        item = self.fixture()
        author = pygit2.Signature("Fixture", "test@example.org")
        self.repo.create_commit(
            "HEAD", author, author, "Changed", self.repo.index.write_tree(), [self.repo.head.target]
        )
        with self.assertRaisesRegex(BuildError, "Project changed"):
            build(item, self.dest, self.stop, lambda _: None)
        self.assertFalse(self.dest.exists())

    def test_second_theme_location_preserves_bytes(self):
        stage = self.root / "stage"
        folder = self.root / "portable"
        for root in (stage / "src/app", self.project / "src/app", folder / "app"):
            (root / "assets").mkdir(parents=True)
            (root / "assets/JAM Themes.json").write_bytes(b"{}")
        data = b'{"themes": []}\r\n'
        (self.project / "src/app/assets/JAM Themes.json").write_bytes(data)
        local_themes(self.project, stage, folder)
        self.assertEqual((folder / "app/assets/JAM Themes.json").read_bytes(), data)

    def test_no_implicit_execution_and_cancel_before_checkout(self):
        item = self.fixture()
        self.assertFalse((self.project / "dist").exists())
        self.stop.set()
        with self.assertRaises(Cancelled):
            build(item, self.dest, self.stop, lambda _: None)
        self.assertFalse(self.dest.exists())

    def test_private_output_rejected(self):
        self.project.mkdir()
        (self.project / "settings.json").write_text("{}")
        with self.assertRaisesRegex(BuildError, "local data"):
            inventory(self.project, self.stop)

    def test_only_fixed_command_vectors(self):
        for windows in (True, False):
            for recipe in (
                "python-platform",
                "python-action",
                "python-default",
                "python-stage",
                "modern",
                "scripts",
                "scripts-upper",
                "tools",
                "tools-upper",
                "portable",
                "portable-alt",
                "dotnet-package",
            ):
                for step in commands(recipe, windows):
                    self.assertIn(
                        step[0],
                        {"python", "powershell", "pwsh", "dotnet"}
                        if windows
                        else {"bash", "dotnet", "python"},
                    )
                    self.assertNotIn("publish", step)
        with self.assertRaises(KeyError):
            commands("anything")
        for name in ("GH_TOKEN", "GITHUB_TOKEN", "OPENAI_API_KEY", "PYTHONPATH", "GIT_DIR"):
            self.assertNotIn(name, environment())
