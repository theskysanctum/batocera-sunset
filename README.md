# Sunset - add-ons app for Batocera

Sunset is a Pygame app for Batocera 44 that downloads and installs add-ons.
It runs from the **Ports** menu in EmulationStation, like a game.

Add-ons are sorted into categories. Our own add-ons are built in, and you can
add GitHub repositories as extra add-ons with an `owner/repo` option.

Each add-on has a card with an **INSTALLED** / **NOT INSTALLED** badge and an
**Install** / **Update** button. Installed SkyDisc also has a **Remove** button.
Sunset downloads or removes the add-on, shows a progress bar, and tells you
when to restart EmulationStation.

## Night Sky look

Sunset uses the same parts as the Night Sky theme:

- **Background:** the theme's own `pixel-gradient.png` (`background.png` in the
  app folder).
- **Palette:** night, panel, ink, soft, muted, cyan, gold, orange and pink.
- **Fonts:** Outfit ExtraBold and Bold, DM Sans Medium and Bold (same files).
- **Selection:** the gold to orange to pink gradient bar, with night text.
- **Panels:** dark glass fill with alpha F2, a light line border and round
  corners. Dialog titles use DM Sans Bold in cyan, like the theme menus.
- **Icons:** pixel icons for SkyDisc, Night Sky and GDL, and a warm pixel
  spark for the Sunset name and GitHub repo add-ons. The spark is the shape
  of the Night Sky wordmark spark.
- **Help bar:** cyan key chips with light uppercase labels.

The Ports list image is made from the same background, icons, fonts and
palette.

## Categories and built-in add-ons

| Category | Add-on | What it does | Source |
| --- | --- | --- | --- |
| **Discs & Drives** | **SkyDisc** | Disc loader and disc builder. Adds the SkyDisc system, a drive scanner, a disc builder and the Xbox ISO tool `extract-xiso`. | `https://github.com/theskysanctum/batocera-skydisc` (GitHub archive) |
| **Themes** | **Night Sky** | A dark theme for Batocera 44: flat Carbon-style system row on a pixel gradient, clean game list, themed menus, 261 platform logos and 13 automatic collection logos. | `https://theskysanctum.com/batocera/night-sky/night-sky.zip` |
| **Game Downloads** | **GDL** | Games downloader for Batocera with a Night Sky interface. Adds the GDL port to the Ports menu. | `https://github.com/theskysanctum/GDL` (GitHub archive) |

SkyDisc does not use an installer script. Sunset downloads the SkyDisc archive
from GitHub, unpacks it and copies the overlay itself.

GDL is installed straight from its GitHub archive. Sunset downloads the
`tar.gz` archive for the `main` branch, checks it, and copies only `ports/GDL`
and `ports/images/GDL.png` into `<userdata>/roms/ports`. It keeps your other
ports, images and videos. It sets `.sh` files and the bundled helpers in
`assets/progs/` executable, replaces the `GDL` folder and image on update, and
adds or updates a GDL entry in `<userdata>/roms/ports/gamelist.xml` while
keeping other entries and comments. If that gamelist is not valid XML, Sunset
leaves it alone and logs a warning. A failed update keeps the old GDL files.

Built-in categories show first in the order above. Other categories show after
them, sorted by name. A category with no add-ons is not shown.

After an install, Sunset sets the badge:

- **SkyDisc** is installed when `system/skydisc/bin/skydisc-scan` and
  `system/configs/emulationstation/es_systems_skydisc.cfg` exist.
- **Night Sky** is installed when `themes/Night Sky/theme.xml` exists.
- **GDL** is installed when `roms/ports/GDL/GDL.sh` exists.
- A **GitHub repo** is installed when its install marker file exists at
  `system/sunset/installed/<owner>__<repo>.installed`.

## Add a GitHub repo to a category

Use the `--add-repo` option with `owner/repo` and a category:

```sh
python3 /userdata/roms/ports/.data/sunset/sunset_ui.py \
  --add-repo owner/repo --category "Themes"
```

`https://github.com/owner/repo` and a `.git` suffix also work. Without
`--category`, the repo goes into **Other**. If the category name matches a
built-in category (`Themes`, `Discs & Drives`, `Game Downloads`), the repo joins
that category.
Any other name makes a new category.

