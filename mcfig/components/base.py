from pathlib import Path
import math,os
from mcfig.paths import ROOT as root
from mcfig import pdf as c
from mcfig.assets import sprite_identity,vector_icon
fonts=c.publication_fonts('serif')
ink,muted,teal,blue,warm=(c.frame_styles()['editorial'][k] for k in ('ink','muted','teal','blue','warm'))
def panel(w,h,*,directory,venue=None,span='column'):
    if venue is None:return c.Figure(w,h,fonts,directory=directory)
    from ..venues import publication_profile
    profile=publication_profile(venue)
    width=profile[{'column':'column_width_bp','full':'text_width_bp'}[span]]
    return c.Figure(width if w is None else w,h,c.publication_fonts(profile['font_family']),directory=directory,typography=profile['typography'])
def route(p,pts,color=ink,lw=.8,dash=False,head=True):
    p._route(pts,color,lw,dash,head)
def sprite(p,id,x,y,w=16,version=None):
    namespace,texture,version=sprite_identity(id,version)
    path=vector_icon(namespace,texture,version)
    name=p.add_pdf(path) if path is not None else p.sprite_form(namespace+':'+texture,version)
    crop=None if path is not None else p.sprite_bounds(name)
    return p.place(name,x,y,w,w,crop=crop)
def scene(p,dir,name,x,y,w,h=None,fill=False,crop=None):
    from .visual import View
    from ..layout import Rect
    path=root/dir/(name+'.pdf')
    if h is None:
        key=p.add_pdf(path);_,sw,sh,*_=p.forms[key];h=w*sh/sw
    return View(path,crop=crop,fill=fill).draw(p,Rect(x,y,w,h))
