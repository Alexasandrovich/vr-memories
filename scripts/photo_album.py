"""A local photo catalogue, thumbnail service and device-aware build queue."""
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from sharp_checkpoint import stream_sha256
import hashlib
import io
import json
import os
from pathlib import Path
import re
from queue import SimpleQueue
import secrets
import subprocess
import sys
import threading
import time
from PIL import Image, ImageOps
from gpu_host import GPU_HOST

FORMATS = {".jpg", ".jpeg", ".png", ".webp"}
SSH = ["ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=6", "-o", "ServerAliveInterval=10",
       "-o", "ServerAliveCountMax=3", GPU_HOST]
HELPER = "cd vr-memories && .venv/bin/python research-v2/build_album_scene.py"


def build_command(mode, digest):
    if os.environ.get("VR_LOCAL_GPU") == "1":
        return [sys.executable, str(Path(__file__).with_name("build_album_scene.py")), mode, digest]
    return SSH + [f"{HELPER} {mode} {digest}"]


class PhotoAlbum:
    def __init__(self, folder, output, portable=False, devices=None):
        self.portable = portable
        self.folder = folder.resolve()
        self.output = output
        self.lock = threading.RLock()
        if portable and devices is None:
            from album_hardware import detect
            devices = detect()
        devices = devices if portable and devices else ["cpu"]
        self.devices = SimpleQueue()
        for device in devices:
            self.devices.put(device)
        self.capacity = len(devices)
        self.worker = ThreadPoolExecutor(max_workers=self.capacity, thread_name_prefix="album")
        self.paths = {}
        self.jobs = {}
        self.known = {}
        for directory, name in [("023-2-jpg","023-2"), ("mountain-memory","mountain-memory")]:
            path = output / directory / "scene.json"
            if path.exists():
                data = json.loads(path.read_text())
                self.known[data["source_sha256"]] = self.ready(name, data)

    @staticmethod
    def ready(name, data):
        return dict(state="ready", scene=name, width=data["width"], height=data["height"],
                    fov=data["vertical_fov_deg"])

    @staticmethod
    @lru_cache(maxsize=4096)
    def digest(path, signature):
        with path.open("rb") as stream:
            return stream_sha256(stream)

    def catalog(self):
        photos, paths = [], {}
        if not self.folder.is_dir():
            raise FileNotFoundError("The photo folder is unavailable")
        for path in sorted(self.folder.rglob("*"), key=lambda p:p.as_posix().casefold()):
            relative = path.relative_to(self.folder)
            if any(part.startswith(".") for part in relative.parts) or path.suffix.lower() not in FORMATS:
                continue
            if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(self.folder):
                continue
            try:
                stat = path.stat()
                key = self.digest(path,(stat.st_size,stat.st_mtime_ns,stat.st_ino))
            except FileNotFoundError:
                continue
            paths[key] = path
            with self.lock:
                ready = self.jobs.get(key,self.known.get(key,{})).get("state") == "ready"
            volume = self.prepared_volume(key) is not None
            photos.append(dict(id=key, name=str(relative), ready=ready or volume, volume=volume))
        with self.lock:
            self.paths = paths
        return dict(name=self.folder.name, photos=photos)

    def photo(self, key):
        with self.lock:
            path = self.paths.get(key)
        if path is None or not path.resolve().is_relative_to(self.folder) or not path.is_file():
            raise KeyError("Фотография больше недоступна")
        return path

    def prepared_volume(self, key):
        if not re.fullmatch(r"[a-f0-9]{64}", key):
            return None
        directories = [self.output / "walk-v12", self.output.parent / ".local/automatic-volumes-v12",
                       self.output.parent / "example/walks"]
        if self.portable:
            directories.append(self.output / "sharp-walk-v1")
        for directory in directories:
            candidate = directory / (key + ".glb")
            if candidate.is_file() and not candidate.is_symlink():
                return candidate
        return None

    @staticmethod
    @lru_cache(maxsize=256)
    def make_thumbnail(key, path):
        with Image.open(path) as image:
            image.draft("RGB",(512,512))
            oriented = ImageOps.exif_transpose(image)
            oriented.thumbnail((480,480))
            image = oriented.convert("RGB")
            out = io.BytesIO()
            image.save(out,"JPEG",quality=86)
            return out.getvalue()

    def status(self,key):
        if self.portable and self.prepared_volume(key):
            return {"state": "ready", "volume": True}
        with self.lock:
            return self.jobs.get(key,self.known.get(key,{"state":"idle"})).copy()

    def select(self,key):
        self.photo(key)
        with self.lock:
            current = self.status(key)
            if current["state"] in ("idle","error"):
                self.jobs[key] = {"state":"queued"}
                self.worker.submit(self.build,key)
            return self.status(key)

    def prepare_all(self):
        # Keep no more than one batch in flight. Never enqueue a whole
        # directory in front of a photo chosen from inside the headset.
        active = set()
        keys = iter(dict.fromkeys(item["id"] for item in self.catalog()["photos"]))
        exhausted = False
        while not exhausted or active:
            while not exhausted and len(active) < self.capacity:
                key = next(keys, None)
                if key is None:
                    exhausted = True
                    break
                if self.prepared_volume(key):
                    continue
                try:
                    self.select(key)
                    active.add(key)
                except KeyError:
                    continue
            if active:
                time.sleep(.25)
                active = {k for k in active if self.status(k)["state"] not in ("ready", "error")}
        print("Background preparation finished. Reopen the album for updated 3D badges.", flush=True)

    def update(self,key,**data):
        with self.lock:
            self.jobs[key] = data

    def build(self,key):
        try:
            if self.portable:
                self.update(key, state="model")
                from sharp_volume import build_volume, active_device
                target = self.output / "sharp-walk-v1" / (key + ".glb")
                device = self.devices.get()
                try:
                    started = time.monotonic()
                    print(f"Preparing {key[:10]} on {active_device(device)}", flush=True)
                    build_volume(self.photo(key), key, target, lambda stage: self.update(key, state=stage), device)
                    print(f"Scene ready on {active_device(device)} in {time.monotonic()-started:.1f}s", flush=True)
                finally:
                    self.devices.put(device)
                self.update(key, state="ready", volume=True)
                return
            self.update(key,state="checking")
            # Only a digest obtained from the catalogue reaches the remote shell.
            assert re.fullmatch("[a-f0-9]{64}",key)
            result = subprocess.run(build_command("check", key),capture_output=True,check=True,timeout=30)
            data = json.loads(result.stdout)
            if data is None:
                self.update(key,state="building")
                with self.photo(key).open("rb") as stream:
                    result = subprocess.run(build_command("build", key),stdin=stream,capture_output=True,check=True,timeout=420)
                data = json.loads(result.stdout)
            self.update(key,**self.ready("album-"+key,data))
        except Exception as error:
            detail = getattr(error,"stderr",b"") or b""
            print("Album build:",key[:10],str(error),detail[-1200:].decode(errors="replace"),flush=True)
            message = "Could not prepare this photo. See the computer log and retry."
            if isinstance(error, ValueError):
                message = str(error)
            self.update(key, state="error", message=message)

