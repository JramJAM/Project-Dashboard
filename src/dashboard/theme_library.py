"""Dashboard's private palette library and JAM Theme Builder interchange format."""

import json
import os
import re
import stat
import tempfile
from collections.abc import Iterable
from contextlib import ExitStack, contextmanager
from copy import deepcopy
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .catalog import resource

BUNDLED = resource("assets/JAM Themes.json")
_SOURCE = "https://github.com/JramJAM"
_MAX_BYTES = 16 * 1024 * 1024
_DEFAULT_OPACITY = Decimal("0.48")
_STATES = ("hover", "pressed", "selected", "focus", "disabled")
_PRIVATE = ("jamDashboardThemes", "jamDefaultThemes", "jamThemeLinks", "jamThemeNames")
ROLES = tuple(
    (
        "appBackground navigationBackground surface alternateSurface elevatedSurface "
        "primaryText secondaryText navigationText disabledText decorativeBorder controlBorder "
        "selectedBorder focusIndicator navigationFocus primaryAction onPrimaryAction "
        "primaryHover onPrimaryHover primaryPressed onPrimaryPressed secondaryAction "
        "onSecondaryAction inputBackground inputText placeholder inputBorder selectedBackground "
        "selectedForeground linkText linkHover modalScrim graphicAccent successBackground "
        "successForeground warningBackground warningForeground errorBackground errorForeground "
        "informationBackground informationForeground"
    ).split()
)
_KEYS = ("s1", "s2", "s3", "s4", "s5")
_STANDARD = ("system", "light", "dark")


def _id_key(value: str) -> str:
    """Use one-to-one casing like Theme Builder's OrdinalIgnoreCase, e.g. ß differs from SS."""
    if value.isascii():
        return value.upper()
    result = []
    for char in value:
        upper = char.upper()
        if len(upper) > 1:
            upper = char.title()
        if len(upper) > 1 or (upper.isascii() and not char.isascii()):
            upper = char
        result.append(upper)
    return "".join(result)


def _unique_keys(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate JSON property.")
    return obj


def _invalid_number(value):
    raise ValueError("Invalid JSON number.")


def _check_json(value, depth=0):
    # Check strings in unknown metadata too. json.loads accepts orphan surrogates.
    if isinstance(value, str):
        value.encode("utf-8")
    elif isinstance(value, (dict, list)):
        if depth >= 64:
            raise ValueError("JSON is nested too deeply.")
        if isinstance(value, dict):
            for key in value:
                key.encode("utf-8")
            value = value.values()
        for child in value:
            _check_json(child, depth + 1)


def _decode(data: bytes):
    try:
        value = json.loads(
            data.decode("utf-8-sig"),
            object_pairs_hook=_unique_keys,
            parse_float=Decimal,
            parse_constant=_invalid_number,
        )
        _check_json(value)
        return value
    except (RecursionError, ValueError, InvalidOperation):
        raise ValueError("Invalid JSON. Check the file format and duplicate properties.") from None


def _encode(value) -> str:
    # Retain exact decimal values, including extension data and very small opacities.
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dict):
        return "{" + ", ".join(_encode(k) + ": " + _encode(v) for k, v in value.items()) + "}"
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(_encode(item) for item in value) + "]"
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def _check_schema(obj):
    if not isinstance(obj, dict):
        raise ValueError("Expected a JSON object.")
    version = obj.pop("schemaVersion", 2)
    if type(version) is not int or version != 2:
        raise ValueError("Only schemaVersion 2 is supported when specified.")


def _text(obj, key):
    value = obj.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Missing or invalid text for {key}.")
    return value


