# MCFig

Programmatic scientific figure production for Minecraft Agent research.

MCFig composes versioned Minecraft geometry, native Blender lighting, vector graphics, publication typography, relational diagrams and statistical charts through one Python API. It is an independent project, not an official Minecraft product.

## Quick start

Requires Python 3.12 or newer, a legitimate Minecraft Java Edition installation containing versions 1.20.1 and 1.21.5, and a local Java Edition world save. Windows x64 is the currently exercised deployment platform. Linux x64 installation paths are implemented but not yet validated end to end; macOS requires additional installation work.

```bash
python bootstrap.py
python -m mcfig doctor
python -m mcfig run examples/overview
python -m mcfig review figures/Examples/Overview
```

For non-standard launchers or multiple saves, provide the local paths explicitly:

```bash
python bootstrap.py --game-root PATH_TO_MINECRAFT --world PATH_TO_WORLD
```

Setup downloads missing Blender, JDK, Node.js, MiEx, MCprep, PBR resource-pack and publication dependencies from upstream. Independent asset downloads run concurrently. Minecraft client versions are identified by the installed JAR metadata, not launcher folder labels. Existing runtime executables and resource caches are reused. It compiles the existing Java asset adapter, indexes the locally installed game, generates reusable vector icons and persists machine-local configuration. The setup does not redistribute the game, game textures or third-party binaries. Use `--reuse-only` after initial setup to avoid upstream downloads; `--blender`, `--java` and `--font-dir` select already installed resources. Exact venue fonts must be present where a publication profile requires them; no silent font substitution is made.

## Windows example gallery

Each recipe is independent and uses only the public authoring API. No unpublished paper assets or experiment results are required.

| Recipe | Output | Capabilities |
| --- | --- | --- |
| examples/overview | figures/Examples/Overview | Native geometry, physical lighting, vector scene composition |
| examples/relationships | figures/Examples/Relationships | Automatic layered graph, original item graphics, conjunctive recipes |
| examples/geometry_statistics | figures/Examples/Geometry_Statistics | Exact authored block counts, measured chart layout, spatial heatmap |

Run the complete gallery:

```powershell
python -m mcfig run examples/overview examples/relationships examples/geometry_statistics
python -m mcfig review figures/Examples/Relationships
python -m mcfig review figures/Examples/Geometry_Statistics
```

Installation can be resumed after an interrupted download. Project-local scratch files and package caches stay under dependencies/. Use an E: drive checkout if the system drive is constrained.

## Author a figure

Create a Python recipe under `recipes/`. Import the public API from `mcfig.api`; use `World` and `Scene` for native geometry, `Figure`/`View`/`Rect` for composition and the shared components for relations, inventories, timelines and charts. Run recipes only through `python -m mcfig run <recipe>`.

See [API documentation](docs/API.md) and [the complete example](recipes/examples/overview.py).

## Output

`figures/Examples/Overview` contains the editable Blender source, a rendered PNG, a native vector scene PDF, and a composed vector figure. Figures and caches are generated locally. Conceptual illustrations are not recorded game observations.

## Third-party resources

- [Blender](https://www.blender.org/) — rendering and geometry.
- [MiEx](https://github.com/BramStoutProductions/MiEx) — native block, item and entity resolution.
- [MCprep](https://github.com/Moo-Ack-Productions/MCprep) — native rig resources.
- [Vanilla Normals Renewed](https://github.com/Poudingue/Vanilla-Normals-Renewed) — LabPBR resources, obtained separately.
- Minecraft Java Edition assets belong to their respective rights holders and are resolved from a lawful local installation. See the [Minecraft Usage Guidelines](https://www.minecraft.net/en-us/usage-guidelines).
- Python and Node publication libraries retain their upstream licenses. Fonts are resolved from local installations or downloaded from their upstream sources.

No unpublished manuscript source, experiment data, local configuration, downloaded resources, or private Git history belongs in the public distribution.

