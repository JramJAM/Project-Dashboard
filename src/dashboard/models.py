"""Immutable records shared by scan workers and the UI."""

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Issue:
    text: str
    file: str
    line: int
    kind: str


@dataclass(frozen=True)
class Details:
    name: str
    description: str
    stack: str
    edited: float
    images: tuple[Path, ...] = ()
    issues: tuple[Issue, ...] = ()
    notes: tuple[str, ...] = ()
    activity_file: str = ""


@dataclass(frozen=True)
class GitInfo:
    state: str = "none"
    branch: str = ""
    staged: int = 0
    modified: int = 0
    untracked: int = 0
    conflicts: int = 0
    ahead: int = 0
    behind: int = 0
    upstream: str = ""
    commit: str = ""
    summary: str = ""
    committed: float = 0
    note: str = ""
    github: str = ""
    revision: str = ""
    recipe: str = ""


@dataclass(frozen=True)
class Project:
    path: Path
    details: Details
    git: GitInfo
    launchers: tuple[Path, ...] = ()
    unavailable: Path | None = None

    @property
    def activity(self) -> float:
        return max(self.git.committed, self.details.edited)
