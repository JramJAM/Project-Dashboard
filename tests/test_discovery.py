import base64
import os
import tempfile
import unittest
from pathlib import Path

from dashboard.discovery import discover, inspect_project
from dashboard.models import Issue

PIXEL = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.warnings = []

    def write(self, name, content=""):
        file = self.root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(content.encode() if isinstance(content, str) else content)
        return file

    def scan(self, *roots):
        return list(discover(list(roots or [self.root]), lambda: False, self.warnings.append))

    def inspect(self):
        return inspect_project(self.root, lambda: False)

    def test_overlapping_roots_nested_and_worktree(self):
        self.write("apps/one/.git/HEAD")
        self.write("apps/two/.git", "gitdir: ../other")
        self.write("apps/two/clients/mobile/package.json")
        self.write("apps/two/src/readme.md")
        self.write("apps/two/docs/examples/package.json")
        self.write("apps/two/fixtures/sample/pyproject.toml")
        self.write("scratch/notes/README.MD")
        self.write("extra/calc/Calc.csproj")
        self.write("standalone/main.py")
        self.write("unknown/five/levels/deeper/folder/go.mod")
        found = self.scan(self.root, self.root / "apps/two")
        self.assertCountEqual(
            found,
            [
                self.root / p
                for p in (
                    "apps/one",
                    "apps/two",
                    "apps/two/clients/mobile",
                    "scratch/notes",
                    "extra/calc",
                    "standalone",
                )
            ],
        )
        self.assertFalse(self.warnings)

    def test_ignored_areas_and_nested_repositories(self):
        self.write("pyproject.toml")
        for folder in (
            ".venv",
            "node_modules",
            "dist",
            "data",
            "build",
            "vendor",
            "private",
            "cache",
            "sessions",
            "secrets",
            ".settings",
        ):
            self.write(f"{folder}/package.json")
            self.write(f"{folder}/file.py", "# TODO: skip")
        self.write("child/.git/HEAD")
        self.write("child/notes.md", "- [ ] child item")
        self.assertCountEqual(self.scan(), [self.root, self.root / "child"])
        result = self.inspect()
        self.assertEqual(result.stack, "Python")
        self.assertFalse(result.issues)

    def test_description_tasks_and_activity(self):
        self.write(
            "README.md",
            "# Atlas\n\n[![status](badge)](status)\n\n## Overview\n"
            "An **offline** project\nfor [mapping](https://example.org).\n\n"
            "![Overview](docs/screenshots/overview.png)\n",
        )
        self.write(
            "docs/tasks.md",
            "- [x] Done\n- [ ] Build *maps*\n~~~\n- [ ] ignore\n~~~\n1. [ ] Export [files](local)\n",
        )
        self.write(
            "src/app.py",
            "value = 3  # TODO: renew labels\n# FIXME(owner) fix units\nlabel = 'TODO: example'\n",
        )
        self.write("src/extra.js", "/* FIXME: restore sizes */\n")
        for file in self.root.rglob("*"):
            if file.is_file():
                os.utime(file, (1000000000, 1000000000))
        os.utime(self.root / "src/app.py", (1500000000, 1500000000))
        self.write("dist/build.py", "# FIXME: ignore")
        result = self.inspect()
        self.assertEqual(result.name, self.root.name)
        self.assertEqual(result.description, "An offline project for mapping.")
        self.assertEqual(result.edited, 1500000000)
        self.assertEqual(result.activity_file, "src/app.py")
        self.assertEqual(
            result.issues,
            (
                Issue("Build *maps*", "docs/tasks.md", 2, "Checklist"),
                Issue("Export files", "docs/tasks.md", 6, "Checklist"),
                Issue("renew labels", "src/app.py", 1, "TODO"),
                Issue("fix units", "src/app.py", 2, "FIXME"),
                Issue("restore sizes", "src/extra.js", 1, "FIXME"),
            ),
        )

    def test_preview_priority_and_validation(self):
        other = self.write("docs/screenshots/01-Settings.png", PIXEL)
        primary = self.write("docs/screenshots/Overview.PNG", PIXEL)
        alt = self.write("preview.png", PIXEL)
        self.write("docs/screenshots/broken.png", b"invalid")
        self.write("docs/screenshots/remote.url", "https://example.org")
        self.write("tests/screenshots/dashboard.png", PIXEL)
        self.write("data/screenshots/overview.png", PIXEL)
        self.write("assets/logo.png", PIXEL)
        self.assertEqual(self.inspect().images, (primary, other, alt))

    def test_metadata_and_quoted_examples_are_not_tasks(self):
        self.write("README.md", "---\ntitle: Atlas\n---\nAtlas\n=====\n\nPlan a short walk.\n")
        self.write("main.py", "text = 'a # TODO: only an example'\n# TODO:\n# FIXME: finish\n(")
        result = self.inspect()
        self.assertEqual(result.description, "Plan a short walk.")
        self.assertEqual(result.issues, (Issue("finish", "main.py", 3, "FIXME"),))

    def test_avoids_secret_and_binary_content(self):
        self.write("credentials.py", "# TODO: local")
        self.write("src/something.secrets.py", "# FIXME: local")
        self.write(".env", "# FIXME: local")
        self.write("bad.py", b"\0# TODO: local")
        self.write("README.md", "# Demo\n- [ ] Set password=example\n")
        self.write("app.py", "# TODO: token = example\n# TODO: add settings")
        result = self.inspect()
        self.assertEqual(result.issues, (Issue("add settings", "app.py", 2, "TODO"),))
        self.assertEqual(result.description, "")

    def test_unavailable_folder_and_empty_project(self):
        self.write(".git/HEAD")
        self.assertEqual(self.scan(self.root / "missing", self.root), [self.root])
        self.assertTrue(self.warnings)
        result = self.inspect()
        self.assertEqual((result.edited, result.activity_file, result.stack), (0, "", "Other"))
        self.assertTrue(inspect_project(self.root / "missing", lambda: False).notes)

    def test_cancel_and_limits(self):
        self.write("TODO.txt", "- [ ] task\n" * 110)
        self.assertFalse(list(discover([self.root], lambda: True, self.warnings.append)))
        self.assertFalse(inspect_project(self.root, lambda: True).issues)
        result = self.inspect()
        self.assertEqual(len(result.issues), 100)
        self.assertTrue(result.notes)

    def test_long_file_limits(self):
        self.write("main.py", ("a" * 270000) + "\n# TODO: late")
        result = self.inspect()
        self.assertFalse(result.issues)
        self.assertTrue(result.notes)

    def test_symlinked_path_components(self):
        other = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        (other / "project").mkdir()
        (other / "project/main.py").write_text("# TODO: outside", encoding="utf-8")
        try:
            (self.root / "linked").symlink_to(other, target_is_directory=True)
        except OSError:
            if os.name != "nt":
                raise
            # Windows often permits junctions even when symlinks require elevation.
            import _winapi

            try:
                _winapi.CreateJunction(str(other), str(self.root / "linked"))
            except PermissionError:
                self.skipTest("Creating junctions is restricted in this environment")
        else:
            (self.root / "README.md").symlink_to(other / "project/main.py")
        self.assertFalse(self.scan(self.root, self.root / "linked/project"))
        self.assertTrue(self.warnings)
        self.assertFalse(self.inspect().issues)
        self.assertFalse(inspect_project(self.root / "linked/project", lambda: False).issues)
