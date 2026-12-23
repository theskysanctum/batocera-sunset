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

remove_rgsx_gamelist() {
    # Remove RGSX entries from the Ports game list; keep other entries and comments.
    python3 - "$GAMELIST" <<'PYEOF'
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

path = Path(sys.argv[1])
RGSX_PATHS = ("./RGSX/RGSX.sh", "./RGSX.sh")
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
    if (game.findtext("path") or "").strip() in RGSX_PATHS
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
        remove_rgsx_gamelist
        if [ "$rgsx_found" = 1 ]; then
            echo "Removed RGSX."
        fi
    else
        echo "WARNING: RGSX could not be removed completely."
    fi
    rm -rf "$PORTS/.rgsx-staging" "$PORTS/.rgsx-old"

    if [ -d "$USERDATA/system/sunset" ] || [ -L "$USERDATA/system/sunset" ]; then
        if rm -rf "$USERDATA/system/sunset"; then
            echo "Removed GitHub repo add-on records. Files from GitHub repo installers stay."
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