Sunset asks the GitHub API for the repo name, description and default branch,
then saves the entry in `<userdata>/system/sunset/repos.json`. If the API is
not reachable, the card uses the repo name and the install tries the `main`
and `master` branches.

Remove a repo from the catalog:

```sh
python3 /userdata/roms/ports/.data/sunset/sunset_ui.py --remove-repo owner/repo
```

This only changes the catalog. It does not remove installed files or run the
repo's `uninstall.sh`.

You can also edit `repos.json` yourself:

```json
{
  "repos": [
    {
      "repo": "owner/repo",
      "category": "Tools",
      "name": "My Tool",
      "description": "What the add-on does.",
      "branch": "main"
    }
  ]
}
```

`repo` and `category` are enough. `name`, `description` and `branch` are
optional. Restart Sunset to see changes in the app.

### What a GitHub repo needs

- An `install.sh` file at the root of the repository.
- The repo archive comes from GitHub (`codeload.github.com`) for the default
  branch. Sunset downloads it to a temporary folder, rejects unsafe paths and
  links, and runs `sh install.sh` in the repo root.
- Sunset passes `--userdata DIR` when the userdata folder is not `/userdata`.
  The script should honor it so test folders work.
- Exit code 0 means success. Sunset then writes the install marker and logs
  the script output. A non-zero exit shows the last `ERROR` line in the app.
- The repo name and `owner/repo` show on the card. The tag line reads
  `GITHUB · OWNER/REPO`.
- Optional: an `uninstall.sh` file at the root of the repository. Sunset runs
  it when you uninstall Sunset. See "Uninstall a GitHub repo add-on" below.
- Install files stay where the script puts them. If the repo has no
  `uninstall.sh`, or if its uninstall script fails, the files stay when Sunset
  is uninstalled.

### Uninstall a GitHub repo add-on

A GitHub repo add-on can include an optional `uninstall.sh` file at the root
of the repository. `sh install.sh uninstall` runs it before it deletes Sunset.
Removing a repo from the catalog with `--remove-repo` does not run the script
and does not remove files.

The uninstall contract for repos:

- Sunset runs `uninstall.sh` only for repos with an install marker in
  `<userdata>/system/sunset/installed/`. The marker holds the repo name and the
  branch that Sunset installed from.
- Sunset downloads the repo archive for that branch again from GitHub
  (`codeload.github.com`), so the computer needs internet access.
- Sunset checks the archive with the same rules as the install: no absolute
  paths, no `..` paths and only regular files and folders. It rejects links
  and other special entries. It does not unpack a rejected archive and does
  not run a script from it.
- Sunset unpacks the archive into a temporary folder and runs
  `sh uninstall.sh` from the repo root there. The script runs from that fresh
  copy, not from the installed files. Use the userdata path to find the files
  to remove.
- Sunset passes `--userdata DIR` when the userdata folder is not `/userdata`.
  The script must honor it, as `install.sh` does.
- The script output goes to `<userdata>/system/logs/sunset.log`.
- Exit code 0 means success. Sunset prints
  `Removed GitHub repo add-on owner/repo.`
- A non-zero exit code or a timeout (5 minutes) prints a warning. The files
  stay, and Sunset continues with the next add-on and with its own removal.
- If the repo has no `uninstall.sh`, Sunset prints a note that its files stay.
  If the download fails, Sunset prints a warning and the files stay.
- `uninstall.sh` runs with the same rights as `install.sh`. Add only repos that
  you trust.

## Install on Batocera

You need Batocera 44, internet access and root SSH (or the xterm from the
system menu). Batocera includes Python 3 and pygame 2.5.2.

### One-line install

On Batocera (SSH, or F1 -> Applications -> xterm), run:

```sh
curl -fsSL https://theskysanctum.com/batocera-sunset/install.sh | sh

# remove it again
curl -fsSL https://theskysanctum.com/batocera-sunset/install.sh | sh -s -- uninstall
```

This URL serves the `install.sh` of the `theskysanctum/batocera-sunset` repository
through GitHub Pages (branch `main`, root folder). The repository is public. The same file is also at
`https://raw.githubusercontent.com/theskysanctum/batocera-sunset/main/install.sh`.
When the script is piped, it downloads the overlay archive
(`https://codeload.github.com/theskysanctum/batocera-sunset/tar.gz/refs/heads/main`),
unpacks it into a temporary folder and installs from there. To use another
source, set `SUNSET_REPO_OWNER`, `SUNSET_REPO_NAME`, `SUNSET_REPO_BRANCH`,
`SUNSET_REPO_SUBDIR` (folder inside the repository; empty for the root) or
`SUNSET_ARCHIVE_URL` (a tar.gz URL). The script works with `sh` and `bash`.

