"""Análise das UVs da malha de jogo: máscara das ilhas no atlas e densidade de texels."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import trimesh


def load_uv_mesh(obj_path: str | Path) -> trimesh.Trimesh:
    mesh = trimesh.load(obj_path, process=False, force="mesh")
    if getattr(mesh.visual, "uv", None) is None:
        raise ValueError(f"{obj_path} não tem UVs")
    return mesh


def uv_mask(mesh: trimesh.Trimesh, size: int) -> np.ndarray:
    """Rasteriza os triângulos UV. True = texel coberto por alguma ilha."""
    uv = mesh.visual.uv
    mask = np.zeros((size, size), dtype=np.uint8)
    pts = np.empty_like(uv)
    pts[:, 0] = uv[:, 0] * size
    pts[:, 1] = (1.0 - uv[:, 1]) * size  # v para cima -> linha da imagem para baixo
    tris = np.round(pts[mesh.faces] * 16).astype(np.int32)  # subpixel (shift=4)
    cv2.fillPoly(mask, list(tris), 1, lineType=cv2.LINE_8, shift=4)
    return mask.astype(bool)


def texel_density(mesh: trimesh.Trimesh, size: int) -> dict:
    """Texels por metro (raiz da razão área UV em texels / área 3D), global e por face."""
    uv = mesh.visual.uv[mesh.faces] * size
    a_uv = 0.5 * np.abs(
        (uv[:, 1, 0] - uv[:, 0, 0]) * (uv[:, 2, 1] - uv[:, 0, 1])
        - (uv[:, 2, 0] - uv[:, 0, 0]) * (uv[:, 1, 1] - uv[:, 0, 1])
    )
    a_3d = mesh.area_faces
    ok = a_3d > 1e-12
    dens = np.sqrt(a_uv[ok] / a_3d[ok])
    w = a_3d[ok] / a_3d[ok].sum()
    return {
        "atlas_size": size,
        "uv_coverage": round(float(a_uv.sum() / size**2), 4),
        "texels_per_meter_mean": round(float((dens * w).sum()), 1),
        "texels_per_meter_p10": round(float(np.percentile(dens, 10)), 1),
        "texels_per_meter_p90": round(float(np.percentile(dens, 90)), 1),
        "surface_area_m2": round(float(a_3d.sum()), 4),
    }