def _normalize(item: dict) -> None:
    """Validate and migrate a detached record, retaining unrelated extension fields."""
    _check_schema(item)
    item.pop("collectionVersion", None)
    for key in ("id", "pairedThemeId"):
        if key == "id" or key in item:
            value = _text(item, key)
            if value != value.strip():
                raise ValueError(f"Remove surrounding whitespace from {key}.")
    _text(item, "name")
    if not isinstance(item.get("description", ""), str):
        raise ValueError("The description must be text.")
    if item.get("description") == "":
        del item["description"]
    if item.get("appearance") not in ("light", "dark"):
        raise ValueError("Appearance must be light or dark.")
    order = item.pop("sourceOrder", 1)
    if type(order) is not int or not 1 <= order <= 2147483647:
        raise ValueError("The source order must be a positive whole number.")
    colors, roles = item.get("swatches"), item.get("roles")
    if not isinstance(colors, dict) or not isinstance(roles, dict):
        raise ValueError("Each theme needs swatches and roles.")
    for key in _KEYS:
        if not re.fullmatch("#[0-9a-fA-F]{6}", _text(colors, key)):
            raise ValueError(f"Use a #RRGGBB color for {key}.")
    for role in ROLES:
        if roles.get(role) not in _KEYS:
            raise ValueError(f"Choose a swatch from s1 to s5 for {role}.")

    legacy = item.pop("treatments", {})
    if not isinstance(legacy, dict):
        raise ValueError("Treatments must be a JSON object.")
    for key in _STATES:
        if key in legacy:
            _text(legacy, key)
            del legacy[key]
    for obj in (legacy, item):
        opacity = obj.get("scrimOpacity", _DEFAULT_OPACITY)
        if type(opacity) not in (Decimal, int, float) or not 0 <= opacity <= 1:
            raise ValueError("Dialog background dimming must be a number between 0 and 1.")
    if "scrimOpacity" in legacy:
        item.setdefault("scrimOpacity", legacy.pop("scrimOpacity"))
    if legacy:
        item["treatments"] = legacy
    opacity = item.get("scrimOpacity")
    if opacity == _DEFAULT_OPACITY or (type(opacity) is float and opacity == 0.48):
        del item["scrimOpacity"]


@dataclass(frozen=True)
class JamTheme:
    id: str
    name: str
    dark: bool
    swatches: tuple[str, ...]
    _mappings: tuple[str, ...]
    description: str
    opacity: float
    paired_id: str | None
    _record: dict = field(repr=False, hash=False)

    def __getitem__(self, role: str) -> str:
        return self.swatches[_KEYS.index(self._mappings[ROLES.index(role)])]

    @classmethod
    def parse(cls, item: dict) -> "JamTheme":
        item = deepcopy(item)
        _normalize(item)
        return cls(
            item["id"],
            item["name"],
            item["appearance"] == "dark",
            tuple(item["swatches"][key].upper() for key in _KEYS),
            tuple(item["roles"][role] for role in ROLES),
            item.get("description", ""),
            float(item.get("scrimOpacity", _DEFAULT_OPACITY)),
            item.get("pairedThemeId"),
            item,
        )

    def display_data(self) -> dict:
        return deepcopy(self._record)


def _parse(data: bytes, *, single=False) -> tuple[tuple[JamTheme, ...], dict]:
    root = _decode(data)
    if single and isinstance(root, dict) and "themes" not in root and "swatches" in root:
        root = {"themes": [root]}
        _check_json(root)
    _check_schema(root)
    root.pop("Source", None)
    if "collectionVersion" in root:
        _text(root, "collectionVersion")
        del root["collectionVersion"]
    items = root.pop("themes", None)
    if not isinstance(items, list):
        raise ValueError("Choose a JAM theme or collection with a themes array.")
    themes = tuple(JamTheme.parse(item) for item in items)
    if len({_id_key(t.id) for t in themes}) != len(themes):
        raise ValueError("Theme IDs must be unique within the file.")
    return themes, root


def _serialize(themes, metadata) -> bytes:
    document = {"Source": _SOURCE, **metadata, "themes": [t._record for t in themes]}
    data = _encode(document).encode("utf-8")
    if len(data) > _MAX_BYTES:
        raise ValueError("The collection would exceed 16 MiB. Choose fewer themes.")
    return data


def _read(path: Path) -> bytes:
    info = path.lstat()
    if (
        not stat.S_ISREG(info.st_mode)
        or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise ValueError("Choose a regular local JSON file.")
    with path.open("rb") as stream:
        data = stream.read(_MAX_BYTES + 1)
    if len(data) > _MAX_BYTES:
        raise ValueError("Choose a JSON file no larger than 16 MiB.")
    return data


def _optional(path):
    try:
        return _read(path)
    except FileNotFoundError:
        return None


@contextmanager
def _writer_lock(directory: Path):
    # A stable sibling locks both private files, which are replaced atomically.
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock_path = directory / "appearance.lock"
    if directory.is_symlink() or directory.is_junction() or lock_path.is_symlink():
        raise ValueError("Use a local settings folder without links.")
    with lock_path.open("a+b") as lock:
        if os.name == "nt":
            import msvcrt

            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


@contextmanager
def _stage(path: Path, data: bytes):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete_on_close=False) as temp:
        temp.write(data)
        temp.flush()
        os.fsync(temp.fileno())
        temp.close()
        yield Path(temp.name)


def _create(temp: Path, path: Path):
    # Publish without replacing a target that appeared while we were writing.
    if os.name == "nt":
        os.rename(temp, path)
    else:
        os.link(temp, path)


def _check_snapshot(path, expected):
    if _optional(path) != expected:
        raise ValueError("Saved themes changed in another window. Restart before changing themes.")


