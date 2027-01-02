# JAM Project Dashboard

## Overview

JAM Project Dashboard puts your local projects in one place. Browse screenshots, see what changed, find unfinished work and open a project or its built application.

The dashboard reads files on your computer. Scanning stays local and never runs project code. The optional GitHub release sort requests dates from GitHub after you enable access. You can use it without signing in.

![Dark dashboard showing six sample projects, their previews, Git status, tasks, activity and launch controls](docs/screenshots/overview.png)

## Getting Started

1. Open **JAM Project Dashboard**. The first scan checks common project locations under your home folder and Documents. When you run the dashboard from its own checkout or the build inside it, the scan also includes neighboring projects. The dashboard leaves itself out of the project list.
2. Choose **File → Manage folders** or press **Ctrl+O**. Add a project folder or a folder containing several projects. Choose **Apply**.
3. Wait for the Git checks to finish. Select a card to see its overview in the lower panel. Double-click the card or choose **Project → Project details** for the full view. Use **Back** or **Esc** to return.

Removing a folder from the list only stops scanning it. Your projects stay where they are. The dashboard saves your folder choices, favorites, sort order, view and launch choices in your local user account. Project descriptions, screenshots and task results stay in memory during use.

## How to Use

### Find a project

- Press **Ctrl+K** or **Ctrl+F** to search. Try a project name, language, branch, file path, description, latest commit or task. Press **Enter** to open the first match.
- Select the star on a project to add it to **Favorites**. Select it again to remove it.
- Choose **Git changes**, **Open tasks** or **Runnable** to narrow the list. Use the left toolbar or **View** to change sections. Choose **Folders** to browse by location.
- Sort by last activity, name, most tasks or Git changes. **Recently Launched** uses the last time Dashboard successfully started a program or handed a file to the desktop. Switching windows and editing files leave this local history unchanged. Switch between the grid and list with the buttons beside the sort menu. Narrow windows use cards to keep the controls visible.
- Choose **File → Refresh** or press **F5** after changing your files, building an app or fetching Git updates.
- Press **Ctrl+Q** to close the dashboard. If a scan is running, the dashboard waits for the active checks to stop.

### Work with the selected project

In **All projects**, use **Grid** for previews or **List** to compare more projects. In the lower panel, choose **Overview**, **Screenshots** or **Launch settings**. Use **Collapse panel** for more space and the same control to reopen it. Dashboard remembers this choice.

Choose **Last GitHub release** to sort by publication date, newest first. Published prereleases count. Projects without dates appear last. This is separate from commits and tags.

Before enabling access, note that Dashboard sends GitHub origin owner and repository names, including private names, to GitHub. It caches dates in memory for 30 minutes. Choose **Public releases only** or **Use existing GitHub sign-in**. The latter uses GH_TOKEN, GITHUB_TOKEN or GitHub CLI without saving the token. To turn requests off, open **Tools → GitHub release access** and choose **Off — stay offline**.

### Launch from the keyboard

While Dashboard is running, press **Ctrl+Alt+J** on Windows or X11, or choose **Tools → Quick Launch**. Type a project name, use the arrow keys to select a match and press **Enter**. Press **Esc** to dismiss the search.

Open **Tools → Launcher settings** to change or disable the shortcut. If another app uses it, choose a different combination. You can also enable **Minimize Dashboard to the tray after launch**. This starts off. When a tray is available, use the Dashboard icon to restore the window, open Quick Launch or quit.

### Change the appearance

The **sun** at the top right means light mode and the **moon** means dark mode. Click it to switch between the two versions of your theme. If you have no linked pair selected, the button switches to the opposite standard mode. Right-click or Shift-click it to restore **System Default** and follow your desktop again.

Open the **palette** beside it. The dashboard comes with 13 themes, each with a light and a dark version.

1. Each card shows a miniature Dashboard grid icon and **Launch** button in that theme’s colors. Use the sun or moon **on a card** to preview its other version. The dashboard keeps its current colors. A theme with just one version shows a fixed Light or Dark label.
2. Select the card to apply the displayed version immediately. The check mark identifies the applied version. The name at the bottom stays visible even when you preview its partner.
3. Choose **Done** or press **Esc** to close the picker. Your choice is saved. Each time you open the picker, linked cards start in the current light or dark mode.

