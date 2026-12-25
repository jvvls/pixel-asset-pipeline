"""Etapa generate: backends image-to-3D com interface comum.

Cada backend recebe a imagem preparada e grava em stage_dir:
  raw.obj + raw_texture.png  (malha bruta com UV e textura, quando o modelo der)
  raw_vc.ply                 (malha com cor por vértice, quando o modelo der)
e devolve (outputs, extra) com versões do modelo e uso de memória.
"""

from __future__ import annotations

from pathlib import Path


def run(cfg: dict, stage_dir: Path, prepared: dict) -> tuple[dict, dict]:
    backend = cfg["generate"]["backend"]
    if backend == "triposr":
        from . import triposr as mod
    elif backend == "sf3d":
        from . import sf3d as mod
    else:
        raise ValueError(f"Backend desconhecido: {backend}")
    return mod.run(cfg, stage_dir, prepared)
