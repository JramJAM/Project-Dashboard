import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from dashboard.theme_library import BUNDLED, ROLES, ThemeLibrary, default_filename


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
        self.directory = directory
        self.saved = self.profile / "color-themes.json"
        self.preference = self.profile / "appearance.dat"
        self.library = ThemeLibrary(self.profile)
        self.bundled = json.loads(BUNDLED.read_bytes())["themes"]

    def export(self, item):
        self.file.write_text(json.dumps(item), encoding="utf-8-sig")
        return self.file

    def read_collection(self, path):
        data = path.read_bytes()
        root = json.loads(data)
        self.assertEqual(root["Source"], "https://github.com/JramJAM")
        self.assertEqual(data.count(b'"Source": "https://github.com/JramJAM"'), 1)
        self.assertNotIn("selected", root)
        self.assertNotIn("schemaVersion", root)
        self.assertNotIn("collectionVersion", root)
        return root

    def test_bundled_defaults_and_manual_modes(self):
        self.assertEqual(
            hashlib.sha256(BUNDLED.read_bytes()).hexdigest(),
            "df238752347d2ee49eba945cb3367971075f4983d7bc2478371c96f78cb1cc0f",
        )
        before = self.saved.read_bytes()
        self.assertEqual(self.read_collection(self.saved)["themes"], self.bundled)
        self.assertEqual(len(self.library.themes), 26)
        self.assertEqual(self.library.selected, "system")
        for dark in (True, False):
            cards = self.library.cards(dark, {})
            self.assertEqual(len(cards), 13)
            self.assertEqual([t.name for t in cards], sorted({t["name"] for t in self.bundled}))
            for t in cards:
                self.assertEqual(t.dark, dark)
                other = self.library.partner(t)
                self.assertEqual(other.name, t.name)
                self.assertIs(self.library.partner(other), t)
        for key in ("dark", "light", "system"):
            self.library.select(key)
            restored = ThemeLibrary(self.profile)
            self.assertEqual(restored.selected, key)
            self.assertIsNone(restored.current)
            self.assertFalse(restored.warning)
        self.assertEqual(before, self.saved.read_bytes())
        with self.assertRaises(ValueError):
            self.library.select("missing")

    def test_one_time_replacement_and_user_changes_on_second_launch(self):
        for old_choice in ("lake", "dark", "light", self.bundled[0]["id"]):
            with self.subTest(old_choice=old_choice):
                folder = self.directory / old_choice
                folder.mkdir()
                legacy = folder / "appearance.json"
                unrelated = folder / "settings.json"
                unrelated.write_bytes(b'{"roots": []}')
                original = json.dumps(
                    dict(collection(theme(), theme(self.bundled[0]["id"])), selected=old_choice)
                ).encode()
                legacy.write_bytes(original)
                library = ThemeLibrary(folder)
                self.assertFalse(library.warning)
                self.assertEqual(
                    library.selected, old_choice if old_choice in ("dark", "light") else "system"
                )
                self.assertEqual(library.themes, self.library.themes)
                self.assertEqual(
                    self.read_collection(folder / "color-themes.json")["themes"], self.bundled
                )
                library.remove(self.bundled[0]["id"])
                library.import_file(self.export(theme("custom")))
                library.select("theme:custom")
                restored = ThemeLibrary(folder)
                self.assertEqual(restored.current.id, "custom")
                self.assertEqual(restored.themes, library.themes)
                self.assertIsNone(restored.partner(restored.themes[0]))
                self.assertEqual(legacy.read_bytes(), original)
                self.assertEqual(unrelated.read_bytes(), b'{"roots": []}')

    def test_preexisting_unversioned_library_is_backed_up_before_replacement(self):
        original = json.dumps(dict(collection(theme()), author="legacy")).encode()
        self.saved.write_bytes(original)
        library = ThemeLibrary(self.profile)
        backup = self.saved.with_suffix(".pre-jam.json")
        self.assertEqual(backup.read_bytes(), original)
        self.assertEqual(library.themes, self.library.themes)
        library.remove(library.themes[0].id)
        self.assertEqual(len(ThemeLibrary(self.profile).themes), 25)
        self.assertEqual(backup.read_bytes(), original)

    def test_cleared_library_stays_empty_until_reimport(self):
        for entry in self.library.themes:
            self.library.remove(entry.id)
        library = ThemeLibrary(self.profile)
        self.assertFalse(library.warning)
        self.assertEqual(library.themes, ())
        self.assertEqual(library.import_file(BUNDLED), (26, 0))
        self.assertEqual(library.import_file(BUNDLED), (0, 26))

    def test_future_bundle_appends_only_new_ids(self):
        first, second = self.library.themes[:2]
        self.library.remove(first.id)
        self.library.select("theme:" + second.id)
        defaults = self.bundled + [theme("fresh")]
        defaults[1]["name"] = "Replacement"
        with patch("dashboard.theme_library.BUNDLED", self.export(collection(*defaults))):
            for _ in range(2):
                library = ThemeLibrary(self.profile)
                self.assertFalse(library.warning)
                self.assertEqual(library.current, second)
                self.assertEqual(library.themes[0], second)
                self.assertEqual(len(library.themes), 26)
                self.assertEqual(library.themes[-1].id, "fresh")

    def test_legacy_migration_metadata_and_round_trip(self):
        root = json.loads(self.saved.read_bytes())
        root["author"] = {"note": "original", "Source": 7, "schemaVersion": 44}
        self.saved.write_text(json.dumps(root), encoding="utf-8")
        library = ThemeLibrary(self.profile)
        item = dict(
            theme("System"),
            description="  first\n second ",
            sourceOrder=3,
            treatments={"hover": "ink", "focus": "solid", "extra": 9, "scrimOpacity": 0.37},
            extra={"Source": "nested", "collectionVersion": "keep", "schemaVersion": 7},
        )
        item["roles"]["unsupported"] = 11
        item["swatches"]["s6"] = "other"
        source = self.export(
            dict(collection(item), Source="other editor", collectionVersion="older", author="source")
        )
        before = source.read_bytes()
        self.assertEqual(library.import_file(source), (1, 0))
        library.select("theme:system")
        restored = ThemeLibrary(self.profile)
        self.assertEqual(restored.selected, "theme:System")
        active = restored.current
        self.assertEqual(active.description, item["description"])
        self.assertEqual(active.opacity, 0.37)
        for role in ROLES:
            self.assertEqual(active[role], item["swatches"][item["roles"][role]].upper())
        self.assertEqual(source.read_bytes(), before)
        self.assertEqual(self.read_collection(self.saved)["author"], root["author"])
        single = self.directory / "theme.json"
        restored.export_file(single, [active])
        output = self.read_collection(single)
        self.assertEqual(set(output), {"Source", "themes", "author"})
        self.assertEqual(output["author"], root["author"])
        del item["sourceOrder"], item["schemaVersion"]
        item.update(scrimOpacity=0.37, treatments={"extra": 9})
        self.assertEqual(output["themes"], [item])
        restored.remove("system")
        self.assertEqual(ThemeLibrary(self.profile).selected, "system")
        self.assertEqual(restored.import_file(single), (1, 0))
        self.assertEqual(ThemeLibrary(self.profile).themes[-1], active)

    def test_selection_duplicates_and_opaque_ids(self):
        opaque = "theme:Café / #1" + "é" * 12000
        self.library.import_file(self.export(theme("lake")))
        self.library.select("theme:lake")
        other = dict(theme("dark"), appearance="light")
        source = self.export(collection(dict(theme("LAKE"), name="Do not replace"), other, theme(opaque)))
        self.assertEqual(self.library.import_file(source), (2, 1))
        self.assertEqual(self.library.import_file(source), (0, 3))
        self.assertEqual(self.library.current.name, "Midnight Lake")
        self.assertEqual([t.id for t in self.library.themes[-3:]], ["lake", "dark", opaque])
        self.library.select("theme:" + opaque)
        self.library.remove("DARK")
        self.assertEqual(ThemeLibrary(self.profile).current.id, opaque)

    def test_ordinal_ids_distinguish_multi_letter_case_expansions(self):
        source = self.export(collection(theme("Straße"), theme("STRASSE"), theme("Café")))
        self.assertEqual(self.library.import_file(source), (3, 0))
        self.library.select("theme:strasse")
        self.assertEqual(self.library.current.id, "STRASSE")
        self.assertEqual(self.library.import_file(self.export(theme("CAFÉ"))), (0, 1))
        self.library.select("theme:straße")
        self.assertEqual(ThemeLibrary(self.profile).current.id, "Straße")

    def test_stable_cards_pairs_and_preview_only(self):
        dark = dict(theme("night"), name="ZZZZ", pairedThemeId="DAY")
        light = dict(theme("day"), name="AAA", appearance="light", pairedThemeId="Night")
        same = [dict(theme("a"), pairedThemeId="b"), dict(theme("b"), pairedThemeId="a")]
        one_way = dict(theme("one"), appearance="light", pairedThemeId="a")
        self.library.import_file(self.export(collection(dark, *same, one_way, light)))
        night, a, b, one, day = self.library.themes[-5:]
        self.library.select("theme:night")
        self.assertIs(self.library.partner(day), night)
        for item in [a, b, one]:
            self.assertIsNone(self.library.partner(item))
        self.assertIs(self.library.cards(True, {})[-1], night)
        self.assertIs(self.library.cards(False, {})[0], day)
        cards = self.library.cards(True, {"night": "day", "day": "day"})
        self.assertIs(cards[0], day)
        self.assertEqual([t for t in cards if t.name == a.name], [a, b, one])
        self.assertIs(self.library.current, night)
        self.assertEqual(ThemeLibrary(self.profile).current, night)
        self.library.remove(day.id)
        self.assertIn(night, self.library.cards(False, {}))

    def test_linked_and_separate_export_order_and_reimport(self):
        dark = dict(theme("night"), name="Nightfall", pairedThemeId="DAY")
        light = dict(theme("day"), name="Daybreak", appearance="light", pairedThemeId="Night")
        self.library.import_file(self.export(collection(dark, light)))
        pair = self.library.themes[-2:]
        joined = self.directory / "paired.json"
        self.library.export_file(joined, pair)
        self.assertEqual([t["id"] for t in self.read_collection(joined)["themes"]], ["day", "night"])
        whole = self.directory / "all.json"
        self.library.export_file(whole, self.library.themes)
        self.assertEqual(
            [t["id"] for t in self.read_collection(whole)["themes"]], [t.id for t in self.library.themes]
        )
        self.library.export_separate(self.directory, pair[0])
        other = ThemeLibrary(self.directory / "other")
        for file in ("Nightfall.json", "Daybreak.json"):
            path = self.directory / file
            self.assertEqual(len(self.read_collection(path)["themes"]), 1)
            self.assertEqual(other.import_file(path), (1, 0))
        self.assertIs(other.partner(other.themes[-1]), other.themes[-2])
        self.assertEqual(other.import_file(joined), (0, 2))
        self.assertEqual(other.import_file(whole), (0, 28))

    def test_export_never_overwrites_or_uses_unsafe_names(self):
        first = self.library.themes[0]
        existing = self.directory / "Strawberry Dark.json"
        existing.write_bytes(b"existing")
        with self.assertRaisesRegex(ValueError, "exists"):
            self.library.export_separate(self.directory, first)
        self.assertFalse((self.directory / "Strawberry Light.json").exists())
        for path in [existing, BUNDLED, self.saved]:
            with self.assertRaisesRegex(ValueError, "exists"):
                self.library.export_file(path, [first])
        self.assertEqual(existing.read_bytes(), b"existing")
        for name in ["../out", "NUL", "AUX.txt", "con", "LPT1", "COM¹", "X" * 251]:
            self.assertEqual(default_filename(name), "theme.json")
        self.assertEqual(default_filename("Sky"), "Sky.json")

    def test_optional_fields_precise_opacity_and_legacy_precedence(self):
        source = self.export(
            collection(
                dict(theme("a"), scrimOpacity=0, description="", treatments={"scrimOpacity": 0.5}),
                dict(theme("b"), scrimOpacity=0.48, treatments={"disabled": "skip"}),
                dict(theme("c"), scrimOpacity=0.37),
            )
        )
        precise = b"0.37000000000000000000000000000001"
        source.write_bytes(source.read_bytes().replace(b"0.37", precise))
        self.library.import_file(source)
        a, b, c = self.read_collection(self.saved)["themes"][-3:]
        self.assertNotIn("description", a)
        self.assertEqual(a["scrimOpacity"], 0)
        self.assertNotIn("scrimOpacity", b)
        self.assertNotIn("treatments", b)
        self.assertEqual(c["scrimOpacity"], 0.37)
        self.assertIn(precise, self.saved.read_bytes())

    def test_invalid_files_rejected_without_partial_import(self):
        original = self.saved.read_bytes()
        for item in (
            {},
            [],
            None,
            collection(),
            collection(theme(), theme("LAKE")),
            collection(theme(), dict(theme("bad"), roles={})),
            dict(collection(theme()), schemaVersion=None),
            dict(collection(theme()), collectionVersion=" "),
            theme(""),
            theme("id "),
            dict(theme(), schemaVersion=2.0),
            dict(theme(), schemaVersion=3),
            dict(theme(), schemaVersion="2"),
            dict(theme(), name=" "),
            dict(theme(), appearance="auto"),
            dict(theme(), description=None),
            dict(theme(), extra="\ud800"),
            dict(theme(), sourceOrder=0),
            dict(theme(), sourceOrder=True),
            dict(theme(), pairedThemeId=" day"),
            dict(theme(), pairedThemeId=None),
            dict(theme(), swatches=None),
            dict(theme(), swatches=dict(theme()["swatches"], s1="#abc")),
            dict(theme(), roles=dict(theme()["roles"], surface="s6")),
            dict(theme(), scrimOpacity=None),
            dict(theme(), scrimOpacity=-0.01),
            dict(theme(), scrimOpacity=True),
            dict(theme(), scrimOpacity="0.48"),
            dict(theme(), treatments=None),
            dict(theme(), treatments={"focus": " "}),
            dict(theme(), treatments={"scrimOpacity": 1.1}, scrimOpacity=0.5),
        ):
            with self.subTest(item=item), self.assertRaises(ValueError):
                self.library.import_file(self.export(item))
        blob = json.dumps(theme()).encode()[1:]
        for bad in (
            b'{"id":"duplicate",' + blob,
            b"\xff",
            b"[" * 5000,
            b'{"scrimOpacity":1.00000000000000001,' + blob,
            b'{"scrimOpacity":-1e-400,' + blob,
            b'{"extra":NaN,' + blob,
            b'{"nested":{"x":1,"x":2},' + blob,
        ):
            self.file.write_bytes(bad)
            with self.assertRaises(ValueError):
                self.library.import_file(self.file)
        self.assertEqual(self.saved.read_bytes(), original)
        self.assertEqual(len(self.library.themes), 26)

    def test_file_size_and_count(self):
        for path in (self.file, self.file.with_suffix(".txt")):
            with self.assertRaises(ValueError) as error:
                self.library.import_file(path)
            self.assertNotIn(str(path), str(error.exception))
        with self.file.open("wb") as stream:
            stream.truncate(16 * 1024 * 1024 + 1)
        with self.assertRaisesRegex(ValueError, "16 MiB"):
            self.library.import_file(self.file)
        self.library.import_file(self.export(collection(*(theme(str(i)) for i in range(257)))))
        self.assertEqual(len(ThemeLibrary(self.profile).themes), 283)

    def test_external_changes_are_protected(self):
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
        with self.assertRaises(ValueError):
            broken.import_file(self.export(theme()))
        self.assertEqual(self.saved.read_bytes(), b"{")

    def test_missing_selection_falls_back_until_reset(self):
        self.preference.write_bytes(b'"theme:absent"')
        library = ThemeLibrary(self.profile)
        self.assertTrue(library.warning)
        self.assertEqual(library.selected, "system")
        library.select("system")
        self.assertFalse(ThemeLibrary(self.profile).warning)

    def test_read_only_files_protected(self):
        first = self.library.themes[0]
        self.library.select("theme:" + first.id)
        original = self.saved.read_bytes()
        for file in (self.saved, self.preference):
            mode = file.stat().st_mode
            try:
                file.chmod(0o444)
                with self.assertRaisesRegex(ValueError, "read-only"):
                    self.library.remove(first.id)
            finally:
                file.chmod(mode)
            self.assertEqual(self.saved.read_bytes(), original)
            self.assertIs(self.library.current, first)

    def test_failed_replace_leaves_old_state_and_no_temp_files(self):
        self.library.select("dark")
        before = set(self.profile.iterdir())
        with patch("dashboard.theme_library.os.replace", side_effect=PermissionError):
            with self.assertRaises(ValueError):
                self.library.select("light")
            with self.assertRaises(ValueError):
                self.library.remove(self.library.themes[0].id)
        self.assertEqual(set(self.profile.iterdir()), before)
        self.assertEqual(self.library.selected, "dark")
        restored = ThemeLibrary(self.profile)
        self.assertEqual(restored.selected, "dark")
        self.assertEqual(len(restored.themes), 26)
