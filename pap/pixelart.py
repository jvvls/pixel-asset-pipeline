"""Pós-processo pixel art de um atlas de textura: redução, paleta, dithering e limpeza.

Funciona sobre o atlas UV, com uma máscara das ilhas, para que o fundo vazio do atlas
não entre no cálculo da paleta nem vaze para as bordas das ilhas.
"""

from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

BAYER4 = np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]], dtype=np.float32) / 16.0


def fill_outside(img: np.ndarray, mask: np.ndarray, max_iter: int = 256) -> np.ndarray:
    """Preenche os texels fora das ilhas com a média dos vizinhos já preenchidos (dilatação)."""
    out = img.astype(np.float32).copy()
    known = mask.astype(bool).copy()
    if not known.any():
        return out
    kernel = (3, 3)
    for _ in range(max_iter):
        if known.all():
            break
        w = known.astype(np.float32)
        acc = cv2.boxFilter(out * w[..., None], -1, kernel, normalize=False, borderType=cv2.BORDER_REPLICATE)
        cnt = cv2.boxFilter(w, -1, kernel, normalize=False, borderType=cv2.BORDER_REPLICATE)
        grow = (~known) & (cnt > 0)
        out[grow] = acc[grow] / cnt[grow][:, None]
        known |= grow
    return out


def downscale(img: np.ndarray, mask: np.ndarray, size: int) -> tuple[np.ndarray, np.ndarray]:
    small = cv2.resize(img, (size, size), interpolation=cv2.INTER_AREA)
    m = cv2.resize(mask.astype(np.float32), (size, size), interpolation=cv2.INTER_AREA) >= 0.5
    return small, m


def load_palette_file(path: str | Path) -> np.ndarray:
    colors = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith(("#", "GIMP", "Name:", "Columns:")) and not _is_hex(line):
            continue
        if _is_hex(line):
            h = line.lstrip("#")
            colors.append([int(h[i:i + 2], 16) for i in (0, 2, 4)])
        else:
            parts = line.split()
            if len(parts) >= 3 and all(p.isdigit() for p in parts[:3]):
                colors.append([int(p) for p in parts[:3]])
    if not colors:
        raise ValueError(f"Nenhuma cor lida de {path}")
    return np.array(colors, dtype=np.uint8)


def _is_hex(s: str) -> bool:
    h = s.lstrip("#")
    return len(h) == 6 and all(c in "0123456789abcdefABCDEF" for c in h)


def _to_lab(rgb_u8: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(rgb_u8.reshape(-1, 1, 3), cv2.COLOR_RGB2LAB).reshape(-1, 3).astype(np.float32)


def compute_palette(rgb: np.ndarray, mask: np.ndarray, k: int, seed: int = 0) -> np.ndarray:
    """k-means em espaço Lab sobre os texels das ilhas. Devolve cores RGB uint8 ordenadas por luminância."""
    px = rgb[mask].reshape(-1, 3).astype(np.uint8)
    unique = np.unique(px, axis=0)
    if len(unique) <= k:
        pal = unique
    else:
        lab = _to_lab(px)
        cv2.setRNGSeed(seed)
        criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 50, 0.5)
        _, _, centers = cv2.kmeans(lab, k, None, criteria, 3, cv2.KMEANS_PP_CENTERS)
        centers = np.clip(centers, 0, 255).astype(np.uint8).reshape(-1, 1, 3)
        pal = cv2.cvtColor(centers, cv2.COLOR_LAB2RGB).reshape(-1, 3)
    lum = pal.astype(np.float32) @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
    return pal[np.argsort(lum)]


