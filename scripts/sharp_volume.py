"""Prepare a camera-aligned, layered walk from Apple's full SHARP prediction."""
import ctypes
import io
import math
import threading
import time
from pathlib import Path
import tempfile

import cv2
import numpy as np
from PIL import Image, ImageCms, ImageOps
import torch

from sharp_inference import infer, predictor, release
from sharp.utils.gaussians import Gaussians3D, compose_covariance_matrices
from sharp_checkpoint import stream_sha256

ROOT = Path(__file__).resolve().parents[1]


_cpu_lock = threading.Lock()
_failed = set()


def metal_predict(pixels, ratio):
    # Only numerical arrays pass through this private, short-lived mount.
    with tempfile.TemporaryDirectory(prefix="job-", dir="/metal") as job:
        folder = Path(job)
        np.savez(folder / "pending-input.npz", pixels=pixels.numpy(), ratio=ratio)
        (folder / "pending-input.npz").replace(folder / "input.npz")
        deadline = time.monotonic() + 255
        while not (folder / "result.npz").is_file():
            if (folder / "failed").exists() or time.monotonic() > deadline:
                raise RuntimeError("The Metal helper stopped or timed out")
            time.sleep(.15)
        with np.load(folder / "result.npz", allow_pickle=False) as data:
            return Gaussians3D(*(torch.from_numpy(data[f"arr_{i}"]) for i in range(5)))


def active_device(device):
    return "cpu" if device in _failed else device


def dispatch(device, pixels, ratio):
    if active_device(device) != "cpu":
        try:
            if device == "mps":
                return metal_predict(pixels, ratio)
            with torch.cuda.device(device):
                return infer(device, pixels, ratio)
        except (RuntimeError, ValueError, OSError, AssertionError, MemoryError) as error:
            print(f"{device} failed ({error}). Retrying full SHARP on CPU.", flush=True)
            _failed.add(device)
            release(device)
        if device.startswith("cuda"):
            try:
                with torch.cuda.device(device):
                    torch.cuda.empty_cache()
            except (RuntimeError, AssertionError):
                pass
    with _cpu_lock:
        return infer("cpu", pixels, ratio)


def read_source(path, key):
    with path.open("rb") as source:
        if stream_sha256(source) != key:
            raise ValueError("Photo changed during preparation. Reopen the album.")
        source.seek(0)
        with Image.open(source) as image:
            focal_35 = image.getexif().get_ifd(0x8769).get(41989)
            photo = ImageOps.exif_transpose(image)
    if min(photo.size) < 128:
        raise ValueError("Choose a photo at least 128 pixels wide and tall.")
    if photo.info.get("icc_profile"):
        profile = ImageCms.ImageCmsProfile(io.BytesIO(photo.info["icc_profile"]))
        photo = ImageCms.profileToProfile(photo, profile, ImageCms.createProfile("sRGB"), outputMode="RGB")
    else:
        photo = photo.convert("RGB")
    w, h = photo.size
    focal = (float(focal_35) * math.hypot(w, h) / math.hypot(36, 24)
             if focal_35 and float(focal_35) > 0 else w / (2 * math.tan(math.pi / 6)))
    return photo, focal


@torch.inference_mode()
def predict(photo, focal, device="cpu"):
    # Same input and disparity convention as sharp.cli.predict.predict_image.
    # Rasterize directly in the capture camera before the world transform.
    image = torch.from_numpy(np.array(photo)).permute(2, 0, 1).float().div_(255)
    pixels = torch.nn.functional.interpolate(image[None], (1536, 1536), mode="bilinear", align_corners=True)
    del image
    return dispatch(device, pixels, focal / photo.width)


