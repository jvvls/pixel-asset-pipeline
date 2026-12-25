# Arquitetura — pipeline imagem → asset 3D com textura pixel art

Status: **MVP implementado** (2026-12-25). Aprovado com: só backends locais, TripoSR como padrão, SF3D preparado (depende de login no HF e compilador C++).
Pesquisa feita em 2026-12-25.

## 0. Medido no primeiro teste de ponta a ponta

Imagem de teste: `examples/police_woman.png`, do próprio repositório do TripoSR (busto). Ainda falta testar com uma referência do jogo.

| Medida | Valor |
|---|---|
| VRAM de pico do TripoSR (chunk 2048, mc 256) | **2,4 GB** na GTX 1650 |
| generate (carregar + inferir + extrair + bake 1024) | 62 s (inferência 2,8 s; bake 43 s) |
| cleanup / texture / preview / export | 5 s / 14 s / 7 s / 2 s |
| Malha bruta → malha de jogo | 151.628 → 4.999 triângulos |
| UVs: Smart UV Project (testado) | 400–480 ilhas, 15–20% do atlas |
| UVs: segmentação por direção (adotada) | 12–13 ilhas, ~40% do atlas, 52 texels/m em média (atlas 256) |
| Unity 6000.7 (batchmode) | rotação 0, escala 1, altura 1,80 m, frente em +Z, textura Point/sem compressão/256 |

Desvios em relação ao plano, com o motivo:

- **UVs:** o Smart UV Project fragmentou a malha decimada. Por isso a segmentação em 6 direções com suavização, mais uma ilha própria para a frente da cabeça com 2× texels.
- **Bake do TripoSR:** o `tsr.bake_texture` original só funciona na CPU (falha com o modelo na GPU). Foi reimplementado no backend.
- **Caminho B:** a visibilidade é medida com um bake de luz direta, com um sol na direção de cada vista sobre material branco. Isso dá N·V × sombra sem rasterizar texels em Python. Números de VRAM marcados "(oficial)" vêm do README/model card do projeto; os demais são de fontes secundárias e precisam ser confirmados na prática.

## 1. Hardware alvo

| Recurso | Valor | Consequência |
|---|---|---|
| GPU | GTX 1650, **4 GB** VRAM, Turing sm_75, sem bf16 | Só modelos pequenos rodam local; flash-attn não suporta; usar SDPA/fp16 |
| RAM | 16 GB | Offload para CPU é possível, mas limitado |
| SO | Windows 11, sem CUDA Toolkit/MSVC instalados | Evitar dependências que compilam extensões CUDA (torchmcubes, nvdiffrast, spconv) |
| Blender | 5.3.1 headless (`--background --python`) | Limpeza, UV, bake, preview e export FBX locais |

## 2. Comparação de modelos image-to-3D

| Modelo | Geometria | Textura/UV | VRAM | Licença código / pesos | Windows | CLI |
|---|---|---|---|---|---|---|
| **TripoSR** (VAST/Stability) | média, superfícies arredondadas (marching cubes) | cor por vértice; `--bake-texture` gera atlas via xatlas | ~6 GB padrão (oficial); relatos de ~4 GB com `run.py` | MIT / MIT | sim (com troca do torchmcubes) | `run.py` |
| **Stable Fast 3D (SF3D)** | melhor que TripoSR, malha já com UV | albedo "delit" + UV unwrap nativo | ~6 GB (oficial); modo CPU via `SF3D_USE_CPU=1` | Stability Community License (grátis até US$1M/ano), pesos gated no HF | sim | `run.py` |
| SPAR3D (Stability) | melhor que SF3D | UV nativo | >7 GB | Stability Community License, gated | sim | sim |
| Hunyuan3D-2 / 2mini / 2.1 (Tencent) | muito boa | Hunyuan3D-Paint (multiview + bake) | shape ~6 GB (oficial, 2.0); shape+textura ~16 GB (oficial); 2.1 ~24 GB | Tencent Hunyuan Community License: **exclui UE, Reino Unido e Coreia do Sul**, limite de uso comercial | parcial | sim |
| TRELLIS.2-4B (Microsoft) | estado da arte, PBR | sim | **24 GB** (oficial) | MIT, mas DINOv3 (licença Meta) e BiRefNet (dados não comerciais) à parte | difícil | sim |
| Pixal3D (TencentARC, SIGGRAPH 2026) | estado da arte, alinhada ao pixel | PBR | 12–24 GB com `--low_vram` (secundário) | código MIT; **pesos com licença própria restritiva** (uso acadêmico) | difícil | sim |

### Texturização condicionada por imagem

