"""Etapa texture: gera as texturas pixel art dos caminhos A e B e o relatório de problemas.

A: textura do próprio modelo 3D (bake da malha bruta nas UVs de jogo) -> pixel art.
B: referências projetadas nas UVs (pap/blender/project_texture.py), combinadas por
   visibilidade; o que nenhuma vista viu recebe a textura do caminho A (nunca a frente
   espelhada nas costas) -> pixel art.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import numpy as np
from PIL import Image

from .. import pixelart, uvtools
from ..blender_runner import run_script

VIEW_PRIORITY = {"front": 1.0, "side": 0.8, "back": 0.9}
CONFIDENCE_MIN = 0.08  # soma de pesos abaixo disso = região não vista pela referência


def _load_rgb(path) -> np.ndarray:
    return np.array(Image.open(path).convert("RGB"))


def _load_gray(path) -> np.ndarray:
    return np.array(Image.open(path).convert("L")).astype(np.float32) / 255.0


def combine_projections(views: dict, fallback: np.ndarray, mask: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Média ponderada das vistas projetadas; devolve (imagem, confiança 0..1)."""
    acc = np.zeros(fallback.shape, dtype=np.float32)
    wsum = np.zeros(fallback.shape[:2], dtype=np.float32)
    for name, files in views.items():
        w = _load_gray(files["weight"])
        if w.max() > 0:
            w = w / w.max()
        w = (w ** 2) * (_load_gray(files["alpha"]) > 0.5) * VIEW_PRIORITY.get(name, 0.8)
        acc += _load_rgb(files["color"]).astype(np.float32) * w[..., None]
        wsum += w
    proj = acc / np.maximum(wsum, 1e-6)[..., None]
    t = np.clip((wsum - CONFIDENCE_MIN) / CONFIDENCE_MIN, 0, 1)[..., None]
    out = fallback.astype(np.float32) * (1 - t) + proj * t
    out[~mask] = 0
    return np.clip(out, 0, 255).astype(np.uint8), t[..., 0]


def coverage_map(conf: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """Verde = cor vinda da referência; vermelho = inferida (textura do modelo); preto = fora das ilhas."""
    img = np.zeros(conf.shape + (3,), dtype=np.uint8)
    img[..., 1] = (conf * 255).astype(np.uint8)
    img[..., 0] = ((1 - conf) * 255).astype(np.uint8)
    img[~mask] = 0
    return img


def run(cfg: dict, stage_dir: Path, clean: dict, prepared: dict, prepare_info: dict, log_dir: Path) -> tuple[dict, dict]:
    t = cfg["texture"]
    size, bake_size = int(t["size"]), int(t["bake_size"])
    mesh = uvtools.load_uv_mesh(clean["obj"])
    mask_hi = uvtools.uv_mask(mesh, bake_size)
    density = uvtools.texel_density(mesh, size)
    palette = pixelart.load_palette_file(t["palette_file"]) if t.get("palette_file") else None
    opts = dict(size=size, palette_size=int(t["palette_size"]), dither=float(t["dither"]),
                denoise=int(t["denoise"]), isolated=bool(t["remove_isolated"]), palette=palette)

    outputs: dict = {}
    report: dict = {"texel_density": density, "warnings": []}
    bake_a = _load_rgb(clean["bake_a"])

    methods = ["a", "b"] if t["method"] == "both" else [t["method"]]
    if t["final"] not in methods:
        methods.append(t["final"])

    if "a" in methods:
        res = pixelart.process(bake_a, mask_hi, **opts)
        pixelart.save_result(res, stage_dir / "texture_a.png", stage_dir / "palette_a.png", stage_dir / "palette_a.json")
        outputs.update(texture_a=stage_dir / "texture_a.png", palette_a=stage_dir / "palette_a.json")
        report["a"] = res["stats"]

    if "b" in methods:
        views = []
        for name in ("front", "side", "back"):
            if f"{name}_rgba" in prepared:
                views.append({"name": name, "image": str(prepared[f"{name}_rgba"]),
                              "bbox": prepare_info[name]["prepared_bbox"], "image_size": cfg["prepare"]["size"]})
        proj = run_script(cfg, "project_texture.py", {
            "views": views, "bake_size": bake_size, "out_dir": stage_dir,
            "result_json": stage_dir / "project_result.json",
        }, log_dir / "blender_project.log", blend=clean["blend"])
        combined, conf = combine_projections({k: v["files"] for k, v in proj["views"].items()}, bake_a, mask_hi)
        Image.fromarray(combined).save(stage_dir / "bake_b.png")
        Image.fromarray(coverage_map(conf, mask_hi)).save(stage_dir / "coverage_b.png")
        res = pixelart.process(combined, mask_hi, **opts)
        pixelart.save_result(res, stage_dir / "texture_b.png", stage_dir / "palette_b.png", stage_dir / "palette_b.json")
        outputs.update(texture_b=stage_dir / "texture_b.png", palette_b=stage_dir / "palette_b.json",
                       coverage_b=stage_dir / "coverage_b.png")
        inferred = float(1 - conf[mask_hi].mean())
        report["b"] = {**res["stats"], "views": [v["name"] for v in views], "inferred_fraction": round(inferred, 3)}
        if inferred > 0.3:
            report["warnings"].append(
                f"B: {inferred:.0%} da superfície não aparece em nenhuma referência e usa a textura do modelo "
                "(vermelho em coverage_b.png). Uma vista lateral/traseira reduziria isso.")

    if density["uv_coverage"] < 0.35:
        report["warnings"].append(
            f"As ilhas UV ocupam só {density['uv_coverage']:.0%} do atlas: muitos texels desperdiçados.")

    final = stage_dir / f"texture_{t['final']}.png"
    shutil.copyfile(final, stage_dir / "texture_final.png")
    outputs["texture_final"] = stage_dir / "texture_final.png"
    (stage_dir / "texture_report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    outputs["report"] = stage_dir / "texture_report.json"
    return outputs, {"report": report}
