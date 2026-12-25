"""Roda scripts de pap/blender/ no Blender em modo background, passando argumentos em JSON."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from .config import ROOT

SCRIPTS = ROOT / "pap" / "blender"
WINDOWS_DEFAULT = Path(r"C:\Program Files\Blender Foundation\Blender 5.3\blender.exe")


def blender_exe(cfg: dict) -> str:
    for cand in (cfg.get("tools", {}).get("blender"), os.environ.get("BLENDER")):
        if cand:
            return cand
    if WINDOWS_DEFAULT.exists():
        return str(WINDOWS_DEFAULT)
    return "blender"


def run_script(cfg: dict, script: str, args: dict, log_path: Path, blend: str | Path | None = None) -> dict:
    """Executa o script (abrindo `blend`, se dado) e devolve o JSON que ele grava em args['result_json']."""
    result_json = Path(args["result_json"])
    if result_json.exists():
        result_json.unlink()
    cmd = [blender_exe(cfg), "--background", "--factory-startup"]
    if blend:
        cmd.append(str(blend))
    cmd += ["--python-exit-code", "1", "--python", str(SCRIPTS / script), "--", json.dumps(args, default=str)]
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with open(log_path, "w", encoding="utf-8", errors="replace") as log:
        proc = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, text=True)
    if proc.returncode != 0 or not result_json.exists():
        tail = log_path.read_text(encoding="utf-8", errors="replace")[-3000:]
        raise RuntimeError(f"Blender falhou em {script} (código {proc.returncode}). Fim do log:\n{tail}")
    return json.loads(result_json.read_text(encoding="utf-8"))