def quantize(rgb: np.ndarray, palette: np.ndarray, dither: float = 0.0) -> np.ndarray:
    """Mapeia cada pixel para a cor mais próxima da paleta (distância em Lab). Devolve índices."""
    h, w = rgb.shape[:2]
    src = rgb.astype(np.float32)
    if dither > 0:
        # amplitude do dithering = distância típica entre cores vizinhas da paleta (em RGB)
        p = palette.astype(np.float32)
        d = np.linalg.norm(p[:, None] - p[None], axis=-1)
        np.fill_diagonal(d, np.inf)
        spread = float(np.median(d.min(axis=1))) if len(p) > 1 else 0.0
        tile = np.tile(BAYER4, (h // 4 + 1, w // 4 + 1))[:h, :w]
        src = src + ((tile - 0.5) * dither * spread)[..., None]
    src = np.clip(src, 0, 255).astype(np.uint8)
    lab = _to_lab(src)
    pal_lab = _to_lab(palette)
    idx = np.empty(len(lab), dtype=np.int32)
    step = 65536
    for i in range(0, len(lab), step):
        d = ((lab[i:i + step, None, :] - pal_lab[None]) ** 2).sum(-1)
        idx[i:i + step] = d.argmin(1)
    return idx.reshape(h, w)


def remove_isolated(idx: np.ndarray, mask: np.ndarray, passes: int = 1) -> np.ndarray:
    """Troca pixels que não têm nenhum vizinho (8-conectado) da mesma cor pela cor mais comum ao redor."""
    out = idx.copy()
    h, w = out.shape
    offsets = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]
    for _ in range(passes):
        pad = np.pad(out, 1, mode="edge")
        neigh = np.stack([pad[1 + dy:1 + dy + h, 1 + dx:1 + dx + w] for dy, dx in offsets], axis=0)
        same = (neigh == out[None]).sum(0)
        lonely = (same == 0) & mask
        if not lonely.any():
            break
        ys, xs = np.where(lonely)
        n = neigh[:, ys, xs]  # (8, N)
        # moda por coluna
        mode = np.array([np.bincount(col).argmax() for col in n.T])
        out[ys, xs] = mode
    return out


def process(
    texture: np.ndarray,
    mask: np.ndarray,
    size: int,
    palette_size: int,
    dither: float = 0.0,
    denoise: int = 1,
    isolated: bool = True,
    palette: np.ndarray | None = None,
) -> dict:
    """texture: RGB uint8 (bake em alta resolução); mask: bool, True dentro das ilhas UV."""
    rgb = texture[..., :3]
    filled = fill_outside(rgb, mask)
    small, m = downscale(filled, mask, size)
    small = np.clip(small, 0, 255).astype(np.uint8)
    if denoise > 0:
        small = cv2.medianBlur(small, 2 * denoise + 1)
    if palette is None:
        palette = compute_palette(small, m, palette_size)
    idx = quantize(small, palette, dither)
    if isolated:
        idx = remove_isolated(idx, m)
    # sarjeta: fora das ilhas, repete a cor da ilha mais próxima (evita vazamento com mipmaps)
    out = palette[idx]
    out = np.clip(fill_outside(out, m), 0, 255).astype(np.uint8)
    out = palette[quantize(out, palette)]  # garante que a sarjeta também usa só cores da paleta
    out[m] = palette[idx][m]
    used = np.unique(idx[m])
    return {
        "image": out,
        "mask": m,
        "palette": palette,
        "stats": {
            "size": size,
            "palette_size": int(len(palette)),
            "colors_used": int(len(used)),
            "coverage": round(float(m.mean()), 4),
        },
    }


def save_result(result: dict, out_png: Path, palette_png: Path, palette_json: Path):
    Image.fromarray(result["image"], "RGB").save(out_png)
    pal = result["palette"]
    sw = 16
    swatch = np.repeat(np.repeat(pal[None], sw, 0), sw, 1)
    Image.fromarray(swatch.astype(np.uint8), "RGB").save(palette_png)
    palette_json.write_text(
        json.dumps({"colors": ["#%02x%02x%02x" % tuple(c) for c in pal], **result["stats"]}, indent=2),
        encoding="utf-8",
    )
