"""Create a portable archive and exercise its extracted copy outside the checkout."""

import hashlib
import os
import shutil
import subprocess
import tarfile
import tempfile
import zipfile
from pathlib import Path

from build import LAUNCHER, NAME, PLATFORM, ROOT, WINDOWS, validate

SCREENSHOTS = {
    "details.png": "389681dbb60fde15027b68c42a5012b329427e648f3e29bffa8e75afd016f478",
    "launch.png": "ab819a536ed3cb0e82bb1c404575b93a81687efbce847cdcfbbc592f26e76a76",
    "overview.png": "59e48df0c2ebd2e2804e565397e99a0a54699263d808137d3540640dd0865543",
    "themes.png": "c8176261bbc1956d3569fc5e915580d7d71a75d323e5d65bade179f8c853c616",
}


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def resources(folder):
    app = folder / "app"
    for item in folder.rglob("*"):
        if item.name.lower() in {".git", "settings.json", "appearance.json", ".env", ".ssh"}:
            raise ValueError(f"Unexpected local data: {item.name}")
        if item.is_symlink() and (
            os.path.isabs(os.readlink(item))
            or not item.resolve(strict=True).is_relative_to(app.resolve())
        ):
            raise ValueError("Unsafe archive link")
    for name, expected in SCREENSHOTS.items():
        if digest(app / "docs/screenshots" / name) != expected:
            raise ValueError(f"Review changed screenshot before distribution: {name}")
    for name in ("README.md", "LICENSE", "assets/dashboard.svg", "THIRD-PARTY-NOTICES.txt"):
        if digest(app / name) != digest(ROOT / name):
            raise ValueError(f"Resource mismatch: {name}")
    for name in ("GPL-3.txt", "LGPL-3.txt"):
        if not (app / "licenses" / name).stat().st_size:
            raise ValueError("Missing license")


def smoke(folder, home):
    resources(folder)
    validate(folder)
    if WINDOWS:
        from check_windows import check

        check(folder / LAUNCHER, profile=home)
    else:
        env = dict(os.environ, HOME=str(home), XDG_CONFIG_HOME=str(home), QT_QPA_PLATFORM="xcb")
        with subprocess.Popen([str(folder / LAUNCHER)], cwd=home, env=env) as proc:
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.terminate()
                proc.wait(timeout=10)
            else:
                raise RuntimeError("Dashboard exited during X11 startup")


def main():
    source = ROOT / "dist" / PLATFORM / NAME
    resources(source)
    output = ROOT / "dist/packages"
    output.mkdir(exist_ok=True)
    label = os.environ.get("PACKAGE_LABEL", "dev")
    if not label.isascii() or not label.isalnum():
        raise ValueError("Invalid package label")
    base = output / f"{NAME.replace(' ', '-')}-{PLATFORM.title()}-{label}"
    if WINDOWS:
        archive = Path(shutil.make_archive(str(base), "zip", source.parent, NAME))
    else:
        archive = base.with_suffix(".tar.gz")
        with tarfile.open(archive, "w:gz") as bundle:
            bundle.add(source, arcname=NAME)
    with tempfile.TemporaryDirectory() as temp:
        target = Path(temp).resolve()
        if target.is_relative_to(ROOT):
            raise ValueError("Use a temporary directory outside the checkout")
        if WINDOWS:
            with zipfile.ZipFile(archive) as bundle:
                for member in bundle.infolist():
                    if not (target / member.filename).resolve().is_relative_to(target):
                        raise ValueError("Archive path escapes the installation folder")
                    bundle.extract(member, target)
        else:
            with tarfile.open(archive) as bundle:
                bundle.extractall(target, filter="data")
        validate(target / NAME)
        # A clean folder replacement must leave the separate profile intact.
        home = target / "profile"
        profile = home / NAME / "settings.json"
        profile.parent.mkdir(parents=True)
        profile.write_bytes(b'{"roots":[]}')
        (target / NAME).rename(target / "previous")
        shutil.copytree(target / "previous", target / NAME, symlinks=True)
        smoke(target / NAME, home)
        if profile.read_bytes() != b'{"roots":[]}':
            raise ValueError("Profile changed during replacement")
    checksum = digest(archive)
    print(checksum, archive.name)
    if os.getenv("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
            print(f"sha={checksum}", file=out)
            print(f"archive={archive.as_posix()}", file=out)


if __name__ == "__main__":
    main()
