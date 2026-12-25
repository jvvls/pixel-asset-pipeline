"""Baixa o código dos backends em commits fixados e os pesos dos modelos.

python scripts/setup_models.py            # TripoSR (MIT, sem login)
python scripts/setup_models.py --sf3d     # + Stable Fast 3D (exige login no HF e licença aceita)
python scripts/setup_models.py --check    # só confere o que está instalado
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VENDOR = ROOT / "vendor"

REPOS = {
    "TripoSR": ("https://github.com/VAST-AI-Research/TripoSR.git", "107cefdc244c39106fa830359024f6a2f1c78871"),
    "stable-fast-3d": ("https://github.com/Stability-AI/stable-fast-3d.git", "ff21fc491b4dc5314bf6734c7c0dabd86b5f5bb2"),
}
WEIGHTS = {
    "TripoSR": ("stabilityai/TripoSR", ["config.yaml", "model.ckpt"]),
    "stable-fast-3d": ("stabilityai/stable-fast-3d", ["config.yaml", "model.safetensors"]),
}


def clone(name: str):
    url, commit = REPOS[name]
    dst = VENDOR / name
    if not dst.exists():
        subprocess.run(["git", "clone", "-q", url, str(dst)], check=True)
    subprocess.run(["git", "-C", str(dst), "fetch", "-q", "origin", commit], check=False)
    subprocess.run(["git", "-C", str(dst), "checkout", "-q", commit], check=True)
    print(f"[ok] {name} em {commit[:10]}")


def download(name: str) -> bool:
    from huggingface_hub import hf_hub_download
    from huggingface_hub.utils import GatedRepoError, HfHubHTTPError

    repo, files = WEIGHTS[name]
    try:
        for f in files:
            hf_hub_download(repo, f)
        print(f"[ok] pesos de {repo} no cache do Hugging Face")
        return True
    except GatedRepoError:
        print(f"[!!] {repo} é gated: aceite a licença em https://huggingface.co/{repo} e rode `huggingface-cli login`.")
    except HfHubHTTPError as e:
        print(f"[!!] falha ao baixar {repo}: {e}")
    return False


def sf3d_extensions_ok() -> bool:
    try:
        import texture_baker  # noqa: F401
        import uv_unwrapper  # noqa: F401
        return True
    except ImportError:
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sf3d", action="store_true")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    VENDOR.mkdir(exist_ok=True)
    names = ["TripoSR"] + (["stable-fast-3d"] if a.sf3d or a.check else [])
    for n in names:
        if a.check:
            print(f"[{'ok' if (VENDOR / n).exists() else '--'}] vendor/{n}")
        else:
            clone(n)
            download(n)
    if "stable-fast-3d" in names:
        if sf3d_extensions_ok():
            print("[ok] extensões do SF3D (texture_baker, uv_unwrapper) instaladas")
        else:
            print("[--] extensões do SF3D não instaladas. Com compilador C++ disponível:\n"
                  f"     {sys.executable} -m pip install -r vendor/stable-fast-3d/requirements.txt")


if __name__ == "__main__":
    main()
