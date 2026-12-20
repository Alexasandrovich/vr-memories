# Run your own album

## One computer and a Quest

Use the **Start Album.command** launcher for your own folder. It works with Docker Desktop on Mac and Docker Engine on Ubuntu. Your computer runs Apple SHARP once per photograph. The headset handles the walk. Your selected folder is mounted read-only and photos stay on your own devices.

### First run

1. Install [Docker Desktop for Mac](https://docs.docker.com/desktop/setup/install/mac-install/) or [Docker Engine for Ubuntu](https://docs.docker.com/engine/install/ubuntu/). Start Docker. Allow about 8 GB of memory for Docker and 10 GB of disk space plus room for scenes. With the larger CUDA image, allow 20 GB plus room for scenes. A 16 GB computer is a good starting point.
2. [Download the ZIP](https://github.com/Alexasandrovich/vr-memories/archive/refs/heads/main.zip) and extract it. Open **Start Album.command** on Mac. On Ubuntu, right-click the extracted folder, open a terminal there and run the command below. It also works in Mac Terminal if Finder cannot open the launcher.

```sh
bash "Start Album.command"
```

3. Choose a folder. On a headless machine, pass an absolute path, for example `bash "Start Album.command" "$HOME/Pictures/Day trip"`. JPEG, PNG and WebP files in subfolders are included. Export HEIC photos to JPEG first. Start with two or three pictures.
4. Keep the launcher running. The terminal prints the **HTTPS address** and **pairing code**. On the Quest, connect to the same Wi-Fi and enter the full address in Quest Browser. Check that the address matches the terminal before continuing through the local certificate prompt. Choose **Enter VR**. Use the controller ray and trigger to enter six digits. Each new browser needs its own code. Reopen the album for a fresh code in the terminal if the previous one expired or was used.
5. Choose a thumbnail with the trigger or use the stick and **A/X**. Look for the **3D** badge on cached photos. To preview on the computer, open the same address and choose **Choose photo**. In the preview use WASD and drag to turn. On a headset, **Enter VR** continues from your selected photo.
6. Press **Ctrl+C** in the terminal to stop. Run the launcher again to choose a different folder. Docker volumes retain the checkpoint and cached scenes. Each folder has its own paired devices. To update the launcher download the latest copy from the README, then run `docker pull ghcr.io/alexasandrovich/vr-memories-album:portable` (use `:portable-cuda` for NVIDIA).

### Controls

| In Quest | Action |
| --- | --- |
| Either grip | Open the album or return to your walk |
| Stick and A or X | Browse across pages and choose an image |
| Point and pull the trigger | Type the pairing code or select a thumbnail |
| Left stick | Walk |
| Right stick | Turn or change height |
| Trigger during a walk | Return to the camera |

### Hardware selection

Run the same launcher everywhere. The terminal shows the actual device list, RAM available to Docker and worker count. The first run may download an image and a local runtime. After startup, look for **Backend**.

| Backend | What happens |
| --- | --- |
| `cuda:0, cuda:1` or similar | On Linux x86-64, a compatible NVIDIA driver and [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html) let Docker run the CUDA image. The launcher checks CUDA inside Docker. Each selected GPU builds one photo at a time. |
| `mps` | On a compatible Apple Silicon Mac with 16 GiB or more, the launcher sets up a native Metal helper in `~/Library/Caches/VR Memories/metal-v1`. It uses a checksum-verified uv installer, an isolated Python environment and SHARP code from the album image. The helper processes numerical arrays in a temporary local folder and releases GPU memory after each photo. |
| `cpu` | Works without GPU drivers. The launcher also uses this path if acceleration is unavailable. The album respects the Docker CPU quota and uses up to six PyTorch threads per worker. |

The launcher skips GPUs with less than 8 GiB of free VRAM at startup and limits concurrency according to Docker memory (one worker per 5 GiB, minimum one). These are scheduling thresholds. A large photo or another GPU workload can still exhaust memory. If accelerated inference fails, the album retries that photo on CPU and disables the failed device for the session. Restart the launcher to check the cards again.

The default is `VR_BACKEND=auto`. To stay entirely inside Docker, use the CPU command below. You can also request `cuda` or `mps` with the same CPU fallback.

```sh
VR_BACKEND=cpu bash "Start Album.command" "$HOME/Pictures"
```

All backends prepare the same two-layer walk using the full FP32 model. Floating-point results may differ slightly. The Quest still renders both eyes locally. Changing backend reuses the same scene cache. Metal keeps a Mac copy of the checkpoint and imports existing Docker weights when available.

### Prepare a folder ahead of time

Run this in the folder containing the launcher. Each worker prepares one photo at a time. With multiple selected GPUs, several photos can finish in parallel. Reopen the album to refresh the **3D** badges. Any selected photo can be viewed as soon as its scene is ready. You can stop and restart this command to resume.

```sh
VR_PREPARE_ALL=1 bash "Start Album.command" "$HOME/Pictures/Day trip"
```

The first run downloads the original [Apple SHARP research checkpoint](../vendor-sharp/LICENSE_MODEL) from the project's release and checks its SHA-256. Internet access is needed for the initial image and weights. Cached walks work offline on the same LAN. A scene includes a photographic texture. Treat the Docker volume `vr-sharp-scenes` as private.

### If something goes wrong

| Symptom | What to check |
| --- | --- |
| The launcher closes immediately | Run it from Terminal to read the error. Check `docker info` and that Docker can read the selected folder. |
| The headset cannot connect | Use the address printed by the launcher. Guest Wi-Fi often blocks device-to-device access. Allow inbound TCP 8443 on your private network. |
| VPN, several network adapters or port already in use | Run `VR_LAN_ADDRESS=192.168.1.20 VR_PORT=8444 bash "Start Album.command"` with the computer’s Wi-Fi address and a free port. |
| No Enter VR button | Open the HTTPS address in the headset’s own browser. A desktop browser usually only offers the preview. |
| The folder looks empty | Check the file types, folder access and hidden folders. Add a JPEG and reopen the album with the grip. |
| Preparation stops | Check the terminal, free space and the Docker memory limit. If the checkpoint download failed, restore Internet access and choose **Retry**. |
| The shared web processor times out | Check access to Hugging Face. The private Docker album runs independently of that service. |

## Other ways to run VR Memories

The steps below are separate alternatives. The web demo has the public examples. The NVIDIA version can stream full Gaussian splats from Linux. The original two-computer setup uses a Mac as a front end for a Linux GPU over SSH.

## Try the demo locally

From the repository root, run the following command and open [the demo](http://localhost:8000). Watch the family bicycle tour, then choose **Walk here**. Use WASD, the arrow keys or the on-screen pad to move. Drag to look around. **Original photo** opens the source crop.

```sh
python3 -m http.server 8000 --bind 127.0.0.1 --directory docs
```

## Web demo in Quest over Wi-Fi

From a clone, set the IPv4 address of the computer running Docker. This starts the published web viewer with an HTTPS endpoint for the headset.

```sh
export VR_LAN_ADDRESS=192.168.1.20   # Replace with this computer's LAN address
docker compose -f compose.yaml -f compose.https.yaml up -d --pull always
```

Open `https://<VR_LAN_ADDRESS>:8443/` in Quest Browser and accept the local certificate prompt. If your browser requires a trusted certificate, use a trusted HTTPS reverse proxy or the public HTTPS demo. With USB debugging connected, another option is `adb reverse tcp:7860 tcp:7860` and `http://localhost:7860/` in the headset. Select **Walk here**, then **Enter VR**. For your photo, open **Try your photo**, create the scene, then **Enter VR**. The left stick walks, the right stick turns in 30-degree steps, and the trigger resets your position. Use the headset's system menu to leave VR.

If you also run the private album, set `VR_QUEST_ALBUM_URL` to its HTTPS address (including `/vr/`) before starting the web HTTPS service. Opening the web home page on Quest then takes you directly to the paired album. Squeeze either grip during a walk to open the thumbnails. Point and pull the trigger, or move the stick and press A or X. Your VR session stays open while the next scene loads.

## Quest album with Docker

Use a Linux x86-64 host with an NVIDIA GPU that supports CUDA 12.4 and H.264 NVENC, a compatible graphics driver and NVIDIA Container Toolkit. The Quest must be able to reach the host’s private IPv4 address. The host network lets the pairing-code page stay on loopback.

```sh
export VR_PHOTOS="$HOME/Pictures"   # Existing directory on that host
docker compose -f compose.album.yaml up -d --pull always
docker compose -f compose.album.yaml logs -f album
```

The server prints the address it selected from the default route. On a machine with a VPN or multiple interfaces, set `VR_LAN_ADDRESS` to the address reachable from the Quest. The first start downloads and verifies the 2.81 GB research checkpoint and builds the included example. Open the pairing code on the Linux host at [localhost:8765/vr/album/code](http://localhost:8765/vr/album/code). For a headless host, run `ssh -L 8765:127.0.0.1:8765 user@gpu-host` from your laptop and open the same link there. In Quest Browser open `https://<VR_LAN_ADDRESS>:8443/vr/`, accept the local certificate if prompted, and enter the code. Select your photo in the album.

The album opens an existing automatic-v12 walk volume directly on the headset when its filename matches the SHA-256 of a photo in your album. To reuse your prepared scenes, add a read-only bind mount from the existing `walk-v12` directory to `/app/outputs/walk-v12` on the album service. The image includes the prepared bicycle lesson for both the original photo and the public demo photo. Other photos use the full SHARP stereo stream. Only a paired device can download a private album volume.

Docker mounts your photos read-only. Named volumes keep the weights, scenes and pairing across restarts. Stop the album with `docker compose -f compose.album.yaml down`. Set `VR_PORT` or `VR_PREVIEW_PORT` before startup if either port is occupied.

## Prepare the GPU host

1. Make the host reachable from the Mac over SSH as `vr-gpu`, or set `VR_GPU_HOST` to your own SSH destination. Check that `ssh -o BatchMode=yes vr-gpu hostname` succeeds.
2. On the GPU host, clone this repository into `~/vr-memories`. The remote worker expects this layout. Set up Python 3.11+, CUDA and the bundled SHARP inference package. The reference renderer uses PyTorch 2.8.0+cu128, gsplat 1.5.3, Triton 3.4.0 and PyAV 18.1.0 with a working H.264 NVENC encoder. The renderer command sets `CUDA_HOME=/usr/local/cuda-12.4`; adjust that path in `scripts/remote_frames.py` for another toolkit location.
3. In a fresh GPU checkout, the following commands lay out the reconstruction and rendering workers. Install a CUDA build of PyTorch suitable for the host before installing SHARP. Review the upstream [model terms](../vendor-sharp/LICENSE_MODEL) before downloading the model.

```sh
cd ~/vr-memories
python3.11 -m venv .venv
.venv/bin/pip install torch==2.8.0 torchvision==0.23.0 --index-url https://download.pytorch.org/whl/cu128
.venv/bin/pip install -e ./vendor-sharp
.venv/bin/pip install gsplat==1.5.3 av==18.1.0
.venv/bin/python scripts/sharp_checkpoint.py
mkdir -p research-v2 outputs
cp scripts/{reconstruct,scene_bundle,sharp_checkpoint}.py .
cp scripts/{stream_sharp,sharp_nv12,contour_motion,build_album_scene}.py research-v2/
ln -s ../.venv research-v2/apple-depth-env
```

Create the two startup scene paths used by the current viewer. You can use the public demo photograph for both. The desktop landing page uses the second path and the standalone viewer uses the first. Your album photos are independent and get their own scenes when selected.

```sh
.venv/bin/python reconstruct.py docs/walk/photo.webp outputs/mountain-memory \
  --horizontal-fov 50 --checkpoint sharp_2572gikvuh.pt
ln -s mountain-memory outputs/023-2-jpg
```

## Start the Mac and pair the Quest

In a clone on the Mac, install Pillow and copy the startup bundles from the GPU. Substitute your SSH destination if you use a different host name.

```sh
python3.11 -m venv .venv
.venv/bin/pip install Pillow
mkdir -p outputs/mountain-memory outputs/023-2-jpg
scp vr-gpu:vr-memories/outputs/mountain-memory/scene.vrmemory outputs/mountain-memory/
cp outputs/mountain-memory/scene.vrmemory outputs/023-2-jpg/
VR_PYTHON="$PWD/.venv/bin/python" "./Start VR.command" "$HOME/Pictures"
```

Open the pairing code on the Mac at [localhost](http://127.0.0.1:8765/vr/album/code). In Quest Browser, open the HTTPS address printed by the launcher, confirm the local certificate if prompted, choose **Смотреть в VR** (Enter VR), and enter the code. The server looks for Wi-Fi on `en0` by default. Set `VR_LAN_ADDRESS` to the Mac’s Wi-Fi IP if it uses a different interface.

| Control | Action |
| --- | --- |
| Trigger in the album | Open a photo |
| Grip | Open or close the album |
| Left stick | Move forward, back or sideways |
| Right stick | Turn or change height |
| Trigger in a scene | Return to the capture position |

Add JPEG, PNG or WebP files and reopen the album to refresh it. Subfolders are included. Keep both hosts running while viewing. Paired devices can open the album. The two startup scenes are accessible to devices that can reach the viewer URL, so choose a shareable photo for those slots.

## About the public scenes

The opening scene is a family bicycle lesson, shared with permission. The two landscape examples use crops from travel photographs. The published photos omit EXIF metadata. Apple SHARP inferred 1,179,648 Gaussians per scene.

| Scene | Guided walk | Source camera assumption |
| --- | --- | --- |
| The first ride | A 22-second film with five shots, opening with a seven-metre pullback | 60° horizontal field of view |
| Sunset canyon | A 12-second curve along the near slope, advancing 6.4 m before returning | 46° horizontal field of view |
| Cable-car window | An eight-second approach, advancing 42 cm as the window frame slides past the mountain | 50° horizontal field of view |

Each film was rendered on an RTX. **Walk here** loads that scene as a compressed SPZ and renders your camera locally with WebGL 2. Camera distances are in the model’s estimated scale. The live camera can turn freely and travel beyond the reconstructed surfaces. Scroll or pinch to change distance, and use **Return to original position** to get back to the source camera.

For the Python tests, install NumPy and Pillow, then run `python -m unittest discover -s tests`.
