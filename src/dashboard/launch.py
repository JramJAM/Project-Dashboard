"""Find likely desktop builds without running them. Only run on a deliberate launch."""

import os
import re
import stat
import subprocess
import sys
from contextlib import contextmanager
from itertools import islice
from pathlib import Path

_WINDOWS = os.name == "nt"
_PLATFORM = "windows" if _WINDOWS else "linux"
_TOOLS = re.compile(
    r"(?:^|[ ._-])(?:setup|install(?:er)?|unins(?:tall)?\d*|uninstaller|"
    r"bootstrapper|crashpad|helper|build|tests?|pythonw?\d*|pip\d*|node|"
    r"cmake|ninja|make|git|msbuild|gradlew|dotnet|rustup)(?:$|[ ._-])",
    re.I,
)


def _plain_stat(path: Path) -> os.stat_result:
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or (
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise ValueError("Choose a local file without any symbolic links or junctions.")
    return info


def _check_path(path: Path) -> os.stat_result:
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError("Choose an absolute path without parent references.")
    if re.search(r"[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]", str(path)):
        raise ValueError("Choose a path without control or text direction characters.")
    if _WINDOWS:
        reserved = os.path.isreserved(path) if hasattr(os.path, "isreserved") else path.is_reserved()
        if (
            len(path.drive) != 2
            or reserved
            or any(":" in name or name.endswith((" ", ".")) for name in path.parts[1:])
        ):
            raise ValueError("Choose a local drive path without streams or device names.")
    for parent in reversed(path.parents):
        _plain_stat(parent)
    return _plain_stat(path)


def _native_binary(path: Path) -> bool:
    if _WINDOWS:
        if path.suffix.lower() != ".exe":
            return False
        with path.open("rb") as stream:
            dos = stream.read(64)
            if len(dos) != 64 or not dos.startswith(b"MZ"):
                return False
            offset = int.from_bytes(dos[60:64], "little")
            if not 64 <= offset <= 1024 * 1024:
                return False
            stream.seek(offset)
            pe = stream.read(24)
            # IMAGE_FILE_EXECUTABLE_IMAGE set, IMAGE_FILE_DLL clear.
            return (
                len(pe) == 24
                and pe.startswith(b"PE\0\0")
                and int.from_bytes(pe[22:24], "little") & 0x2002 == 2
            )
    if not os.access(path, os.X_OK):
        return False
    with path.open("rb") as stream:
        elf = stream.read(20)
    return (
        len(elf) == 20
        and elf.startswith(b"\x7fELF")
        and elf[5] in (1, 2)
        and int.from_bytes(elf[16:18], "little" if elf[5] == 1 else "big") in (2, 3)
    )


def validate_launcher(project: Path, target: Path) -> Path:
    """Validate a manual or detected choice. Binary headers do not imply trust."""
    if not project.is_absolute() or not target.is_relative_to(project) or target == project:
        raise ValueError("Choose a program inside this project folder.")
    try:
        info = _check_path(target)
        if not stat.S_ISREG(info.st_mode) or not _native_binary(target):
            kind = "Windows .exe" if _WINDOWS else "Linux ELF file with execute permission"
            raise ValueError(f"Choose a native {kind}.")
    except OSError as exc:
        raise ValueError(f"Cannot read the selected program. {exc.strerror}") from exc
    return target


def _entries(folder: Path, limit: int):
    try:
        if stat.S_ISDIR(_check_path(folder).st_mode):
            with os.scandir(folder) as entries:
                for entry in islice(entries, limit):
                    if not entry.name.startswith((".", "_")):
                        yield Path(entry.path)
    except (OSError, ValueError):
        return


def detect_launchers(project: Path) -> tuple[Path, ...]:
    """Inspect shallow build locations, never recursing into support folders."""
    project = project.absolute()
    builds = project / "dist" / _PLATFORM
    candidates = []
    for folder, limit in ((builds, 64), (project, 128)):
        for item in _entries(folder, limit):
            try:
                if folder == builds and stat.S_ISDIR(_plain_stat(item).st_mode):
                    if item.name.lower() in {"app", "bin", "lib", "tools", "venv", "node_modules"}:
                        continue
                    expected = item / (item.name + (".exe" if _WINDOWS else ""))
                    try:
                        matched = stat.S_ISREG(_plain_stat(expected).st_mode)
                    except FileNotFoundError:
                        matched = False
                    if matched:
                        item = expected
                    else:
                        # Some portable builds use a platform or version folder.
                        # Never guess between several executables in such a folder.
                        choices = [
                            p
                            for p in _entries(item, 32)
                            if (not _WINDOWS or p.suffix.lower() == ".exe")
                            and not _TOOLS.search(p.stem)
                            and ".so" not in p.suffixes
                            and stat.S_ISREG(_plain_stat(p).st_mode)
                            and (_WINDOWS or os.access(p, os.X_OK))
                        ]
                        if len(choices) != 1:
                            continue
                        item = choices[0]
                if _TOOLS.search(item.stem) or ".so" in item.suffixes:
                    continue
                if _WINDOWS and item.suffix.lower() != ".exe":
                    continue
                info = _plain_stat(item)
                if not stat.S_ISREG(info.st_mode) or (not _WINDOWS and not info.st_mode & 0o111):
                    continue
                candidates.append(validate_launcher(project, item))
            except (OSError, ValueError):
                continue
    return tuple(
        sorted(
            candidates,
            key=lambda p: (
                p.parent == project,
                p.stem.casefold() != project.name.casefold(),
                p.name.casefold(),
            ),
        )
    )


def _child_environment() -> dict[str, str]:
    env = os.environ.copy()
    if getattr(sys, "frozen", False):
        env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
        if not _WINDOWS:
            original = env.pop("LD_LIBRARY_PATH_ORIG", None)
            if original is None:
                env.pop("LD_LIBRARY_PATH", None)
            else:
                env["LD_LIBRARY_PATH"] = original
        bundle = getattr(sys, "_MEIPASS", None)
        if bundle:
            for key in ("PATH", "QT_PLUGIN_PATH", "QML2_IMPORT_PATH"):
                if key in env:
                    paths = [
                        p for p in env[key].split(os.pathsep) if p and not Path(p).is_relative_to(bundle)
                    ]
                    if paths:
                        env[key] = os.pathsep.join(paths)
                    else:
                        del env[key]
    return env


@contextmanager
def _system_dll_search():
    # PyInstaller's Windows DLL search directory is inherited across CreateProcess.
    if not (_WINDOWS and getattr(sys, "frozen", False)):
        yield
        return
    import ctypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    previous = ctypes.create_unicode_buffer(32768)
    if kernel.GetDllDirectoryW(len(previous), previous) >= len(previous):
        raise OSError("Cannot read DLL search directory.")
    if not kernel.SetDllDirectoryW(None):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        yield
    finally:
        kernel.SetDllDirectoryW(previous.value or None)


def run_launcher(project: Path, target: Path) -> None:
    """Recheck the chosen file and start it with no shell, arguments or inherited I/O."""
    env = _child_environment()
    target = validate_launcher(project, target)
    with _system_dll_search():
        subprocess.Popen(
            [str(target)],
            executable=str(target),
            cwd=target.parent,
            shell=False,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=not _WINDOWS,
        )