![Blueberry Dark is selected in Color themes while the Banana card previews its light version](docs/screenshots/themes.png)

With the keyboard, use **Tab** to reach a preview button and **Space** to switch the preview. With a card focused, use the arrow keys, **Home** or **End** to select a card. **Enter** or **Space** applies the displayed version.

### Add, remove or share themes

Open the **palette** and choose **Add/remove themes**. Each light and dark version has its own row showing which file contains it.

- Choose **Add themes…** to import one or more JAM Theme Builder JSON files. The first import that adds a theme creates `User Themes.json` in your settings folder. The original files stay unchanged. The dashboard skips exact duplicates and IDs already in your personal file. Choose **Close** to return to the cards.
- Choose **Remove…**, then **Remove** to confirm. This edits the file shown on the row. Removing an installed theme affects everyone using that copy of the dashboard. Removing the active version restores **System Default**. Its partner remains available.
- Open **…** beside a version to export just that theme. For a linked pair you can also export both versions together or in separate files. **Export collection…** saves the entire library. Choose a new filename or an empty folder to avoid conflicts.

### Where your themes are saved

The picker combines two independent files into one alphabetical list. **System Default** comes first.

- **Installed themes** live in `app/assets/JAM Themes.json` beside the other program resources. To replace all installed themes, close the dashboard and replace this file with a different JAM collection. A fresh copy of the original file restores any installed themes you removed.
- **Personal themes** live in `User Themes.json` under `%LOCALAPPDATA%\JAM Project Dashboard` on Windows or `~/.config/JAM Project Dashboard` on Linux (under `$XDG_CONFIG_HOME` if set). They stay available when you replace or remove the installed file.

Two themes can have the same name. If a personal theme has the same ID as an installed theme, even with different capitalization, the personal one takes its place. Remove the personal version to see the installed one again.

The dashboard reads both files at startup and whenever you reopen **Color themes**. It leaves older combined libraries untouched and ignores them. If your selected theme is missing, the dashboard uses **System Default**. You can still switch between light and dark or import personal themes with no installed file.

### Review a project

![Project details for a sample monitor with a screenshot, latest Git commit, modified file count and three open tasks with sources](docs/screenshots/details.png)

**Screenshots** come from existing local PNG, JPEG and WebP files. For best results, put them in the project's `docs/screenshots` folder. Give the main image a name such as `overview.png`. Use the arrows to browse several images and select the image to enlarge it. The dashboard never starts a project to capture its screen.

**About** shows the first usable paragraph of the README, the project folder, recent file activity and the main language detected. The copy button copies the full folder path. The activity time on a card uses the newer of the last local commit and the latest relevant file change found by the scan.

**Git status** shows the branch, local changes and latest commit when available. A file with both staged and unstaged edits can count in both groups. A new folder can count as one untracked item. Ahead and behind counts compare against your last local copy of the upstream branch. Fetch updates in your usual Git app, then refresh the dashboard.

**Open tasks** shows unchecked Markdown checklist items and TODO or FIXME comments with the file and line number. These are clues from your files. They can include reminders that are already out of date. A zero count means the scan found no matching items in the files it checked.

### Open a folder or run a program

Select the folder path on a card or list row to open the project in your file manager. If the path starts with `...`, only the end fits. Hover over it to see the full path. In project details, select **Folder**.

Choose **Switch To** to activate a matching running application. Use the drop-down beside it and choose **Launch another instance** to start it again. Dashboard looks for a desktop window owned by the exact executable. Scripts, documents and background processes may have no matching window.

Choose **Launch** to review the file and its location. **Only open files and programs you trust.** The dashboard asks by default, with **Cancel** selected.

![Launch confirmation showing the sample program, working folder and unchecked option to skip future confirmations](docs/screenshots/launch.png)

