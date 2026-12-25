# pixel-asset-pipeline

Ferramentas de linha de comando para transformar uma imagem de referência em um asset 3D para Unity com textura pixel art, no estilo de jogos de PS2: geometria simples, silhueta clara e detalhe na textura.

Orquestrado por Claude Code, processado no Blender em modo background, com modelos image-to-3D de pesos abertos. Sem APIs comerciais obrigatórias.

Arquitetura, comparação de modelos, hardware e limitações: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Instalação (Windows, testado com GTX 1650 4 GB / 16 GB RAM)

Requisitos: Python 3.12, Git, [Blender 5.3](https://www.blender.org/) (caminho padrão do Windows, variável `BLENDER` ou `tools.blender` na config), GPU NVIDIA opcional.

```bash
python -m venv .venv
.venv/Scripts/python -m pip install torch==2.6.0 torchvision==0.21.0 --index-url https://download.pytorch.org/whl/cu124
.venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python scripts/setup_models.py          # TripoSR: código no commit fixado + pesos (~1,7 GB)
.venv/Scripts/python -m pytest -q                      # testes unitários + integridade dos assets gerados
```

### Stable Fast 3D (opcional)

1. Aceite a licença em https://huggingface.co/stabilityai/stable-fast-3d (Stability AI Community License: grátis até US$ 1M de receita anual).
2. `.venv/Scripts/huggingface-cli login` com um token de leitura.
3. Instale um compilador C++ (Visual Studio Build Tools, carga "Desenvolvimento para desktop com C++") e siga [requirements-sf3d.txt](requirements-sf3d.txt).
4. `python scripts/setup_models.py --sf3d` confere tudo. Use com `--backend sf3d --device cpu`: em 4 GB de VRAM ele estoura a memória, e na CPU leva ~2 min por imagem. A geometria sai mais definida que a do TripoSR, mas o albedo dele clareia as cores; prefira `texture.final = "b"`.

## Uso

```bash
.venv/Scripts/python pipeline.py \
  --input references/personagem.png \
  --output assets/personagem \
  --texture-size 256 \
  --palette-size 32 \
  --target-polygons 5000
```

Opcional: `--view-side` (vista do lado esquerdo do personagem) e `--view-back`. As vistas só são usadas na projeção da textura (caminho B); nenhuma vista nova é inventada.

Etapas, cada uma com saída em sua pasta e registrada em `manifest.json` (parâmetros, versões, tempos, hashes):

| Etapa | Pasta | Saída |
|---|---|---|
| prepare | `00_input/` | referência sem fundo, recortada e centralizada |
| generate | `10_raw/` | malha bruta do modelo (`raw.obj` + `raw_texture.png`, `raw_vc.ply`) |
| cleanup | `20_clean/` | `clean.blend`, `game.obj` (malha de jogo com UVs), `bake_a.png` |
| texture | `30_texture/` | `texture_a.png`, `texture_b.png`, paletas, `coverage_b.png`, `texture_report.json` |
| preview | `40_preview/` | renders frente/lado/costas/perspectiva/distâncias e `sheet_*.png` |
| export | `50_export/` | `<nome>.fbx` + `<nome>.png` |

Retomar sem regenerar: `--from-stage texture` (refaz dali em diante), `--only preview`, `--until cleanup`. Todos os parâmetros estão em [config/default.toml](config/default.toml); um TOML por asset entra com `--config`.

### Ajustes mais comuns

- `cleanup.head_top_fraction`: faixa da altura tratada como cabeça para ganhar mais texels. Use 0,5–0,55 para busto e ~0,15 para corpo inteiro. Se ela cortar o rosto, aparece uma costura no meio da face.
- `texture.final`: `a` usa a textura do próprio modelo, `b` usa a referência projetada. B é mais fiel na frente e traz a iluminação pintada na referência.
- `texture.dither`: 0 a 1. `texture.palette_file`: paleta fixa `.hex` ou `.gpl`, compartilhada entre assets.

## Unity

1. Copie `unity/Editor/` para `Assets/PixelAssetPipeline/Editor/`.
2. Coloque `<nome>.fbx` e `<nome>.png` numa pasta `Assets/PixelAssets/<nome>/`.
3. O importador aplica filtro Point, sem compressão, mipmaps ligados, wrap Clamp, escala 1 e sem rig, e cria `<nome>_mat.mat` (URP Unlit). As constantes no topo de `PixelAssetImporter.cs` mudam isso.

Validação em batchmode, que gera um `PixelAssetsReport.json` no projeto:

```bash
Unity.exe -batchmode -quit -nographics -projectPath <projeto> -executeMethod PixelAssetPipeline.PixelAssetValidator.Run -logFile -
```

Eixos conferidos com uma sonda assimétrica: a frente do asset (-Y no Blender) entra na Unity apontando para +Z, com rotação 0 e escala 1.

## Licença

Código deste repositório: MIT. Os modelos têm licenças próprias, listadas em [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#2-comparação-de-modelos-image-to-3d). Pesos e código de terceiros não são distribuídos aqui: `scripts/setup_models.py` baixa cada um da fonte oficial.
