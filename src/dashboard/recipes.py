"""Fixed local build entry points. Never interpret commands from project metadata."""

import os

WINDOWS = os.name == "nt"
PLATFORM = "windows" if WINDOWS else "linux"


def identify(tree):
    """Match the committed files in the existing read-only Git worker."""

    def source(path):
        try:
            blob = tree[path]
            if blob.filemode in (0o100644, 0o100755) and blob.size <= 256 * 1024:
                return blob.data
        except (KeyError, ValueError, AttributeError):
            pass
        return b""

    python = source("scripts/build.py")
    if b'add_argument("action"' in python and b'"build"' in python:
        return "python-action"
    if b'add_argument("system"' in python and b'"windows"' in python:
        return "python-platform"
    if b"--pwsh-home" in python:
        return "python-default"
    if b"--stage" in source("tools/package.py") and b"--linux" in source("tools/package.py"):
        return "python-stage"
    if source("scripts/package.ps1") and source("scripts/package-linux.sh"):
        return "dotnet-package"
    if source("scripts/build-windows.ps1") and source("scripts/build-linux.sh"):
        return "modern"
    if source("scripts/build-linux.sh"):
        if source("scripts/build.ps1"):
            return "scripts"
        if source("scripts/Build.ps1"):
            return "scripts-upper"
    if source("tools/build-linux.sh"):
        if source("tools/Build.ps1"):
            return "tools-upper"
        if source("tools/build.ps1"):
            return "tools"
    portable = source("tools/Build-Portable.ps1")
    if b"WorkingTree" in portable and source("tools/build-linux.py"):
        return "portable"
    if b"TestWorkingTree" in portable and source("tools/build_linux.py"):
        return "portable-alt"
    return ""


def commands(recipe, windows=WINDOWS):
    """Return argument vectors only. No publish, tag, workflow or arbitrary shell options."""
    platform = "windows" if windows else "linux"
    if recipe == "dotnet-package":
        project = "src" if windows else "src/linux"
        return [
            ("dotnet", "restore", project, "--locked-mode"),
            ("pwsh", "scripts/package.ps1") if windows else ("bash", "scripts/package-linux.sh"),
        ]
    if recipe == "python-stage":
        return [("python", "tools/package.py", "--stage", *(() if windows else ("--linux",)))]
    if recipe.startswith("python-"):
        args = {"python-action": ("build",), "python-platform": (platform,), "python-default": ()}
        return [("python", "scripts/build.py", *args[recipe])]
    if recipe == "portable":
        return [
            (
                "powershell",
                "tools/Build-Portable.ps1",
                "-WorkingTree",
                "-StageOnly",
                "-OutputDirectory",
                "dist/windows",
            )
            if windows
            else ("python", "tools/build-linux.py", "dist/linux", "--stage")
        ]
    if recipe == "portable-alt":
        return [
            ("powershell", "tools/Build-Portable.ps1", "-TestWorkingTree", "-StageOnly")
            if windows
            else ("python", "tools/build_linux.py")
        ]
    scripts = {
        "modern": ("pwsh", "scripts/build-windows.ps1"),
        "scripts": ("powershell", "scripts/build.ps1"),
        "scripts-upper": ("powershell", "scripts/Build.ps1"),
        "tools": ("powershell", "tools/build.ps1"),
        "tools-upper": ("powershell", "tools/Build.ps1"),
    }
    host, path = scripts[recipe]
    return [(host, path) if windows else ("bash", path.split("/")[0] + "/build-linux.sh")]