To skip this question for **all projects**, check **Don’t ask again for any project** and confirm with **Launch**. The setting lasts across restarts. Canceling or closing the question keeps confirmations on. To restore them, right-click any **Launch** or **Set up** button and select **Ask before launching**. Scanning and editing paths never start programs.

### Change a project's launch path

1. Right-click **Launch** on a card, in the list or in project details. Choose **Edit path…**. You can also focus the button and press **Shift+F10**. If you see **Set up**, select it to open the same settings.
2. Review the current path. Pick a detected build or choose **Browse** to select any regular file inside the project. You can choose a Windows .exe, .bat or .cmd file, a Linux executable or a document that opens with its usual application. Automatic detection looks only for native programs.
3. Choose **Save** to remember this program for just this project. Choose **Cancel** to leave the path unchanged. To return to the suggested build, select **Automatic detection** and save.

If a rebuild moves the saved file, open **Launch settings**. Check the suggested replacement, choose **Select suggestion** and review the full path before choosing **Save**. If there is no suitable match, choose **Browse**. Saving a path never starts the app.

## System Requirements

- A 64-bit Windows or Linux computer with a graphical desktop. Use a build made for your operating system and processor.
- Read access to local project folders. Git information requires a readable Git working tree. The portable builds include the Git reader and Python runtime.
- On Linux, a compatible desktop runtime for Qt 6 and an X11 or Wayland session. On Wayland, use Quick Launch from Tools and switch windows through the desktop. X11 window switching needs a compatible window manager and the XRes library (libxcb-res.so.0).

## Installation

Open the [latest JAM Project Dashboard release](https://github.com/JramJAM/Project-Dashboard/releases/latest). Under **Assets**, choose the **JAM-Project-Dashboard-Windows** ZIP file or the **JAM-Project-Dashboard-Linux** TAR.GZ file. Skip the source code archives. Extract the whole folder to a location where you can run programs and edit the installed themes.

- **Windows** — Open **JAM Project Dashboard.exe**.
- **Linux** — Open **JAM Project Dashboard**. The launcher must have permission to run.

Keep the lowercase `app` folder beside the launcher. It contains the program's supporting files, including this guide and its screenshots. To update, close the dashboard and use the complete new folder. The new folder replaces the installed themes, so save a copy of any edits to `JAM Themes.json` first. Your preferences and personal themes are stored separately.

## Troubleshooting

| Problem | What to try |
| --- | --- |
| A project is missing | Check **Manage folders**, clear the search and select **All projects**. Add the project folder directly. The scan looks up to four levels deep for Git, a README, common project files or recognized starting files. It skips linked folders, build output and dependency folders. |
| A scan looks incomplete | Open **Scan notes** if shown and read the notes on the project. A scan can find up to 500 projects. Very large folders and files are checked only in part. Try a smaller folder. |
| A preview is missing | Check the image opens locally. Use a PNG, JPEG or WebP file of at most 16 MiB and 22 million pixels. The dashboard keeps up to 12 previews per project. |
| A theme is missing | Choose a valid JAM Theme Builder JSON file up to 16 MiB. Older version 2 files also work. Check both versions of a linked card. If another window changed a file, reopen **Color themes** before trying again. If one file is damaged, the other still works. |
| My colors do not appear | System high contrast takes priority. When you leave high contrast, the dashboard restores your choice. |
| Git is unavailable or looks different | Refresh and check the repository in your Git app. A slow query, unusual repository layout or external configuration can prevent a check. Personal Git settings and filters may give different results in other tools. |
| Release dates are missing | Check the GitHub origin, your access and your connection. GitHub rate limits can delay updates. Cached dates may still appear. |
| A launch fails | Check the file still exists inside the project and matches this operating system. Choose it again in **Launch settings**. Avoid symbolic links and junctions. For documents, check your default application. |
| The app will not open | Restore the complete matching `app` folder beside the launcher. On Linux, check execute permission and your desktop's Qt runtime requirements. |

The project uses the [MIT License with Commons Clause v1.0](LICENSE). See the [third-party notices](THIRD-PARTY-NOTICES.txt) for included components.