def _write(path, data, expected):
    with _stage(path, data) as temp:
        _check_snapshot(path, expected)
        if expected is None:
            _create(temp, path)
        else:
            if not path.stat().st_mode & 0o222:
                raise ValueError("The saved file is read-only. Check your profile permissions.")
            os.replace(temp, path)


def _valid_name(name: str) -> bool:
    stem = name.split(".")[0].rstrip(" ").upper()
    return (
        bool(name.strip())
        and len(name.encode("utf-16-le")) <= 500
        and (os.name == "nt" or len(name.encode()) <= 250)
        and not re.search(r'[\x00-\x1f<>:"/\\|?*]', name)
        and not re.fullmatch(r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³]", stem)
    )


def default_filename(name: str) -> str:
    return (name if _valid_name(name) else "theme") + ".json"


def _export(files):
    published = 0
    try:
        with ExitStack() as stack:
            staged = []
            for path, data in files:
                if path.suffix.lower() != ".json" or not _valid_name(path.stem):
                    raise ValueError("Choose a valid JSON filename.")
                if path.exists() or path.is_symlink():
                    raise FileExistsError
                staged.append((stack.enter_context(_stage(path, data)), path))
            for temp, path in staged:
                _create(temp, path)
                published += 1
    except OSError as exc:
        message = (
            "The file already exists. Choose a different name or folder."
            if isinstance(exc, FileExistsError)
            else "Could not export. Check the folder and permissions."
        )
        if published:
            message = f"Exported {published} of {len(files)} files. " + message
        raise ValueError(message) from None


