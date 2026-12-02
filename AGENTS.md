# MCFig authoring instructions

Read `docs/API.md` and the selected venue's actual publication requirements before composing a figure. Use `mcfig.api` for all recipes and the official CLI for production. Reuse the shared layout, material, lighting, geometry, typography, asset and PDF systems; do not duplicate the implementation.

Use the original game asset identity, physical dimensions and coherent semantic mappings. Keep real observations and numerical measurements distinct from conceptual illustrations. Do not invent episode evidence or data. Use native optical rendering and vector export; include original raster evidence only when scientifically necessary.

Create recipes under `recipes/` and put generated figures under `figures/`. Run `python -m mcfig run <recipe>` and review the actual exported PDF at publication size.

