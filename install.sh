#!/bin/sh
# Sunset port installer for Batocera.
#
# Copies the Pygame add-ons app into the Ports folder:
#   /userdata/roms/ports/Sunset.sh
#   /userdata/roms/ports/.data/sunset/
#   /userdata/roms/ports/images/sunset.png
# and adds a Ports list entry to /userdata/roms/ports/gamelist.xml.
#
# Local use (from a copy of this folder):
#   sh install.sh [install|uninstall] [--userdata DIR]
#
# One-line use (BUA and RGSX style; the script downloads the overlay from GitHub):
#   curl -fsSL https://theskysanctum.com/batocera-sunset/install.sh | sh
#   curl -fsSL https://theskysanctum.com/batocera-sunset/install.sh | sh -s -- uninstall
#
# --userdata DIR is for a test folder or a different Batocera userdata path.

set -u

# Where the piped installer gets the overlay. The GitHub archive has one top
# folder named <repo>-<branch>, then the folder this script lives in.
REPO_OWNER="${SUNSET_REPO_OWNER:-theskysanctum}"
REPO_NAME="${SUNSET_REPO_NAME:-batocera-sunset}"
REPO_BRANCH="${SUNSET_REPO_BRANCH:-main}"
REPO_SUBDIR="${SUNSET_REPO_SUBDIR:-}"
ARCHIVE_URL="${SUNSET_ARCHIVE_URL:-https://codeload.github.com/$REPO_OWNER/$REPO_NAME/tar.gz/refs/heads/$REPO_BRANCH}"

USERDATA="/userdata"
ACTION="install"
CUSTOM_USERDATA=0
PORT_FILE="Sunset.sh"
DATA_NAME="sunset"
IMAGE_NAME="sunset.png"
TEMP_DIR=""

usage() {
    echo "Usage: $0 [install|uninstall] [--userdata DIR]"
}

cleanup() {
    if [ -n "$TEMP_DIR" ] && [ -d "$TEMP_DIR" ]; then
        rm -rf "$TEMP_DIR"
    fi
}
trap cleanup 0 1 2 3 15

while [ $# -gt 0 ]; do
    case "$1" in
        install|uninstall) ACTION="$1" ;;
        --userdata)
            shift
            if [ $# -lt 1 ]; then usage; exit 2; fi
            USERDATA="$1"
            CUSTOM_USERDATA=1
            ;;
        -h|--help) usage; exit 0 ;;
        *) usage; exit 2 ;;
    esac
    shift
done

# Find the overlay: next to this script, or in a fresh download when this script
# is piped to sh/bash (then $0 is the shell, so no overlay folder is found).
SCRIPT_DIR=""
if [ -n "${0:-}" ] && [ -f "$0" ]; then
    SCRIPT_DIR=$(cd "$(dirname "$0")" 2>/dev/null && pwd) || SCRIPT_DIR=""
fi
OVERLAY="$SCRIPT_DIR/overlay"

if [ "$ACTION" = "install" ] && [ ! -d "$OVERLAY/roms/ports/.data/$DATA_NAME" ]; then
    echo "Downloading the Sunset overlay from $ARCHIVE_URL ..."
    TEMP_DIR=$(mktemp -d 2>/dev/null) || TEMP_DIR=""
    if [ -z "$TEMP_DIR" ]; then
        TEMP_DIR="/tmp/sunset-install.$$"
        mkdir -p "$TEMP_DIR" || { echo "ERROR: cannot make a temporary folder." >&2; exit 1; }
    fi
    archive="$TEMP_DIR/sunset.tar.gz"

    if command -v curl >/dev/null 2>&1; then
        curl -fsSL --retry 2 -o "$archive" "$ARCHIVE_URL" || {
            echo "ERROR: cannot download Sunset from $ARCHIVE_URL" >&2
            echo "Check the internet connection, or copy this folder to Batocera and run sh install.sh from it." >&2
            exit 1
        }
    elif command -v wget >/dev/null 2>&1; then
        wget -q -O "$archive" "$ARCHIVE_URL" || {
            echo "ERROR: cannot download Sunset from $ARCHIVE_URL" >&2
            echo "Check the internet connection, or copy this folder to Batocera and run sh install.sh from it." >&2
            exit 1
        }
    else
        echo "ERROR: curl or wget is needed to download Sunset." >&2
        exit 1
    fi

    if ! command -v tar >/dev/null 2>&1; then
        echo "ERROR: tar is needed to unpack the Sunset archive." >&2
        exit 1
    fi
    tar -xzf "$archive" -C "$TEMP_DIR" || { echo "ERROR: cannot unpack the Sunset archive." >&2; exit 1; }

    if [ -n "$REPO_SUBDIR" ]; then
        OVERLAY="$TEMP_DIR/$REPO_NAME-$REPO_BRANCH/$REPO_SUBDIR/overlay"
    else
        OVERLAY="$TEMP_DIR/$REPO_NAME-$REPO_BRANCH/overlay"
    fi
    if [ ! -d "$OVERLAY/roms/ports/.data/$DATA_NAME" ]; then
        echo "ERROR: the downloaded archive has no overlay folder where expected." >&2
        exit 1
    fi
    echo "Downloaded."