def rasterize(g, width, height):
    """Project anisotropic covariances and integrate splats in depth order."""
    rows = []
    scale = torch.tensor([width / 2, height / 2])
    for start in range(0, g.mean_vectors.shape[1], 65536):
        part = slice(start, start + 65536)
        xyz = g.mean_vectors[0, part]
        z = xyz[:, 2:3].clamp_min(.001)
        ndc = xyz[:, :2] / z
        jacobian = torch.cat((torch.eye(2).expand(len(z), -1, -1), -ndc[..., None]), dim=2)
        jacobian *= (scale / z)[..., None]
        covariance = compose_covariance_matrices(g.quaternions[0, part], g.singular_values[0, part])
        projected = jacobian @ covariance @ jacobian.transpose(-1, -2)
        conic = projected[:, [0, 0, 1], [0, 1, 1]]
        rows.append(torch.cat(((ndc + 1) * scale - .5, z, conic,
                               g.opacities[0, part, None], g.colors[0, part]), dim=1).numpy())
    splats = np.ascontiguousarray(np.concatenate(rows), dtype=np.float32)
    order = np.argsort(splats[:, 2]).astype(np.int32)
    output = np.zeros((height, width, 6), dtype=np.float32)
    raster = ctypes.CDLL(str(ROOT / "splat.so")).raster
    raster.argtypes = [ctypes.c_int] * 3 + [ctypes.c_void_p] * 3
    raster.restype = None
    raster(width, height, len(order), splats.ctypes.data, order.ctypes.data, output.ctypes.data)
    return output


def surface(depth, aspect, focal_ratio, longest, split):
    """Match the original camera exactly and break faces at depth steps."""
    h, w = depth.shape
    scale = longest / max(w, h)
    rows, cols = max(2, round(h * scale)), max(2, round(w * scale))
    v, u = np.mgrid[0:rows, 0:cols].astype(np.float32)
    u = u.ravel() / (cols - 1)
    v = v.ravel() / (rows - 1)
    x = np.clip(np.rint(u * w - .5).astype(int), 0, w - 1)
    y = np.clip(np.rint(v * h - .5).astype(int), 0, h - 1)
    z = depth[y, x]
    p = np.arange(rows * cols).reshape(rows, cols)[:-1, :-1].ravel()
    triangles = np.vstack((np.stack((p, p + cols, p + 1), axis=1),
                           np.stack((p + 1, p + cols, p + cols + 1), axis=1)))
    if split:
        depths = z[triangles]
        continuous = depths.max(axis=1) < depths.min(axis=1) * 1.08
        # A dropped triangle leaves a line of background at the original pose.
        # Partition each cut face into three local patches at its corners.
        # They cover exactly the source triangle but can separate in stereo.
        cuts = triangles[~continuous]
        triangles = triangles[continuous]
        if len(cuts):
            corners = cuts.ravel()
            edges = np.roll(cuts, -1, axis=1).ravel()
            previous = np.roll(cuts, 1, axis=1).ravel()
            ids = len(z) + np.arange(len(corners) * 3).reshape(-1, 3)
            triangles = np.vstack((triangles, np.column_stack((corners, ids[:, 0], ids[:, 1])),
                                   np.column_stack((corners, ids[:, 1], ids[:, 2]))))

            def extend(coord):
                a, b, c = coord[corners], coord[edges], coord[previous]
                extra = np.column_stack(((a + b) / 2, (a + b + c) / 3, (a + c) / 2))
                return np.concatenate((coord, extra.ravel()))

            u, v = extend(u), extend(v)
            z = np.concatenate((z, np.repeat(z[corners], 3)))
    points = np.column_stack(((u - .5) * z / focal_ratio, (.5 - v) * z / (aspect * focal_ratio), -z))
    projection = np.column_stack((u * z, v * z, z))
    return points, triangles, projection


