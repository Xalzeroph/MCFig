"""Shared publication surfaces and original-material accents."""
from ..mc_texture_data import native_palette,content_surface,contrast_ratio,mark_color,editorial_palette_spec
C=native_palette()

from .base import panel,route,ink,muted
from ..layout import Rect
from ..pdf import frame_styles,stepped_outline
from .art import gradient
from ..resolve_mc_assets import active_version
ART=frame_styles()['editorial']['surfaces']
def surface(p,x,y,w,h,role='neutral',edge=True):
    pale,tint,accent=ART[role]
    k=min(3.0,w/14,h/5)
    points=stepped_outline(x,y,w,h,k)
    p.cmd.append('q '+' '.join(f'{u:.4f} {p.h-v:.4f} '+('m' if i==0 else 'l') for i,(u,v) in enumerate(points))+' h W n')
    gradient(p,'art_surface_'+role+'_'+str(w)+'_'+str(h),x,y,w,h,tint,pale)
    p.cmd.append('Q')
    if edge:
        # Open editorial surface: accent at the leading corner, quiet trailing edge.
        # The contained region remains light; the structure is not a heavy card.
        route(p,points[10:]+points[:2],accent,.65,head=False)
        route(p,points[4:8],C['grid'],.38,head=False)
        p.rect(x+k,y+.35,min(13,w/3),1.1,accent)
def material_tab(p,x,y,w,material):
    # Real native texture cropped to a small material cue, not a stretched bitmap frame.
    n=p.sprite_form('minecraft:block/'+material,active_version())
    _,sw,sh,*_=p.forms[n];unit=6/sw
    p.sprite_piece(n,x,y,w,2.2,(0,0,sw,sh),unit,unit,True,True)

def heading_block(p,r,title='',subtitle='',*,material=None,panel_title=False,
                  divider=False,align='left',draw=True,title_size=None,subtitle_size=None,title_color=ink):
    """Measure and optionally draw a physical text block; return the remaining rectangle.
    No page fractions, implicit scaling or forced material treatment.
    """
    from .visual import wrap_text
    ts=title_size or p.typography['panel_title_pt' if panel_title else 'title_pt']
    ss=subtitle_size or p.typography['panel_subtitle_pt' if panel_title else 'subtitle_pt']
    gap=p.typography['tight_gap_pt'];lead=p.typography['leading_ratio']
    y=r.y
    if material:
        if draw:material_tab(p,r.x,y,min(r.w,3*ts),material)
        y+=2.2+gap
    for i,(text,size,bold,color) in enumerate(((title,ts,True,title_color),(subtitle,ss,False,muted))):
        if not text:continue
        if i and title:y+=gap
        for line in wrap_text(p,text,r.w,size,bold):
            if draw:
                if align=='center':p.centered(r.center[0],y,line,size,color,bold)
                else:p.text(r.x,y,line,size,color,bold)
            y+=size*lead
    if title or subtitle or material:y+=p.typography['group_gap_pt']
    if divider:
        if draw:route(p,[(r.x,y),(r.x+r.w,y)],C['grid'],.55,head=False)
        y+=p.typography['group_gap_pt']
    return Rect(r.x,y,r.w,r.y+r.h-y)

def caption_block(p,r,text,*,size=None,draw=True,color=ink,leading=None):
    """Physical caption/note layout; single line centered, multiple left aligned."""
    from .visual import wrap_text
    size=size or p.typography['note_pt']
    lines=wrap_text(p,text,r.w,size)
    lead=leading or size*p.typography['leading_ratio']
    if draw:
        for i,line in enumerate(lines):
            if leading is not None:
                p.optical_text(r.center[0] if len(lines)==1 else r.x,r.y+(i+.5)*lead,line,size,color,align='center' if len(lines)==1 else 'left')
            elif len(lines)==1:p.centered(r.center[0],r.y+i*lead,line,size,color)
            else:p.text(r.x,r.y+i*lead,line,size,color)
    return len(lines)*lead

def paper(w,h,*,directory,venue=None,span='column',title=None,aside=None):
    p=panel(w,h,directory=directory,venue=venue,span=span)
    w=p.w
    p.rect(0,0,w,h,C['white'])
    # Subtle paper tone only at outer margins; no blanket green wash.
    gradient(p,'paper_top',0,0,w,23,C['paper'],C['white'])
    if title:
        p.heading_overflow=heading_row(p,Rect(8,4,p.w-16,19),title,aside,divider=True)
    return p

def heading_row(p,r,title,aside=None,*,divider=False):
    """Optional compact title/aside row. Overflow aside is returned to the caller."""
    t=p.typography;ts=t['figure_title_pt'];ss=t['figure_aside_pt']
    p.optical_text(r.x,r.y+8,title,ts,ink,True,align='left')
    overflow=aside or ''
    if aside and p.text_width(title,ts,True)+p.text_width(aside,ss)+t['section_gap_pt']<=r.w:
        p.optical_text(r.x+r.w,r.y+8,aside,ss,muted,align='right')
        overflow=''
    if divider:route(p,[(r.x,r.y+r.h),(r.x+r.w,r.y+r.h)],C['grid'],.6,head=False)
    return overflow

