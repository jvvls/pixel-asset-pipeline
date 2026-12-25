"""Pipeline imagem de referência -> asset 3D pixel art para Unity.

Exemplo:
  python pipeline.py --input references/character.png --output assets/character \
      --texture-size 256 --palette-size 32 --target-polygons 5000

Etapas: prepare, generate, cleanup, texture, preview, export.
  --from-stage texture   refaz a partir de texture usando os intermediários salvos
  --only preview         roda só uma etapa
  --until cleanup        para depois de cleanup
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path

from pap import STAGES
from pap.config import load_config
from pap.manifest import Manifest

log = logging.getLogger("pipeline")


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--input", help="imagem de referência frontal (PNG/JPG)")
    p.add_argument("--view-side", help="vista lateral opcional (vista do lado esquerdo do asset, +X)")
    p.add_argument("--view-back", help="vista traseira opcional")
    p.add_argument("--output", required=True, help="pasta do asset")
    p.add_argument("--config", help="TOML extra que sobrescreve config/default.toml")
    p.add_argument("--from-stage", choices=STAGES)
    p.add_argument("--only", choices=STAGES)
    p.add_argument("--until", choices=STAGES)
    p.add_argument("--force", action="store_true", help="refaz etapas mesmo se já concluídas")
    # atalhos para os parâmetros mais usados
    p.add_argument("--texture-size", type=int)
    p.add_argument("--palette-size", type=int)
    p.add_argument("--target-polygons", type=int)
    p.add_argument("--height", type=float, help="altura final em metros (0 mantém)")
    p.add_argument("--dither", type=float)
    p.add_argument("--texture-method", choices=["a", "b", "both"])
    p.add_argument("--final-texture", choices=["a", "b"])
    p.add_argument("--backend", choices=["triposr", "sf3d"])
    p.add_argument("--device", choices=["cuda", "cpu"])
    p.add_argument("--chunk-size", type=int)
    return p.parse_args(argv)


def overrides_from(args) -> dict:
    o: dict = {}

    def put(section, key, value):
        if value is not None:
            o.setdefault(section, {})[key] = value

    put("texture", "size", args.texture_size)
    put("texture", "palette_size", args.palette_size)
    put("texture", "dither", args.dither)
    put("texture", "method", args.texture_method)
    put("texture", "final", args.final_texture)
    put("cleanup", "target_polygons", args.target_polygons)
    put("cleanup", "height_m", args.height)
    put("generate", "backend", args.backend)
    put("generate", "device", args.device)
    put("generate", "chunk_size", args.chunk_size)
    return o


def select_stages(args) -> list[str]:
    if args.only:
        return [args.only]
    start = STAGES.index(args.from_stage) if args.from_stage else 0
    end = STAGES.index(args.until) + 1 if args.until else len(STAGES)
    return STAGES[start:end]


def rel(asset_dir: Path, outputs: dict) -> dict:
    return {k: str(Path(v).resolve().relative_to(asset_dir.resolve())).replace("\\", "/") for k, v in outputs.items()}


def main(argv=None) -> int:
    args = parse_args(argv)
    asset_dir = Path(args.output).resolve()
    asset_dir.mkdir(parents=True, exist_ok=True)
    (asset_dir / "logs").mkdir(exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[logging.StreamHandler(sys.stdout),
                  logging.FileHandler(asset_dir / "logs" / "pipeline.log", encoding="utf-8")],
    )
    cfg = load_config(args.config, overrides_from(args))
    man = Manifest(asset_dir)
    man.data["config"] = cfg
    stages = select_stages(args)
    if args.from_stage or args.force:
        man.invalidate_from(stages[0], STAGES)

    for stage in stages:
        if man.done(stage) and not args.force and not args.only:
            log.info("[%s] já concluída, pulando (use --from-stage ou --force para refazer)", stage)
            continue
        missing = [s for s in STAGES[:STAGES.index(stage)] if not man.done(s)]
        if missing:
            log.error("[%s] depende de etapas não concluídas: %s", stage, ", ".join(missing))
            return 2
        log.info("[%s] iniciando", stage)
        t = time.time()
        outputs, extra, params = run_stage(stage, args, cfg, man)
        man.record(stage, params, rel(asset_dir, outputs), time.time() - t, extra)
        log.info("[%s] concluída em %.1fs", stage, time.time() - t)
    return 0


def run_stage(stage: str, args, cfg: dict, man: Manifest):
    d = man.stage_dir(stage)
    A = man.asset_dir

    def out(prev_stage, key) -> Path:
        return A / man.outputs(prev_stage)[key]

    if stage == "prepare":
        if not args.input:
            raise SystemExit("--input é obrigatório para a etapa prepare")
        from pap.stages import prepare

        outputs, extra = prepare.run(cfg, d, {"front": args.input, "side": args.view_side, "back": args.view_back})
        return outputs, extra, cfg["prepare"]

    if stage == "generate":
        from pap.stages import generate

        prepared = {k: A / v for k, v in man.outputs("prepare").items()}
        outputs, extra = generate.run(cfg, d, prepared)
        return outputs, extra, cfg["generate"]

    if stage == "cleanup":
        from pap.blender_runner import run_script

        c = cfg["cleanup"]
        res = run_script(cfg, "cleanup.py", {
            "raw_obj": out("generate", "raw_obj"),
            "raw_texture": out("generate", "raw_texture"),
            "out_dir": d,
            "target_polygons": c["target_polygons"],
            "height_m": c["height_m"],
            "merge_distance": c["merge_distance"],
            "auto_smooth_angle": c["auto_smooth_angle"],
            "uv_island_margin": c["uv_island_margin"],
            "head_top_fraction": c["head_top_fraction"],
            "head_texel_scale": c["head_texel_scale"],
            "bake_size": cfg["texture"]["bake_size"],
            "result_json": d / "cleanup_result.json",
        }, A / "logs" / "blender_cleanup.log")
        outputs = {k: Path(v) for k, v in res.pop("outputs").items()}
        outputs["result"] = d / "cleanup_result.json"
        return outputs, {"mesh": res}, c

    if stage == "texture":
        from pap.stages import texture

        clean = {k: A / v for k, v in man.outputs("cleanup").items()}
        prepared = {k: A / v for k, v in man.outputs("prepare").items()}
        info = man.data["stages"]["prepare"]["views"]
        outputs, extra = texture.run(cfg, d, clean, prepared, info, A / "logs")
        return outputs, extra, cfg["texture"]

    if stage == "preview":
        from pap.blender_runner import run_script
        from pap.stages.preview import contact_sheet

        blend = out("cleanup", "blend")
        p = cfg["preview"]
        variants = {"mesh": None}
        for key in ("texture_a", "texture_b"):
            if key in man.outputs("texture"):
                variants[key.split("_")[1]] = out("texture", key)
        outputs = {}
        for prefix, tex in variants.items():
            res = run_script(cfg, "preview.py", {
                "texture": tex, "out_dir": d, "prefix": prefix, "size": p["size"],
                "distances": p["distances"], "result_json": d / f"preview_{prefix}.json",
            }, A / "logs" / f"blender_preview_{prefix}.log", blend=blend)
            sheet = d / f"sheet_{prefix}.png"
            contact_sheet(out("prepare", "front_rgba"), res["files"], sheet, tex)
            outputs[f"sheet_{prefix}"] = sheet
        return outputs, {}, p

    if stage == "export":
        import shutil

        from pap.blender_runner import run_script

        name = cfg["export"]["name"] or A.name
        png = d / f"{name}.png"
        shutil.copyfile(out("texture", "texture_final"), png)
        res = run_script(cfg, "export_fbx.py", {
            "texture": png, "out_dir": d, "name": name, "result_json": d / "export_result.json",
        }, A / "logs" / "blender_export.log", blend=out("cleanup", "blend"))
        return {"fbx": Path(res["fbx"]), "png": png}, {"export": res}, cfg["export"]

    raise NotImplementedError(stage)


if __name__ == "__main__":
    sys.exit(main())
