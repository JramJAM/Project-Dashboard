# Developing JAM Project Dashboard

Use a clean checkout and Python 3.12 or newer with pip and venv. The native dependencies need matching wheels for your platform. The tested environments use 64-bit Windows with Python 3.12 and Ubuntu 26.04 with Python 3.14. Run commands from the repository root. A Git command-line installation is useful for development. The dashboard itself uses pygit2.

## Windows PowerShell

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
$env:PYTHONPATH = "src"
.\.venv\Scripts\python.exe -m unittest discover -s tests
.\.venv\Scripts\ruff.exe check src scripts tests
.\.venv\Scripts\python.exe src\main.py
.\.venv\Scripts\python.exe scripts\build.py
.\.venv\Scripts\python.exe scripts\check_windows.py "dist\windows\JAM Project Dashboard\JAM Project Dashboard.exe"
```

The last command uses a temporary profile on a separate Win32 desktop. It checks client hit testing, modified clicks, dialog ownership and close behavior. It does not switch desktops or send input to the user's desktop.

## Linux

Install Python with venv and the desktop dependencies for the chosen Qt platform plugin. On Ubuntu, the X11 plugin needs the XCB libraries including libxcb-cursor0, xkbcommon-x11 and OpenGL runtime libraries. A headless GUI check can use Xvfb with xauth.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-build.txt
export PYTHONPATH=src
.venv/bin/python -m unittest discover -s tests
.venv/bin/ruff check src scripts tests
.venv/bin/python src/main.py
.venv/bin/python scripts/build.py
"dist/linux/JAM Project Dashboard/JAM Project Dashboard"
```

Build on each target operating system. Use a Linux file system that supports symbolic links and executable modes when copying the Linux build. The build script creates a fresh staging folder, checks the layout, runs the packaged Git reader on a temporary repository, then installs the result under `dist/windows` or `dist/linux`. A previous build is preserved in `build`. The launcher and lowercase `app` folder are a unit. Verify a copy outside the checkout with a disposable account or profile before distributing it.

## Local distributable builds

From **Tools → Build Distributable**, choose **Selected Project** for the current project or **All Projects** for the entire scan, including projects hidden by a filter. Wait for scanning to finish first. The command creates local archives and does not publish, push, tag or call an AI service.

Review the path, commit and build commands for each checked project. Clear any you do not trust. Build scripts run with your account permissions and may download dependencies or run their own checks. The temporary checkout protects existing output from routine replacement and does not sandbox untrusted code. **Remember approval** is optional and applies to that path and commit only. Refresh with F5 after committing changes.

- Install Git and the project's own build tools on the host. Depending on the recipe these include PowerShell, PowerShell 7, Python, Bash or the .NET SDK. Tools must be on Dashboard’s PATH. Windows PowerShell steps request RemoteSigned for that process. Machine policies still apply.
- The Git worker recognizes specific pairs of platform scripts under scripts or tools and known Python build interfaces. See src/dashboard/recipes.py for the fixed commands. Scanning never runs them. Unsupported layouts and missing commits are skipped. No arbitrary command field is read from a project.
- Up to two projects build concurrently. Each uses a separate checkout of the approved local commit. For projects with a tracked JAM Themes.json, Dashboard copies the current source collection from assets or src/app/assets into the portable app before archiving. Other working tree changes are excluded. Commit code changes before building.
- Use **Build results** to return to a hidden queue. Select a project to see errors or open its output. **Open batch** shows the entire run. Each run gets a fresh directory under Distributables beside Dashboard’s settings. Windows creates ZIP files and Linux creates TAR.GZ files. Linux packages can still require system runtimes. Canceling leaves completed archives intact. Local archives do not replace distribution review or release checks.

## Automated checks and packages

Open Actions → Dashboard → Run workflow to check a development revision. Pull requests to main, pushes to main and the weekly Tuesday run also test and package both platforms. Weekly and manual runs report newer Python pins and action versions in the job summary. Review upgrades before changing pins. A separate Dependabot runner is intentionally avoided so that every job is gated on public repository visibility.