fi

if [ "$ACTION" = "install" ] && [ ! -d "$OVERLAY/roms/ports/.data/$DATA_NAME" ]; then
    echo "ERROR: the overlay folder was not found next to this script." >&2
    exit 1
fi
if [ "$CUSTOM_USERDATA" = 0 ] && [ ! -f /usr/share/batocera/batocera.version ]; then
    echo "ERROR: This installer is for Batocera. Run it on Batocera (SSH or xterm), or add --userdata DIR to install into a test folder." >&2
    exit 1
fi

PORTS="$USERDATA/roms/ports"
GAMELIST="$PORTS/gamelist.xml"

if ! command -v python3 >/dev/null 2>&1; then
    echo "ERROR: python3 was not found. Sunset needs Python 3 and pygame." >&2
    exit 1
fi

if ! mkdir -p "$USERDATA/roms" "$PORTS" "$PORTS/images" "$PORTS/.data"; then
    echo "ERROR: cannot write to $PORTS. Run this as root on Batocera." >&2
    exit 1
fi

update_gamelist() {
    # $1 = add or remove
    python3 - "$GAMELIST" "$1" "./$PORT_FILE" "./images/$IMAGE_NAME" <<'PYEOF'
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

path = Path(sys.argv[1])
action = sys.argv[2]
port_path = sys.argv[3]
image_path = sys.argv[4]
DESC = ("Download and install Batocera add-ons: SkyDisc (a disc loader and "
        "builder), the Night Sky theme and more.")
FIELDS = {
    "path": port_path,
    "name": "Sunset",
    "desc": DESC,
    "image": image_path,
    "developer": "The Sky Sanctum",
    "publisher": "The Sky Sanctum",
    "genre": "Utility",
    "players": "1",
}
try:
    parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))
    if path.is_file() and path.read_text(encoding="utf-8").strip():
        tree = ET.parse(path, parser=parser)
        root = tree.getroot()
        if root.tag != "gameList":
            raise ValueError("root tag is not gameList")
    else:
        root = ET.Element("gameList")
        tree = ET.ElementTree(root)
except Exception as exc:
    sys.stderr.write("WARNING: %s is not valid XML (%s); it was left unchanged.\n" % (path, exc))
    raise SystemExit(0)

games = root.findall("game")
mine = [g for g in games if (g.findtext("path") or "").strip() == port_path]
if action != "add" and not mine:
    # Nothing to remove: leave the file alone (and do not create it).
    raise SystemExit(0)
if action == "add":
    if mine:
        game = mine[0]
        for other in mine[1:]:
            root.remove(other)
    else:
        game = ET.SubElement(root, "game")
    for tag, value in FIELDS.items():
        find = game.find(tag)
        if find is None:
            find = ET.SubElement(game, tag)
        find.text = value
else:
    for game in mine:
        root.remove(game)
try:
    ET.indent(tree, space="  ")
except AttributeError:
    pass
tmp = path.with_name(path.name + ".tmp")
tree.write(tmp, encoding="UTF-8", xml_declaration=True)
Path(tmp).replace(path)
PYEOF
}

