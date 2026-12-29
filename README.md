# JAM Project Dashboard

## Overview

JAM Project Dashboard puts your local projects in one place. Browse screenshots, see what changed, find unfinished work and open a project or its built application.

The dashboard reads files on your computer. It does not upload your projects, contact Git hosting services or run project code during a scan. You can use it without signing in.

![Dark dashboard showing six sample projects, their previews, Git status, tasks, activity and launch controls](docs/screenshots/overview.png)

## Getting Started

1. Open **JAM Project Dashboard**. The first scan checks common project locations under your home folder and Documents. When you run the dashboard from its own checkout or the build inside it, the scan also includes neighboring projects. The dashboard leaves itself out of the project list.
2. Choose **Manage folders** or press **Ctrl+O**. Add a project folder or a folder containing several projects. Choose **Apply**.
3. Wait for the Git checks to finish. Select a project name or preview to see its details. Use **Back** or **Esc** to return.

Removing a folder from the list only stops scanning it. Your projects stay where they are. The dashboard saves your folder choices, favorites, sort order, view and launch choices in your local user account. Project descriptions, screenshots and task results stay in memory during use.

## How to Use

### Find a project

- Press **Ctrl+K** or **Ctrl+F** to search. Try a project name, language, branch, file path, description, latest commit or task. Press **Enter** to open the first match.
- Select the star on a project to add it to **Favorites**. Select it again to remove it.
- Choose **Git changes**, **Open tasks** or **Runnable** to narrow the list. The numbers in the sidebar count projects. Choose a folder to see projects under it.
- Sort by last activity, name, most tasks or Git changes. Switch between the grid and list with the buttons beside the sort menu. Narrow windows use cards to keep the controls visible.
- Choose **Refresh** or press **F5** after changing your files, building an app or fetching Git updates.
- Press **Ctrl+Q** to close the dashboard. If a scan is running, the dashboard waits for the active checks to stop.

### Change the appearance

Use the two buttons at the top left to change the dashboard’s appearance. The **sun** means light mode and the **moon** means dark mode. Select that button to switch to the opposite standard mode, even when you are using a custom theme. Choose the **palette** and then **System Default** to follow your desktop again.

The palette starts with **System Default**. To add colors of your own, use a version 2 JSON theme or collection exported from JAM Theme Builder.

1. Open the **palette**, choose **Add/remove themes**, then **Add themes…** and select one or more JSON files.
2. Choose **Back**. Select a preview to apply its colors immediately. You can also use the arrow keys to try themes.
3. Choose **Done** when you are happy with the colors. The dashboard remembers your selection and keeps local copies of the imported themes.

![Color themes showing System Default and four example imports with five swatches each. Tidepool is selected.](docs/screenshots/themes.png)

To remove a copy, choose **Add/remove themes**, **Remove** and **Confirm remove**. Removing the active theme returns you to **System Default**. Your original files stay intact.

### Review a project

![Project details for a sample monitor with a screenshot, latest Git commit, modified file count and three open tasks with sources](docs/screenshots/details.png)

**Screenshots** come from existing local PNG, JPEG and WebP files. For best results, put them in the project's `docs/screenshots` folder. Give the main image a name such as `overview.png`. Use the arrows to browse several images and select the image to enlarge it. The dashboard never starts a project to capture its screen.

**About** shows the first usable paragraph of the README, the project folder, recent file activity and the main language detected. The copy button copies the full folder path. The activity time on a card uses the newer of the last local commit and the latest relevant file change found by the scan.

**Git status** shows the branch, local changes and latest commit when available. A file with both staged and unstaged edits can count in both groups. A new folder can count as one untracked item. Ahead and behind counts compare against your last local copy of the upstream branch. Fetch updates in your usual Git app, then refresh the dashboard.

**Open tasks** shows unchecked Markdown checklist items and TODO or FIXME comments with the file and line number. These are clues from your files. They can include reminders that are already out of date. A zero count means the scan found no matching items in the files it checked.

### Open a folder or run a program

Select the folder path on a card or list row to open the project in your file manager. If the path starts with `...`, only the end fits. Hover over it to see the full path. In project details, select **Folder**.

Choose **Launch** to review the program and working folder. **Only launch software you trust.** The dashboard asks by default, with **Cancel** selected.

![Launch confirmation showing the sample program, working folder and unchecked option to skip future confirmations](docs/screenshots/launch.png)

To skip this question for **all projects**, check **Don’t ask again for any project** and confirm with **Launch**. The setting lasts across restarts. Canceling or closing the question keeps confirmations on. To restore them, right-click any **Launch** or **Set up** button and select **Ask before launching**. Scanning and editing paths never start programs.

### Change a project's launch path

1. Right-click **Launch** on a card, in the list or in project details. Choose **Edit path…**. You can also focus the button and press **Shift+F10**. If you see **Set up**, select it to open the same settings.
2. Review the current path. Pick a detected build or choose **Browse** to select a Windows executable or Linux executable binary inside the project.
3. Choose **Save** to remember this program for just this project. Choose **Cancel** to leave the path unchanged. To return to the suggested build, select **Automatic detection** and save.

## System Requirements

- A 64-bit Windows or Linux computer with a graphical desktop. Use a build made for your operating system and processor.
- Read access to local project folders. Git information requires a readable Git working tree. The portable builds include the Git reader and Python runtime.
- On Linux, a compatible desktop runtime for Qt 6 and an X11 or Wayland session. The file manager action uses your desktop's folder handler.

## Installation

If you have a built copy, keep the entire **JAM Project Dashboard** folder together. Place it in a location you can read and run programs from.

- **Windows** — Open **JAM Project Dashboard.exe**.
- **Linux** — Open **JAM Project Dashboard**. The launcher must have permission to run.

Keep the lowercase `app` folder beside the launcher. It contains the program's supporting files, including this guide and its screenshots. To update, close the dashboard and use the complete new folder. Your preferences are stored separately.

## Troubleshooting

| Problem | What to try |
| --- | --- |
| A project is missing | Check **Manage folders**, clear the search and select **All projects**. Add the project folder directly. The scan looks up to four levels deep for Git, a README, common project files or recognized starting files. It skips linked folders, build output and dependency folders. |
| A scan looks incomplete | Open **Scan notes** if shown and read the notes on the project. A scan can find up to 500 projects. Very large folders and files are checked only in part. Try a smaller folder. |
| A preview is missing | Check the image opens locally. Use a PNG, JPEG or WebP file of at most 16 MiB and 22 million pixels. The dashboard keeps up to 12 previews per project. |
| A theme is missing | Check that the file is a JAM version 2 JSON export of at most 2 MiB. The dashboard skips themes already in your library and stores up to 256 themes. The pictured examples are sample imports. |
| The sun or moon is unavailable | Windows contrast themes take priority. When you leave high contrast, the dashboard restores your choice. |
| Git is unavailable or looks different | Refresh and check the repository in your Git app. A slow query, unusual repository layout or external configuration can prevent a check. Personal Git settings and filters may give different results in other tools. |
| A launch fails | Check the file still exists inside the project and matches this operating system. Choose it again in **Launch settings**. Scripts, shortcuts, symbolic links and junctions are unsupported. |
| The app will not open | Restore the complete matching `app` folder beside the launcher. On Linux, check execute permission and your desktop's Qt runtime requirements. |

The project uses the [MIT License with Commons Clause v1.0](LICENSE). See the [third-party notices](THIRD-PARTY-NOTICES.txt) for included components.
