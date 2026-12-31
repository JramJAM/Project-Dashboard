# Repository Guidelines

## Project Structure

`src/main.py` starts JAM Project Dashboard or its isolated Git worker.
Inside `src/dashboard/`, `window.py` and `views.py` define the PySide6
interface. `scan.py` coordinates project discovery, Git status, and launcher
checks off the GUI thread. Keep project inspection read-only. Never execute
code from a project during discovery.

`assets/` holds the icons and bundled `JAM Themes.json`. Tests live in
`tests/`, build and packaging tools in `scripts/`, and third-party license
texts in `packaging/licenses/`.

## Local Development and Builds

From the repository root, activate a Python 3.12+ virtual environment.
Set `$env:PYTHONPATH = "src"` in PowerShell or `export PYTHONPATH=src` in
Bash. See [the development guide](docs/DEVELOPMENT.md) for platform setup.

| Command | Purpose |
| --- | --- |
| `python -m pip install -r requirements-build.txt` | Install runtime and development dependencies. |
| `python src/main.py` | Launch the desktop app. |
| `ruff check src scripts tests` | Check imports and Python style. |
| `python -m unittest discover -s tests` | Run the full test suite. |
| `python scripts/build.py` | Build and verify the native app in `dist/windows/` or `dist/linux/`. |
| `python scripts/package.py` | Package the native build in `dist/packages/`. |

Build on each target OS. Keep the launcher beside its lowercase `app/` directory.

## Coding Style

Use four spaces per indent, `snake_case` for modules, functions, and variables,
and `PascalCase` for classes. Follow the 106-character line length in
`pyproject.toml`. Let Ruff check import ordering.

## Testing Guidelines

Name files `test_<module>.py` and `unittest.TestCase` methods `test_<behavior>`.
Cover changed behavior and add regression tests for fixes. CI sets no minimum
coverage percentage. Use Qt's `QTest` for widget interactions.

Use temporary projects and profiles. Before testing removal of a bundled
theme, redirect `dashboard.theme_library.BUNDLED` to a disposable copy.
Removal edits the owning file.

## Commits and Pull Requests

Use a short imperative subject describing the change, such as
`Skip the running dashboard during discovery`. Target `main`, explain the
behavior change, link relevant issues, and list checks run by platform.
For UI changes, include screenshots with synthetic data. Keep personal paths,
settings, and generated builds out of commits.
