"""manifest.json de cada asset: etapas concluídas, parâmetros, versões e hashes."""

from __future__ import annotations

import hashlib
import json
import platform
import time
from pathlib import Path

from . import __version__

LAYOUT = {
    "prepare": "00_input",
    "generate": "10_raw",
    "cleanup": "20_clean",
    "texture": "30_texture",
    "preview": "40_preview",
    "export": "50_export",
}


def file_hash(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()[:16]


class Manifest:
    def __init__(self, asset_dir: Path):
        self.asset_dir = Path(asset_dir)
        self.path = self.asset_dir / "manifest.json"
        if self.path.exists():
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
        else:
            self.data = {
                "pipeline_version": __version__,
                "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "platform": platform.platform(),
                "stages": {},
            }

    def stage_dir(self, stage: str) -> Path:
        d = self.asset_dir / LAYOUT[stage]
        d.mkdir(parents=True, exist_ok=True)
        return d

    def done(self, stage: str) -> bool:
        return self.data["stages"].get(stage, {}).get("status") == "done"

    def outputs(self, stage: str) -> dict:
        return self.data["stages"].get(stage, {}).get("outputs", {})

    def record(self, stage: str, params: dict, outputs: dict, seconds: float, extra: dict | None = None):
        hashed = {}
        for key, rel in outputs.items():
            p = self.asset_dir / rel
            hashed[key] = {"path": rel, "sha256": file_hash(p) if p.is_file() else None}
        entry = {
            "status": "done",
            "finished": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "seconds": round(seconds, 1),
            "params": params,
            "outputs": {k: v["path"] for k, v in hashed.items()},
            "hashes": {k: v["sha256"] for k, v in hashed.items()},
        }
        if extra:
            entry.update(extra)
        self.data["stages"][stage] = entry
        self.save()

    def invalidate_from(self, stage: str, order: list[str]):
        for s in order[order.index(stage):]:
            self.data["stages"].pop(s, None)
        self.save()

    def save(self):
        self.asset_dir.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8")
