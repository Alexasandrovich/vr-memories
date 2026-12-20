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
backend="${VR_BACKEND:-auto}"
case "$backend" in auto|cpu|cuda|mps) ;; *) fail "VR_BACKEND must be auto, cpu, cuda or mps." ;; esac
repo=ghcr.io/alexasandrovich/vr-memories-album
image="${VR_ALBUM_IMAGE:-$repo:portable}"
args=(-p "$address:$port:$port" -e VR_LAN_ADDRESS="$address" -e VR_PORT="$port"
      -e VR_PREPARE_ALL="${VR_PREPARE_ALL:-0}" -v "$folder:/photos:ro"
      -v vr-sharp-scenes:/app/outputs -v "vr-pair-$scope:/app/.local")
if [[ -n "${VR_CONTAINER_NAME:-}" ]]; then
    args+=(--name "$VR_CONTAINER_NAME")
fi
echo "Sharing the selected folder read-only. Press Ctrl+C to stop."
echo "If port $port is busy, stop the other album or set VR_PORT to a free port."

ensure_image() {
    local version
    version=$(docker image inspect --format '{{index .Config.Labels "io.vr-memories.hardware"}}' "$1" 2>/dev/null || true)
    if [[ "$version" != 1 ]]; then
        echo "Downloading $1. The first new photo also needs the 2.81 GB SHARP checkpoint."
        if ! docker pull "$1"; then
            docker image inspect "$1" >/dev/null 2>&1 || return 1
            echo "Offline. Using the cached image."
        fi
    fi
}

system=$(uname -s)
arch=$(uname -m)
if [[ "$system" == Linux && "$arch" == x86_64 && ( "$backend" == auto || "$backend" == cuda ) ]]; then
    if [[ -c /dev/nvidiactl || "$backend" == cuda ]] || command -v nvidia-smi >/dev/null; then
        cuda="${VR_CUDA_IMAGE:-$repo:portable-cuda}"
        free=$(nvidia-smi --query-gpu=memory.free --format=csv,noheader,nounits 2>/dev/null || true)
        if [[ -n "$free" ]] && ! awk '$1+0 >= 8192 {ok=1} END{exit !ok}' <<< "$free"; then
            echo "No NVIDIA card has 8 GiB free. Skipping the CUDA download and using CPU."
        elif docker info --format '{{json .Runtimes}}' | grep -q '"nvidia"' &&
           ensure_image "$cuda" &&
           docker run --rm --gpus all "$cuda" python -c 'import torch; assert torch.cuda.is_available(), "CUDA unavailable inside Docker"'; then
            exec docker run --rm --init --gpus all -e VR_BACKEND=cuda "${args[@]}" -v vr-sharp-models:/app/models "$cuda"
        else
            echo "CUDA could not start. Check the NVIDIA driver and Container Toolkit. Falling back to CPU."
        fi
    fi
elif [[ "$backend" == cuda ]]; then
    echo "CUDA requires Linux x86-64. Falling back to CPU."
fi

ensure_image "$image" || fail "Check your Internet connection and access to ghcr.io."

# Metal cannot run in the Linux container. Keep its Python environment
# private to this user. The helper shares numerical arrays, never a TCP port.
setup_metal() (
    set -e
    umask 077
    mkdir -p "$mac/models" "$mac/scripts" || exit 1
    cd "$mac" || exit 1
    if [[ ! -x env/bin/python || ! -f env/installed-v1 ]]; then
        echo "Preparing a private Apple Silicon environment for SHARP..."
        curl -fsSL --retry 2 -o uv.whl 'https://files.pythonhosted.org/packages/d7/ca/bf37d86af6e16e45fa2b1a03300784ff3297aa9252a23dfbeaf6e391e72e/uv-0.8.22-py3-none-macosx_11_0_arm64.whl' || exit 1
        echo '6706b782ad75662df794e186d16b9ffa4946d57c88f21d0eadfd43425794d1b0  uv.whl' | LC_ALL=C shasum -a 256 -c - || exit 1
        unzip -p uv.whl '*/scripts/uv' > uv.tmp || exit 1
        chmod 700 uv.tmp && mv uv.tmp uv || exit 1
        if [[ ! -x env/bin/python ]]; then
            ./uv venv --python 3.11 env || exit 1
        fi
        ./uv pip install --quiet --python env/bin/python torch==2.8.0 torchvision==0.23.0 \
            numpy==2.2.6 scipy==1.15.3 plyfile==1.1.3 timm==1.0.22 pillow==11.3.0 || exit 1
        touch env/installed-v1
    fi
    id=$(docker image inspect --format '{{.Id}}' "$image") || exit 1
    if [[ ! -f image-id || "$(cat image-id)" != "$id" || ! -f scripts/metal_worker.py ]]; then
        stage=$(docker create -v vr-sharp-models:/app/models:ro "$image") || exit 1
        trap 'docker rm "$stage" >/dev/null' EXIT
        docker cp "$stage:/app/vendor-sharp/src/sharp" ./ || exit 1
        for file in sharp_inference sharp_checkpoint metal_worker; do
            docker cp "$stage:/app/scripts/$file.py" ./scripts/ || exit 1
        done
        weight=sharp_2572gikvuh.pt
        if [[ ! -e models/$weight ]] && docker cp "$stage:/app/models/$weight" models/import.tmp 2>/dev/null; then
            mv models/import.tmp "models/$weight"
        fi
        echo "$id" > image-id || exit 1
    fi
    PYTHONPATH="$mac" env/bin/python scripts/metal_worker.py probe
)

if [[ "$system" == Darwin && "$arch" == arm64 && ( "$backend" == auto || "$backend" == mps ) ]]; then
    echo "Mac       $(sysctl -n machdep.cpu.brand_string) · $(($(sysctl -n hw.memsize) / 1073741824)) GiB shared memory"
    mac="$HOME/Library/Caches/VR Memories/metal-v1"
    if [[ "$image" != "$repo:portable" && "$backend" == auto ]]; then
        echo "Custom image. Set VR_BACKEND=mps only if you trust its native code. Using CPU."
        exec docker run --rm --init -e VR_BACKEND=cpu "${args[@]}" -v vr-sharp-models:/app/models "$image"
    fi
    if [[ "$(sysctl -n hw.memsize)" -ge 17179869184 ]] && setup_metal; then
        export PYTHONPATH="$mac"
        exec "$mac/env/bin/python" "$mac/scripts/metal_worker.py" serve "${args[@]}" "$image"
    fi
    echo "Metal needs a compatible Mac with at least 16 GiB. Setup failed or memory is low. Using CPU."
elif [[ "$backend" == mps ]]; then
    echo "Metal requires Apple Silicon. Falling back to CPU."
fi
exec docker run --rm --init -e VR_BACKEND=cpu "${args[@]}" -v vr-sharp-models:/app/models "$image"
