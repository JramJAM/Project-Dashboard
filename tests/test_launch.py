import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from dashboard import launch

# Just enough header data for recognition. These cannot actually run.
PE = b"MZ" + bytes(58) + (64).to_bytes(4, "little") + b"PE\0\0" + bytes(18) + b"\x02\0"
ELF = b"\x7fELF\x02\x01" + bytes(10) + b"\x03\0\x3e\0"


class LauncherTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "Sample"
        self.builds = self.root / "dist" / launch._PLATFORM
        self.builds.mkdir(parents=True)

    def program(self, name, folder=None):
        path = (folder or self.root) / (name + (".exe" if launch._WINDOWS else ""))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(PE if launch._WINDOWS else ELF)
        path.chmod(0o755)
        return path

    def test_detection_is_shallow_and_platform_specific(self):
        root = self.program("Sample")
        portable = self.program("Sample Editor", self.builds / "Sample Editor")
        direct = self.program("Viewer", self.builds)
        for name in ("Sample-Setup", "unins000", "python", "Build", "Foo Installer"):
            self.program(name)
        self.program("Other", self.root / "dist" / "other")
        self.program("Worker", portable.parent / "app")
        self.program("app", self.builds / "app")
        self.program("Nested", self.root / "third_party")
        self.program("Wrong").write_bytes(b"echo ignore")
        with patch.object(launch.subprocess, "Popen") as start:
            self.assertEqual(launch.detect_launchers(self.root), (portable, direct, root))
            start.assert_not_called()

    def test_single_program_in_version_folder(self):
        target = self.program("Viewer", self.builds / "portable")
        self.assertEqual(launch.detect_launchers(self.root), (target,))
        self.program("Other", target.parent)
        self.assertEqual(launch.detect_launchers(self.root), ())

    def test_manual_choice_and_invalid_paths(self):
        target = self.program("Choice", self.root / "custom")
        self.assertEqual(launch.validate_launcher(self.root, target), target)
        script = self.root / "launch.cmd"
        script.write_bytes(PE)
        for bad in (
            self.root,
            self.root / "custom",
            target.relative_to(self.root),
            self.program("Outside", self.root.parent),
            self.root / "gone",
            self.root / "custom" / ".." / "custom" / target.name,
            script,
        ):
            with self.subTest(path=bad), self.assertRaises(ValueError):
                launch.validate_launcher(self.root, bad)

    def test_manual_files_and_associations(self):
        for name in ("a file", "notes & plans.txt", "custom.filetype"):
            file = self.root / name
            file.write_text("Sample")
            self.assertEqual(launch.validate_launcher(self.root, file, manual=True), file)
            self.assertNotIn(file, launch.detect_launchers(self.root))
            with patch.object(launch.subprocess, "Popen") as start:
                if os.name == "nt":
                    with patch.object(os, "startfile") as opened:
                        launch.run_launcher(self.root, file, manual=True)
                        opened.assert_called_once_with(str(file), "open", cwd=str(self.root))
                else:
                    with patch("PySide6.QtGui.QDesktopServices.openUrl", return_value=True) as opened:
                        launch.run_launcher(self.root, file, manual=True)
                        self.assertEqual(opened.call_args.args[0].toLocalFile(), str(file))
                start.assert_not_called()
            file.unlink()
            with self.assertRaises(ValueError):
                launch.run_launcher(self.root, file, manual=True)
        outside = self.root.parent / "outside.txt"
        outside.write_text("Sample")
        for bad in (outside, self.root, self.builds):
            with self.assertRaises(ValueError):
                launch.validate_launcher(self.root, bad, manual=True)

    def test_manual_scripts_run_in_their_own_folder(self):
        for suffix in (".bat", ".CMD") if os.name == "nt" else (".sh", ""):
            folder = self.root / ("Example & scripts " + (suffix[1:] or "plain"))
            folder.mkdir()
            script = folder / ("Check & spaces ! %TEMP%" + suffix)
            script.write_text(
                "@echo off\necho done>result.txt\n"
                if os.name == "nt"
                else "#!/bin/sh\necho done >result.txt\n"
            )
            script.chmod(0o755)
            marker = folder / "result.txt"
            self.assertNotIn(script, launch.detect_launchers(self.root))
            self.assertFalse(marker.exists())
            child = launch.run_launcher(self.root, script, manual=True)
            self.assertEqual(child.wait(timeout=10), 0)
            self.assertEqual(marker.read_text().strip(), "done")

    def test_linked_build_directory(self):
        outside = self.program("Editor", self.root.parent / "outside")
        link = self.builds / "Editor"
        if os.name == "nt":
            import _winapi

            try:
                _winapi.CreateJunction(str(outside.parent), str(link))
            except PermissionError:
                # Restricted Windows test environments cannot create junctions.
                self.program("Editor", link)
                real_stat = Path.lstat

                def with_reparse_point(path):
                    if path == link:
                        return SimpleNamespace(
                            st_mode=stat.S_IFDIR, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT
                        )
                    return real_stat(path)

                mock_stat = patch.object(Path, "lstat", with_reparse_point)
                mock_stat.start()
                self.addCleanup(mock_stat.stop)
        else:
            link.symlink_to(outside.parent, target_is_directory=True)
        self.assertEqual(launch.detect_launchers(self.root), ())
        with self.assertRaises(ValueError):
            launch.validate_launcher(self.root, link / outside.name)
        with self.assertRaises(ValueError):
            launch.validate_launcher(self.root, link / outside.name, manual=True)

    def test_elf_files_require_executable_permission(self):
        path = self.root / "Editor"
        path.write_bytes(ELF)
        with patch.object(launch, "_WINDOWS", False), patch.object(os, "access") as access:
            access.return_value = False
            self.assertFalse(launch._native_binary(path))
            access.return_value = True
            self.assertTrue(launch._native_binary(path))
            path.write_bytes(b"#!/bin/sh\n")
            self.assertFalse(launch._native_binary(path))

    def test_detect_pe_but_exclude_dll(self):
        path = self.root / "Editor.EXE"
        with patch.object(launch, "_WINDOWS", True):
            path.write_bytes(PE)
            self.assertTrue(launch._native_binary(path))
            path.write_bytes(PE[:-1] + b"\x20")
            self.assertFalse(launch._native_binary(path))

    @patch.object(launch.subprocess, "Popen")
    def test_recheck_before_start_and_pass_no_arguments(self, start):
        target = self.program("Space & punctuation", self.root / "custom")
        launch.run_launcher(self.root, target)
        args, kwargs = start.call_args
        self.assertEqual(args, ([str(target)],))
        self.assertEqual(kwargs["executable"], str(target))
        self.assertEqual(kwargs["cwd"], target.parent)
        self.assertFalse(kwargs["shell"])
        target.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            launch.run_launcher(self.root, target)
        start.assert_called_once()

    def test_packaged_environment(self):
        bundle = self.root / "bundle"
        env = {
            "LD_LIBRARY_PATH": str(bundle),
            "LD_LIBRARY_PATH_ORIG": "system",
            "PATH": os.pathsep.join([str(bundle / "bin"), "other"]),
            "QT_PLUGIN_PATH": str(bundle / "plugins"),
        }
        with (
            patch.object(sys, "frozen", True, create=True),
            patch.object(sys, "_MEIPASS", str(bundle), create=True),
            patch.object(launch, "_WINDOWS", False),
            patch.dict(os.environ, env),
        ):
            child = launch._child_environment()
            self.assertEqual(child["PYINSTALLER_RESET_ENVIRONMENT"], "1")
            self.assertEqual(child["LD_LIBRARY_PATH"], "system")
            self.assertEqual(child["PATH"], "other")
            self.assertNotIn("QT_PLUGIN_PATH", child)
            self.assertEqual(os.environ["QT_PLUGIN_PATH"], env["QT_PLUGIN_PATH"])
