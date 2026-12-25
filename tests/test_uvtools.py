import numpy as np
import trimesh

from pap import uvtools


def _quad(uv_scale=0.5):
    v = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]], float)
    f = np.array([[0, 1, 2], [0, 2, 3]])
    uv = np.array([[0, 0], [1, 0], [1, 1], [0, 1]], float) * uv_scale
    return trimesh.Trimesh(v, f, visual=trimesh.visual.TextureVisuals(uv=uv), process=False)


def test_uv_mask_coverage():
    mask = uvtools.uv_mask(_quad(0.5), 64)
    assert abs(mask.mean() - 0.25) < 0.03
    assert mask[-1, 0] and not mask[0, -1]  # v=0 fica embaixo na imagem


def test_texel_density_unit_square():
    d = uvtools.texel_density(_quad(0.5), 256)
    assert abs(d["texels_per_meter_mean"] - 128) < 1
    assert abs(d["uv_coverage"] - 0.25) < 1e-6
