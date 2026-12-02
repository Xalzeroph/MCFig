"""Publication-specific geometry and typographic differences, not a rendering theme."""
from pathlib import Path
from functools import lru_cache
import json
from .paths import ROOT

@lru_cache(None)
def _registry():
    return json.loads((ROOT/'mcfig'/'venues.json').read_text(encoding='utf8'))

def publication_venues():
    return tuple(_registry()['venues'])

def publication_profile(venue):
    from .pdf import frame_styles
    registry=_registry()
    entry=registry['venues'][venue]
    layout=registry['layouts'][entry['layout']]
    result={**registry['common'],**layout,**entry}
    result['figure_rules']=[rule for part in (registry['common'],layout,entry) for rule in part.get('figure_rules',())]
    tex_to_bp=72/72.27
    if 'page_width_in' in layout:
        full=layout['page_width_in']*72-2*layout['side_margin_tex_pt']*tex_to_bp
        gap=layout['column_gap_tex_pt']*tex_to_bp
    else:
        scale={'mm':72/25.4,'in':72}[layout['unit']]
        full=layout['text_width']*scale
        gap=layout.get('column_gap',0)*scale
    n=layout['columns']
    result.update(venue=venue,text_width_bp=full,column_width_bp=(full-(n-1)*gap)/n,column_gap_bp=gap)
    # Official body size is a preferred physical label size, not an invented
    # mandatory minimum for every figure element.
    body=result['body_tex_pt']*tex_to_bp
    typography=dict(frame_styles()['editorial']['typography'])
    typography.update({key:body for key in ('tick_pt','axis_title_pt','legend_pt','category_pt','panel_title_pt')})
    reference=registry['venues']['ACL-2027']['body_tex_pt']*tex_to_bp
    for key in ('body_pt','detail_pt','section_title_pt','figure_title_pt','figure_aside_pt','figure_note_pt',
                'formula_pt','item_label_pt','item_quantity_pt','node_title_pt','node_body_pt','record_label_pt',
                'record_title_pt','rail_title_pt','rail_body_pt','text_line_pt','stage_title_pt',
                'table_header_pt','table_body_pt','sequence_label_pt','sequence_step_pt'):
        typography[key]*=body/reference
    result['typography']=typography
    return result

def publication_width(venue,span='column'):
    p=publication_profile(venue)
    return p[{'column':'column_width_bp','full':'text_width_bp'}[span]]


def publication_sampling():
    return _registry()['common']['sampling']

def render_dimensions(width,height,box_bp,*,crop_margin=None):
    """Sample the actual physical placement, reserving crop support."""
    import math
    factors=(box_bp[0]/width,box_bp[1]/height)
    factor=min(factors) if crop_margin is None else max(factors)/(1-2*crop_margin)
    scale=factor*publication_sampling()['render_ppi']/72
    return math.ceil(width*scale),math.ceil(height*scale)

def preview_scale():
    return publication_sampling()['preview_dpi']/72
