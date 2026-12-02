# Authoring API

The public entry point is mcfig.api. The Blender worker executes recipes through python -m mcfig run. The ordinary Python CLI does not import bpy.

## Geometry and scene

World.add(layer, position, identifier, properties=None, climate=None) stores a native block record. World.view(layers=None, omit=None, offsets=None) returns a selected, transformed scene geometry; overlapping locations are resolved by last selected layer. World.geometry() exports the layer records. A World is independent of a Blender scene.

Scene.populate(blocks, climate=None) batches asset requests and creates native blocks. Scene.block, item, player, mob, structure and slab are scene operations. Native models are resolved by the existing MiEx authority; native rigs use the existing MCprep assets.

Scene.camera(location, target, width, height, orthographic=None, fov=70, margin=None, print_box=None, crop_to_geometry=False) creates the camera; when supplied, print_box determines sampling from the final physical placement. Scene.project(camera, points) returns normalized top-left-origin view coordinates. Scene.export(name, camera, directory) produces the editable source blend, render, physical vector PDF and vector geometry blend through the existing exporter. Export is destructive to the in-memory source mesh objects; instantiate a new Scene for another view.

Example:

```python
from pathlib import Path
from mcfig.api import Scene, World, Figure, Rect, View, mm

out = Path("figures") / "Component_Gallery" / "example"
world = World()
for x in range(4):
    for y in range(3):
        world.add("ground", (x, y, -1), "grass_block")
world.add("station", (1, 1, 0), "crafting_table")

scene = Scene()
scene.populate(world.view(), climate=(0.7, 0.4))
scene.player((1.5, -0.6, 0), look_at=(1.5, 0.5, 0.8))
cam = scene.camera((8, -12, 9), (1.5, 1, 0.5), 800, 600,
                   orthographic=7, margin=0.05)
anchor = scene.project(cam, [(1.5, 0.5, 1.0)])[0]
scene.export("workshop", cam, out)

fig = Figure(mm(77), 150, directory=out)
placement = View(out / "workshop.pdf").draw(fig, Rect(5, 16, mm(77)-10, 125))
x, y = placement.point(*anchor)
fig.text(5, 3, "Workshop", 10, bold=True)
fig.write("overview")
```

## Publication and components

Rect uses PDF points with top-left origin; split, grid, inset, anchor and fit are geometric operations. mm converts physical millimeters to PDF points. Placement is the shared transform for Form placement, cropping and projected labels. Crop rectangles use PDF source bottom-left coordinates. View.draw and Figure.place return the same placement transform.

Figure owns page size, fonts, Form resources and output directory. Its vector primitives include text, centered text, rectangles, polygons, native texture forms, original GUI nine-slice frames and imported native vector forms. PDF form importing currently targets this system's own classic-xref PDF format, not arbitrary external PDFs. Text uses subset-embedded Type 0 CID fonts, an explicit CID-to-glyph map and ToUnicode. Characters supported by the selected TrueType font, including mathematical Unicode symbols, remain searchable and copyable. Widths are the same measured font advances used for layout. Complex-script shaping and general LaTeX typesetting remain outside this implementation.

