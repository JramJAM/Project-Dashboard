"""Build a portable desktop folder using the active build environment."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import uuid
from importlib.metadata import distribution
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"
NAME = "JAM Project Dashboard"
WINDOWS = sys.platform == "win32"
PLATFORM = "windows" if WINDOWS else "linux"
LAUNCHER = NAME + (".exe" if WINDOWS else "")


def windows_metadata(path: Path) -> None:
    path.write_text(
        f"""VSVersionInfo(
        ffi=FixedFileInfo(filevers=(1,0,0,0), prodvers=(1,0,0,0),
                          mask=63, flags=0, OS=0x40004, fileType=1, subtype=0, date=(0,0)),
        kids=[StringFileInfo([StringTable('040904B0', [
            StringStruct('CompanyName', 'JramJAM'),
            StringStruct('ProductName', '{NAME}'),
            StringStruct('FileDescription', '{NAME}'),
            StringStruct('InternalName', '{NAME}'),
            StringStruct('OriginalFilename', '{NAME}.exe'),
            StringStruct('FileVersion', '1.0.0.0'),
            StringStruct('ProductVersion', '1.0.0.0')
        ])]), VarFileInfo([VarStruct('Translation', [1033, 1200])])])""",
        encoding="utf-8",
    )


def copy_licenses(destination: Path) -> None:
    destination.mkdir()
    for name in (
        "PySide6-Essentials",
        "shiboken6",
        "pygit2",
        "cffi",
        "pycparser",
        "pyinstaller",
    ):
        dist = distribution(name)
        folder = destination / f"{name}-{dist.version}"
        for item in dist.files or ():
            if item.parts[0].endswith(".dist-info") and item.name.lower().startswith(
                ("license", "copying", "authors", "notice")
            ):
                folder.mkdir(exist_ok=True)
                shutil.copyfile(dist.locate_file(item), folder / item.name)

    base = Path(sys.base_prefix)
    for candidate in (
        base / "LICENSE.txt",
        base / "LICENSE",
        base / "lib" / f"python{sys.version_info.major}.{sys.version_info.minor}" / "LICENSE.txt",
    ):
        if candidate.is_file():
            shutil.copyfile(candidate, destination / "Python.txt")
            break
    for license_name in ("GPL-3.txt", "LGPL-3.txt"):
        shutil.copyfile(ROOT / "packaging/licenses" / license_name, destination / license_name)
    if not WINDOWS:
        docs = Path(os.environ.get("DEBIAN_PACKAGE_DOCS", "/usr/share/doc"))
        for name in (
            "libxcb-cursor0",
            "libxcb-icccm4",
            "libxcb-image0",
            "libxcb-keysyms1",
            "libxcb-render-util0",
            "libxcb-res0",
            "libxcb-shape0",
            "libxcb-util1",
            "libxcb-xkb1",
            "libxkbcommon-x11-0",
        ):
            notice = docs / name / "copyright"
            if notice.is_file():
                shutil.copyfile(notice, destination / f"{name}.txt")


def freeze(stage: Path) -> Path:
    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--windowed",
        "--onedir",
        "--noupx",
        "--contents-directory",
        "app",
        "--name",
        NAME,
        "--specpath",
        str(stage),
        "--workpath",
        str(stage / "work"),
        "--distpath",
        str(stage / "out"),
        "--hidden-import",
        "PySide6.QtSvg",
        "--hidden-import",
        "_cffi_backend",
        "--collect-all",
        "pygit2",
    ]
    if WINDOWS:
        version = stage / "version.txt"
        windows_metadata(version)
        command.extend(
            [
                "--version-file",
                str(version),
                "--icon",
                str(ROOT / "assets/dashboard.ico"),
            ]
        )
    subprocess.run([*command, str(ROOT / "src/main.py")], cwd=ROOT, check=True)
    return stage / "out" / NAME


def add_resources(app: Path) -> None:
    screenshots = [
        ROOT / "docs/screenshots" / name
        for name in ("overview.png", "details.png", "themes.png", "launch.png")
    ]
    for source in [
        ROOT / "assets/dashboard.svg",
        ROOT / "assets/JAM Themes.json",
        ROOT / "README.md",
        ROOT / "LICENSE",
        ROOT / "THIRD-PARTY-NOTICES.txt",
        *screenshots,
    ]:
        if source == ROOT / "assets/JAM Themes.json" and not source.exists():
            continue
        target = app / source.relative_to(ROOT)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        if not target.stat().st_size:
            raise ValueError(f"Empty resource: {source.name}")
    copy_licenses(app / "licenses")


def validate(package: Path) -> None:
    launcher = package / LAUNCHER
    if {entry.name for entry in package.iterdir()} != {
        LAUNCHER,
        "app",
    } or not os.access(launcher, os.X_OK):
        raise RuntimeError("Unexpected portable package layout or missing executable permission.")
    # Verify the bundled native Git libraries and the windowed launcher's pipes.
    with tempfile.TemporaryDirectory() as temp:
        project = Path(temp).resolve()
        marker = project / ".git"
        (marker / "objects").mkdir(parents=True)
        (marker / "refs/heads").mkdir(parents=True)
        (marker / "HEAD").write_bytes(b"ref: refs/heads/main\n")
        result = subprocess.run(
            [str(launcher), "--git-worker"],
            cwd=project,
            check=True,
            timeout=30,
            input=json.dumps(str(project)).encode("ascii"),
            stdout=subprocess.PIPE,
        )
        status = json.loads(result.stdout)
        if status.get("state") != "clean" or status.get("branch") != "main":
            raise RuntimeError(f"Bundled Git worker failed its empty repository check: {status!r}")


def install(package: Path, destination: Path) -> None:
    backup = BUILD / f"backup-{PLATFORM}-{uuid.uuid4().hex}"
    if destination.is_symlink() or destination.is_junction():
        raise RuntimeError("Refusing to replace a linked application folder.")
    if destination.exists():
        if not destination.is_dir() or not (destination / LAUNCHER).is_file():
            raise RuntimeError(f"Unrecognized existing output: {destination}")
        destination.rename(backup)
        print(f"Previous build preserved at {backup}")
    try:
        package.rename(destination)
    except OSError:
        if backup.exists() and not destination.exists():
            backup.rename(destination)
        raise
    print(f"Built and verified {destination / LAUNCHER}")


def main() -> None:
    if not WINDOWS and sys.platform != "linux":
        raise SystemExit("Build on Windows or Linux for the corresponding platform.")
    output = ROOT / "dist" / PLATFORM
    for folder in (BUILD, output.parent, output):
        if folder.is_symlink() or folder.is_junction():
            raise RuntimeError(f"Refusing to build through a linked folder: {folder}")
        folder.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=BUILD, prefix="stage-") as temp:
        package = freeze(Path(temp))
        add_resources(package / "app")
        validate(package)
        install(package, output / NAME)


if __name__ == "__main__":
    main()