def background_texture(rgb, depth, far, render):
    """Continue local background detail behind contours, guided by hidden splats."""
    from scipy.spatial import cKDTree

    mask = (far > depth * 1.10).astype(np.uint8)
    base = cv2.inpaint(rgb, mask, 3, cv2.INPAINT_NS)
    observed = (render[..., 2] > .25) & (mask > 0)
    linear = render[..., 3:][observed] / render[..., 2:3][observed]
    srgb = np.where(linear < .0031308, linear * 12.92, 1.055 * np.maximum(0, linear)**(1/2.4) - .055)
    base[observed] = np.clip(srgb * 255, 0, 255).astype(np.uint8)
    # Copy overlapping patches, not individual pixels, so straight edges and
    # fine texture do not turn into streaks during sideways motion.
    size, step = 28, 12
    half = size // 2
    h, w = mask.shape
    valid = cv2.dilate(mask, np.ones((size + 4,) * 2, np.uint8)) == 0
    valid[:half] = valid[-half:] = False
    valid[:, :half] = valid[:, -half:] = False
    donors = np.argwhere(valid[::4, ::4]) * 4
    if not len(donors):
        return base
    centers = np.argwhere(mask[::step, ::step]) * step
    if not len(centers):
        return base
    centers = np.clip(centers, half, (h - half, w - half))
    # Avoid a visible grid when several patches share the same donor.
    variations = np.random.default_rng(42).integers(-4, 5, size=centers.shape)
    centers = np.clip(centers + variations, half, (h - half, w - half))

    def features(image, z, coords):
        y, x = coords.T
        color = cv2.blur(image, (size, size))[y, x]
        return np.column_stack((color, coords * [.35, .10], np.log(z[y, x]) * 36))

    tree = cKDTree(features(rgb, depth, donors))
    _, indices = tree.query(features(base, far, centers), eps=.2)
    result = np.zeros_like(rgb, dtype=np.float32)
    weights = np.zeros((h, w, 1), dtype=np.float32)
    window = np.outer(np.hanning(size), np.hanning(size)).astype(np.float32)[..., None]
    for (y, x), (sy, sx) in zip(centers - half, donors[indices] - half):
        result[y:y+size, x:x+size] += window * rgb[sy:sy+size, sx:sx+size]
        weights[y:y+size, x:x+size] += window
    use = (mask > 0) & (weights[..., 0] > .1)
    detail = result[use] / weights[use]
    base[use] = np.rint(.55 * detail + .45 * base[use]).astype(np.uint8)
    return base


def layers_for_walk(render, photo, focal):
    h, w = render.shape[:2]
    depth = render[..., 0].copy()
    invalid = (render[..., 1] < .05).astype(np.uint8)
    if invalid.all():
        raise ValueError("No visible SHARP surfaces")
    if invalid.any():
        depth = cv2.inpaint(depth, invalid, 3, cv2.INPAINT_NS)
    depth = cv2.medianBlur(np.clip(depth, .08, 1000), 3)
    # Extend the farther surface behind silhouettes. Only the newly revealed
    # regions sample this layer. The front layer uses the original photograph.
    rgb = np.asarray(photo)
    plate = cv2.resize(rgb, (w, h), interpolation=cv2.INTER_AREA)
    # Propagate only genuine occlusion edges, not gentle ground slopes.
    near_edge = cv2.dilate(depth, np.ones((7, 7), np.uint8)) > 1.10 * depth
    seeds = cv2.dilate(depth, np.ones((9, 9), np.uint8)) * near_edge
    radius = max(3, round(.055 * max(h, w)))
    far = np.maximum(depth, cv2.dilate(seeds, np.ones((radius, 2 * radius + 1), np.uint8)))
    plate = background_texture(plate, depth, far, render)
    camera = photo.width / photo.height, focal / photo.width
    # Smooth the hidden layer's depth only. Its color never filters the
    # photograph. A depth cliff here would stretch texels across a gap.
    behind = 1 / cv2.GaussianBlur(1 / far, (0, 0), sigmaX=max(2, radius / 3))
    back = surface(np.maximum(behind, depth) * 1.025, *camera, 150, False)
    front = surface(depth, *camera, 480, True)
    return [back, front], [plate, rgb]


def build_volume(source, key, target, progress, device="cpu"):
    from volume_export import write_volume
    photo, focal = read_source(source, key)
    scale = min(1., 1280 / max(photo.size))
    if min(photo.size) * scale < 32:
        raise ValueError("Choose a less extreme aspect ratio.")
    progress("model")
    predictor("cpu")
    progress("building")
    gaussians = predict(photo, focal, device)
    progress("projecting")
    render = rasterize(gaussians, round(photo.width * scale), round(photo.height * scale))
    layers, images = layers_for_walk(render, photo, focal)
    target.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        output = Path(tmp) / "scene.glb"
        write_volume(output, layers, images, focal, photo.height, gaussians.mean_vectors.shape[1])
        output.replace(target)