Component API:
- Item, inventory, sequence, recipe: native sprites/vector icons, slots, temporal sequences, conjunctive recipes. Labels are wrapped by measured widths; a row reserves one shared label height. Item.draw returns the placed visual rectangle; sequence connects actual icon bounds rather than arbitrary cell fractions.
- Node, Edge, graph: caller-provided semantic relations and explicit node geometry; optional item icon and explicit intermediate routing points. Node titles and body lines are measured and wrapped without reducing the font size; author-specified node height must accommodate the result.
- Record, wrap_text: labelled fields, measured line wrapping and semantic surfaces.
- View, annotation, label_rail: source PDF views, projected annotations and ordered right-side callouts. label_rail measures and wraps titles/descriptions, preserves each supplied projection anchor, and solves bounded weighted isotonic placement (PAVA) using fixed label heights and physical clearance. Its common leader corridor preserves order; it is not general obstacle routing. Supply a rail with sufficient height and an unobstructed corridor.
- timeline: caller-supplied time or ordinal intervals, with no inference of elapsed time.
- surface, gradient, fade, pixel_rail, material_tab, rule: publication surfaces and restrained Minecraft material cues. heading_block(p, rect, title, subtitle, ...) lays out measured heading lines, optional native material accent and divider, returning the remaining Rect; draw=False measures without rendering. Sizes and spacing are centralized in styles.json editorial.typography. chart_area(p, rect, ...) reserves measured heading, axis-title, numeric tick, category/icon/group, value-label, legend and note regions and returns the plot rectangle. Supply the same categories, icons, icon sizes and group definitions to the data-mark component. Top legends can share the axis-title row when the measured rows fit; line legends reproduce the line and point glyph. aligned_chart_areas(p, rows, equal_gutters=False) composes the same chart_area measurements across a rectangular grid of (Rect, options) pairs; column gutters and row top/bottom reservations are shared. equal_gutters=True uses common horizontal gutters for all columns, yielding equal plot widths when outer cells are equal. Rows with different measured reservations may have different heights. Use row_categories, row_icons, row_icon_size and category_size to measure a horizontal identity rail; pass the same options to horizontal_bars or paired. This is a rectangular composition primitive, not an arbitrary global layout solver.
- Scale, axes, bars, points, heatmap, legend: vector quantitative marks with caller-supplied values and domains. Bars and points are clipped to the plot region. None/non-finite point samples break connected paths, and missing heatmap values are omitted or drawn in an explicitly supplied missing color; missing is never converted to zero. The same chart module also exposes horizontal_bars, stacked_bars, paired, bands, steps, waterfall, histogram, intervals, distributions, bubbles, parallel, radial, donut, mosaic, partition, flows, event_raster, waffle, sunburst, pareto, upset, alluvial, contours, dendrogram, arc_network and colorbar. These operate on declared quantities, domains, summaries, paths and hierarchy, not inferred experiments. The colorbar shares the heatmap numeric color transfer. heatmap(annotate=True, fmt='.2f', bold_rows=(), size=7.5) renders values from the actual numeric matrix and selects black/white text by linear-sRGB contrast against each actual cell fill. Missing values remain unannotated. points(styles=...) and legend(kind='line', styles=...) share named method glyphs: circle, square, diamond or pixel, plus dash and width. chart_area passes legend_styles through to its measured legend. paired accepts a pair of marker names. Glyph shapes encode identity; nominal filled areas are equal for the same radius. Horizontal row_category_labels shares real icon identity, physical width and common row centers with horizontal_bars and paired. category_labels places native item or block identities at supplied exact category centers, optionally in original-style slots; bars accepts icons, icon_size, slot, value_labels and label_size, and per-category colors. legend accepts icons, size and icon_size, retaining an independent flat quantitative color swatch. Reserve physical clearance outside the quantitative axes. `python -m mcfig run studies/mc_chart_reference` generates publication-scale native-art statistical examples. `python -m mcfig run studies/chart_atlas` produces the D01–D64 prototype atlas. MP5 Table 4 values have one shared source, recipes/studies/mp5_table4.json. General statistical inference, exact graph obstacle routing and arbitrary chart composition remain separate from the display primitives.