### From a copy on the device

From a copy of this folder on Batocera (for example `/userdata/batocera-sunset`):

```sh
sh install.sh
```

The installer copies these files:

- `/userdata/roms/ports/Sunset.sh` - the port launcher
- `/userdata/roms/ports/.data/sunset/` - the app, background, fonts and
  licence files
- `/userdata/roms/ports/images/sunset.png` - the Ports list image

It also adds one `<game>` entry for the port to
`/userdata/roms/ports/gamelist.xml`. Other entries in that file stay as they
are. If the file is not valid XML, the installer leaves it alone and prints a
warning. At the end it asks EmulationStation to reload its game lists when
EmulationStation is idle (best effort, through `http://127.0.0.1:1234`).

Then open **Ports** in EmulationStation and start **Sunset**.
If the port does not show, update the Ports game list or restart
EmulationStation.

Test folder or different userdata path (local copy or piped):

```sh
sh install.sh --userdata /path/to/test-userdata
curl -fsSL https://theskysanctum.com/batocera-sunset/install.sh | sh -s -- --userdata /path/to/test-userdata
```

The `--userdata` mode works on any Linux system, including WSL. It skips the
system service setup for SkyDisc and the SkyDisc logo step, because the target
is not the running Batocera `/userdata` with its built-in themes.

### Remove

```sh
sh install.sh uninstall
```

This removes the port, the app files, the image and the gamelist entry. It also
removes installed add-ons:

- SkyDisc: stops and disables `skydisc_loader` on Batocera, cleans leftover
  mounts, BIOS leftovers and theme copies, and removes the SkyDisc files. This
  is the same as **Remove SkyDisc** in the app.
- Night Sky: removes `<userdata>/themes/Night Sky`.
- GDL: removes `<userdata>/roms/ports/GDL`, `<userdata>/roms/ports/images/GDL.png`,
  its gamelist entry and `<userdata>/saves/ports/gdl` (catalog, settings, logs and
  API key files). Downloaded games in `<userdata>/roms/<system>` stay.

For each installed GitHub repo add-on, Sunset downloads its repo archive and
runs its optional `uninstall.sh` (see "Uninstall a GitHub repo add-on" above).
It prints a warning if the script fails or the repo cannot be reached. Then it
removes Sunset's GitHub repo records (`<userdata>/system/sunset`, including
`repos.json` and install markers). Files from a repo without `uninstall.sh`,
or from a repo whose uninstall script fails, stay. Other ports, themes and
gamelist entries stay. If the gamelist has no entry for the port, the file is
left as it is (and no gamelist is created). When piped, `uninstall` does not
download the Sunset archive. It downloads a GitHub repo archive only when an
install marker for that repo exists.

## Use the app

The screen is a 1280x720 logical surface. By default it starts fullscreen with
`pygame.FULLSCREEN | pygame.SCALED`, so it fills the Batocera screen on 720p,
1080p and 4K. Use `--windowed` to start in a 1280x720 window.

| Action | Keyboard | Gamepad | Mouse |
| --- | --- | --- | --- |
| Choose an add-on | Up / Down or W / S | D-pad up / down or left stick | Click a card |
| Scroll the list | - | - | Mouse wheel |
| Install or update | Enter or Space | A | Click the Install button |
| Remove SkyDisc (when installed) | Delete | X | Click the Remove button |
| Confirm remove | Enter or Space | A | Click Remove |
| Cancel remove | Esc or Backspace | B | Click Cancel |
| Close a result dialog | Enter, Space or Esc | A or B | Click anywhere |
| Quit | Esc or Backspace | B, Back or Start | Window close |

The list shows category headers and cards. When the list is longer than the
screen, it scrolls to keep the selected card in view.

Input is ignored while an install or removal runs. After an install, the
result dialog gives a short note: for SkyDisc, restart EmulationStation or
reboot if the SkyDisc system does not show; for Night Sky, restart
EmulationStation or pick Night Sky in **User Interface Settings > Theme Set**;
for a GitHub repo, a general restart note.

