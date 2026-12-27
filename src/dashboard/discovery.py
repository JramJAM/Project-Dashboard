"""Bounded, read-only discovery. Project files are treated only as data."""

from __future__ import annotations

import io
import os
import re
import stat
import tokenize
from collections import Counter, deque
from collections.abc import Callable, Iterator
from pathlib import Path

from .models import Details, Issue

_SKIP = set(
    """
    __pycache__ node_modules bower_components vendor packages-cache dependencies
    venv env site-packages dist build out target bin obj debug release coverage
    generated tmp temp cache caches data appdata runtime logs backups backup
    credentials secrets private sessions profiles userdata user-data keys
    system32 windows.old programdata $recycle.bin
""".split()
) | {"system volume information", "user data"}
_INTERNAL = set(
    """
    src lib include assets resources docs documentation screenshots images
    test tests fixtures examples example sample samples demos demo scripts tools
    packaging installer third_party third-party
""".split()
)
_MANIFESTS = {
    "pyproject.toml": "Python",
    "requirements.txt": "Python",
    "setup.py": "Python",
    "setup.cfg": "Python",
    "pipfile": "Python",
    "package.json": "JavaScript",
    "tsconfig.json": "TypeScript",
    "cargo.toml": "Rust",
    "go.mod": "Go",
    "cmakelists.txt": "C++",
    "meson.build": "C++",
    "pom.xml": "Java",
    "build.gradle": "Java",
    "build.gradle.kts": "Kotlin",
    "package.swift": "Swift",
    "gemfile": "Ruby",
    "composer.json": "PHP",
    "pubspec.yaml": "Dart",
    "project.godot": "Godot",
    "mix.exs": "Elixir",
    "deno.json": "TypeScript",
}
_PROJECT_SUFFIXES = {
    ".csproj": "C#",
    ".fsproj": "F#",
    ".vbproj": "Visual Basic",
    ".sln": ".NET",
    ".slnx": ".NET",
    ".vcxproj": "C++",
    ".uproject": "Unreal",
}
_LANGUAGES = {
    ".py": "Python",
    ".pyw": "Python",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".mjs": "JavaScript",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".vue": "Vue",
    ".svelte": "Svelte",
    ".html": "HTML",
    ".css": "CSS",
    ".cs": "C#",
    ".fs": "F#",
    ".c": "C",
    ".h": "C",
    ".cpp": "C++",
    ".hpp": "C++",
    ".cc": "C++",
    ".go": "Go",
    ".rs": "Rust",
    ".java": "Java",
    ".kt": "Kotlin",
    ".swift": "Swift",
    ".rb": "Ruby",
    ".php": "PHP",
    ".dart": "Dart",
    ".lua": "Lua",
    ".gd": "Godot",
    ".ps1": "PowerShell",
    ".psm1": "PowerShell",
    ".sh": "Shell",
    ".ahk": "AutoHotkey",
    ".bat": "Batch",
    ".cmd": "Batch",
    ".sql": "SQL",
    ".ex": "Elixir",
}
_READMES = ("readme.md", "readme.rst", "readme.txt", "readme", "readme.markdown")
_DOCS = {".md", ".mdx", ".markdown", ".rst"}
_TASKS = {"todo", "todos", "tasks", "backlog", "roadmap", "checklist"}
_PICTURES = {".png", ".jpg", ".jpeg", ".webp"}
_Cancelled = Callable[[], bool]
_Warn = Callable[[str], None]
_Folder = tuple[Path, bool, list[tuple[Path, os.stat_result]]]