Use `publication_profile(venue)` and `publication_width(venue, span='column')` for the versioned publication geometry and font choices. `publication_venues()` lists the registered venue/phase keys. `panel(None, h, directory=..., venue='ACL-2027', span='column')` selects the physical width and typography of that venue; `span='full'` uses its full text width. All profiles reuse the same components and Minecraft palette. `mcfig/venues.json` holds shared defaults, layout families and venue-specific differences with source provenance; do not duplicate rendering recipes per venue. The official CLI specimen is `python -m mcfig run studies/venue_template_study`. For ACL, `python -m mcfig run studies/acl_placement_study` creates A4 physical-placement proofs and an official-style LaTeX inclusion specimen using the existing figures. `caption_block(p, rect, text, size=..., draw=False)` measures wrapped caption height; `draw=True` places one-line captions centered and multiline captions left-aligned, with optional color. Use the actual ACL caption size `profile['caption_tex_pt']*72/72.27`. `paper(..., venue=..., span=...)` uses the same panel geometry. The A4 proof is not a compiled manuscript; the LaTeX specimen uses the original ACL style and figure widths. `Figure.text_ink_bounds` and `optical_text` use actual font ink bounds; the `italic=True` option selects the actual italic or bold italic font. `Figure.inline(x, y, runs, size, color, bold=False, align='left', draw=True)` shares measured roman, var, sub, subvar, sup, supvar and operator runs. It is linear mathematical notation, not a TeX parser. The operator face is DejaVu Math TeX Gyre; the venue selects the Latin text family. Only actually used font subsets are embedded. Use English text and standard scientific Unicode symbols in production figures; the existing PDF review reports embedded font names, symbols and unexpected CJK/fullwidth/replacement characters without adding a runtime gate. The venue template study also generates the typography plates; bar/legend `styles` share vector `fill_pattern` identities (`solid`, `diagonal`, `horizontal`, `pixel`). These profiles implement figure geometry, not complete manuscript compliance; consult the recorded source and stage. Use the actual venue text width and document fonts for final figures. The gallery is an executable composition example, not a final paper figure or a benchmark. Its quantitative views derive layer counts and the spatial distribution of unique occupied construction cells directly from design_geometry.json.

## Native Blender scene and publication resources

- `Scene.instances` creates sparse native-model repeats using a shared Geometry Nodes group and the existing asset resolver. Dense adjacent terrain still uses the existing population and face-culling path.
- `Scene.render_channels` renders the original scene before destructive vector conversion, retains a multilayer EXR and an editable compositor scene, and exports registered display previews. Explicit depth range, subject identity and optional focus parameters define the editorial mapping.
- `Scene.line_art` evaluates native Grease Pencil Line Art and projects the strokes into the common camera coordinates. Geometry contours do not reproduce transparency-texture boundaries exactly.
- `Scene.player` accepts a held native item and UV grip/tip anchors; `Scene.player_action` generates authored arm keyframes; `Scene.render_frames` samples the shared scene at specified frames. These are illustration controls, not a Minecraft action simulator.
- `View` accepts vector PDF or raster display images through the same placement transform. Raster resources use original pixel dimensions, RGB Flate streams and optional alpha soft masks; they do not embed raw EXR floating-point data.
- Reproduce the capability study with `python -m mcfig run studies/blender_capability_study studies/compose_blender_capability_study`. See handbook §§8.11 and 12.26 for details and actual output metrics.

## Implementation boundaries

World selection and layout slicing are linear in the selected blocks/cells. The heatmap grid is constructed once, not once per row. Native texture Forms are encoded once per recipe process and registered by identity per page. Item sprites use the exact nonzero-alpha bounds for placement; full GUI nine-slice frames retain their native canvas. Original texture extraction uses the versioned asset catalog and shared texture resolver. The ordered legend measures labels with the embedded font and packs them into rows; missing bar values are omitted, not interpreted as zero. The color authority is the active original Minecraft client JAR, resolved through the existing asset catalog and mc_texture_data.native_palette; styles.json stores semantic role references, frame geometry and typography. Use native_palette(), material_color(block), material_mark(block), mix_color(a,b,t), and contrast_ink(fill) through mcfig.api. Raw material colors are exact predominant opaque texels; publication marks are adapted against the native paper surface, and text roles are adapted against the native panel surface. Scene.slab accepts a native palette role for synthetic geometry and Scene.export accepts a native palette role for the PDF background; native block materials remain unchanged. Numeric axes paint the exact plotting rectangle in native paper gray. The MP5 Table 4 source also carries method color roles and marker identity. The five historical reference-reproduction recipes retain source-specific design colors; they are not production themes. Paper-specific scientific encodings remain in their recipes. Native meshes, textures, physical lighting, PDF serialization and page review remain in the existing implementation. Paper-specific scientific data, authored topology, scene paths and composition intent remain in recipes/papers; reusable visual styles and layout algorithms belong to mcfig.

