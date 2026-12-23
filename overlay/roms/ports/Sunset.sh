#!/bin/bash
# Sunset - Batocera Ports launcher.
# Starts the Pygame add-ons app on the Batocera screen.

if [ -r /proc/1/environ ]; then
    while IFS= read -r entry; do
        case "${entry%%=*}" in
            DISPLAY|XAUTHORITY|WAYLAND_DISPLAY|XDG_RUNTIME_DIR) export "$entry" ;;
        esac
    done <<EOF
$(tr '\0' '\n' < /proc/1/environ)
EOF
fi
export DISPLAY="${DISPLAY:-:0.0}"

DIR="$(cd "$(dirname "$0")" && pwd)"
APP="$DIR/.data/sunset/sunset_ui.py"

if ! command -v python3 >/dev/null 2>&1; then
    echo "python3 was not found." >&2
    exit 1
fi
if [ ! -f "$APP" ]; then
    echo "The Sunset app files were not found in $DIR/.data/sunset." >&2
    exit 1
fi

exec python3 "$APP" "$@"
