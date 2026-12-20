"""Write the local viewer's indexed, photo-projected GLB format."""
import io
import json
import math
import struct
import numpy as np
from PIL import Image


def write_volume(path, layers, images, focal, height, gaussian_count):
    blob = bytearray()
    views = []
    accessors = []
    meshes = []
    pngs = []

    def block(raw):
        blob.extend(bytes(-len(blob) % 4))
        start = len(blob)
        blob.extend(raw)
        views.append(dict(buffer=0, byteOffset=start, byteLength=len(raw)))
        return len(views) - 1

    def attr(a, t, typ, bounds=False):
        rec = dict(
            bufferView=block(a.tobytes()), componentType=typ, count=len(a), type=t
        )
        if bounds:
            rec.update(min=a.min(0).tolist(), max=a.max(0).tolist())
        accessors.append(rec)
        return len(accessors) - 1

    for image in images:
        file = io.BytesIO()
        Image.fromarray(image).save(file, "PNG", compress_level=2)
        pngs.append(dict(bufferView=block(file.getvalue()), mimeType="image/png"))

    for i, (vertices, faces, projection) in enumerate(layers):
        attrs = {
            "POSITION": attr(vertices.astype("<f4"), "VEC3", 5126, True),
            "_PHOTO_PROJECTION": attr(projection.astype("<f4"), "VEC3", 5126),
            "_PHOTO_WEIGHT": attr(np.ones(len(vertices), dtype="<f4"), "SCALAR", 5126),
        }
        index = attr(faces.astype("<u4").ravel(), "SCALAR", 5125)
        primitive = dict(attributes=attrs, indices=index, material=0, extras=dict(sourcePhoto=i))
        meshes.append(dict(primitives=[primitive]))
    ids = list(range(len(meshes)))
    extras = dict(
        eye=[0, 0, 0], target=[0, 0, -1], cameraUp=[0, 1, 0],
        fov=math.degrees(2 * math.atan(height / (2 * focal))),
        reconstruction="Apple SHARP", gaussianCount=gaussian_count,
    )
    textures = [dict(source=i) for i in range(len(images))]
    blob.extend(bytes(-len(blob) % 4))
    doc = dict(
        asset={"version": "2.0"},
        scene=0,
        scenes=[{"nodes": ids}],
        nodes=[{"mesh": i} for i in ids],
        meshes=meshes,
        materials=[{"doubleSided": True}],
        buffers=[{"byteLength": len(blob)}],
        bufferViews=views,
        accessors=accessors,
        images=pngs,
        textures=textures,
        extras=extras,
    )
    header = json.dumps(doc, separators=(",", ":")).encode()
    header += b" " * (-len(header) % 4)
    with path.open("wb") as fp:
        fp.write(struct.pack("<4sII", b"glTF", 2, 28 + len(header) + len(blob)))
        fp.write(struct.pack("<I4s", len(header), b"JSON"))
        fp.write(header)
        fp.write(struct.pack("<I4s", len(blob), b"BIN\0"))
        fp.write(blob)