| Opção | Ideia | Viabilidade local |
|---|---|---|
| Hunyuan3D-Paint | gera multiview a partir de normal/position maps e faz bake | não (≥16 GB) |
| TEXGen | difusão direto no espaço UV (700M) | duvidosa; sensível ao layout UV (treinado com xatlas) |
| UniTEX (CVPR 2026) | texturização sem UV | não verificado; provavelmente remoto |
| **Projeção das vistas de referência no Blender** | projeta frente/lado/costas nas UVs reais com máscara de visibilidade, preenche o não visto, faz bake | **sim, sem IA, determinístico** |

## 3. Escolha inicial

- **Geração local (MVP): TripoSR.** Único com código e pesos MIT que tem chance real em 4 GB. Rodar com `--chunk-size` reduzido e trocar `torchmcubes` (que exige compilar CUDA) por marching cubes do scikit-image/PyMCubes.
- **Segundo backend local: SF3D** (CPU ou GPU com resolução de textura reduzida), pela malha já com UV e albedo sem iluminação embutida. Exige aceitar a licença no Hugging Face (login).
- **Backend remoto (opcional, desligado por padrão):** Hunyuan3D-2 ou TRELLIS.2 numa GPU alugada ou no Colab, chamado pela mesma interface. Nada pago é executado sem autorização.
- **Texturização:** dois caminhos, ambos implementados:
  - **A — reprocessar a textura do modelo:** reduzir para 128/256/512, quantizar para 16/32/64 cores (k-means em espaço Lab ou median cut), dithering ordenado (Bayer) opcional, filtro de moda para remover pixels soltos, dilatação das bordas das ilhas.
  - **B — projetar as referências:** no Blender, projeção ortográfica de cada vista nas UVs do mesh otimizado, peso por ângulo normal × direção da câmera, regiões não vistas preenchidas pela vista mais próxima/cor dominante da região (nunca espelhar a frente nas costas), bake para o atlas e depois o mesmo pós-processo pixel art de A.

## 4. Módulos

```
pipeline.py                 orquestrador CLI (etapas independentes, retomáveis)
pap/
  config.py                 carrega config/default.toml + flags da CLI
  manifest.py               manifest.json por asset: versões, hashes, parâmetros, tempos
  stages/
    prepare.py              remove fundo, recorta, centraliza, preserva proporção
    generate/               backends image-to-3D (interface comum)
      triposr.py
      sf3d.py
      remote.py
    pixelart.py             quantização, paleta, dithering, limpeza (Pillow/NumPy/OpenCV)
  blender/                  scripts rodados com blender --background --python
    cleanup.py              merge, normais, escala, orientação, origem, decimate, UV
    project_texture.py      caminho B
    preview.py              renders frente/lado/costas/perspectiva, com e sem textura
    export_fbx.py           FBX + PNG para Unity
unity/Editor/PixelAssetImporter.cs   AssetPostprocessor: Point, sem mipmaps (opção), sem compressão
tests/                      pytest: arquivos, UVs, resolução, contagem de polígonos, FBX
```

Cada asset vira uma pasta:

```
assets/<nome>/
  00_input/      referência original + preparada
  10_raw/        malha original do modelo (+ textura/UV se houver)
  20_clean/      malha limpa e decimada (.blend + .glb)
  30_texture/    atlas A e B, paleta, mapa de densidade de texels
  40_preview/    renders
  50_export/     <nome>.fbx + <nome>.png
  manifest.json  etapas concluídas, parâmetros, versões, hashes
  logs/
```

`python pipeline.py --input ... --output ... --from-stage texture` refaz só a partir da etapa pedida, usando os arquivos intermediários.

## 5. Limitações esperadas

- **Qualidade da geometria do TripoSR é a maior limitação.** Superfícies moles, dedos e rosto pouco definidos, costas inventadas. Para personagem humanoide, o resultado deve servir de base, não de modelo final.
- **Uma vista só = costas adivinhadas.** O modelo gera a parte de trás; a textura dela será inferida, não fiel.
- **Textura pixel art automática tem teto.** Quantização dá blocos de cor, mas não dá o desenho intencional de um artista. O pipeline gera previews e marca as regiões problemáticas (costuras, ilhas pequenas demais, olhos), não promete eliminá-las.
- **256×256 não é 256×256 no personagem.** A densidade de texels depende do layout UV; o pipeline mede e reporta texels por unidade de área por ilha.
- **Malha não fica pronta para rigging.** Topologia triangulada sem loops nas articulações. Rigging fica fora do MVP.
- **Avaliação visual pelo Claude não é garantia de qualidade.**
- **Windows sem toolchain CUDA:** dependências que compilam extensões ficam fora ou vão para o backend remoto.
