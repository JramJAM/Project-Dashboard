import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from dashboard.theme_library import ROLES, ThemeLibrary


def theme(key="lake"):
    return {
        "schemaVersion": 2,
        "id": key,
        "name": "Midnight Lake",
        "appearance": "dark",
        "swatches": {f"s{i}": f"#{i}fc0ff" for i in range(1, 6)},
        "roles": {role: f"s{i % 5 + 1}" for i, role in enumerate(ROLES)},
    }


def collection(*items):
    return {"schemaVersion": 2, "themes": items}


class ThemeLibraryTests(unittest.TestCase):
    def setUp(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.file = directory / "export.JSON"
        self.profile = directory / "profile"
        self.saved = self.profile / "appearance.json"
        self.library = ThemeLibrary(self.profile)

    def export(self, item):
        self.file.write_text(json.dumps(item), encoding="utf-8-sig")
        return self.file

    def test_default_and_manual_modes(self):
        self.assertFalse(self.profile.exists())
        self.assertEqual(self.library.themes, ())
        self.assertEqual(self.library.selected, "system")
        for key in ("dark", "light", "system"):
            self.library.select(key)
            restored = ThemeLibrary(self.profile)
            self.assertEqual(restored.selected, key)
            self.assertIsNone(restored.current)
            self.assertFalse(restored.warning)
            with self.assertRaises(ValueError):
                restored.remove(key)
        with self.assertRaises(ValueError):
            self.library.select("missing")

    def test_normalized_private_copy_and_removal(self):
        item = theme()
        item["extra"] = "private details"
        item["roles"]["unsupported"] = "private details"
        item["swatches"]["s6"] = "private details"
        source = self.export(item)
        before = source.read_bytes()
        self.assertEqual(self.library.import_file(source), (1, 0))
        self.assertEqual(self.library.selected, "system")
        self.library.select("lake")
        saved = self.saved.read_text("utf-8")
        self.assertNotIn("private", saved)
        self.assertNotIn(source.name, saved)
        restored = ThemeLibrary(self.profile)
        active = restored.current
        self.assertEqual(active.name, item["name"])
        self.assertTrue(active.dark)
        self.assertEqual(len(active.swatches), 5)
        self.assertEqual(active["appBackground"], "#1FC0FF")
        self.assertEqual(active["elevatedSurface"], "#5FC0FF")
        restored.select("light")
        self.assertEqual(ThemeLibrary(self.profile).themes, (active,))
        restored.select("lake")
        restored.remove("lake")
        self.assertEqual(ThemeLibrary(self.profile).selected, "system")
        self.assertEqual(ThemeLibrary(self.profile).themes, ())
        self.assertEqual(source.read_bytes(), before)

    def test_collection_order_and_duplicates(self):
        self.library.import_file(self.export(theme()))
        self.library.select("lake")
        other = dict(theme("new"), appearance="light")
        source = self.export(collection(theme("LAKE"), other, theme("last")))
        self.assertEqual(self.library.import_file(source), (2, 1))
        self.assertEqual(self.library.import_file(source), (0, 3))
        self.assertEqual([t.id for t in self.library.themes], ["lake", "new", "last"])
        self.assertFalse(self.library.themes[1].dark)
        self.library.remove("new")
        self.assertEqual(self.library.selected, "lake")

    def test_invalid_themes_rejected_without_partial_import(self):
        for item in (
            {},
            [],
            None,
            collection(),
            collection(theme(), theme("Lake")),
            collection(theme(), dict(theme("bad"), roles={})),
            theme("SyStem"),
            theme("DARK"),
            theme("light"),
            theme(""),
            theme("id "),
            dict(theme(), schemaVersion=2.0),
            dict(theme(), appearance="auto"),
            dict(theme(), name="a" * 161),
            dict(theme(), name="\u202eabc"),
            dict(theme(), name="\ud800"),
            dict(theme(), swatches=None),
            dict(theme(), swatches=dict(theme()["swatches"], s1="#abc")),
            dict(theme(), roles=dict(theme()["roles"], surface="s6")),
        ):
            with self.subTest(item=item), self.assertRaises(ValueError):
                self.library.import_file(self.export(item))
        duplicate = b'{"id":"ignored",' + json.dumps(theme()).encode()[1:]
        for bad in (duplicate, b"\xff", b"[" * 5000):
            self.file.write_bytes(bad)
            with self.assertRaises(ValueError):
                self.library.import_file(self.file)
        self.assertFalse(self.saved.exists())
        self.assertEqual(self.library.themes, ())

    def test_file_and_count_limits(self):
        for path in (self.file, self.file.with_suffix(".txt")):
            with self.assertRaises(ValueError) as error:
                self.library.import_file(path)
            self.assertNotIn(str(path), str(error.exception))
        self.file.write_bytes(b" " * (2 * 1024 * 1024 + 1))
        with self.assertRaisesRegex(ValueError, "2 MiB"):
            self.library.import_file(self.file)
        self.library.import_file(self.export(collection(*(theme(str(i)) for i in range(256)))))
        with self.assertRaisesRegex(ValueError, "256"):
            self.library.import_file(self.export(theme()))
        self.assertEqual(len(ThemeLibrary(self.profile).themes), 256)

    def test_existing_changes_are_protected(self):
        stale = ThemeLibrary(self.profile)
        self.library.select("dark")
        with self.assertRaisesRegex(ValueError, "changed"):
            stale.select("light")
        self.assertEqual(stale.selected, "system")
        self.assertEqual(ThemeLibrary(self.profile).selected, "dark")
        self.saved.write_text("{", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "changed"):
            self.library.select("light")
        broken = ThemeLibrary(self.profile)
        self.assertTrue(broken.warning)
        self.assertEqual(broken.selected, "system")
        with self.assertRaises(ValueError):
            broken.select("light")
        self.assertEqual(self.saved.read_bytes(), b"{")

    def test_failed_replace_leaves_old_state_and_no_temp_files(self):
        self.library.select("dark")
        before = set(self.profile.iterdir())
        with (
            patch("dashboard.theme_library.os.replace", side_effect=PermissionError),
            self.assertRaises(ValueError),
        ):
            self.library.select("light")
        self.assertEqual(set(self.profile.iterdir()), before)
        self.assertEqual(self.library.selected, "dark")
        self.assertEqual(ThemeLibrary(self.profile).selected, "dark")