remove_gamelist_entries() {
    # Remove the given Ports game list paths; keep other entries and comments.
    python3 - "$GAMELIST" "$@" <<'PYEOF'
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

path = Path(sys.argv[1])
remove_paths = set(sys.argv[2:])
if not path.is_file() or path.is_symlink():
    raise SystemExit(0)
try:
    parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))
    tree = ET.parse(path, parser=parser)
    root = tree.getroot()
    if root.tag != "gameList":
        raise ValueError("root tag is not gameList")
except Exception as exc:
    sys.stderr.write("WARNING: %s is not valid XML (%s); it was left unchanged.\n" % (path, exc))
    raise SystemExit(0)
mine = [
    game for game in root.findall("game")
    if (game.findtext("path") or "").strip() in remove_paths
]
if not mine:
    raise SystemExit(0)
for game in mine:
    root.remove(game)
try:
    ET.indent(tree, space="  ")
except AttributeError:
    pass
tmp = path.with_name(path.name + ".tmp")
try:
    tree.write(tmp, encoding="UTF-8", xml_declaration=True)
    tmp.chmod(0o644)
    tmp.replace(path)
except OSError as exc:
    try:
        tmp.unlink()
    except OSError:
        pass
    sys.stderr.write("WARNING: cannot write %s: %s\n" % (path, exc))
PYEOF
}

remove_github_repos() {
    # Run optional uninstall.sh from each installed GitHub repo.
    python3 - "$USERDATA" <<'PYEOF'
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

userdata = Path(sys.argv[1])
installed_dir = userdata / "system" / "sunset" / "installed"
log_path = userdata / "system" / "logs" / "sunset.log"
OWNER_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?$")
REPO_RE = re.compile(r"^[A-Za-z0-9._-]{1,100}$")
BRANCH_RE = re.compile(r"^[A-Za-z0-9._/-]{1,100}$")


def log(message):
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("a", encoding="utf-8") as handle:
            for line in str(message).splitlines() or [""]:
                handle.write("%s %s\n" % (stamp, line))
    except OSError:
        pass


def say(message):
    print(message, flush=True)


def valid_repo(value):
    parts = value.split("/")
    if len(parts) != 2:
        return False
    owner, repo = parts
    return (
        bool(OWNER_RE.fullmatch(owner))
        and bool(REPO_RE.fullmatch(repo))
        and repo not in (".", "..")
    )


def last_error_line(output):
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    for line in reversed(lines):
        if line.upper().startswith("ERROR"):
            return line
    return lines[-1] if lines else "No output."


if not installed_dir.is_dir():
    raise SystemExit(0)
for marker in sorted(installed_dir.glob("*.installed")):
    if not marker.is_file() or marker.is_symlink():
        continue
    try:
        lines = marker.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as exc:
        say("WARNING: Cannot read GitHub repo marker %s: %s" % (marker, exc))
        continue
    repo = lines[0].strip() if lines else ""
    branch = lines[1].strip() if len(lines) > 1 else ""
    expected = repo.casefold().replace("/", "__") + ".installed"
    if (
        not valid_repo(repo)
        or marker.name.casefold() != expected
        or not BRANCH_RE.fullmatch(branch)
        or ".." in branch
        or branch.startswith("/")
        or branch.endswith("/")
    ):
        say("WARNING: Skipped GitHub repo marker %s: it has an invalid name or branch." % marker.name)
        continue
    base = os.environ.get("SUNSET_GITHUB_CODELOAD", "https://codeload.github.com").rstrip("/")
    url = f"{base}/{repo}/tar.gz/refs/heads/{urllib.parse.quote(branch, safe='/')}"
    work = Path(tempfile.mkdtemp(prefix="sunset-repo-uninstall-"))
    try:
        archive = work / "repo.tar.gz"
        request = urllib.request.Request(url, headers={"User-Agent": "Sunset"})
        try:
            with urllib.request.urlopen(request, timeout=60) as response, archive.open("wb") as handle:
                shutil.copyfileobj(response, handle)
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                raise ValueError(f"github.com/{repo} has no branch {branch} (HTTP 404).") from exc
            raise ValueError(f"GitHub answered HTTP {exc.code} for {repo}.") from exc
        except (urllib.error.URLError, OSError, TimeoutError) as exc:
            raise ValueError(f"cannot download {repo} from GitHub: {exc}") from exc
        extract_dir = work / "src"
        extract_dir.mkdir()
        try:
            with tarfile.open(archive, "r:gz") as tf:
                members = tf.getmembers()
                if not members:
                    raise ValueError("the repository archive is empty.")
                for member in members:
                    name = member.name
                    if (
                        not name
                        or name.startswith("/")
                        or "\\" in name
                        or ".." in Path(name).parts
                    ):
                        raise ValueError(f"the repository archive has an unsafe path: {name}")
                    if not (member.isfile() or member.isdir()):
                        raise ValueError(
                            f"the repository archive has an unsupported entry: {name}"
                        )
                if hasattr(tarfile, "data_filter"):
                    tf.extractall(extract_dir, members=members, filter="data")
                else:
                    tf.extractall(extract_dir, members=members)
        except (tarfile.TarError, OSError) as exc:
            raise ValueError(f"the repository archive is not valid: {exc}") from exc
        entries = list(extract_dir.iterdir())
        root = entries[0] if len(entries) == 1 and entries[0].is_dir() else extract_dir
        script = root / "uninstall.sh"
        if not script.is_file() or script.is_symlink():
            say(f"GitHub repo add-on {repo} has no uninstall.sh; its files stay.")
            log(f"{repo}: no uninstall.sh; uninstall skipped.")
            continue
        args = ["sh", str(script)]
        if os.path.abspath(str(userdata)) != "/userdata":
            args += ["--userdata", str(userdata)]
        log(f"{repo}: running uninstaller: " + " ".join(args))
        try:
            result = subprocess.run(
                args, cwd=str(root), stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True, errors="replace",
                timeout=300.0,
            )
        except subprocess.TimeoutExpired as exc:
            raise ValueError("the uninstall script took too long and was stopped.") from exc
        output = result.stdout or ""
        if output:
            log(f"{repo} uninstaller output:\n" + output.rstrip())
        if result.returncode != 0:
            message = (
                f"the uninstall script failed (exit code {result.returncode}): "
                f"{last_error_line(output)}"
            )
            say(f"WARNING: Cannot remove GitHub repo add-on {repo}: {message}")
            log(f"{repo}: warning: {message}")
            continue
        say(f"Removed GitHub repo add-on {repo}.")
        log(f"{repo}: uninstall finished.")
    except Exception as exc:
        say(f"WARNING: Cannot remove GitHub repo add-on {repo}: {exc}")
        log(f"{repo}: warning: {exc}")
    finally:
        shutil.rmtree(work, ignore_errors=True)
PYEOF
}

