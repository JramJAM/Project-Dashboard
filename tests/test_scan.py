import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from dashboard import APP_NAME
from dashboard.models import GitInfo
from dashboard.scan import Scan


class ScanTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.neighbor = self.root / APP_NAME
        self.neighbor.mkdir()
        (self.neighbor / "README.md").touch()

    def check_scan(self, *roots):
        scan = Scan([self.root, *roots], {})
        initial, updated, warnings = [], [], []
        scan.initial.connect(initial.append)
        scan.updated.connect(updated.append)
        scan.warning.connect(warnings.append)
        with patch("dashboard.scan.read_git", return_value=GitInfo("clean")) as read_git:
            scan.run()
        self.assertFalse(warnings)
        self.assertEqual([[item.path for item in batch] for batch in initial], [[self.neighbor]])
        self.assertEqual([item.path for item in updated], [self.neighbor])
        read_git.assert_called_once_with(self.neighbor)

    def test_source_checkout_and_overlapping_roots(self):
        checkout = self.root / "renamed"
        module = checkout / "src/dashboard/catalog.py"
        module.parent.mkdir(parents=True)
        module.touch()
        (checkout / "pyproject.toml").touch()
        with patch("dashboard.catalog.__file__", str(module)):
            self.check_scan(checkout)

    def test_packaged_build_in_checkout_and_extracted_copy(self):
        for platform in ("windows", "linux", None):
            with self.subTest(platform=platform), tempfile.TemporaryDirectory(dir=self.root) as stage:
                base = Path(stage)
                if platform:
                    (base / "pyproject.toml").touch()
                    base = base / "dist" / platform
                package = base / APP_NAME
                (package / "app").mkdir(parents=True)
                (package / "app/README.md").touch()
                launcher = package / APP_NAME
                launcher.touch()
                with (
                    patch.object(sys, "frozen", True, create=True),
                    patch.object(sys, "executable", str(launcher)),
                ):
                    self.check_scan(package)