### Remove SkyDisc

When SkyDisc is installed, its card shows a **Remove** button. Choose it with
the mouse, or press **Delete** on the keyboard or **X** on the gamepad. Sunset
asks for confirmation first. Choose **Remove** to continue or **Cancel** to keep
SkyDisc.

Removal stops and disables `skydisc_loader` on Batocera, unmounts leftover
`/media/skydisc-sr*` optical mounts, runs the SkyDisc BIOS cleanup helper,
removes an old SkyDisc `theme.xml` and old Carbon theme wrapper, removes the
SkyDisc-installed logo copies recorded at install (only if unchanged), saves
the Batocera overlay if built-in theme files changed, deletes `system/skydisc`, the service
file, `es_systems_skydisc.cfg`, and the `.keep`, `*.skydisc` and temporary
theme files in `roms/skydisc`. The `roms/skydisc` folder is removed only when
it is empty, so your own files there stay. On Batocera it asks EmulationStation
to reload game lists. A custom `theme.xml` and your own logo files are left
alone.

You can also remove SkyDisc from the command line:

```sh
python3 /userdata/roms/ports/.data/sunset/sunset_ui.py --remove-addon skydisc
```

Command line options (and environment variables):

```sh
python3 sunset_ui.py [--windowed] [--userdata DIR] [--base-url URL]
                     [--add-repo OWNER/REPO] [--category NAME]
                     [--remove-repo OWNER/REPO] [--remove-addon KEY]
```

- `--userdata DIR` or `SUNSET_USERDATA` - userdata folder (default `/userdata`)
- `--base-url URL` or `SUNSET_BASE_URL` - site base URL (default `https://theskysanctum.com`)
- `--windowed` - use a window instead of fullscreen
- `--add-repo OWNER/REPO`, `--category NAME` - add a GitHub repo and exit
- `--remove-repo OWNER/REPO` - remove a GitHub repo and exit
- `--remove-addon KEY` - remove an add-on and exit (currently SkyDisc: `skydisc` or `SkyDisc`)

The port launcher passes on any arguments it gets. For tests and mirrors,
`SUNSET_GITHUB_API` and `SUNSET_GITHUB_CODELOAD` can point at other GitHub API
and archive base URLs. SkyDisc uses `SUNSET_SKYDISC_ARCHIVE_URL` if set (else
the SkyDisc repo archive under `SUNSET_GITHUB_CODELOAD`). The Xbox ISO tool uses
`SUNSET_XISO_URL` and `SUNSET_XISO_SHA256`; `SUNSET_SKIP_XISO=1` skips it.
GDL uses `SUNSET_GDL_ARCHIVE_URL` (or `SUNSET_GDL_URL`) if set (else the GDL
repo archive under `SUNSET_GITHUB_CODELOAD`). The
SkyDisc logo step reads `SUNSET_THEMES_DIR` for the Batocera built-in themes
folder. Sunset calls `batocera-save-overlay` only when userdata is `/userdata`,
or when `SUNSET_SAVE_OVERLAY` points at a command (for tests). For tests,
`SUNSET_BATOCERA_SERVICES`, `SUNSET_ES_URL` and `SUNSET_MEDIA_DIR` point at a
fake service command, a fake EmulationStation and a fake media folder.

## Safety and logs

- Downloads go to a temporary folder first. Night Sky is unpacked in a staging
  folder and only replaces the old theme when every file is in place. A failed
  update keeps the old theme.
- The Night Sky ZIP must contain `README.txt` and `Night Sky/theme.xml`, and
  only files under `Night Sky/`. Absolute paths, `..` paths and other files are
  rejected.
- A GitHub archive (repo add-ons, the SkyDisc archive and the GDL archive) is
  rejected if any path is absolute or has `..`, or if it has anything other
  than regular files and folders (links, devices and so on are rejected)
  before anything is written.
- GDL is installed from its GitHub archive with no installer script. Sunset
  checks the archive has `ports/GDL/GDL.sh`, copies only `ports/GDL/` and
  `ports/images/GDL.png` (the rest of the repo is skipped), and unpacks into
  `<userdata>/roms/ports/.gdl-staging`. It moves the old `GDL` folder and image
  to `.gdl-old` and replaces them only when every file is in place. A failed
  update keeps the old GDL files and image. Other ports, images and videos
  stay, and the GDL gamelist entry uses `./GDL/GDL.sh` and `./images/GDL.png`.