class AlbumPairing:
    """Short-lived local enrollment code; remember only hashes of device cookies."""
    def __init__(self, store):
        self.store = store
        self.lock = threading.Lock()
        self.code = None
        self.expires = 0
        self.attempts = []
        self.tokens = set(json.loads(store.read_text()) if store.exists() else [])

    def local_code(self):
        with self.lock:
            if not self.code or time.monotonic() >= self.expires:
                self.code = f"{secrets.randbelow(1000000):06d}"
                self.expires = time.monotonic()+900
            return self.code

    def authorize(self, value):
        now = time.monotonic()
        with self.lock:
            self.attempts = [t for t in self.attempts if now-t<60]
            if len(self.attempts)>=8:
                raise TimeoutError("Подождите минуту перед следующей попыткой.")
            self.attempts.append(now)
            if not self.code or self.expires<=now or not secrets.compare_digest(self.code,value):
                return None
            token = secrets.token_urlsafe(32)
            enrolled = self.tokens | {hashlib.sha256(token.encode()).hexdigest()}
            temp = self.store.with_suffix(".tmp")
            fd = os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
            with os.fdopen(fd,"w") as f:
                json.dump(sorted(enrolled),f)
            temp.replace(self.store)
            self.tokens = enrolled
            self.code = None
            self.attempts.clear()
            return token

    def accepts(self,token):
        return hashlib.sha256(token.encode()).hexdigest() in self.tokens
