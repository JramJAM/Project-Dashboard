"""Private, per-profile copies of JAM Theme Builder v2 display data."""

import json
import os
import re
import stat
import tempfile
import unicodedata
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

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
_MAX_BYTES = 2 * 1024 * 1024
_MAX_COUNT = 256


def _label(text: str) -> str:
    if not isinstance(text, str) or not 1 <= len(text) <= 160 or text.strip() != text:
        raise ValueError
    if any(unicodedata.category(c) in ("Cc", "Cf", "Cs", "Zl", "Zp") for c in text):
        raise ValueError
    return text


@dataclass(frozen=True)
class JamTheme:
    id: str
    name: str
    dark: bool
    swatches: tuple[str, ...]
    _mappings: tuple[str, ...]

    def __getitem__(self, role: str) -> str:
        return self.swatches[_KEYS.index(self._mappings[ROLES.index(role)])]

    @classmethod
    def parse(cls, item: dict) -> "JamTheme":
        _check_version(item)
        if item["appearance"] not in ("light", "dark"):
            raise ValueError
        colors = tuple(item["swatches"][key] for key in _KEYS)
        if not all(re.fullmatch("#[0-9a-fA-F]{6}", color) for color in colors):
            raise ValueError
        mappings = tuple(item["roles"][role] for role in ROLES)
        if not all(key in _KEYS for key in mappings):
            raise ValueError
        return cls(
            _label(item["id"]),
            _label(item["name"]),
            item["appearance"] == "dark",
            tuple(color.upper() for color in colors),
            mappings,
        )

    def display_data(self) -> dict:
        return {
            "schemaVersion": 2,
            "id": self.id,
            "name": self.name,
            "appearance": "dark" if self.dark else "light",
            "swatches": dict(zip(_KEYS, self.swatches)),
            "roles": dict(zip(ROLES, self._mappings)),
        }


def _check_version(item):
    if (
        not isinstance(item, dict)
        or type(item.get("schemaVersion")) is not int
        or item["schemaVersion"] != 2
    ):
        raise ValueError


def _unique_keys(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError
    return obj


def _invalid_number(value):
    raise ValueError


def _parse(data: bytes, *, saved=False) -> tuple[tuple[JamTheme, ...], str]:
    try:
        root = json.loads(
            data.decode("utf-8-sig"), object_pairs_hook=_unique_keys, parse_constant=_invalid_number
        )
        _check_version(root)
        items = root["themes"] if saved else root.get("themes", [root])
        if not isinstance(items, list) or len(items) > _MAX_COUNT:
            raise ValueError
        themes = tuple(JamTheme.parse(item) for item in items)
        seen = set(_STANDARD)
        for theme in themes:
            key = theme.id.casefold()
            if key in seen:
                raise ValueError
            seen.add(key)
        selected = root["selected"] if saved else "system"
        if not isinstance(selected, str):
            raise ValueError
        if selected not in _STANDARD and not any(t.id == selected for t in themes):
            selected = "system"
        return themes, selected
    except (KeyError, TypeError, ValueError, RecursionError):
        raise ValueError(
            "Choose a JAM version 2 theme or collection. Check the IDs, colors and roles."
        ) from None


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
        raise ValueError("Choose a JSON file no larger than 2 MiB.")
    return data


@contextmanager
def _writer_lock(directory: Path):
    # Lock a stable sibling since the JSON file itself is replaced atomically.
    # Closing the handle releases the lock even when the process exits abruptly.
    with (directory / "appearance.lock").open("a+b") as lock:
        if os.name == "nt":
            import msvcrt

            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


class ThemeLibrary:
    def __init__(self, directory: Path):
        self._path = directory / "appearance.json"
        self._snapshot = None
        self.themes: tuple[JamTheme, ...] = ()
        self.selected = "system"
        self.warning = ""
        try:
            self._snapshot = _read(self._path)
            self.themes, self.selected = _parse(self._snapshot, saved=True)
        except FileNotFoundError:
            pass
        except (ValueError, OSError):
            self.warning = (
                "Could not read saved themes. The previous file is safe. Check your profile and restart."
            )

    @property
    def current(self) -> JamTheme | None:
        return next((t for t in self.themes if t.id == self.selected), None)

    def select(self, id: str) -> None:
        if id not in _STANDARD and not any(t.id == id for t in self.themes):
            raise ValueError("This theme is unavailable.")
        self._save(self.themes, id)

    def remove(self, id: str) -> None:
        remaining = tuple(t for t in self.themes if t.id != id)
        if len(remaining) == len(self.themes):
            raise ValueError("Choose an imported theme to remove.")
        self._save(remaining, "system" if self.selected == id else self.selected)

    def import_file(self, path: Path) -> tuple[int, int]:
        if path.suffix.lower() != ".json":
            raise ValueError("Choose a local JSON file.")
        try:
            data = _read(path)
        except OSError:
            raise ValueError(
                "Could not read the selected theme file. Check its location and permissions."
            ) from None
        incoming, _ = _parse(data)
        if not incoming:
            raise ValueError("This collection is empty.")
        existing = {t.id.casefold() for t in self.themes}
        added = tuple(t for t in incoming if t.id.casefold() not in existing)
        if len(self.themes) + len(added) > _MAX_COUNT:
            raise ValueError("You can keep up to 256 themes.")
        if added:
            self._save(self.themes + added, self.selected)
        return len(added), len(incoming) - len(added)

    def _save(self, themes: tuple[JamTheme, ...], selected: str) -> None:
        if self.warning:
            raise ValueError(self.warning)
        obj = {"schemaVersion": 2, "selected": selected, "themes": [t.display_data() for t in themes]}
        data = json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode()
        if len(data) > _MAX_BYTES:
            raise ValueError("The theme library would exceed 2 MiB. Choose a smaller collection.")
        directory = self._path.parent
        try:
            directory.mkdir(parents=True, exist_ok=True)
            with _writer_lock(directory):
                try:
                    current = _read(self._path)
                except FileNotFoundError:
                    current = None
                if current != self._snapshot:
                    raise ValueError(
                        "Saved themes changed in another window. Restart before changing themes."
                    )
                with tempfile.NamedTemporaryFile(dir=directory, delete_on_close=False) as temp:
                    temp.write(data)
                    temp.close()
                    os.replace(temp.name, self._path)
        except OSError:
            raise ValueError(
                "Could not save the theme change. Check your profile permissions and try again."
            ) from None
        self._snapshot = data
        self.themes = themes
        self.selected = selected
