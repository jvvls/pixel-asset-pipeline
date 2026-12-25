"""Etapa prepare: remove fundo, recorta e centraliza a referência, preservando proporção.

Não gera vistas novas: só processa as que o usuário forneceu (frente obrigatória,
lado e costas opcionais).
"""

from __future__ import annotations

import shutil
from pathlib import Path

import numpy as np
from PIL import Image

_rembg_session = None


def _has_real_alpha(img: Image.Image) -> bool:
    return img.mode == "RGBA" and img.getextrema()[3][0] < 255


def remove_background(img: Image.Image) -> Image.Image:
    """Usa o alpha da imagem se ela já for transparente; senão roda o rembg (U^2-Net)."""
    global _rembg_session
    if _has_real_alpha(img):
        return img
    import rembg

    if _rembg_session is None:
        _rembg_session = rembg.new_session()
    return rembg.remove(img.convert("RGB"), session=_rembg_session)


def crop_to_square(rgba: Image.Image, foreground_ratio: float, size: int) -> tuple[Image.Image, dict]:
    """Recorta no bbox do alpha, centraliza num quadrado e aplica a margem pedida."""
    arr = np.array(rgba)
    alpha = arr[..., 3]
    ys, xs = np.where(alpha > 16)
    if len(xs) == 0:
        raise ValueError("A remoção de fundo não deixou nenhum pixel do asset.")
    y1, y2, x1, x2 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    fg = arr[y1:y2, x1:x2]
    h, w = fg.shape[:2]
    side = int(round(max(h, w) / foreground_ratio))
    canvas = np.zeros((side, side, 4), dtype=np.uint8)
    oy, ox = (side - h) // 2, (side - w) // 2
    canvas[oy:oy + h, ox:ox + w] = fg
    out = Image.fromarray(canvas).resize((size, size), Image.LANCZOS)
    scale = size / side
    info = {
        "source_bbox": [int(x1), int(y1), int(x2), int(y2)],
        "aspect_hw": round(h / w, 4),
        # bbox do asset dentro da imagem preparada, em pixels
        "prepared_bbox": [round(ox * scale, 2), round(oy * scale, 2),
                          round((ox + w) * scale, 2), round((oy + h) * scale, 2)],
    }
    return out, info


def to_gray_background(rgba: Image.Image) -> Image.Image:
    """Composição sobre cinza 0.5, como o TripoSR espera."""
    a = np.array(rgba).astype(np.float32) / 255.0
    rgb = a[..., :3] * a[..., 3:4] + (1 - a[..., 3:4]) * 0.5
    return Image.fromarray((rgb * 255).round().astype(np.uint8))


def run(cfg: dict, stage_dir: Path, inputs: dict[str, str]) -> tuple[dict, dict]:
    """inputs: {"front": path, "side": path?, "back": path?}"""
    p = cfg["prepare"]
    outputs, extra = {}, {}
    for view, src in inputs.items():
        if not src:
            continue
        src = Path(src)
        dst_orig = stage_dir / f"{view}_original{src.suffix.lower()}"
        shutil.copyfile(src, dst_orig)
        rgba = remove_background(Image.open(src))
        prepared, info = crop_to_square(rgba.convert("RGBA"), p["foreground_ratio"], p["size"])
        prepared.save(stage_dir / f"{view}_rgba.png")
        outputs[f"{view}_original"] = dst_orig
        outputs[f"{view}_rgba"] = stage_dir / f"{view}_rgba.png"
        if view == "front":
            to_gray_background(prepared).save(stage_dir / "front_gray.png")
            outputs["front_gray"] = stage_dir / "front_gray.png"
        extra[view] = info
    return outputs, {"views": extra}
