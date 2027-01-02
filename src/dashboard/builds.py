"""Run trusted local builds in disposable, single-revision Git clones."""

import json
import os
import re
import signal
import stat
import subprocess
import tarfile
import tempfile
import time
import zipfile
from pathlib import Path

from .git_status import _check_metadata, _Restricted
from .launch import _check_path, _child_environment, _plain_stat, _system_dll_search
from .recipes import PLATFORM, WINDOWS, commands


class BuildError(Exception):
    pass


class Cancelled(BuildError):
    pass


def check_stop(stop):
    if stop.is_set():
        raise Cancelled("Cancelled")


def environment():
    env = _child_environment()
    for key in list(env):
        upper = key.upper()
        if upper.startswith(("GIT_", "GH_", "GITHUB_", "CODEX_", "PYTHON", "CI_", "SSH_", "QT_")) or (
            upper in ("BASH_ENV", "ENV", "VIRTUAL_ENV", "CDPATH")
            or upper.endswith(("_TOKEN", "_PASSWORD", "_API_KEY", "_SECRET"))
        ):
            del env[key]
    env.update(
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_TERMINAL_PROMPT="0",
        GIT_NO_REPLACE_OBJECTS="1",
        DOTNET_CLI_TELEMETRY_OPTOUT="1",
        DOTNET_PROCESSOR_COUNT=str(max(1, (os.cpu_count() or 2) // 2)),
        CMAKE_BUILD_PARALLEL_LEVEL="2",
        PYTHONDONTWRITEBYTECODE="1",
    )
    env["PATH"] = os.pathsep.join(p for p in env.get("PATH", "").split(os.pathsep) if os.path.isabs(p))
    return env


def executable(tool, env):
    def find(name):
        for folder in env["PATH"].split(os.pathsep):
            path = Path(folder) / (name + ".exe" if WINDOWS else name)
            if path.is_absolute() and path.is_file() and os.access(path, os.X_OK):
                return str(path)
        return None

    if tool == "python":
        if WINDOWS and (py := find("py")):
            return [py, "-3", "-I", "-B"]
        if WINDOWS and (uv := find("uv")):
            return [
                uv,
                "run",
                "--no-project",
                "--offline",
                "--no-config",
                "--no-python-downloads",
                "python",
                "-I",
                "-B",
            ]
        if python := find("python" if WINDOWS else "python3"):
            return [python, "-I", "-B"]
    elif path := find(tool):
        if tool in ("pwsh", "powershell"):
            return [
                path,
                "-NoLogo",
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "RemoteSigned",
                "-File",
            ]
        return [path]
    raise BuildError(f"Missing {tool}. Install it on PATH and restart Dashboard.")


def terminate(process):
    if WINDOWS:
        kill = Path(os.environ["SystemRoot"]) / "System32/taskkill.exe"
        try:
            subprocess.run(
                [str(kill), "/PID", str(process.pid), "/T", "/F"],
                timeout=10,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            pass
        if process.poll() is None:
            process.kill()
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    process.wait(timeout=10)


def run(args, cwd, env, stop):
    check_stop(stop)
    with tempfile.TemporaryFile() as log:
        with _system_dll_search():
            process = subprocess.Popen(
                args,
                cwd=cwd,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=not WINDOWS,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        deadline = time.monotonic() + 1800
        while process.poll() is None:
            if stop.wait(0.2) or time.monotonic() >= deadline:
                terminate(process)
                check_stop(stop)
                raise BuildError("Build step timed out after 30 minutes.")
        if process.returncode:
            log.seek(max(0, log.seek(0, os.SEEK_END) - 4096))
            tail = log.read().decode("utf8", "replace").strip()
            raise BuildError(f"{Path(args[0]).name} exited with code {process.returncode}.\n{tail}")


def portable_folder(stage):
    output = stage / "dist" / PLATFORM
    if not output.is_dir():
        raise BuildError(f"Missing dist/{PLATFORM} output.")
    _check_path(output)
    if (output / "app").is_dir():
        return output
    candidates = []
    for folder in output.iterdir():
        if stat.S_ISDIR(_plain_stat(folder).st_mode) and (folder / "app").is_dir():
            candidates.append(folder)
    if len(candidates) != 1:
        raise BuildError("Expected one fresh portable folder containing app/.")
    return candidates[0]


def inventory(folder, stop):
    files = []
    launchers = []
    for parent, dirs, names in os.walk(folder, onerror=raise_error):
        check_stop(stop)
        for name in dirs + names:
            path = Path(parent) / name
            info = _plain_stat(path)
            if name.casefold() in {
                ".git",
                ".ssh",
                ".env",
                "settings.json",
                "user themes.json",
                "appearance.dat",
                "credentials.json",
                "session.dat",
            }:
                raise BuildError(f"Unexpected local data in build: {name}")
            if stat.S_ISDIR(info.st_mode):
                continue
            if not stat.S_ISREG(info.st_mode) or info.st_nlink > 1:
                raise BuildError("Cannot package linked or special files.")
            if (
                path.parent == folder
                and info.st_size
                and (path.suffix.lower() == ".exe" if WINDOWS else info.st_mode & 0o111)
            ):
                launchers.append(path)
            files.append(path)
    if not launchers or not any(p.is_relative_to(folder / "app") for p in files):
        raise BuildError("The portable output needs a launcher and a nonempty app/ folder.")
    return files, launchers[0]


def raise_error(error):
    raise error


def local_themes(project, stage, folder):
    """Only the collection data may override committed files, never executable inputs."""
    for relative in ("assets/JAM Themes.json", "src/app/assets/JAM Themes.json"):
        if not (stage / relative).is_file():
            continue
        source = project / relative
        target = folder / "app/assets/JAM Themes.json"
        if not stat.S_ISREG(_check_path(source).st_mode):
            raise BuildError("Expected a local JAM Themes.json file.")
        with source.open("rb") as stream:
            data = stream.read(16 * 1024 * 1024 + 1)
        if len(data) > 16 * 1024 * 1024 or not isinstance(json.loads(data), (dict, list)):
            raise BuildError("Check the local JAM Themes.json file.")
        if not stat.S_ISREG(_check_path(target).st_mode) or target.stat().st_nlink != 1:
            raise BuildError("Cannot verify the packaged theme file.")
        if target.read_bytes() != data:
            target.write_bytes(data)
        if target.read_bytes() != data:
            raise BuildError("Local theme verification failed.")
        return


def package(project, stage, destination, stop):
    folder = portable_folder(stage)
    files, launcher = inventory(folder, stop)
    local_themes(project, stage, folder)
    name = folder.name if folder.name != PLATFORM else (launcher.stem if WINDOWS else launcher.name)
    suffix = ".zip" if WINDOWS else ".tar.gz"
    destination.mkdir(parents=True, exist_ok=True)
    _check_path(destination)
    result = destination / (name + "-" + PLATFORM.title() + suffix)
    with tempfile.TemporaryDirectory(dir=destination) as tmp:
        archive = Path(tmp) / result.name
        if WINDOWS:
            with zipfile.ZipFile(archive, "x", zipfile.ZIP_DEFLATED) as z:
                for path in files:
                    check_stop(stop)
                    z.write(path, name + "/" + path.relative_to(folder).as_posix())
            with zipfile.ZipFile(archive) as z:
                if z.testzip():
                    raise BuildError("ZIP verification failed.")
        else:
            with tarfile.open(archive, "x:gz", compresslevel=4) as tar:
                for path in files:
                    check_stop(stop)
                    info = tar.gettarinfo(str(path), name + "/" + path.relative_to(folder).as_posix())
                    info.uid = info.gid = 0
                    info.uname = info.gname = ""
                    info.mode = 0o755 if info.mode & 0o111 else 0o644
                    with path.open("rb") as stream:
                        tar.addfile(info, stream)
            with tarfile.open(archive, "r:gz") as tar:
                if len(tar.getmembers()) != len(files):
                    raise BuildError("Archive verification failed.")
        check_stop(stop)
        if os.path.lexists(result):
            raise BuildError("The output already exists.")
        archive.rename(result)
    return result


def build(item, destination, stop, progress):
    revision = item.git.revision
    if not re.fullmatch("[0-9a-f]{40}", revision):
        raise BuildError("Refresh the dashboard to identify the current commit.")
    try:
        _check_path(item.path)
        _check_metadata(item.path)
    except (_Restricted, ValueError, OSError) as exc:
        raise BuildError("Project path or Git metadata is unavailable or unsafe.") from exc
    env = environment()
    git = executable("git", env)
    steps = commands(item.git.recipe)
    with tempfile.TemporaryDirectory(prefix="jam-") as tmp:
        base = Path(tmp).resolve()
        stage = base / "src"
        progress("Preparing")
        run(
            [
                *git,
                "-c",
                "protocol.allow=never",
                "-c",
                "protocol.file.allow=always",
                "clone",
                "--no-local",
                "--no-checkout",
                "--single-branch",
                *([] if item.git.recipe == "modern" else ["--depth=1"]),
                "--no-tags",
                "--template=",
                "--",
                str(item.path),
                str(stage),
            ],
            base,
            env,
            stop,
        )
        # Never build the tip of a branch that moved after approval.
        import pygit2

        repo = pygit2.Repository(stage)
        try:
            if str(repo.head.target) != revision:
                raise BuildError("Project changed. Refresh with F5 and review the new commit.")
        finally:
            repo.free()
        run([*git, "checkout", "--detach", revision], stage, env, stop)
        if (stage / "dist").exists():
            raise BuildError("Committed dist/ output is not supported.")
        if item.git.recipe == "portable":
            (stage / "dist" / PLATFORM).mkdir(parents=True)
        for tool, script, *args in steps:
            if tool != "dotnet":
                path = stage / script
                if not stat.S_ISREG(_check_path(path).st_mode):
                    raise BuildError("Build script is missing.")
            progress("Restoring dependencies" if tool == "dotnet" else "Building")
            run([*executable(tool, env), script, *args], stage, env, stop)
        progress("Packaging")
        return package(item.path, stage, destination, stop)