The workflows use standard hosted runners without Actions artifact uploads or remote caches. Development archives expire with the runner. To keep a local archive, run the platform build above, then run `python scripts/package.py` in the same virtual environment (use `xvfb-run -a python scripts/package.py` on headless Linux). Look in `dist/packages`. When replacing a manual image, review its content and metadata before updating its SHA-256 in the package script.

Only a newly pushed YYYYMMDD tag at the main tip starts publication. Use the local publication date after explicit release approval. Both jobs build the tagged revision and stage their tested archives on one draft. The final job checks both downloads, adds SHA256SUMS, publishes and rechecks the public downloads. A failed draft stays available for inspection. A failure after publication needs immediate review. Existing releases and moved tags require manual review for an in-place update. Never delete a tag or unrelated assets to retry.

## Design and testing

- Discovery treats project files as data. It scans at most 60,000 directory entries for up to 500 projects, then at most 10,000 entries and 400 text files per project. It reads up to 256 KiB per text file and 4 MiB in total per project. Code and Markdown extraction stops after the first 100 displayed tasks. The Python scanner uses the language tokenizer. Other languages use comment patterns.
- Up to three workers read projects at a time. The local Git reader runs in a child process with a four-second timeout. It does not invoke the Git CLI, update remotes or run configured filter commands. Personal configuration and some external Git metadata are skipped.
- The UI decodes local images on demand. Launcher discovery checks shallow build paths under `dist/windows` or `dist/linux` and the project root. Automatic detection requires native binaries. Manual choices allow any regular file under the project with the same containment and link checks. Moving a saved file must never silently select or start a replacement. Header validation helps avoid mistakes and does not establish trust.
- The installed `app/assets/JAM Themes.json` and the profile's `User Themes.json` are independent. Reopening the picker reloads both. A personal ID overrides the same ID in the installed file. Only imports create the personal collection. Removal edits the owning file, so always point `dashboard.theme_library.BUNDLED` at a disposable fixture in tests that remove defaults. The selection lives in `appearance.dat`. Old combined libraries are ignored.
- Test imports with current and legacy Theme Builder JSON, including a standalone theme and separate linked variants. Export a single theme, a linked pair and the whole collection. Verify them with Theme Builder, including extension fields and the case-sensitive top-level `Source`. Use a disposable profile for removal, restart, preview and contrast tests. The packaging check compares the extracted asset with the source and exercises a legacy upgrade.
- Launch confirmations default to on. Exercise the right-click menu and the opt-out with a disposable profile and harmless test binaries. Check that canceling leaves settings intact, opting out survives restart and validation still runs before launch.
- Test **Tools → Quick Launch** with Enter and Escape, and change or disable Ctrl+Alt+J in **Tools → Launcher settings**. Try a conflicting shortcut. Verify **Recently Launched** in Grid and List after restarting. Only successful process starts and desktop handoffs change the local launch time. Canceling, switching windows and failed launches must leave it unchanged.
- Test **Switch To** with a visible native app and a same-name executable elsewhere. Exercise **Launch another instance** from the launch menu. Windows checks the owning process image. Native X11 needs an EWMH window manager and XRes with local process IDs (libxcb-res.so.0). Global shortcuts use Windows hotkeys or X11 key grabs. Wayland uses the Tools menu and regular launch. Test optional tray hiding, restore and quit, including a session without a tray.
- Tests use disposable projects. Do not commit local settings, test outputs, live project data, keys, absolute personal paths, session data or screenshots from a real library. The four manual images are the only previews copied into the build.
- To refresh the manual images, set `PYTHONPATH` to `src` and run the environment's Python with `scripts/capture.py build/captures`. It creates synthetic repositories, inert program headers and a disposable profile, runs the dashboard in Blueberry dark mode and captures its widgets. Review all four PNG files and their metadata before copying the approved images to `docs/screenshots`. The example artwork belongs to the temporary fixtures.
- On Windows, check Personalization, text scaling, high contrast and keyboard focus. On Linux, check both X11 and Wayland where available. A virtual display does not test a physical desktop or compositor.