class ThemeLibrary:
    def __init__(self, directory: Path):
        self._path = directory / "color-themes.json"
        self._preference = directory / "appearance.dat"
        self._snapshot = self._choice = None
        self._metadata = {}
        self.themes: tuple[JamTheme, ...] = ()
        self.selected = "system"
        self.warning = ""
        self._blocked = False
        try:
            self._snapshot = _optional(self._path)
            self._choice = _optional(self._preference)
            if self._snapshot is not None:
                installed, metadata = _parse(self._snapshot)
                if "jamDashboardThemes" in metadata:
                    version = metadata["jamDashboardThemes"]
                    if type(version) is not int or version != 1:
                        raise ValueError("Unsupported palette library version.")
                    self.themes, self._metadata = installed, metadata
            self._defaults()
        except (OSError, ValueError):
            self._blocked = True
            self.warning = (
                "Could not load or save color themes. Check color-themes.json, the bundled "
                "JAM Themes.json and profile permissions, then restart."
            )
        self._index = {_id_key(t.id): t for t in self.themes}
        if self._choice is not None:
            try:
                self.selected = self._resolve(_decode(self._choice))
            except ValueError:
                if not self.warning:
                    self.warning = "The selected color theme is unavailable. Using System Default."

    def _defaults(self):
        bundled, metadata = _parse(_read(BUNDLED))
        if not bundled:
            raise ValueError("Missing bundled themes.")
        if not self._metadata:
            # First installation of this generation. Never import the old Dashboard
            # collection, even when an old theme used a bundled ID.
            self.themes = bundled
            self._metadata = dict(
                metadata,
                jamDashboardThemes=1,
                jamThemeLinks=True,
                jamThemeNames=True,
                jamDefaultThemes=[t.id for t in bundled],
            )
            selected = "system"
            if self._choice is None:
                try:
                    legacy = _decode(_read(self._path.with_name("appearance.json")))
                    if isinstance(legacy, dict) and legacy.get("selected") in _STANDARD:
                        selected = legacy["selected"]
                except (OSError, ValueError):
                    pass
            self._save(self.themes, selected if selected != "system" else None, initialize=True)
            return

        # An offered ID stays marked after deletion. Only future, previously
        # unseen bundled IDs can be appended to this generation.
        seen = self._metadata.get("jamDefaultThemes")
        if not isinstance(seen, list) or not all(isinstance(key, str) for key in seen):
            raise ValueError("Invalid bundled theme history.")
        known = {_id_key(key) for key in seen}
        installed = {_id_key(t.id) for t in self.themes}
        new = tuple(t for t in bundled if _id_key(t.id) not in known)
        if new:
            seen.extend(t.id for t in new)
            updated = self.themes + tuple(t for t in new if _id_key(t.id) not in installed)
            self._save(updated)

    def _find(self, key: str) -> JamTheme | None:
        return self._index.get(_id_key(key))

    def _resolve(self, key: str) -> str:
        if key in _STANDARD:
            return key
        if isinstance(key, str) and key.startswith("theme:"):
            if entry := self._find(key[6:]):
                return "theme:" + entry.id
        raise ValueError("This theme is unavailable.")

    @property
    def current(self) -> JamTheme | None:
        return self._find(self.selected[6:]) if self.selected.startswith("theme:") else None

    def partner(self, entry: JamTheme) -> JamTheme | None:
        other = self._find(entry.paired_id) if entry.paired_id else None
        if other and other.dark != entry.dark and _id_key(other.paired_id or "") == _id_key(entry.id):
            return other
        return None

    def cards(self, dark: bool, previews: dict[str, str]) -> list[JamTheme]:
        result = []
        hidden = set()
        for entry in self.themes:
            if entry.id in hidden:
                continue
            other = self.partner(entry)
            if other:
                hidden.add(other.id)
                visible = previews.get(entry.id)
                if visible == other.id or (visible != entry.id and entry.dark != dark):
                    entry = other
            result.append(entry)
        return sorted(result, key=lambda t: t.name.casefold())

    def select(self, key: str) -> None:
        self._save(selected=self._resolve(key))

    def remove(self, id: str) -> None:
        entry = self._find(id)
        if entry is None:
            raise ValueError("Choose a theme in your library.")
        remaining = tuple(t for t in self.themes if t is not entry)
        self._save(remaining, "system" if self.current is entry else None)

    def import_file(self, path: Path) -> tuple[int, int]:
        if path.suffix.lower() != ".json":
            raise ValueError("Choose a local JSON file.")
        try:
            incoming, _ = _parse(_read(path), single=True)
        except OSError:
            raise ValueError(
                "Could not read the selected theme file. Check its location and permissions."
            ) from None
        if not incoming:
            raise ValueError("This collection has no themes.")
        # Collection metadata belongs to its original file. Only records travel.
        added = tuple(t for t in incoming if self._find(t.id) is None)
        if added:
            self._save(self.themes + added)
        return len(added), len(incoming) - len(added)

    def _export_data(self, entries):
        metadata = {k: v for k, v in self._metadata.items() if k not in _PRIVATE}
        return _serialize(entries, metadata)

    def export_file(self, path: Path, entries: Iterable[JamTheme]) -> None:
        whole = entries is self.themes
        items = tuple(entries)
        installed = {t.id: t for t in self.themes}
        if (
            not items
            or len({t.id for t in items}) != len(items)
            or any(installed.get(t.id) is not t for t in items)
        ):
            raise ValueError("Select the themes again before exporting.")
        if not whole and len(items) == 2 and self.partner(items[0]) is items[1]:
            items = sorted(items, key=lambda t: t.dark)
        _export([(path, self._export_data(items))])

    def export_separate(self, folder: Path, entry: JamTheme) -> None:
        other = self.partner(entry)
        if other is None or self._find(entry.id) is not entry:
            raise ValueError("Choose a linked light and dark theme to export separately.")
        same = entry.name.casefold() == other.name.casefold()
        files = []
        for item in sorted((entry, other), key=lambda t: t.dark):
            name = item.name
            if same:
                name += " Dark" if item.dark else " Light"
            if not _valid_name(name):
                raise ValueError("A theme name cannot be used as a filename. Export it individually.")
            files.append((folder / (name + ".json"), self._export_data([item])))
        _export(files)

    def _save(
        self, themes: tuple[JamTheme, ...] | None = None, selected: str | None = None, *, initialize=False
    ) -> None:
        if self._blocked:
            raise ValueError(self.warning)
        try:
            with _writer_lock(self._path.parent):
                _check_snapshot(self._path, self._snapshot)
                _check_snapshot(self._preference, self._choice)
                if initialize and self._snapshot is not None:
                    # Protect an unversioned file at the new location as well.
                    backup = self._path.with_suffix(".pre-jam.json")
                    if _optional(backup) != self._snapshot:
                        _write(backup, self._snapshot, None)
                if (
                    selected is not None
                    and self._choice is not None
                    and not self._preference.stat().st_mode & 0o222
                ):
                    raise ValueError("The appearance preference is read-only.")
                if themes is not None:
                    data = _serialize(themes, self._metadata)
                    _write(self._path, data, self._snapshot)
                    self._snapshot = data
                    self.themes = themes
                    self._index = {_id_key(t.id): t for t in themes}
                if selected is not None:
                    choice = _encode(selected).encode()
                    try:
                        _write(self._preference, choice, self._choice)
                    except (OSError, ValueError):
                        if themes is None:
                            raise
                        # The active entry has already been removed. A stale ID
                        # will also resolve to System Default on the next launch.
                        self.selected = selected
                        self.warning = "Themes saved, but the appearance preference could not be updated."
                        return
                    self._choice = choice
                    self.warning = ""
                    self.selected = selected
        except OSError:
            raise ValueError(
                "Could not save the theme change. Check your profile permissions and try again."
            ) from None
