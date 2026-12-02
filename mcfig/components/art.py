from ..mc_texture_data import native_palette
C=native_palette()
from .base import route
from ..pdf import rgb
import zlib
# Native PDF axial shading, wrapped in existing Form resource mechanism.
def stream(d,cmd):
    raw=zlib.compress(cmd.encode('ascii'),9)
    return (d+f' /Length {len(raw)} /Filter /FlateDecode >>\nstream\n').encode()+raw+b'\nendstream'
def gradient(p,name,x,y,w,h,a,b,*,axis="x"):
    name=('gradient',w,h,a,b,axis)
    end=(w,0) if axis=='x' else (0,h)
    if name not in p.forms:
        sh=f'<< /ShadingType 2 /ColorSpace /DeviceRGB /Coords [0 0 {end[0]} {end[1]}] /Function << /FunctionType 2 /Domain [0 1] /C0 [{rgb(a)}] /C1 [{rgb(b)}] /N 1 >> /Extend [true true] >>'.encode()
        p.forms[name]=(len(p.forms)+1,w,h,zlib.compress(b'/S sh'),b'<< /Shading << /S 1 0 R >> >>',{1:sh})
    p.place(name,x,y,w,h)
def fade(p,name,x,y,w,h,start,end):
    name=('fade',w,h,start,end)
    # white foreground with axial luminosity mask, true continuous opacity.
    if name not in p.forms:
        sh=f'<< /ShadingType 2 /ColorSpace /DeviceGray /Coords [0 0 {w} 0] /Function << /FunctionType 2 /Domain [0 1] /C0 [{start}] /C1 [{end}] /N 1 >> /Extend [true true] >>'.encode()
        mask=stream(f'<< /Type /XObject /Subtype /Form /FormType 1 /BBox [0 0 {w} {h}] /Group << /S /Transparency /CS /DeviceGray /I true >> /Resources << /Shading << /S 1 0 R >> >>','/S sh')
        gs=b'<< /Type /ExtGState /SMask << /S /Luminosity /G 2 0 R >> >>'
        p.forms[name]=(len(p.forms)+1,w,h,zlib.compress(f'q /Fade gs 1 1 1 rg 0 0 {w} {h} re f Q'.encode()),b'<< /ExtGState << /Fade 3 0 R >> >>',{1:sh,2:mask,3:gs})
    p.place(name,x,y,w,h)
def rule(p,x,y,w,color=C['grid'],width=.6):
    route(p,[(x,y),(x+w,y)],color,width,head=False)
def pixel_rail(p,x,y,w,h):
    # Cropped corners, light edge and shadow; no solid fill over content.
    edge=C['frame_edge'];light=C['white'];dark=C['soft_shadow'];d=.85;k=3
    pts=[(x+k,y),(x+w-k,y),(x+w-k,y+k),(x+w,y+k),(x+w,y+h-k),(x+w-k,y+h-k),(x+w-k,y+h),(x+k,y+h),(x+k,y+h-k),(x,y+h-k),(x,y+k),(x+k,y+k),(x+k,y)]
    route(p,pts,edge,.9,head=False)
    route(p,[(x+k+1,y+1.5),(x+w-k-1,y+1.5)],light,.8,head=False)
    route(p,[(x+w-1.5,y+k+1),(x+w-1.5,y+h-k-1),(x+k+1,y+h-1.5)],dark,.65,head=False)
    # Subtle custom Creeper-inspired negative-space glyph, corner only.
    pixel_motif(p,x+w-15,y+5,1.3,C['frame_edge'])

def pixel_motif(p,x,y,size,color):
    for j,row in enumerate(('11011','11011','00100','01110','01010')):
        for i,b in enumerate(row):
            if b=='1':p.rect(x+i*size,y+j*size,size,size,color)