remove_addons() {
    # SkyDisc removal needs the SkyDisc service, mount and theme cleanup in the app.
    if [ -d "$USERDATA/system/skydisc" ] || \
       [ -f "$USERDATA/system/configs/emulationstation/es_systems_skydisc.cfg" ] || \
       [ -f "$USERDATA/system/services/skydisc_loader" ] || \
       [ -f "$USERDATA/system/skydisc-theme-copies.json" ] || \
       [ -f "$USERDATA/roms/skydisc/.keep" ]; then
        if [ -f "$PORTS/.data/$DATA_NAME/sunset_ui.py" ]; then
            python3 "$PORTS/.data/$DATA_NAME/sunset_ui.py" \
                --userdata "$USERDATA" --remove-addon skydisc || \
                echo "WARNING: SkyDisc could not be removed completely."
        else
            echo "WARNING: SkyDisc files were found, but the Sunset app is missing; SkyDisc was not removed."
        fi
    fi

    if [ -e "$USERDATA/themes/Night Sky" ] || [ -L "$USERDATA/themes/Night Sky" ]; then
        if rm -rf "$USERDATA/themes/Night Sky"; then
            echo "Removed Night Sky."
        else
            echo "WARNING: Night Sky could not be removed completely."
        fi
    fi
    rm -rf "$USERDATA/themes/.night-sky-staging" "$USERDATA/themes/.night-sky-old"

    rgsx_found=0
    if [ -e "$PORTS/RGSX" ] || [ -L "$PORTS/RGSX" ] || \
       [ -e "$PORTS/images/RGSX.png" ] || [ -L "$PORTS/images/RGSX.png" ] || \
       [ -e "$PORTS/videos/RGSX.mp4" ] || [ -L "$PORTS/videos/RGSX.mp4" ]; then
        rgsx_found=1
    fi
    if rm -rf "$PORTS/RGSX" && \
       rm -f "$PORTS/images/RGSX.png" "$PORTS/videos/RGSX.mp4"; then
        remove_gamelist_entries "./RGSX/RGSX.sh" "./RGSX.sh"
        if [ "$rgsx_found" = 1 ]; then
            echo "Removed RGSX."
        fi
    else
        echo "WARNING: RGSX could not be removed completely."
    fi
    rm -rf "$PORTS/.rgsx-staging" "$PORTS/.rgsx-old"

    gdl_found=0
    if [ -e "$PORTS/GDL" ] || [ -L "$PORTS/GDL" ] || \
       [ -e "$PORTS/images/GDL.png" ] || [ -L "$PORTS/images/GDL.png" ] || \
       [ -e "$PORTS/videos/GDL.mp4" ] || [ -L "$PORTS/videos/GDL.mp4" ] || \
       [ -e "$USERDATA/saves/ports/gdl" ] || [ -L "$USERDATA/saves/ports/gdl" ]; then
        gdl_found=1
    fi
    if rm -rf "$PORTS/GDL" "$USERDATA/saves/ports/gdl" && \
       rm -f "$PORTS/images/GDL.png" "$PORTS/videos/GDL.mp4"; then
        remove_gamelist_entries "./GDL/GDL.sh" "./GDL.sh"
        if [ "$gdl_found" = 1 ]; then
            echo "Removed GDL."
        fi
    else
        echo "WARNING: GDL could not be removed completely."
    fi
    rm -rf "$PORTS/.gdl-staging" "$PORTS/.gdl-old"

    remove_github_repos

    if [ -d "$USERDATA/system/sunset" ] || [ -L "$USERDATA/system/sunset" ]; then
        if rm -rf "$USERDATA/system/sunset"; then
            echo "Removed GitHub repo add-on records."
        else
            echo "WARNING: GitHub repo add-on records could not be removed."
        fi
    fi
}