## Workspace layout

Assets and figure outputs are under assets/ and figures/ respectively. Vendor-managed resources remain in dependencies/External/. See mcfig.paths for canonical paths. Local assets and generated outputs are excluded from source-only Git tracking.

### Native optical scene authoring

- `Scene.lighting(material_pack=..., relief_depth=..., edge_radius=..., wetness=...)` uses the shared LabPBR material graph and optional source-height geometry; the relief scale is expressed in model units. Preserve the original color texture and native UV.
- `Scene.environment(elevation, azimuth=None, solar_energy=None, sky_multiplier=1, temperature=None, moon=None, night_ambient=None, frame=None)` edits the shared sun/sky state; angles are degrees. `frame` authors native keyframes. Weather controls are illustration settings, not meteorological simulations.
- `Scene.atmosphere(..., wind_frames=..., wind_scale=...)` authors native cloud advection within the existing atmosphere graph.
- `Scene.import_world(path, corner_strength=1)` consumes MiEx world geometry, including its native corner UV when present. The existing world import tool generates corner UVs.
- `Scene.export(..., native_optics=True)` evaluates the native Cycles surface transport before the existing vector conversion. The result approximates the camera field inside geometric boundaries; use registered raster/EXR outputs for out-of-bound volumetric effects, depth of field or other effects that cannot be expressed faithfully as surface regions. See handbook 12.42–12.45.

### Physical sampling and articulated motion

- Scene.camera(..., print_box=(width_bp,height_bp), crop_to_geometry=True/False) derives render sampling from the physical publication placement. Use crop_to_geometry only with an explicit fit margin. The common venue profile owns render PPI and preview DPI.
- Scene.player(..., reach=..., held=..., grip_uv=..., tip_uv=...) uses the existing articulated rig. With a held tool and tip UV, the reach target is the tool tip; otherwise it is the hand. Scene.player_action(objects,name,targets) bakes the same solver into armature and held-tool actions at the requested frames. Unreachable targets saturate at the physical reach limit. The solution is geometric, not a collision or game simulation.

The official review CLI supports --metadata-only and recursive glob patterns. Reports include actual raster placement pixels, physical size, axis PPI and minimum principal PPI through nested PDF transforms. Default review still generates 300 DPI previews.

## Shared authoring authority (2026-12-01)

- Use the public mcfig.api for production composition. The five old paper helper modules and base text/box/strip wrappers were deleted; use Figure.text/centered/lines/write and existing components directly. Paper recipes own data, authored scientific topology, scene paths and composition intent, not another renderer or publication style.
- Publication: paper, heading_row, heading_block, caption_block, finish_figure, paragraph, badge, section_band, formula_band, comparison_table. Use p.typography for semantic physical type levels. caption_block(..., leading=...) supports compact optical alignment without shrinking fonts. Venue defaults are derived from the official reference profile; explicit physical layout choices remain possible.
- Visual: item_mark, item_rail, item_record, item_conversion, category_labels, inventory (None means an empty slot; padding is in physical points), circle_mark, number_marker, circular_edge, numbered_route, annotation(marker='circle' or 'square'). Use the same native identity and slot padding in mechanisms and statistics. heatmap fmt accepts a format specifier or callable; scientific formatting remains the caller's choice.
- Scene: record_board(name,center,size,material), place_item(identifier,center,scale,kind), model_bounds(obj), project_file(path,points). View(...,crop='support' or 'ink') uses the common sampled support backend; registered_views(p,views,rectangles,align='bottom') assumes equal source-scale views and calculates the largest common physical scale. Placement.points maps normalized top-left source anchors through the exact same transform as the displayed graphic; Rect.port computes a rectangular endpoint. scene(...) returns its Placement and can derive height from the source aspect. Original assets and optical rendering stay authoritative.
- gradient(...,axis='y') and pixel_motif reuse the existing PDF vector Form and pixel-art primitives; review remains the only production PDF preview implementation. No forwarding compatibility layer or paper-specific visual subsystem. The shared convergence covered 29 distinct CLI recipes, 219 successful COMPOSED events across three batches, 181 text-audit reports with zero unexpected characters; see handbook for the partial failed batch, successful reruns and visual-review scope.

