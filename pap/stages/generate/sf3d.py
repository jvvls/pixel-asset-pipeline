"""Backend Stable Fast 3D (Stability AI Community License): https://github.com/Stability-AI/stable-fast-3d

Pesos gated no Hugging Face: aceite a licença em https://huggingface.co/stabilityai/stable-fast-3d
e faça login (.venv/Scripts/huggingface-cli login). As extensões texture_baker e uv_unwrapper precisam de
compilador C++ (no Windows: Visual Studio Build Tools); veja docs/SETUP.md.

Roda o run.py do SF3D num subprocesso (mesmo venv) e converte o mesh.glb (com UV e
albedo) para o formato comum do pipeline: raw.obj + raw_texture.png.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import trimesh
from PIL import Image

from ...config import ROOT

VENDOR = ROOT / "vendor" / "stable-fast-3d"
MODEL_ID = "stabilityai/stable-fast-3d"


def run(cfg: dict, stage_dir: Path, prepared: dict) -> tuple[dict, dict]:
    if not (VENDOR / "run.py").is_file():
        raise RuntimeError("vendor/stable-fast-3d não encontrado. Rode: python scripts/setup_models.py --sf3d")
    g = cfg["generate"]
    env = dict(os.environ)
    if g["device"] == "cpu":
        env["SF3D_USE_CPU"] = "1"
    tmp = stage_dir / "sf3d_out"
    t = time.time()
    # a imagem RGBA já recortada; o SF3D não remove fundo de novo se houver alpha
    cmd = [sys.executable, str(VENDOR / "run.py"), str(prepared["front_rgba"]),
           "--output-dir", str(tmp), "--texture-resolution", str(g["raw_texture_size"]),
           "--foreground-ratio", str(cfg["prepare"]["foreground_ratio"]), "--remesh_option", "none"]
    with open(stage_dir / "sf3d.log", "w", encoding="utf-8", errors="replace") as log:
        subprocess.run(cmd, cwd=VENDOR, env=env, stdout=log, stderr=subprocess.STDOUT, check=True)
    seconds = round(time.time() - t, 1)

    scene = trimesh.load(tmp / "0" / "mesh.glb", force="scene")
    mesh = trimesh.util.concatenate(list(scene.geometry.values())) if len(scene.geometry) > 1 \
        else next(iter(scene.geometry.values()))
    mesh = mesh.copy()
    # o GLB do SF3D é Y para cima com a frente da referência em -Z (conferido no preview: com
    # +Z o rosto saía na vista de costas); o pipeline espera Z para cima e frente em +X
    mesh.apply_transform(trimesh.transformations.rotation_matrix(np.pi / 2, [1, 0, 0]))
    mesh.apply_transform(trimesh.transformations.rotation_matrix(-np.pi / 2, [0, 0, 1]))
    mat = mesh.visual.material
    tex = getattr(mat, "baseColorTexture", None) or getattr(mat, "image", None)
    if tex is None:
        raise RuntimeError("SF3D não devolveu textura de cor base")
    Image.fromarray(np.array(tex.convert("RGB"))).save(stage_dir / "raw_texture.png")
    # include_texture=True é o que grava as UVs (vt); com False o trimesh descarta as UVs
    # (medido: 0 linhas vt). O .mtl/.png extras que ele grava junto não são usados.
    mesh.visual = trimesh.visual.TextureVisuals(uv=mesh.visual.uv)
    mesh.export(stage_dir / "raw.obj", include_texture=True)
    outputs = {"raw_obj": stage_dir / "raw.obj", "raw_texture": stage_dir / "raw_texture.png",
               "raw_glb": tmp / "0" / "mesh.glb"}
    extra = {"model": {"id": MODEL_ID, "license": "Stability AI Community License"},
             "device": g["device"], "timings": {"total": seconds}, "raw_faces": int(len(mesh.faces)),
             "orientation": {"up": "+Z", "front": "+X"}}
    return outputs, extra
