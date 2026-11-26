"""Renders STL files to PNG images so the model can visually check its own work.

Several parts are drawn in different colours, so the model (and the user) can
tell the components of an assembly apart.
"""

from __future__ import annotations

import io
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # no window, render to memory
import matplotlib.pyplot as plt
import numpy as np
from mpl_toolkits.mplot3d.art3d import Poly3DCollection
from stl import mesh as stl_mesh

# (title, elevation, azimuth)
VIEWS = [
    ("Isometric", 30, -60),
    ("Top (looking down -Z)", 90, -90),
    ("Front (looking along +Y)", 0, -90),
    ("Right (looking along -X)", 0, 0),
]

# Distinct, colour-blind friendly part colours (RGB 0-1)
PART_COLORS = [
    (0.36, 0.55, 0.80),  # blue
    (0.90, 0.60, 0.20),  # orange
    (0.35, 0.70, 0.45),  # green
    (0.80, 0.40, 0.55),  # rose
    (0.60, 0.50, 0.80),  # violet
    (0.55, 0.55, 0.55),  # grey
    (0.85, 0.80, 0.30),  # yellow
    (0.30, 0.70, 0.75),  # teal
]


def load_mesh(source) -> np.ndarray:
    """Triangles as an (n, 3, 3) array, from a path or bytes."""
    if isinstance(source, (bytes, bytearray)):
        return stl_mesh.Mesh.from_file("part.stl", fh=io.BytesIO(source)).vectors
    return stl_mesh.Mesh.from_file(str(source)).vectors


def part_color(index: int, color: list | tuple | None = None) -> tuple:
    """Use the colour from the CAD model if it has one, otherwise the palette."""
    if color:
        return tuple(color[:3])
    return PART_COLORS[index % len(PART_COLORS)]


def _shade(tris: np.ndarray, base: tuple, elev: float, azim: float) -> np.ndarray:
    normals = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    normals /= np.linalg.norm(normals, axis=1, keepdims=True) + 1e-12
    e, a = np.radians(elev), np.radians(azim)
    light = np.array([np.cos(e) * np.cos(a), np.cos(e) * np.sin(a), np.sin(e)])
    intensity = 0.35 + 0.65 * np.abs(normals @ light)
    return np.clip(np.array(base)[None, :] * intensity[:, None], 0, 1)


def render_views(sources, colors: list | None = None) -> list[bytes]:
    """Render the standard views of one or more parts. Returns one PNG (bytes) per view.

    `sources`: a path/bytes for one STL, or a list of them (one per part).
    `colors`:  optional list of per-part colours (None entries use the palette).
    """
    if isinstance(sources, (str, Path, bytes, bytearray)):
        sources = [sources]
    meshes = [load_mesh(s) for s in sources]
    colors = colors or [None] * len(meshes)
    bases = [part_color(i, c) for i, c in enumerate(colors)]

    # One collection for all parts, so matplotlib depth-sorts faces across parts.
    all_tris = np.concatenate(meshes)
    allpts = all_tris.reshape(-1, 3)
    lo, hi = allpts.min(axis=0), allpts.max(axis=0)
    center, span = (lo + hi) / 2, (hi - lo).max() / 2 * 1.1

    images = []
    for title, elev, azim in VIEWS:
        fig = plt.figure(figsize=(5, 5), dpi=100)
        ax = fig.add_subplot(111, projection="3d", proj_type="ortho")
        face_colors = np.concatenate([_shade(t, b, elev, azim) for t, b in zip(meshes, bases)])
        ax.add_collection3d(Poly3DCollection(all_tris, facecolors=face_colors, edgecolors="none"))
        for setter, c in zip((ax.set_xlim, ax.set_ylim, ax.set_zlim), center):
            setter(c - span, c + span)
        ax.set_box_aspect((1, 1, 1))
        ax.view_init(elev=elev, azim=azim)
        ax.set_xlabel("X")
        ax.set_ylabel("Y")
        ax.set_zlabel("Z")
        ax.set_title(title)
        buf = io.BytesIO()
        fig.savefig(buf, format="png", bbox_inches="tight")
        plt.close(fig)
        images.append(buf.getvalue())
    return images
