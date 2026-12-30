import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from dashboard.theme_library import ROLES, ThemeLibrary, default_filename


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
        self.profile.mkdir()
        self.saved = self.profile / "User Themes.json"
        self.bundle = directory / "JAM Themes.json"
        self.enterContext(patch("dashboard.theme_library.BUNDLED", self.bundle))
        self.bundled = [
            dict(theme("berry-light"), name="Strawberry", appearance="light", pairedThemeId="berry-dark"),
            dict(theme("berry-dark"), name="Strawberry", pairedThemeId="berry-light"),
        ]
        self.bundle.write_text(json.dumps(collection(*self.bundled)))
        self.preference = self.profile / "appearance.dat"
        self.library = ThemeLibrary(self.profile)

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

    def test_fresh_start_ignores_old_libraries_and_keeps_standard_modes(self):
        before = self.bundle.read_bytes()
        old = json.dumps(dict(collection(theme()), selected="dark")).encode()
        files = [
            self.profile / name for name in ("appearance.json", "color-themes.json", "settings.json")
        ]
        for path in files:
            path.write_bytes(old)
        self.library.reload()
        self.assertEqual(self.library.selected, "system")
        self.assertEqual([t.id for t in self.library.themes], [t["id"] for t in self.bundled])
        for dark in (True, False):
            (card,) = self.library.cards(dark, {})
            self.assertEqual(card.dark, dark)
            self.assertIs(self.library.partner(self.library.partner(card)), card)
        self.assertEqual(self.library.import_file(self.bundle), (0, len(self.bundled)))
        self.assertEqual(before, self.bundle.read_bytes())
        self.bundle.unlink()
        self.library.reload()
        self.assertFalse(self.library.themes)
        for key in ("dark", "light", "system"):
            self.library.select(key)
            restored = ThemeLibrary(self.profile)
            self.assertEqual(restored.selected, key)
            self.assertIsNone(restored.current)
        self.assertFalse(self.saved.exists())
        self.assertFalse(self.bundle.exists())
        for path in files:
            self.assertEqual(path.read_bytes(), old)

    def test_edit_replace_restore_and_clear_independent_files(self):
        original = [dict(theme(f"d{i}"), name=f"Default {i}") for i in range(10)]
        jam = json.dumps(dict(collection(*original), note={"Source": "retained"})).encode()
        self.bundle.write_bytes(jam)
        self.library.reload()
        self.assertEqual(
            self.library.import_file(self.export(collection(*(theme(f"p{i}") for i in range(3))))), (3, 0)
        )
        self.library.select("theme:p2")
        personal = self.saved.read_bytes()
        self.assertEqual(self.bundle.read_bytes(), jam)
        self.assertEqual(len(self.library.cards(True, {})), 13)
        for key in ["d2", "d8"]:
            self.library.remove(key)
        reduced = self.read_collection(self.bundle)
        self.assertEqual(reduced["note"], {"Source": "retained"})
        self.assertEqual(len(reduced["themes"]), 8)
        self.assertEqual(len(self.library.themes), 11)
        self.assertEqual(self.saved.read_bytes(), personal)
        new = [dict(theme(f"new{i}"), name=f"New {i}") for i in range(4)]
        self.bundle.write_text(json.dumps(collection(*new)))
        self.library.reload()
        self.assertEqual(
            [t.id for t in self.library.themes], ["new0", "new1", "new2", "new3", "p0", "p1", "p2"]
        )
        self.assertEqual(self.library.current.id, "p2")
        self.bundle.write_bytes(jam)
        self.library.reload()
        self.assertEqual(len(self.library.themes), 13)
        self.assertEqual(self.saved.read_bytes(), personal)
        for t in self.library.themes:
            self.library.remove(t.id)
        self.assertEqual(self.read_collection(self.bundle)["themes"], [])
        self.assertEqual(self.read_collection(self.saved)["themes"], [])
        self.assertFalse(ThemeLibrary(self.profile).themes)
        self.assertEqual(self.library.selected, "system")

    def test_personal_survives_missing_invalid_empty_or_replaced_defaults(self):
        self.library.import_file(self.export(theme("mine")))
        self.library.select("theme:mine")
        saved = self.saved.read_bytes()
        self.bundle.unlink()
        for data in (None, b"{", b'{"themes":[]}', json.dumps(collection(theme("new"))).encode()):
            if data is not None:
                self.bundle.write_bytes(data)
            self.library.reload()
            self.assertEqual(self.library.current.id, "mine")
            self.assertEqual(ThemeLibrary(self.profile).current.id, "mine")
            self.assertEqual(self.saved.read_bytes(), saved)
            self.assertEqual(bool(self.library.warning), data == b"{")
            self.library.import_file(self.export(theme("extra")))
            self.library.remove("extra")
            if data is None:
                self.assertFalse(self.bundle.exists())
            else:
                self.assertEqual(self.bundle.read_bytes(), data)

    def test_personal_override_same_name_and_stale_ownership(self):
        original = self.bundle.read_bytes()
        stale = ThemeLibrary(self.profile)
        self.library.select("theme:berry-dark")
        personal = dict(self.bundled[1], id="BERRY-DARK", description="Personal")
        self.assertEqual(
            self.library.import_file(
                self.export(collection(personal, dict(theme("second"), name="Strawberry")))
            ),
            (2, 0),
        )
        self.assertEqual(self.library.current.description, "Personal")
        self.assertEqual(len(self.library.cards(True, {})), 2)
        self.assertEqual(ThemeLibrary(self.profile).current.id, "BERRY-DARK")
        with self.assertRaisesRegex(ValueError, "changed"):
            stale.remove("berry-dark")
        self.library.remove("berry-dark")
        self.assertEqual(self.bundle.read_bytes(), original)
        self.assertEqual(self.library.selected, "system")
        self.assertEqual(self.library.themes[1].description, "")

    def test_cross_source_exports_and_metadata(self):
        self.bundle.write_text(
            json.dumps({"themes": [self.bundled[0]], "fromJam": 1, "label": "default"})
        )
        self.saved.write_text(
            json.dumps({"themes": [self.bundled[1]], "fromUser": 2, "label": "personal"})
        )
        self.library.reload()
        light, dark = self.library.themes
        self.assertIs(self.library.partner(dark), light)
        for name, entries in (
            ("single", [light]),
            ("pair", [dark, light]),
            ("whole", self.library.themes),
        ):
            target = self.directory / (name + ".json")
            self.library.export_file(target, entries)
            result = self.read_collection(target)
            self.assertEqual(result["fromJam"], 1)
            if name == "single":
                self.assertNotIn("fromUser", result)
                self.assertEqual(result["label"], "default")
            else:
                self.assertEqual(result["fromUser"], 2)
                self.assertEqual(result["label"], "personal")
                self.assertEqual([t["id"] for t in result["themes"]], [light.id, dark.id])
        self.library.export_separate(self.directory, dark)
        for mode, label in (("Light", "default"), ("Dark", "personal")):
            result = self.read_collection(self.directory / f"Strawberry {mode}.json")
            self.assertEqual(result["label"], label)
            self.assertEqual(len(result["themes"]), 1)

    def test_invalid_personal_file_does_not_disable_defaults(self):
        self.saved.write_bytes(b"broken")
        self.library.reload()
        self.assertIn("User Themes.json", self.library.warning)
        self.library.select("theme:berry-dark")
        self.library.remove("berry-light")
        self.assertEqual(self.library.current.id, "berry-dark")
        with self.assertRaises(ValueError):
            self.library.import_file(self.export(theme()))
        self.assertEqual(self.saved.read_bytes(), b"broken")
        self.saved.write_text(json.dumps(collection(theme())))
        with self.assertRaisesRegex(ValueError, "changed"):
            self.library.remove("berry-dark")

    def test_stale_writes_and_shared_installation(self):
        other = ThemeLibrary(self.directory / "other")
        self.library.remove("berry-light")
        with self.assertRaisesRegex(ValueError, "changed"):
            other.remove("berry-dark")
        stale = ThemeLibrary(self.profile)
        self.library.import_file(self.export(theme()))
        with self.assertRaisesRegex(ValueError, "changed"):
            stale.import_file(self.export(theme("another")))
        self.assertEqual(len(self.read_collection(self.saved)["themes"]), 1)
        other.import_file(self.export(theme("other")))
        self.assertEqual(ThemeLibrary(self.profile).themes[-1].id, "lake")

    def test_legacy_migration_metadata_and_round_trip(self):
        root = {"themes": []}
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
        self.assertEqual(other.import_file(whole), (0, len(self.library.themes)))

    def test_export_never_overwrites_or_uses_unsafe_names(self):
        first = self.library.themes[0]
        existing = self.directory / "Strawberry Dark.json"
        existing.write_bytes(b"existing")
        with self.assertRaisesRegex(ValueError, "exists"):
            self.library.export_separate(self.directory, first)
        self.assertFalse((self.directory / "Strawberry Light.json").exists())
        for path in [existing, self.bundle, self.saved]:
            with self.assertRaises(ValueError):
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
        original = self.bundle.read_bytes()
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
        self.assertFalse(self.saved.exists())
        self.assertEqual(self.bundle.read_bytes(), original)
        self.assertEqual(len(self.library.themes), len(self.bundled))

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
        self.assertEqual(len(ThemeLibrary(self.profile).themes), len(self.bundled) + 257)

    def test_external_changes_are_protected(self):
        stale = ThemeLibrary(self.profile)
        self.library.select("dark")
        with self.assertRaisesRegex(ValueError, "changed"):
            stale.select("light")
        self.assertEqual(stale.selected, "system")
        self.assertEqual(ThemeLibrary(self.profile).selected, "dark")
        self.saved.write_text("{", encoding="utf-8")
        self.library.select("light")
        self.assertEqual(self.library.selected, "light")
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
        original = self.bundle.read_bytes()
        for file in (self.bundle, self.preference):
            mode = file.stat().st_mode
            try:
                file.chmod(0o444)
                with self.assertRaisesRegex(ValueError, "read-only"):
                    self.library.remove(first.id)
            finally:
                file.chmod(mode)
            self.assertEqual(self.bundle.read_bytes(), original)
            self.assertIs(self.library.current, first)

    def test_personal_read_only_and_first_failed_import(self):
        source = self.export(theme())
        with patch("dashboard.theme_library._create", side_effect=PermissionError):
            with self.assertRaises(ValueError):
                self.library.import_file(source)
        self.assertFalse(self.saved.exists())
        self.assertEqual(self.library.import_file(source), (1, 0))
        before = self.saved.read_bytes()
        mode = self.saved.stat().st_mode
        try:
            self.saved.chmod(0o444)
            with self.assertRaisesRegex(ValueError, "read-only"):
                self.library.remove("lake")
            with self.assertRaisesRegex(ValueError, "read-only"):
                self.library.import_file(self.export(theme("other")))
            self.library.remove("berry-dark")
            self.assertEqual(self.saved.read_bytes(), before)
        finally:
            self.saved.chmod(mode)

    def test_simultaneous_writers_do_not_publish_partial_changes(self):
        from dashboard.theme_library import _default_lock, _writer_lock

        before = self.bundle.read_bytes()
        with _default_lock(self.bundle):
            with self.assertRaisesRegex(ValueError, "busy"):
                self.library.remove("berry-light")
        with _writer_lock(self.profile):
            with self.assertRaises(ValueError):
                self.library.import_file(self.export(theme()))
        self.assertFalse(self.saved.exists())
        self.assertEqual(self.bundle.read_bytes(), before)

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
        self.assertEqual(len(restored.themes), len(self.bundled))