es_reload() {
    if command -v curl >/dev/null 2>&1; then
        idle="$(curl -s --connect-timeout 1 http://127.0.0.1:1234/isIdle 2>/dev/null || true)"
        case "$idle" in
            *true*) curl -s --connect-timeout 2 http://127.0.0.1:1234/reloadgames >/dev/null 2>&1 || true ;;
        esac
    fi
}

echo "Sunset installer for Batocera"

if [ "$ACTION" = "install" ]; then
    rm -rf "$PORTS/.data/$DATA_NAME"
    cp -a "$OVERLAY/roms/ports/.data/$DATA_NAME" "$PORTS/.data/$DATA_NAME" || { echo "ERROR: cannot copy the app files." >&2; exit 1; }
    rm -rf "$PORTS/.data/$DATA_NAME/__pycache__"
    cp -a "$OVERLAY/roms/ports/$PORT_FILE" "$PORTS/$PORT_FILE" || { echo "ERROR: cannot copy the port script." >&2; exit 1; }
    cp -a "$OVERLAY/roms/ports/images/$IMAGE_NAME" "$PORTS/images/$IMAGE_NAME" || { echo "ERROR: cannot copy the port image." >&2; exit 1; }
    chmod 755 "$PORTS/$PORT_FILE" "$PORTS/.data/$DATA_NAME" || exit 1
    find "$PORTS/.data/$DATA_NAME" -type d -exec chmod 755 {} +
    find "$PORTS/.data/$DATA_NAME" -type f -exec chmod 644 {} +
    chmod 644 "$PORTS/images/$IMAGE_NAME" || exit 1
    update_gamelist add
    es_reload
    echo "Installed Sunset in $PORTS."
    echo "Open EmulationStation, go to Ports and start Sunset."
    echo "If the port does not show, update the Ports game list or restart EmulationStation."
else
    remove_addons
    update_gamelist remove
    rm -f "$PORTS/$PORT_FILE" "$PORTS/images/$IMAGE_NAME"
    rm -rf "$PORTS/.data/$DATA_NAME"
    es_reload
    echo "Removed Sunset and its add-ons."
fi
