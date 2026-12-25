# pixel-asset-pipeline

Ferramentas de linha de comando para transformar uma imagem de referência em um asset 3D para Unity com textura pixel art, no estilo de jogos de PS2: geometria simples, silhueta clara e detalhe na textura.

Orquestrado por Claude Code, processado no Blender em modo background, com modelos image-to-3D de pesos abertos. Sem APIs comerciais obrigatórias.

> Status: em setup. A arquitetura proposta, a comparação de modelos, os requisitos de hardware e as limitações estão em [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Uso previsto

```bash
python pipeline.py \
  --input references/character.png \
  --output assets/character \
  --texture-size 256 \
  --palette-size 32 \
  --target-polygons 5000
```

Etapas: `prepare → generate → cleanup → texture → preview → export`, cada uma retomável com `--from-stage`.

## Licença

Código deste repositório: MIT. Os modelos de IA usados têm licenças próprias, listadas em [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#2-comparação-de-modelos-image-to-3d). Os pesos não são distribuídos aqui.