- SkyDisc is installed from its GitHub archive with no installer script.
  Sunset checks the archive has the expected overlay files, runs the old BIOS
  cleanup helper if one is there, replaces `<userdata>/system/skydisc`, copies
  `skydisc_loader`, `es_systems_skydisc.cfg` and `roms/skydisc/.keep`, and sets
  the file modes. On Batocera (userdata is `/userdata` and `batocera-services`
  exists) it stops, enables and starts `skydisc_loader` and asks
  EmulationStation to reload game lists. Off Batocera that step is skipped.
- SkyDisc removal runs the same checks in reverse: it stops and disables
  `skydisc_loader`, releases leftover optical mounts, runs the BIOS cleanup
  helper, removes old SkyDisc theme files and recorded unchanged logo copies,
  deletes the SkyDisc files and asks EmulationStation to reload. A failure to stop or
  disable the service is logged as a warning; the file removal continues.
- SkyDisc is theme-agnostic. Sunset does not write
  `<userdata>/roms/skydisc/theme.xml`; it removes an old SkyDisc-made file of
  that name and the old Carbon wrapper under
  `<userdata>/system/configs/emulationstation/themes/es-theme-carbon`.
  EmulationStation then uses the selected theme for SkyDisc. Sunset copies the
  SkyDisc logos (`skydisc.svg`, `skydisc-w.svg`, `skydisc.png`,
  `skydisc-w.png`) into the logo folder of each installed theme under
  `<userdata>/themes`, the Batocera theme folder
  (`/usr/share/emulationstation/themes`) and
  `<userdata>/system/configs/emulationstation/themes`. It finds a theme's logo
  folder by the system logo files in it, so Carbon, Clean UI, Night Sky and
  other themes keep their own layout and colors and show the SkyDisc logo in
  SVG or PNG folders. Existing logo files and custom `skydisc` logos are left
  alone. SkyDisc only adds logo files: it does not change a theme's
  `theme.xml`, view files or layout, and it does not change EmulationStation
  view settings. Night Sky includes its own copy of `skydisc.svg`; SkyDisc
  leaves that file unchanged while the selected theme keeps its view type and
  layout. SkyDisc records the files it copies in
  `<userdata>/system/skydisc-theme-copies.json`; removal deletes only recorded
  copies that are still unchanged, so a theme's own logo or an edited file
  stays. A custom `theme.xml` in `roms/skydisc` is left alone with a warning.
  If a theme has no system-logo folder, EmulationStation shows the SkyDisc name
  as text. For logo copies in the system theme folder, Sunset runs
  `batocera-save-overlay` so the change survives reboot; a failure is logged
  as a warning and the install or removal continues.
- `extract-xiso` is downloaded from its pinned GitHub release and checked with
  SHA-256 before it goes into `system/skydisc/bin/`. If the download or check
  fails, Sunset logs a warning and the SkyDisc install still succeeds. Sunset
  also logs whether `chdman` was found.
- Repo add-ons run their downloaded `install.sh` with `sh` and get
  `--userdata DIR` when the userdata folder is not `/userdata`. The script
  output goes to the log.
- Log file: `/userdata/system/logs/sunset.log`. It holds every install start,
  SkyDisc setup steps, repo installer output, finished installs, catalog
  changes and errors. No download progress is logged.

## Files

```
overlay/roms/ports/Sunset.sh                  Port launcher (runs the app)
overlay/roms/ports/.data/sunset/
  sunset_core.py                              Add-ons, categories, downloads, checks, log
  sunset_ui.py                                Pygame UI, input, scrolling, worker thread, CLI
  background.png                              Night Sky pixel gradient (from the theme)
  fonts/                                      Outfit + DM Sans fonts and OFL licences
overlay/roms/ports/images/sunset.png          Ports list image (640x480)
install.sh                                    Port installer (local copy or one-line piped use)
tools/make_port_image.py                      Makes the Ports list image (pygame only)
tests/test_port.py                            Unit and UI tests
```

The UI fonts are under the SIL Open Font License (see `fonts/OFL-*.txt`).
`background.png` is the Night Sky theme background (same image).

## Tests