def finish_figure(p,name,caption):
    text=(getattr(p,'heading_overflow','')+' | ' if getattr(p,'heading_overflow','') else '')+caption
    size=p.typography['figure_note_pt']
    h=caption_block(p,Rect(8,0,p.w-16,0),text,size=size,draw=False)
    caption_block(p,Rect(8,p.h-3-h,p.w-16,h),text,size=size,color=muted)
    p.write(name)

def semantic_fill(p,r,role):
    p.rect(*r.args(),ART[role][1] if role in ART else role)

def section_band(p,r,title,*,role='positive',color=ink,background=None,accent=None,size=None):
    bg=content_surface(background or ART[role][0]);p.rect(*r.args(),bg);p.rect(r.x,r.y,1.2,r.h,accent or ART[role][2])
    p.text(r.x+5,r.y+2,title,size or p.typography['section_title_pt'],content_ink(color,bg),True)

def tex_formula(p,r,formula,*,preamble='',size=None):
    """Place the actual TeX-generated formula at physical size."""
    from ..publication_runtime import formula_pdf
    key=p.add_external_pdf(formula_pdf(formula,preamble,size or p.typography['formula_pt']))
    _,w,h,*_=p.forms[key]
    return p.place(key,r.center[0]-w/2,r.center[1]-h/2,w,h)

def formula_band(p,r,formula,*,role='positive',color=ink):
    p.rect(*r.args(),ART[role][0])
    route(p,[(r.x,r.y+.4),(r.x+r.w,r.y+.4)],ART[role][2],.65,head=False)
    size=p.typography['formula_pt']
    if isinstance(formula,str):p.centered(r.center[0],r.y+4,formula,size,color,True)
    else:p.inline(r.center[0],r.y+3,formula,size,color,align='center')

def comparison_table(p,r,heads,rows,widths,*,colors=None):
    """Measured table geometry; authors supply column weights, facts and colors."""
    from .visual import wrap_text
    t=p.typography;hs=t['table_header_pt'];bs=t['table_body_pt'];gap=t['tight_gap_pt']
    cols=r.split(widths)
    y=r.y
    for i,row in enumerate((heads,*rows)):
        size=hs if i==0 else bs
        lines=[wrap_text(p,str(v),cell.w-2*gap,size,i==0 or j==0) for j,(v,cell) in enumerate(zip(row,cols))]
        lead=size*t['leading_ratio'];h=2*gap+max(map(len,lines),default=1)*lead
        if i and i%2:semantic_fill(p,Rect(r.x,y,r.w,h),'neutral')
        for j,(v,cell,ls) in enumerate(zip(row,cols,lines)):
            for k,line in enumerate(ls):
                p.centered(cell.center[0],y+gap+k*lead,line,size,(colors or {}).get(v,ink),i==0 or j==0)
        y+=h
        if i==0:route(p,[(r.x,y),(r.x+r.w,y)],C['grid'],.6,head=False)
    return y

def paragraph(p,r,text,*,size=None,leading=None,color=ink,bold=False):
    from .visual import wrap_text
    size=size or p.typography['body_pt'];leading=leading or size*p.typography['leading_ratio']
    lines=wrap_text(p,text,r.w,size,bold)
    for i,line in enumerate(lines):p.text(r.x,r.y+i*leading,line,size,color,bold)
    return len(lines)*leading

def badge(p,x,y,text,*,accent=None,size=None):
    size=size or p.typography['detail_pt'];gap=p.typography['tight_gap_pt']
    w=p.text_width(text,size,True)+4*gap;h=size*p.typography['leading_ratio']+2*gap
    p.rect(x,y,w,h,C['panel_surface'])
    if accent:p.rect(x,y,w,1,accent)
    p.optical_text(x+w/2,y+h/2,text,size,C['ink'],True)
    return Rect(x,y,w,h)

def content_ink(color,background):
    """Preserve semantic hue when legible on the light content carrier."""
    minimum=editorial_palette_spec()['text_contrast']
    if contrast_ratio(color,background)>=minimum and color!=C['white']:return color
    return mark_color(color,{**C,'local':background},minimum,'local')

def overlay_label(p,x,y,text,*,size=None,color=ink,bold=False,align='left',background=None):
    """A tight light plate behind text directly over artwork, not a global wash."""
    size=size or p.typography['detail_pt'];bg=content_surface(background or C['white'])
    pad=p.typography['overlay_padding_pt']
    a,b,c,d=p.text_ink_bounds(text,size,bold)
    w=c-a;h=d-b
    left=x-{'left':0,'center':w/2,'right':w}[align]
    p.roundrect(left-pad,y-h/2-pad,w+2*pad,h+2*pad,p.typography['overlay_corner_pt'],bg)
    p.optical_text(x,y,text,size,content_ink(color,bg),bold,align=align)
    return Rect(left-pad,y-h/2-pad,w+2*pad,h+2*pad)
