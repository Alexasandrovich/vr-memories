# VR Memories

**Step back into a family photograph.** In *Black Mirror*’s “Eulogy,” a man visits places inside old photographs. That idea stayed with me. I wanted to open my own family album and choose where to stand in a moment I remembered. [The episode](https://www.netflix.com/tudum/articles/black-mirror-eulogy-ending-explained)

**[Visit the bicycle lesson →](https://alexasandrovich.github.io/vr-memories/)** · **[Bring your own photo →](https://alexasandrovich.github.io/vr-memories/try.html)**

[![The camera pulls back from a child and grandfather, revealing the bicycle, the yard and the edges of the reconstructed photograph.](docs/first-ride/preview.webp)](https://alexasandrovich.github.io/vr-memories/)

## Open your own folder in VR

Use a **Mac or Ubuntu computer with Docker**, a Quest and the same home Wi-Fi. Start with a few JPEG, PNG or WebP photos. For a first run, allow about 8 GB of Docker memory and 10 GB of free disk space (20 GB with CUDA). Read the [Apple research terms](vendor-sharp/LICENSE_MODEL) before downloading the model.

1. **Start Docker.** In Terminal, download the small [launcher](https://github.com/Alexasandrovich/vr-memories/blob/main/Start%20Album.command) and run it. You only need this file.

   ```sh
   curl -fL https://raw.githubusercontent.com/Alexasandrovich/vr-memories/main/Start%20Album.command -o "Start Album.command"
   bash "Start Album.command"
   ```

2. **Choose your photo folder.** The launcher downloads a prebuilt image and prints a private HTTPS address and a six-digit code. Keep the terminal open.
3. **Put on your Quest.** Open that address in Quest Browser, confirm the local certificate for your address, and choose **Enter VR**. Point at the keypad and pull the trigger to enter the code.
4. **Pick a photo.** Move a stick and press **A** or **X**. Squeeze either grip to switch photos without leaving VR. The left stick walks, the right stick turns or changes height, and the trigger returns you to the camera.

**Hardware is selected automatically.** The launcher prints the backend, memory and worker count. On Linux it can prepare different photos on different NVIDIA cards. On a compatible Apple Silicon Mac with 16 GB or more it sets up a private Python helper for Metal. CPU fallback uses the same full SHARP model. [How hardware selection works](guides/setup.md#hardware-selection)

**The first time you open a photo**, your computer builds a scene with the full Apple SHARP checkpoint. The weights download once (2.81 GB). Once the weights were cached, the canyon example took 37 seconds to prepare with Metal on a 16 GB M1 Pro. Other photos and machines will vary. A **3D** label means the scene is ready. You can [prepare a folder ahead of time](guides/setup.md#prepare-a-folder-ahead-of-time).

**During a walk**, Quest renders both eyes locally. The portable album converts the predicted Gaussians to textured layers and uses the original picture for visible detail. Small steps work best. Large moves can reveal stretched or incomplete areas behind people and at the edges of the photograph.

[Setup, troubleshooting and controls](guides/setup.md) · [NVIDIA rendering on Linux](guides/setup.md#quest-album-with-docker) · [Viewer dependencies and licenses](viewer/README.md)

### The first ride

My grandfather is teaching me to ride. Up close you can see his fingers around the handlebars. Back away and the bicycle, the parked car and the fence separate in depth. Keep going and you can see where the photograph runs out.

Apple SHARP reconstructs one 3D scene from the picture. The film takes a camera through that scene. **Walk here** puts the same scene under your control, starting from the frame you’re watching. Try pausing halfway through the opening pullback, then walk off to one side.

| In the browser | Control |
| --- | --- |
| Move through the scene | WASD, arrow keys or the on-screen pad |
| Turn around or look up and down | Drag to look, or use Q/E to turn left and right |
| Move closer or farther | Scroll, pinch, or hold W/S |
| Find your way back | **Return to original position** |

**Bring your own photograph.** On a phone, select a JPEG, PNG or WebP and press **Create 3D scene**. A shared SHARP server processes the image and the walk opens in the same tab. Allow a few minutes, particularly when the service is busy. Desktop browsers with WebGPU can also process the photo privately on the device after an initial download of about 690 MB. [Try your photo](https://alexasandrovich.github.io/vr-memories/try.html) · [Cloud processor](https://huggingface.co/spaces/notaneimu/ml-sharp-3d-viewer) · [Browser model](docs/vendor/sharp-browser/NOTICE.md)

**Walk the bicycle lesson in Quest 2.** Open the demo in Quest Browser, choose **Walk here**, then **Enter VR**. The headset downloads the prepared 26 MiB scene once. Both eyes, head movement and the sticks work locally from then on. In a timed sideways walk on a physical Quest 2 the bicycle scene ran at about 90 frames/s, at 1612 × 1774 pixels per eye with 4× multisampling. The headset compositor occasionally repeated a frame. Newly uploaded SHARP scenes use the Gaussian viewer.

### Just want the web demo?

Open [the public demo](https://alexasandrovich.github.io/vr-memories/) or run its prebuilt image on Mac, Windows or Linux and visit [localhost:7860](http://localhost:7860).

```sh
docker run --rm -p 127.0.0.1:7860:7860 ghcr.io/alexasandrovich/vr-memories:latest
```

The public upload page offers the shared SHARP service and, on supported desktops, on-device WebGPU processing. Use the private launcher above for a folder of photos. [Web demo over Wi-Fi](guides/setup.md#web-demo-in-quest-over-wi-fi)

### Research model

This repository includes the SHARP inference [source and notices](vendor-sharp/NOTICE). The [research checkpoint](https://github.com/Alexasandrovich/vr-memories/releases/tag/sharp-2572gikvuh) is distributed with Apple’s model agreement. On the GPU host, `python3.11 scripts/sharp_checkpoint.py` downloads the two parts, reassembles the original weights and verifies their SHA-256. The prebuilt browser demos run without the checkpoint.

Apple Machine Learning Research Model is licensed under the Apple Machine Learning Research Model License Agreement. The grant covers non-commercial scientific research and excludes product development and commercial use. [Full model terms](vendor-sharp/LICENSE_MODEL)
