"""Build a public sample in a fresh portable container and verify its cache."""
import json
from pathlib import Path
import struct
import sys
import time

sys.path.insert(0, "/app/scripts")
from photo_album import PhotoAlbum


def main():
    album = PhotoAlbum(Path("/photos"), Path("/app/outputs"), portable=True)
    photo = next(item for item in album.catalog()["photos"] if item["name"] == "photo.webp")
    key = photo["id"]
    assert not photo["volume"]
    job = album.select(key)
    previous = None
    while job["state"] not in ("ready", "error"):
        if job["state"] != previous:
            previous = job["state"]
            print(previous, flush=True)
        time.sleep(1)
        job = album.status(key)
    assert job.get("volume"), job
    path = album.prepared_volume(key)
    with path.open("rb") as stream:
        magic, version, size, length, kind = struct.unpack("<4sIII4s", stream.read(20))
        assert (magic, version, size, kind) == (b"glTF", 2, path.stat().st_size, b"JSON")
        doc = json.loads(stream.read(length))
    assert doc["extras"]["gaussianCount"] == 1179648
    assert len(doc["meshes"]) == 2
    assert len(doc["textures"]) == 2
    restarted = PhotoAlbum(album.folder, album.output, portable=True)
    restarted.catalog()
    assert restarted.select(key) == {"state": "ready", "volume": True}
    print("SHARP reconstruction and warm start passed", flush=True)


if __name__ == "__main__":
    main()