Tests run on Linux (WSL is fine) with Python 3 and pygame, using a dummy SDL
video driver. They start a local HTTP server with a fake SkyDisc archive and
`extract-xiso` ZIP, a small theme ZIP, a fake GDL archive, a Sunset archive
for the piped installer, and a fake GitHub API and archive server, so they do
not need the internet.

```sh
python3 -m unittest discover -s tests -v
```

The tests cover:

- core: all built-in installs, progress callbacks, updates, bad HTTP status,
  unreachable server, bad ZIP files, ZIP-slip paths, failed update keeps the
  old theme, unknown add-on, SkyDisc removal
- GDL install: download of the GitHub archive URL and the override variables,
  unpack of only `ports/GDL` and `ports/images/GDL.png` (repo README, gamelist,
  video, other ports, Windows files skipped), file and folder modes including
  scripts and bundled helpers, other ports/images/videos kept, gamelist entry
  added or updated with comments and other entries kept, new gamelist created,
  invalid gamelist left alone, update replaces the `GDL` folder and image
  without duplicate entries, failed update keeps the old install, and bad
  archives (HTTP error, not a tar.gz, unsafe path, link, missing `GDL.sh`)
  rejected before any files are written
- SkyDisc direct install: archive download without any `install.sh` request,
  file copy and modes, old files replaced, BIOS cleanup helper, theme-agnostic
  logo copies in fake Carbon, Clean UI and Night Sky theme folders (SVG and
  PNG folders, logo folder discovery, regional and non-logo folders skipped),
  old SkyDisc theme override and Carbon wrapper removed, existing and custom
  logos kept, theme `theme.xml`, view files and view settings unchanged,
  custom `theme.xml` kept with a warning, fake overlay save command
  called and failure warning, service stop, enable and start plus
  EmulationStation reload on a fake Batocera setup, service failure,
  `extract-xiso` install with checksum, wrong checksum, missing or bad XISO
  download, skip flag, no overlay folder, missing file, unsafe path; removal
  of files, old theme override, wrapper, built-in and user theme logo copies
  recorded by SkyDisc, edited and pre-existing logos left alone, overlay save
  on removal, and BIOS helper, custom theme and files left alone, service
  stop and disable plus EmulationStation reload, optical mount cleanup,
  service failure warning, unsupported and unknown add-ons
- repo add-ons: built-in categories, `owner/repo` parsing, adding repos to
  built-in and new categories, metadata fetch and fallback, installing a
  GitHub repo, `master` branch fallback, installer failure, missing
  `install.sh`, unsafe and symlink archives, missing repo, removal, bad
  `repos.json`
- installer: shell syntax, Batocera-only guard, local copy and modes, gamelist
  merge without duplicates, invalid gamelist left alone, uninstall removes
  built-in add-ons, GDL and GitHub repo records while other ports, themes and
  gamelist entries stay, optional repo `uninstall.sh` success, missing script
  keeps files, script failure warning, unsafe, symlink and missing archives
  rejected, invalid marker skipped, repo without marker not downloaded, piped
  install from an archive URL, piped uninstall without download, piped
  download error and bad archive, port launcher starts the app, CLI
  `--add-repo`, `--remove-repo` and `--remove-addon`
- UI: category headers, keyboard, gamepad hat/axis/buttons, mouse, scrolling
  with mouse wheel and keyboard, installing a repo card and the GDL card,
  busy state ignores input, done and error dialogs, badges refresh after
  install, SkyDisc removal with the Remove button and confirmation dialog,
  keyboard Delete and gamepad X, cancel with keys, gamepad and mouse, remove
  error dialog

## What was checked

- `sh -n` and `bash -n` on the shell scripts, `py_compile` on the Python files.
- The test suite above (72 tests) on WSL Ubuntu 24.04 with pygame 2.5.2,
  dummy video driver.
- A fullscreen run under Xvfb (1280x720 screen, X11 video driver) with
  `xdotool` key and mouse input. The Sunset window opened at 1280x720+0+0 and
  filled the screen. The run checked: layout; Up/Down selection; Enter to
  install SkyDisc; mouse click on the Night Sky card and its Install button;
  progress dialog; done dialogs; click to close; mouse wheel scroll; a catalog
  added with `--add-repo` (three repos); repo install with Enter; Esc to quit
  (exit code 0). Logs showed both built-in installs and the repo install.
  SkyDisc was installed from its archive (no installer script); the log
  showed `SkyDisc: extract-xiso installed.` from the local test ZIP.
