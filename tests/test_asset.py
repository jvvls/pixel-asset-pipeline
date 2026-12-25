"""Integridade de um asset gerado. Aponte com PAP_ASSET=assets/<nome>; sem isso, usa todos os assets/*/."""

import json
import os
import subprocess
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from pap import STAGES, uvtools
from pap.blender_runner import blender_exe
from pap.manifest import file_hash

ROOT = Path(__file__).resolve().parent.parent


def _assets():
    if os.environ.get("PAP_ASSET"):
        return [Path(os.environ["PAP_ASSET"])]
    return sorted(p.parent for p in (ROOT / "assets").glob("*/manifest.json"))


ASSETS = _assets()
pytestmark = pytest.mark.skipif(not ASSETS, reason="nenhum asset gerado em assets/")


@pytest.fixture(params=ASSETS, ids=lambda p: p.name)
def asset(request):
    d = request.param
    man = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
    return d, man


def test_all_stages_done_and_hashes_match(asset):
    d, man = asset
    for stage in STAGES:
        st = man["stages"].get(stage)
        assert st and st["status"] == "done", f"etapa {stage} não concluída"
        for key, rel in st["outputs"].items():
            p = d / rel
            assert p.is_file() and p.stat().st_size > 0, f"{stage}.{key} ausente: {rel}"
            assert file_hash(p) == st["hashes"][key], f"{rel} mudou desde a etapa {stage}"


def test_texture_resolution_and_palette(asset):
    d, man = asset
    t = man["config"]["texture"]
    img = np.array(Image.open(d / man["stages"]["texture"]["outputs"]["texture_final"]).convert("RGB"))
    assert img.shape[:2] == (t["size"], t["size"])
    assert len(np.unique(img.reshape(-1, 3), axis=0)) <= t["palette_size"]


def test_game_mesh_uvs_and_budget(asset):
    d, man = asset
    mesh = uvtools.load_uv_mesh(d / man["stages"]["cleanup"]["outputs"]["obj"])
    uv = mesh.visual.uv
    assert uv.min() >= -1e-4 and uv.max() <= 1 + 1e-4, "UV fora de [0,1]"
    target = man["config"]["cleanup"]["target_polygons"]
    assert len(mesh.faces) <= target * 1.02
    assert len(mesh.faces) >= min(target, man["stages"]["cleanup"]["mesh"]["raw_triangles"]) * 0.8


def test_fbx_reimports_in_blender(asset, tmp_path):
    d, man = asset
    fbx = d / man["stages"]["export"]["outputs"]["fbx"]
    assert fbx.read_bytes()[:18] == b"Kaydara FBX Binary"
    exe = blender_exe(man["config"])
    out = tmp_path / "r.json"
    expr = (
        "import bpy,json;bpy.ops.wm.read_factory_settings(use_empty=True);"
        f"bpy.ops.import_scene.fbx(filepath=r'{fbx}');"
        "o=[o for o in bpy.data.objects if o.type=='MESH'][0];"
        "json.dump({'tris':sum(len(p.vertices)-2 for p in o.data.polygons),'uv':len(o.data.uv_layers),"
        "'dims':list(o.dimensions)},"
        f"open(r'{out}','w'))"
    )
    try:
        subprocess.run([exe, "-b", "--factory-startup", "--python-expr", expr], check=True, capture_output=True,
                       timeout=300)
    except FileNotFoundError:
        pytest.skip("Blender não encontrado")
    r = json.loads(out.read_text())
    assert r["uv"] >= 1
    assert r["tris"] == man["stages"]["export"]["export"]["triangles"]
    h = man["config"]["cleanup"]["height_m"]
    if h:
        assert abs(max(r["dims"]) - h) < 0.05 * h or abs(sorted(r["dims"])[1] - h) < 0.05 * h
