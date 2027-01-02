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
    "details.png": "05e70b88a77df23c9422da42a52c7dfafff463df2dfd44dd181ae59716818721",
    "launch.png": "7921f9598114bdeda9184c52523af21fa80e5715a6c5f287a7acc4cee3084888",
    "overview.png": "2f14ba1a1a2fa5f80f6739c85eca0bf14565d6128b60241e8da975fd6cbf9522",
    "themes.png": "aa8646f4a50607b44b80e2c21aeddd3dc179963835663f155f93e16fafcc4afb",
}


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def resources(folder):
    app = folder / "app"
    for item in folder.rglob("*"):
        if item.name.lower() in {
            ".git",
            "settings.json",
            "appearance.json",
            "appearance.dat",
            "appearance.lock",
            "user themes.json",
            "jam themes.json.lock",
            "color-themes.json",
            "color-themes.pre-jam.json",
            ".env",
            ".ssh",
        }:
            raise ValueError(f"Unexpected local data: {item.name}")
        if item.is_symlink() and (
            os.path.isabs(os.readlink(item))
            or not item.resolve(strict=True).is_relative_to(app.resolve())
        ):
            raise ValueError("Unsafe archive link")
    for name, expected in SCREENSHOTS.items():
        if digest(app / "docs/screenshots" / name) != expected:
            raise ValueError(f"Review changed screenshot before distribution: {name}")
    for name in (
        "README.md",
        "LICENSE",
        "assets/dashboard.svg",
        "assets/JAM Themes.json",
        "THIRD-PARTY-NOTICES.txt",
    ):
        if digest(app / name) != digest(ROOT / name):
            raise ValueError(f"Resource mismatch: {name}")
    for name in ("GPL-3.txt", "LGPL-3.txt"):
        if not (app / "licenses" / name).stat().st_size:
            raise ValueError("Missing license")


def smoke(folder, home):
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
        legacy = profile.with_name("appearance.json")
        combined = profile.with_name("color-themes.json")
        personal = profile.with_name("User Themes.json")
        previous = b'{"themes":[],"selected":"dark"}'
        legacy.write_bytes(previous)
        combined.write_bytes(previous)
        (target / NAME).rename(target / "previous")
        shutil.copytree(target / "previous", target / NAME, symlinks=True)
        resources(target / NAME)
        validate(target / NAME)
        smoke(target / NAME, home)
        resources(target / NAME)
        if personal.exists():
            raise ValueError("Startup unexpectedly created a personal theme file")
        # Exercise a missing installed collection in this disposable extraction only.
        installed = target / NAME / "app/assets/JAM Themes.json"
        installed.rename(target / "detached.json")
        sample = (target / "detached.json").read_bytes()
        personal.write_bytes(sample)
        smoke(target / NAME, home)
        if installed.exists() or personal.read_bytes() != sample:
            raise ValueError("Startup regenerated defaults or changed personal themes")
        if profile.read_bytes() != b'{"roots":[]}' or any(
            path.read_bytes() != previous for path in (legacy, combined)
        ):
            raise ValueError("Profile changed during replacement")
    checksum = digest(archive)
    print(checksum, archive.name)
    if os.getenv("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
            print(f"sha={checksum}", file=out)
            print(f"archive={archive.as_posix()}", file=out)


if __name__ == "__main__":
    main()
