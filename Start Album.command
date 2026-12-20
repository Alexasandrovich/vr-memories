#!/usr/bin/env bash
# Self-contained launcher. Only Docker and the system folder chooser are needed.
set -euo pipefail

fail() { echo "VR Memories: $*" >&2; exit 1; }
command -v docker >/dev/null || fail "Install Docker Desktop or Docker Engine, then reopen this launcher."
if ! docker info >/dev/null 2>&1; then
    if [[ "$(uname -s)" == Darwin ]]; then
        open -a Docker || fail "Start Docker Desktop first."
        echo "Waiting for Docker Desktop..."
        for attempt in {1..60}; do
            if docker info >/dev/null 2>&1; then break; fi
            sleep 2
        done
    fi
    docker info >/dev/null 2>&1 || fail "Start Docker and check that 'docker info' works for your user."
fi

folder="${1:-${VR_PHOTOS:-}}"
if [[ -z "$folder" ]]; then
    if [[ "$(uname -s)" == Darwin ]]; then
        folder=$(osascript -e 'POSIX path of (choose folder with prompt "Choose a photo folder for VR Memories")') || exit 0
    elif command -v zenity >/dev/null && [[ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]]; then
        folder=$(zenity --file-selection --directory --title="Choose a photo folder for VR Memories") || exit 0
    else
        read -r -p "Path to your photo folder: " folder
    fi
fi
[[ -d "$folder" && -r "$folder" ]] || fail "Choose an existing folder you can read."
folder=$(cd -- "$folder" && pwd -P)
[[ "$folder" != / ]] || fail "Choose a folder of photos, not the entire filesystem."
address="${VR_LAN_ADDRESS:-}"
if [[ -z "$address" ]]; then
    if [[ "$(uname -s)" == Darwin ]]; then
        interface=$(route -n get default 2>/dev/null | awk '/interface:/{print $2}') || true
        address=$(ipconfig getifaddr "${interface:-en0}" 2>/dev/null || ipconfig getifaddr en0 2>/dev/null) || true
    else
        address=$(ip -4 route get 192.0.2.1 2>/dev/null | awk '{for(i=1;i<NF;i++) if($i=="src"){print $(i+1);exit}}') || true
    fi
fi
[[ "$address" =~ ^(10\.|192\.168\.|172\.(1[6-9]|2[0-9]|3[01])\.) ]] || fail "Set VR_LAN_ADDRESS to your computer's private Wi-Fi IPv4 address."
port="${VR_PORT:-8443}"
[[ "$port" =~ ^[1-9][0-9]{0,4}$ && "$port" -lt 65536 ]] || fail "VR_PORT must be between 1 and 65535."
if command -v sha256sum >/dev/null; then
    scope=$(printf '%s' "$folder" | sha256sum | cut -c1-16)
else
    scope=$(printf '%s' "$folder" | LC_ALL=C shasum -a 256 | cut -c1-16)
fi
image="${VR_ALBUM_IMAGE:-ghcr.io/alexasandrovich/vr-memories-album:portable}"
if ! docker image inspect "$image" >/dev/null 2>&1; then
    echo "Downloading the album. The first photo also needs the 2.81 GB Apple SHARP research checkpoint."
    docker pull "$image" || fail "Check your Internet connection and access to ghcr.io."
fi
echo "Sharing the selected folder read-only. Press Ctrl+C to stop."
echo "If port $port is busy, stop the other album or set VR_PORT to a free port."
exec docker run --rm --init \
    -p "$address:$port:$port" -e VR_LAN_ADDRESS="$address" -e VR_PORT="$port" \
    -e VR_PREPARE_ALL="${VR_PREPARE_ALL:-0}" \
    -v "$folder:/photos:ro" -v vr-sharp-models:/app/models \
    -v vr-sharp-scenes:/app/outputs -v "vr-pair-$scope:/app/.local" "$image"
