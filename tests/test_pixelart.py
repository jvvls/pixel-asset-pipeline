import numpy as np

from pap import pixelart


def _gradient(size=128):
    y, x = np.mgrid[0:size, 0:size]
    img = np.stack([x * 2, y * 2, (x + y)], axis=-1).clip(0, 255).astype(np.uint8)
    return img


def test_process_uses_only_palette_colors():
    img = _gradient()
    mask = np.ones(img.shape[:2], bool)
    res = pixelart.process(img, mask, size=32, palette_size=16)
    out = res["image"].reshape(-1, 3)
    pal = {tuple(c) for c in res["palette"]}
    assert res["image"].shape == (32, 32, 3)
    assert len(pal) <= 16
    assert {tuple(c) for c in out} <= pal


def test_mask_excludes_background_from_palette():
    img = np.zeros((64, 64, 3), np.uint8)
    img[:, :32] = (200, 30, 30)
    img[:, 32:] = (0, 255, 0)  # fora das ilhas
    mask = np.zeros((64, 64), bool)
    mask[:, :32] = True
    res = pixelart.process(img, mask, size=16, palette_size=4)
    assert (0, 255, 0) not in {tuple(c) for c in res["palette"]}


def test_remove_isolated_replaces_lonely_pixel():
    idx = np.zeros((5, 5), np.int32)
    idx[2, 2] = 3
    out = pixelart.remove_isolated(idx, np.ones((5, 5), bool))
    assert out[2, 2] == 0


def test_fill_outside_reaches_every_texel():
    img = np.zeros((16, 16, 3), np.float32)
    img[4:8, 4:8] = 100
    mask = np.zeros((16, 16), bool)
    mask[4:8, 4:8] = True
    out = pixelart.fill_outside(img, mask)
    assert np.allclose(out, 100)


def test_dither_keeps_palette():
    img = _gradient(64)
    pal = pixelart.compute_palette(img, np.ones((64, 64), bool), 8)
    idx = pixelart.quantize(img, pal, dither=1.0)
    assert idx.min() >= 0 and idx.max() < len(pal)


def test_palette_file_hex_and_gpl(tmp_path):
    hexf = tmp_path / "p.hex"
    hexf.write_text("ff0000\n#00ff00\n")
    gpl = tmp_path / "p.gpl"
    gpl.write_text("GIMP Palette\nName: x\n#\n  0   0 255 azul\n")
    assert pixelart.load_palette_file(hexf).tolist() == [[255, 0, 0], [0, 255, 0]]
    assert pixelart.load_palette_file(gpl).tolist() == [[0, 0, 255]]