- Headless screenshot review of the main list, the installed SkyDisc card
  with its Remove button, the remove confirmation dialog, the installed Night
  Sky card, busy and result dialogs, the scrolled category list and the Ports
  list image; Xvfb screenshots of the same views (before the Remove button).
- Live installs into test userdata folders on WSL: SkyDisc from
  `https://codeload.github.com/theskysanctum/batocera-skydisc/tar.gz/refs/heads/main`
  with the real `extract-xiso` release download and SHA-256 check, and Night
  Sky from `https://theskysanctum.com/batocera/night-sky/night-sky.zip`. On
  WSL the SkyDisc service registration was skipped, the logo step logged that
  no theme logo folders were found, and the `chdman` check logged a warning;
  the install still finished with all overlay files in place.
- Theme-agnostic SkyDisc logo step on WSL: with the current Night Sky theme
  folder and fake Carbon and Clean UI folder layouts, Sunset removed the old
  theme override and Carbon wrapper, put the SVG and PNG logos into the right
  theme logo folders, skipped regional and controller folders, and left
  pre-existing and custom logo files alone. A fake overlay save command ran
  on install and removal. Removal deleted only the unchanged copies SkyDisc
  recorded; pre-existing logos stayed. A second check with an earlier Night
  Sky ZIP installed 273 logos (including 13 automatic collection logos) with no
  `skydisc.svg`; SkyDisc added `skydisc.svg` and `skydisc-w.svg`; removal
  removed them and kept all 13 collection logos. No theme `theme.xml`, view
  file or view setting changed. The current Night Sky ZIP includes its own
  `skydisc.svg` (274 logos), so SkyDisc leaves that logo file alone.
- The live one-line URL `https://theskysanctum.com/batocera-sunset/install.sh`
  on WSL: the served script matched the local file, and
  `curl -fsSL ... | sh -s -- --userdata DIR` downloaded the GitHub archive,
  installed the port, launcher, image, app files and gamelist entry. Piped
  uninstall removed them again.
- Live SkyDisc install from its GitHub archive with the real `extract-xiso`
  into that test userdata, then `sunset_ui.py --remove-addon skydisc` from the
  installed Sunset copy: output `Removed SkyDisc.`, and the SkyDisc files,
  service file, system config and `roms/skydisc` folder were gone. Off
  Batocera the service step was skipped.
- The real GDL GitHub archive
  (`https://codeload.github.com/theskysanctum/GDL/tar.gz/refs/heads/main`)
  downloaded and installed into a test userdata on WSL: 38 files copied to
  `roms/ports/GDL` in about 3 seconds, `GDL/GDL.sh` mode 755, `GDL/assets/progs/`
  with all 7 bundled helpers present, `images/GDL.png` mode 644, the repo
  README and gamelist not unpacked, and `gamelist.xml` got the GDL entry. A
  second install removed a stale file from `GDL/` and updated the files without
  a duplicate gamelist entry; staging and backup folders were removed.
- The piped installer (`sh -s -- --userdata DIR`) against a local archive
  server, including piped uninstall, download error and bad archive.

## Not checked

- A real Batocera 44 machine: the Ports menu entry and image, the
  EmulationStation reload call, fullscreen output on a TV, SkyDisc service
  registration and removal (`skydisc_loader` stop and disable, optical mount
  cleanup) on Batocera, the SkyDisc logo in real Carbon, Clean UI and Night Sky
  themes drawn by EmulationStation, and `batocera-save-overlay` on a real
  Batocera boot partition (theme logo copies were tested with fake Carbon,
  Clean UI and Night Sky folder layouts and with the real Night Sky theme
  folder on WSL).
- Scaling to 1080p/4K on a real display or a window manager. Xvfb has no
  window manager, so the fullscreen test used a 1280x720 screen.
- A physical gamepad.
- The optional GitHub repo `uninstall.sh` step with a real GitHub repo or on a
  real Batocera machine. It was tested with local test archives on WSL.
- The new GDL card pixel icon on screen, and the GDL app itself on a real
  Batocera machine. Sunset's GDL install and update were tested on WSL with
  the real GDL GitHub archive.