def _ordinary(info: os.stat_result) -> bool:
    return not (
        stat.S_ISLNK(info.st_mode)
        or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def _safe_root(path: Path) -> bool:
    # Check each component before descending. Resolving first would follow links.
    if not path.is_absolute() or str(path).startswith(("\\\\", "//")):
        return False
    try:
        for part in (*reversed(path.parents), path):
            info = part.lstat()
            if not _ordinary(info) or not stat.S_ISDIR(info.st_mode):
                return False
        return True
    except (ValueError, OSError):
        return False


def _project(names: set[str], inside: bool) -> bool:
    if names.intersection({".git", ".hg", ".svn", ".project", *_MANIFESTS}):
        return True
    if any(name.endswith(tuple(_PROJECT_SUFFIXES)) for name in names):
        return True
    if inside:
        return False
    return bool(
        names.intersection(_READMES)
        or names.intersection(
            {
                "makefile",
                "dockerfile",
                "index.html",
                "main.py",
                "app.py",
                "main.go",
                "main.rs",
                "main.cpp",
                "main.c",
            }
        )
    )


def _walk(roots: list[Path], cancelled: _Cancelled, warn: _Warn, *, discovery: bool) -> Iterator[_Folder]:
    """Visit shallow folders first, limiting work across all roots together."""
    queue = deque()
    seen: set[Path] = set()
    depth_limit, remaining = (4, 60_000) if discovery else (10, 10_000)
    for root in roots:
        if cancelled():
            return
        root = Path(os.path.abspath(root))
        if _safe_root(root):
            queue.append((root, 0, False))
        else:
            warn(f"Folder unavailable or linked: {root}")

    while queue and not cancelled():
        folder, depth, inside = queue.popleft()
        if folder in seen:
            continue
        seen.add(folder)
        dirs, files = [], []
        names: set[str] = set()
        try:
            with os.scandir(folder) as entries:
                for count, entry in enumerate(entries):
                    if cancelled():
                        return
                    if not remaining:
                        warn("Scan limit reached. Some folders were skipped.")
                        return
                    if count >= 4096:
                        warn("A large folder was only partially scanned.")
                        break
                    remaining -= 1
                    name = entry.name.casefold()
                    if name.startswith(".") and name not in {".git", ".hg", ".svn", ".project"}:
                        continue
                    if name in _SKIP or name.startswith("cmake-build-"):
                        continue
                    try:
                        info = entry.stat(follow_symlinks=False)
                    except OSError:
                        warn("Some entries could not be inspected.")
                        continue
                    if not _ordinary(info):
                        continue
                    names.add(name)
                    if name.startswith("."):
                        continue
                    if stat.S_ISDIR(info.st_mode):
                        dirs.append(Path(entry.path))
                    elif not discovery and stat.S_ISREG(info.st_mode):
                        files.append((Path(entry.path), info))
        except OSError:
            warn("A folder could not be read.")
            continue
        if not discovery and depth and ".git" in names:
            continue
        project = _project(names, inside)
        yield folder, project, files
        if depth < depth_limit:
            for child in sorted(dirs):
                if discovery and (project or inside) and child.name.casefold() in _INTERNAL:
                    continue
                queue.append((child, depth + 1, inside or project))
        elif dirs and not discovery:
            warn("Deeply nested files were skipped.")


def discover(roots: list[Path], cancelled: _Cancelled, warn: _Warn) -> Iterator[Path]:
    """Find projects in selected folders and up to four levels below them."""
    reported = set()

    def report_once(message: str) -> None:
        if message not in reported:
            reported.add(message)
            warn(message)

    count = 0
    for folder, project, _ in _walk(roots, cancelled, report_once, discovery=True):
        if project:
            yield folder
            count += 1
            if count >= 500:
                warn("Showing the first 500 projects. Choose smaller folders to narrow the scan.")
                return


_SECRET = re.compile(
    r"(?i)(?:password|passwd|secret|api[_-]?key|access[_-]?token|token)\s*['\"]?\s*[:=]"
    r"|-----BEGIN .*PRIVATE KEY|://[^\s/@:]+:[^\s/@]+@|(?:gh[pousr]_|sk-|Bearer )[\w.-]{12,}"
)
_CHECKBOX = re.compile(r"^\s*(?:>\s*)?(?:[-+*]|\d+[.)])\s+\[ \]\s+(.+)")
_COMMENT = re.compile(
    r"(?:^|\s)(?:#+|//+|/\*+|--|;|<!--|\*|REM\s)\s*(TODO|FIXME)\b"
    r"(?:\([^)]*\))?\s*[:\-]?\s*(.*)",
    re.I,
)


def _plain(text: str, limit: int) -> str:
    if _SECRET.search(text):
        return ""
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"<[^>]+>", "", text).replace("**", "").replace("__", "").replace("`", "")
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _python_comments(text: str) -> Iterator[tuple[int, str]]:
    """Use Python's lexer so task-like text inside strings is ignored."""
    try:
        for token in tokenize.generate_tokens(io.StringIO(text).readline):
            if token.type == tokenize.COMMENT:
                yield token.start[0], token.string
    except (SyntaxError, tokenize.TokenError):
        # An unfinished edit or a truncated file can end in an incomplete token.
        pass


def _extract(text: str, relative: str, readme: bool, doc: bool, issues: list[Issue]) -> str:
    paragraph = []
    complete = False
    fence = ""
    front_matter = (
        readme
        and text.startswith(("---\n", "---\r\n"))
        and bool(re.search(r"^(-{3}|\.{3})\r?$", text[4:], re.M))
    )
    if relative.lower().endswith((".py", ".pyw")):
        if not re.search(r"TODO|FIXME", text, re.I):
            return ""
        lines = _python_comments(text)
    else:
        lines = enumerate(text.splitlines(), 1)
    for number, raw in lines:
        line = raw[:2048].strip()
        if front_matter:
            if number > 1 and line in {"---", "..."}:
                front_matter = False
            continue
        if doc:
            if line.startswith(("```", "~~~")):
                if not fence:
                    fence = line[:3]
                elif line.startswith(fence):
                    fence = ""
                continue
            if fence:
                continue
        if len(issues) < 101:
            match = _CHECKBOX.match(line) if doc else None
            if match:
                kind, label = "Checklist", match[1]
            elif match := _COMMENT.search(line):
                kind, label = match[1].upper(), match[2].removesuffix("*/").removesuffix("-->")
            else:
                kind = label = ""
            if label and (label := _plain(label, 240)):
                issues.append(Issue(label, relative, number, kind))
        if readme and not complete:
            if len(paragraph) == 1 and re.fullmatch(r"={3,}|-{3,}", line):
                paragraph.clear()  # Underlined Markdown and reStructuredText headings
            elif line.startswith(("#", "!", "[!", "<", "|", "---", "===", "- ", "* ", ">")) or not line:
                complete = bool(paragraph)
            elif clean := _plain(line, 320):
                paragraph.append(clean)
                complete = len(paragraph) >= 5
    return _plain(" ".join(paragraph), 320)