## Content-aware art direction (2026-12-01)

- Dark native structure and physical lighting are allowed. Only backgrounds carrying text or pictures are lightened. `content_surface(color)` is the shared light-content conversion; never use it to globally recolor scientific data or Minecraft models. `overlay_label(p,x,y,text,...)` uses actual glyph bounds and provides a tight light backplate; `annotation(...,over_image=True)` uses it for direct artwork annotations. Quantitative colors and contrast-aware labels keep their scientific mapping.
- `Figure.frame(...)` returns a Rect for the actual interior, including asymmetric original nine-slice metadata. For a caption within the frame, draw at the returned center, not the outer rectangle center. `nine_slice(...,content=None)` is the unmodified original source; the production frame uses the configured light center while retaining the original native corners and edge pieces. Scene's synthetic record-board surface receives physical lighting and shadows. Default optics follow the shared native Scene profile; scientific comparison recipes may explicitly select their experimental optical conditions.

## Physical preview and registered detail

- `numeric_ticks(domain, intervals=5)` returns regular decimal ticks inside the supplied numeric domain; `tick_label(value)` is shared by chart measurement and output. Explicit scientific domains and data are unchanged.
- `Placement.region((u,v,w,h))` maps a normalized top-left source rectangle into the page. `Placement.source_region` returns the matching bottom-left PDF crop. `View.detail(p,parent,box,target,color=...,via=...)` reuses the same source Form, draws the identified source region and optional leader, and returns the actual magnified Placement for registered labels.
- `python -m mcfig tool review_research_atlas --gray --cvd --width 800 <directories>` renders a common physical scale within each directory; `--dpi` specifies an exact sampling density. The shared review backend generates Machado 2009 full-severity simulated display images without altering the original PDFs.

## Publication engines and scientific geometry

- Bootstrap project-local dependencies: `python -m mcfig tool bootstrap_publication`; inspect `python -m mcfig doctor`. Figure text uses HarfBuzz glyph/cluster shaping, actual measured advances, embedded font subsets and PDF positioning. No separate font renderer.
- `layered_graph(p,r,nodes,edges,direction='RIGHT',draw=True)` uses ELK and returns its physical footprint. Fixed author-supplied graph coordinates still use graph. `constrained_rects(bounds,rectangles,separations=...,alignments=...)` uses Kiwi for explicit physical ordering, boundaries and alignment. No arbitrary global optimum claim.
- `Scale(...,kind='log')`, `numeric_ticks(...,kind='log')`, `axes/points(...,xkind=...,ykind=...)`, `chart_area(...,xkind=...,ykind=...)` share the scientific transform and measurement; linear scientific multipliers and continuous Oklab color transfer share existing chart authority.
- `Scene.visible_anchors(camera,points,tolerance=...)` returns normalized coordinates and opaque geometric first-hit visibility. `tex_formula(p,r,formula,preamble=...,size=...)` imports a vector TeX formula Form. `python -m mcfig tool compile_publication <tex>` compiles actual local manuscript; `python -m mcfig tool probe_publication <venue ...>` compiles source samples and extracts runtime geometry. Tectonic is installed; see handbook for the actual compile state, rather than assuming all publisher kits have compiled.

- Fixed authored layouts use `graph(p,nodes,edges,avoid=True,obstacles=...,clearance=...)`: libavoid-js 0.5.0-beta.8 computes native rectangle/pin routing in a single transaction; explicit via points retain their intent. Default clearance includes actual label ink and backplate padding. Data marks whose center lies within the domain retain the full physical glyph; connecting geometry remains clipped.
- Real TeX math and ACL placement specimen now compile successfully; six source-template probes passed with matching page geometry. See `venues.json` runtime_probe records. IJCAI's mandatory pdfinfo and AAAI's pdfLaTeX requirement are not solved by XeTeX. These are actual compiler observations, not replacements for venue rules.
