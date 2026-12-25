"""Monta folhas de contato com a referência, as 4 vistas, as distâncias e o atlas."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ORDER = ["front", "side", "back", "persp"]


def _tile(img: Image.Image, cell: int, bg=(40, 40, 46)) -> Image.Image:
    img = img.convert("RGBA")
    img.thumbnail((cell, cell), Image.NEAREST)
    out = Image.new("RGBA", (cell, cell), bg + (255,))
    out.alpha_composite(img, ((cell - img.width) // 2, (cell - img.height) // 2))
    return out


def contact_sheet(reference: Path, files: dict, out_path: Path, texture: Path | None, cell: int = 320):
    row1 = [("referência", Image.open(reference))] + [(k, Image.open(files[k])) for k in ORDER if k in files]
    dist = sorted((k for k in files if k.startswith("dist_")), key=lambda k: float(k.split("_")[1]))
    row2 = [(k.replace("dist_", "dist ") + "x altura", Image.open(files[k])) for k in dist]
    if texture:
        row2.append(("atlas", Image.open(texture)))
    cols = max(len(row1), len(row2))
    pad = 22
    sheet = Image.new("RGBA", (cols * cell, 2 * (cell + pad)), (24, 24, 28, 255))
    draw = ImageDraw.Draw(sheet)
    for r, row in enumerate((row1, row2)):
        for c, (label, img) in enumerate(row):
            x, y = c * cell, r * (cell + pad)
            sheet.alpha_composite(_tile(img, cell), (x, y + pad))
            draw.text((x + 6, y + 5), label, fill=(220, 220, 220, 255))
    sheet.convert("RGB").save(out_path)