def _preview_rank(relative: Path) -> tuple[int, int, str] | None:
    folders = {part.casefold() for part in relative.parts[:-1]}
    stem = relative.stem.casefold()
    if folders.intersection({"test", "tests", "fixtures", "examples", "samples"}):
        return None
    if folders.intersection({"screenshots", "screenshot", "previews", "screens"}):
        location = 0
    elif re.search(
        r"(?:^|[-_ ])(?:screenshot|overview|preview|dashboard|main-window)(?:$|[-_ 0-9])", stem
    ):
        location = 1
    else:
        return None
    primary = any(label in stem for label in ("overview", "dashboard", "main", "home"))
    return location, int(not primary), relative.as_posix().casefold()


def _valid_preview(path: Path) -> bool:
    with path.open("rb") as stream:
        header = stream.read(32)
    suffix = path.suffix.lower()
    if suffix == ".png":
        return header.startswith(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR")
    if suffix == ".webp":
        return header.startswith(b"RIFF") and header[8:12] == b"WEBP"
    return header.startswith(b"\xff\xd8\xff")


def inspect_project(path: Path, cancelled: _Cancelled) -> Details:
    """Extract local evidence without importing code or running build tools."""
    path = Path(os.path.abspath(path))
    notes: set[str] = set()
    languages, manifests = Counter(), Counter()
    texts, previews = [], []
    edited, activity = 0.0, ""
    for _, _, files in _walk([path], cancelled, notes.add, discovery=False):
        for file, info in files:
            name, suffix = file.name.casefold(), file.suffix.casefold()
            if name.endswith((".min.js", ".min.css", ".g.cs", ".designer.cs", ".generated.ts")):
                continue
            if re.search(
                r"(?:^|[._-])(?:secret[s]?|credential[s]?|private|token[s]?|passwords?|session[s]?|env)(?:[._-]|$)",
                name,
            ):
                continue
            relative = file.relative_to(path)
            readme = file.parent == path and name in _READMES
            task = file.stem.casefold() in _TASKS and suffix in {"", ".txt", *_DOCS}
            doc = readme or task or suffix in _DOCS
            language = _LANGUAGES.get(suffix)
            manifest = _MANIFESTS.get(name) or _PROJECT_SUFFIXES.get(suffix)
            if manifest:
                manifests[manifest] += 1
            if language:
                languages[language] += 1
            if doc or language:
                priority = _READMES.index(name) if readme else (10 if task else 20 if doc else 30)
                texts.append((priority, relative, doc, info.st_size))
            elif suffix in _PICTURES:
                rank = _preview_rank(relative)
                if rank and 0 < info.st_size <= 16 * 1024 * 1024:
                    previews.append((rank, file))
            elif (
                not manifest
                and name not in {"makefile", "dockerfile"}
                and suffix
                not in {".toml", ".yaml", ".yml", ".xaml", ".ui", ".qml", ".svg", ".xml", ".json"}
            ):
                continue
            if info.st_mtime > edited:
                edited, activity = info.st_mtime, relative.as_posix()

    images, issues = [], []
    description = ""
    for _, file in sorted(previews)[:48]:
        if cancelled() or len(images) == 12:
            break
        try:
            if _valid_preview(file):
                images.append(file)
        except OSError:
            notes.add("A preview could not be read.")
    remaining = 4 * 1024 * 1024
    for count, (priority, relative, doc, size) in enumerate(sorted(texts)):
        if cancelled() or len(issues) >= 101:
            break
        if count >= 400 or remaining <= 0:
            notes.add("Only part of this project was checked for tasks.")
            break
        limit = min(remaining, 256 * 1024)
        if size > limit:
            notes.add("Large files were only partially checked for tasks.")
        try:
            with (path / relative).open("rb") as stream:
                data = stream.read(limit)
        except OSError:
            notes.add("Some files could not be read.")
            continue
        remaining -= len(data)
        if b"\0" in data:
            continue
        content = data.decode("utf-8-sig", errors="replace")
        summary = _extract(content, relative.as_posix(), priority < 10, doc, issues)
        description = description or summary
    if len(issues) > 100:
        notes.add("Showing the first 100 open items.")
    # Break ties using manifests so directory iteration order never affects the label.
    counts = languages or manifests
    stack = max(sorted(counts), key=lambda key: (counts[key], manifests[key]), default="Other")
    return Details(
        path.name,
        description,
        stack,
        edited,
        tuple(images),
        tuple(issues[:100]),
        tuple(sorted(notes)),
        activity,
    )
