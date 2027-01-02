"""Read one working tree offline. A slow native status call can be terminated."""

import json
import os
import re
import stat
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path

from .models import GitInfo
from .recipes import identify

_TIMEOUT = 4
_UNKNOWN = GitInfo(state="unknown", note="Could not read this Git repository.")
_RESTRICTED = GitInfo(state="unknown", note="Skipped external or unusual Git metadata.")


def read_git(path: Path) -> GitInfo:
    """Never run Git, hooks, filter commands, or Python from the scanned tree."""
    path = path.absolute()
    if path.drive.startswith("\\\\"):
        return _RESTRICTED
    try:
        (path / ".git").lstat()
    except FileNotFoundError:
        return GitInfo()
    except OSError:
        return _UNKNOWN

    # Start in the application directory. Isolated mode excludes the current
    # directory, user site packages and PYTHONPATH when running from source.
    command = [sys.executable, "--git-worker"]
    if not getattr(sys, "frozen", False):
        command = [
            sys.executable,
            "-I",
            "-B",
            "-c",
            (
                "import sys; sys.path.insert(0, sys.argv[1]); "
                "from dashboard.git_status import git_worker; sys.exit(git_worker())"
            ),
            str(Path(__file__).resolve().parents[1]),
        ]
    try:
        output = subprocess.run(
            command,
            cwd=Path(sys.executable).parent,
            timeout=_TIMEOUT,
            check=True,
            input=json.dumps(str(path)).encode("ascii"),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return GitInfo(**json.loads(output.stdout))
    except subprocess.TimeoutExpired:
        return GitInfo(state="unknown", note="Git status took too long. Try refreshing.")
    except (OSError, subprocess.SubprocessError, ValueError, TypeError):
        return _UNKNOWN


class _Restricted(Exception):
    pass


def _metadata(path: Path) -> os.stat_result | None:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if (
        stat.S_ISLNK(info.st_mode)
        or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise _Restricted
    return info


def _small_file(path: Path) -> bytes:
    info = _metadata(path)
    if info is None:
        return b""
    if not stat.S_ISREG(info.st_mode) or info.st_size > 256_000:
        raise _Restricted
    with path.open("rb") as stream:
        return stream.read(256_001)


def _local_link(path: Path, target: bytes) -> Path:
    raw = target.strip().decode("utf-8")
    if not raw or raw.replace("\\", "/").startswith("//"):
        raise _Restricted
    result = Path(os.path.abspath(path.parent / raw))
    if result.drive.startswith("\\\\"):
        raise _Restricted
    for part in reversed(result.parents):
        _metadata(part)
    _metadata(result)
    return result


def _check_metadata(path: Path) -> None:
    for part in reversed(path.parents):
        _metadata(part)
    _metadata(path)
    marker = path / ".git"
    info = _metadata(marker)
    if not info:
        raise _Restricted
    folder = common = marker
    if stat.S_ISREG(info.st_mode):
        # A linked worktree must be registered at both ends. Arbitrary .git
        # redirects and alternate object databases are outside this scan.
        pointer = _small_file(marker)
        if not pointer.startswith(b"gitdir: "):
            raise _Restricted
        folder = _local_link(marker, pointer[8:])
        back = folder / "gitdir"
        if folder.parent.name != "worktrees" or _local_link(back, _small_file(back)) != marker:
            raise _Restricted
        link = folder / "commondir"
        common = _local_link(link, _small_file(link))
        if common != folder.parent.parent:
            raise _Restricted
    elif not stat.S_ISDIR(info.st_mode) or _metadata(marker / "commondir"):
        raise _Restricted
    for file in (common / "config", folder / "config.worktree"):
        data = _small_file(file).replace(b"\\\n", b"").replace(b"\\\r\n", b"")
        if re.search(rb"(?i)\[\s*include|(?:worktree|attributesfile|excludesfile)\s*=", data):
            raise _Restricted
    for file in (
        folder / "HEAD",
        folder / "index",
        common / "refs",
        common / "packed-refs",
        common / "objects",
        common / "objects/info",
        common / "objects/pack",
        common / "info",
        common / "info/exclude",
        common / "info/attributes",
    ):
        _metadata(file)
    if _metadata(common / "objects/info/alternates"):
        raise _Restricted


def github_slug(url):
    """Only pass an owner and repo, never a remote URL or embedded credentials."""
    match = re.fullmatch(
        r"(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)"
        r"([a-z0-9-]{1,39})/([a-z0-9_.-]{1,104})/?",
        url or "",
        re.IGNORECASE | re.ASCII,
    )
    if match:
        name = match[2].lower().removesuffix(".git")
        if name.strip("."):
            return f"{match[1].lower()}/{name}"
    return ""


def _inspect(path: Path) -> GitInfo:
    _check_metadata(path)
    import pygit2
    from pygit2.enums import ConfigLevel, RepositoryOpenFlag
    from pygit2.enums import FileStatus as F

    # Retain system line-ending defaults on Windows. Do not import personal
    # configuration or user-specific include files.
    if os.name == "nt":
        pygit2.settings.search_path[ConfigLevel.PROGRAMDATA] = ""
    for level in (ConfigLevel.XDG, ConfigLevel.GLOBAL):
        pygit2.settings.search_path[level] = ""
    repo = pygit2.Repository(path, flags=RepositoryOpenFlag.NO_SEARCH)
    if not repo.workdir or Path(repo.workdir) != path:
        return _RESTRICTED

    staged = modified = untracked = conflicts = 0
    # As with ordinary short status, count a wholly untracked folder once.
    index = F.INDEX_NEW | F.INDEX_MODIFIED | F.INDEX_DELETED | F.INDEX_RENAMED | F.INDEX_TYPECHANGE
    worktree = F.WT_MODIFIED | F.WT_DELETED | F.WT_TYPECHANGE | F.WT_RENAMED | F.WT_UNREADABLE
    for flags in repo.status(untracked_files="normal").values():
        if flags & F.CONFLICTED:
            conflicts += 1
        else:
            staged += bool(flags & index)
            modified += bool(flags & worktree)
            untracked += bool(flags & F.WT_NEW)
    state = "changes" if staged or modified or untracked or conflicts else "clean"
    try:
        github = github_slug(repo.remotes["origin"].url)
    except (KeyError, ValueError, pygit2.GitError, UnicodeError):
        github = ""
    changes = {
        "github": github,
        "state": state,
        "staged": staged,
        "modified": modified,
        "untracked": untracked,
        "conflicts": conflicts,
    }
    if repo.head_is_unborn:
        branch = repo.lookup_reference("HEAD").target.removeprefix("refs/heads/")
        return GitInfo(**changes, branch=branch[:160], note="No commits yet.")

    head = repo.head
    commit = head.peel(pygit2.Commit)
    branch = "Detached HEAD" if repo.head_is_detached else head.shorthand
    upstream = note = ""
    ahead = behind = 0
    if not repo.head_is_detached:
        try:
            tracking = repo.lookup_branch(branch).upstream
            if tracking:
                ahead, behind = repo.ahead_behind(commit.id, tracking.target)
                upstream = tracking.shorthand[:160]
        except (KeyError, ValueError, pygit2.GitError):
            note = "Upstream comparison unavailable."
    subject = commit.raw_message[:1024].split(b"\n", 1)[0].decode("utf-8", "replace")
    return GitInfo(
        **changes,
        branch=branch[:160],
        commit=str(commit.id)[:8],
        revision=str(commit.id),
        recipe=identify(commit.tree),
        summary=" ".join(subject.split())[:240],
        committed=commit.commit_time,
        upstream=upstream,
        ahead=ahead,
        behind=behind,
        note=note,
    )


def git_worker() -> int:
    """Private one-request entry point. No paths or error details in logs."""
    if sys.stdin is None or sys.stdout is None:
        return 1
    try:
        path = Path(json.loads(sys.stdin.buffer.read(256_000)))
        result = _inspect(path)
    except _Restricted:
        result = _RESTRICTED
    except Exception:  # noqa: BLE001 - isolate parser failures without exposing repository data
        result = _UNKNOWN
    sys.stdout.buffer.write(json.dumps(asdict(result)).encode("ascii"))
    return 0
