"""Backend TripoSR (MIT): https://github.com/VAST-AI-Research/TripoSR

O código fica em vendor/TripoSR (scripts/setup_models.py clona no commit fixado).
O torchmcubes original exige compilar CUDA; aqui ele é substituído pelo marching
cubes do scikit-image antes de importar o tsr.
"""

from __future__ import annotations

import subprocess
import sys
import time
import types
from pathlib import Path

import numpy as np
from PIL import Image

from ...config import ROOT

VENDOR = ROOT / "vendor" / "TripoSR"
MODEL_ID = "stabilityai/TripoSR"


def _install_mcubes_shim():
    """Fornece `torchmcubes.marching_cubes(volume, level)` usando scikit-image."""
    if "torchmcubes" in sys.modules:
        return
    import torch
    from skimage import measure

    def marching_cubes(volume, level):
        vol = volume.detach().float().cpu().numpy()
        verts, faces, _, _ = measure.marching_cubes(vol, level)
        # torchmcubes devolve vértices em ordem (x, y, z) = índices invertidos;
        # o tsr reordena com [..., [2, 1, 0]], então devolvemos na ordem dele.
        verts = verts[:, ::-1].copy()
        # Inverter os eixos espelha a malha; inverter a ordem dos índices devolve as
        # normais para fora (conferido: volume com sinal positivo).
        faces = faces[:, ::-1].copy()
        return torch.from_numpy(verts).float(), torch.from_numpy(faces.astype(np.int64))

    shim = types.ModuleType("torchmcubes")
    shim.marching_cubes = marching_cubes
    sys.modules["torchmcubes"] = shim


def _bake_texture(mesh, model, scene_code, resolution: int) -> dict:
    """Igual ao tsr.bake_texture, mas consulta o triplane no device do modelo.

    O original monta as posições na CPU e falha com o modelo na GPU.
    """
    import torch
    from tsr.bake_texture import make_atlas, rasterize_position_atlas

    padding = round(max(2, resolution / 256))
    atlas = make_atlas(mesh, resolution, padding)
    pos_tex = rasterize_position_atlas(mesh, atlas["vmapping"], atlas["indices"], atlas["uvs"], resolution, padding)
    flat = pos_tex.reshape(-1, 4)
    positions = torch.tensor(flat[:, :3], device=scene_code.device)
    with torch.no_grad():
        rgb = model.renderer.query_triplane(model.decoder, positions, scene_code)["color"]
    rgba = np.concatenate([rgb.float().cpu().numpy().reshape(-1, 3), flat[:, 3:4]], axis=1)
    rgba[rgba[:, 3] == 0.0] = 0
    return {**atlas, "colors": rgba.reshape(resolution, resolution, 4)}


def _vendor_commit() -> str | None:
    try:
        return subprocess.check_output(["git", "-C", str(VENDOR), "rev-parse", "HEAD"], text=True).strip()
    except Exception:
        return None


def run(cfg: dict, stage_dir: Path, prepared: dict) -> tuple[dict, dict]:
    if not (VENDOR / "tsr").is_dir():
        raise RuntimeError("vendor/TripoSR não encontrado. Rode: python scripts/setup_models.py")
    _install_mcubes_shim()
    sys.path.insert(0, str(VENDOR))
    import torch
    import xatlas
    from tsr.system import TSR

    g = cfg["generate"]
    device = g["device"] if (g["device"] == "cpu" or torch.cuda.is_available()) else "cpu"
    timings = {}

    t = time.time()
    model = TSR.from_pretrained(MODEL_ID, config_name="config.yaml", weight_name="model.ckpt")
    model.renderer.set_chunk_size(g["chunk_size"])
    model.to(device)
    timings["load"] = round(time.time() - t, 1)
    if device.startswith("cuda"):
        torch.cuda.reset_peak_memory_stats()

    image = Image.open(prepared["front_gray"]).convert("RGB")
    t = time.time()
    with torch.no_grad():
        scene_codes = model([image], device=device)
    timings["infer"] = round(time.time() - t, 1)

    t = time.time()
    # malha com cor por vértice (registro da saída original do modelo)
    mesh_vc = model.extract_mesh(scene_codes, True, resolution=g["mc_resolution"])[0]
    mesh_vc.export(stage_dir / "raw_vc.ply")
    timings["extract"] = round(time.time() - t, 1)

    t = time.time()
    mesh = model.extract_mesh(scene_codes, False, resolution=g["mc_resolution"])[0]
    bake = _bake_texture(mesh, model, scene_codes[0], g["raw_texture_size"])
    xatlas.export(
        str(stage_dir / "raw.obj"),
        mesh.vertices[bake["vmapping"]],
        bake["indices"],
        bake["uvs"],
        mesh.vertex_normals[bake["vmapping"]],
    )
    Image.fromarray((bake["colors"] * 255.0).astype(np.uint8)).transpose(Image.FLIP_TOP_BOTTOM).save(
        stage_dir / "raw_texture.png"
    )
    timings["bake"] = round(time.time() - t, 1)

    peak = None
    if device.startswith("cuda"):
        peak = round(torch.cuda.max_memory_allocated() / 2**20)

    outputs = {
        "raw_obj": stage_dir / "raw.obj",
        "raw_texture": stage_dir / "raw_texture.png",
        "raw_vc": stage_dir / "raw_vc.ply",
    }
    extra = {
        "model": {"id": MODEL_ID, "code": "VAST-AI-Research/TripoSR", "commit": _vendor_commit(), "license": "MIT"},
        "device": device,
        "peak_vram_mib": peak,
        "timings": timings,
        "raw_faces": int(len(mesh.faces)),
        # orientação da saída: Z para cima, frente da referência olhando para +X
        "orientation": {"up": "+Z", "front": "+X"},
    }
    return outputs, extra
