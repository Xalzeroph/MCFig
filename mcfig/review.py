from mcfig.paths import EXTERNAL
from pathlib import Path
from mcfig.paths import ROOT
import sys,json,re,unicodedata
sys.path.insert(0,str(EXTERNAL/'pdf_renderer'))
import pypdfium2 as pdf
from pypdfium2 import raw
import bpy,numpy as np

def render_pixels(page,scale,transparent=False):
    """Render once in the existing publication-review backend."""
    bm=page.render(scale=scale,force_bitmap_format=raw.FPDFBitmap_BGRA,rev_byteorder=True,
                   fill_color=(0,0,0,0) if transparent else (255,255,255,255))
    try:
        return np.frombuffer(bm.buffer,dtype=np.uint8).reshape(bm.height,bm.stride)[:,:bm.width*4].reshape(bm.height,bm.width,4).copy()
    finally:
        bm.close()

# Machado, Oliveira & Fernandes (TVCG 2009), severity 1.0.
# Source coefficients: https://github.com/njsmith/colorspacious/blob/master/colorspacious/cvd.py
VISION_MATRICES={
    'protanopia':((.152286,1.052583,-.204868),(.114503,.786281,.099216),(-.003882,-.048116,1.051998)),
    'deuteranopia':((.367322,.860646,-.227968),(.280085,.672501,.047413),(-.011820,.042940,.968881)),
    'tritanopia':((1.255528,-.076749,-.178779),(-.078411,.930809,.147602),(.004733,.691367,.303900)),
    'gray':((.2126,.7152,.0722),)*3,
}
def vision_preview(pixels,mode):
    """Simulate display RGB in linear light, leaving alpha and source PDF intact."""
    rgb=pixels[:,:,:3].astype(np.float32)/255
    linear=np.where(rgb<=.04045,rgb/12.92,((rgb+.055)/1.055)**2.4)
    transformed=np.clip(linear@np.asarray(VISION_MATRICES[mode],dtype=np.float32).T,0,1)
    result=pixels.copy()
    result[:,:,:3]=np.rint(255*np.where(transformed<=.0031308,12.92*transformed,1.055*transformed**(1/2.4)-.055)).astype(np.uint8)
    return result

def save_preview(pixels,path):
    im=bpy.data.images.new(Path(path).stem,width=pixels.shape[1],height=pixels.shape[0],alpha=True)
    im.pixels.foreach_set(np.flipud(pixels).astype(np.float32).ravel()/255)
    im.filepath_raw=str(path);im.file_format='PNG';im.save();bpy.data.images.remove(im)

def sample_support(path,scale=1,*,background=None):
    """Return sampled alpha support and source dimensions in PDF points."""
    d=pdf.PdfDocument(str(path))
    try:
        page=d[0];w,h=page.get_size()
        pixels=render_pixels(page,scale,transparent=background is None)
        mask=pixels[:,:,3]>0 if background is None else np.any(pixels[:,:,:3]<250,axis=2)
        return mask,w,h
    finally:
        d.close()

def support_bounds(path,scale=1,*,background=None):
    """Sample nonzero-alpha support, expanded by one sample at every edge."""
    mask,w,h=sample_support(path,scale,background=background)
    ys=np.flatnonzero(mask.any(axis=1));xs=np.flatnonzero(mask.any(axis=0))
    if not len(xs):return (0,0,w,h)
    sx=w/mask.shape[1];sy=h/mask.shape[0]
    return (max(0,(xs[0]-1)*sx),max(0,h-(ys[-1]+2)*sy),
            min(w,(xs[-1]+2)*sx),min(h,h-(ys[0]-1)*sy))

def free_rect(path,placement,width,height,preferred,*,clearance=0,scale=1):
    """Find an empty sampled source rectangle nearest the preferred page center.

    Exact over the integer-sample candidate grid, O(HW) time and space.
    Does not claim continuous geometric clearance or general multi-label routing.
    """
    from .layout import Rect
    mask,w,h=sample_support(path,scale)
    H,W=mask.shape
    x,y,_,_,s=placement.geometry
    a,b,c,d=placement.source_box
    # Restrict the search to the existing source crop.
    sx=w/W;sy=h/H
    x0=int(np.ceil(a/sx));x1=int(np.floor(c/sx))
    y0=int(np.ceil((h-d)/sy));y1=int(np.floor((h-b)/sy))
    nx=int(np.ceil((width+2*clearance)/(s*sx)))
    ny=int(np.ceil((height+2*clearance)/(s*sy)))
    if nx>x1-x0 or ny>y1-y0:return None
    tile=mask[y0:y1,x0:x1]
    integral=np.pad(tile,((1,0),(1,0))).cumsum(0,dtype=np.int64).cumsum(1,dtype=np.int64)
    sums=integral[ny:,nx:]-integral[:-ny,nx:]-integral[ny:,:-nx]+integral[:-ny,:-nx]
    cx=x+((np.arange(sums.shape[1])+x0+nx/2)*sx-a)*s
    cy=y+((np.arange(sums.shape[0])+y0+ny/2)*sy-(h-d))*s
    cost=(cy[:,None]-preferred[1])**2+(cx[None,:]-preferred[0])**2
    cost[sums!=0]=np.inf
    index=np.argmin(cost)
    if not np.isfinite(cost.flat[index]):return None
    i,j=np.unravel_index(index,cost.shape)
    return Rect(float(cx[j]-width/2),float(cy[i]-height/2),width,height)

def publication_text_report(text):
    chars=sorted(set(text))
    special=[{'char':c,'code':f'U+{ord(c):04X}','name':unicodedata.name(c,'UNKNOWN')}
             for c in chars if ord(c)>127]
    unexpected=[entry for entry in special if
        any(term in entry['name'] for term in ('CJK','IDEOGRAPH','HIRAGANA','KATAKANA','HANGUL','FULLWIDTH','HALFWIDTH','BOPOMOFO'))
        or 0x3000<=ord(entry['char'])<=0x303f
        or entry['char'] in ('\ufffd','\ufffc','\ufffe','\uffff')]
    return dict(symbols=special,unexpected=unexpected)

def raster_resolution(page):
    """Actual image placements through nested PDF Form transforms."""
    import math
    results=[]
    stack=[(None,pdf.PdfMatrix())]
    kinds=(raw.FPDF_PAGEOBJ_FORM,raw.FPDF_PAGEOBJ_IMAGE)
    while stack:
        form,parent=stack.pop()
        for obj in page.get_objects(filter=kinds,max_depth=1,form=form):
            m=obj.get_matrix().multiply(parent)
            if obj.type==raw.FPDF_PAGEOBJ_FORM:
                stack.append((obj,m))
                continue
            w,h=obj.get_px_size()
            x,y=math.hypot(m.a,m.b),math.hypot(m.c,m.d)
            if not min(w,h,x,y):continue
            # Largest principal pixel footprint is the lowest sampling density.
            pixel=np.array(((m.a/w,m.c/h),(m.b/w,m.d/h)))
            footprint=float(np.linalg.svd(pixel,compute_uv=False)[0])
            results.append(dict(pixels=[w,h],placed_bp=[x,y],ppi_xy=[72*w/x,72*h/y],minimum_ppi=72/footprint))
    return results

def review(directory,patterns=('*.pdf',),on_image=None,scale=None,*,preview=True):
    from .venues import preview_scale
    scale=preview_scale() if scale is None else scale
    out=Path(directory)
    if isinstance(patterns,str):patterns=(patterns,)
    reports=[]
    for f in sorted({f for pattern in patterns for f in out.glob(pattern)}):
        d=pdf.PdfDocument(str(f));p=d[0];w,h=p.get_size();t=p.get_textpage()
        b=f.read_bytes()
        report=dict(name=f.name,path=f.relative_to(out).as_posix(),size=f.stat().st_size,bp=[w,h],images=len(re.findall(rb'/Subtype /Image\b',b)),fonts=len(re.findall(rb'/FontFile2\b',b)),text=t.get_text_range())
        if preview:
            a=render_pixels(p,scale)
            height,width=a.shape[:2]
            save_preview(a,f.with_suffix('.png'))
            y,x=np.nonzero(np.any(a[:,:,:3]<245,axis=2))
            report.update(preview_pixels=[width,height],preview_dpi=scale*72,ink_bounds=[int(x.min()),int(y.min()),int(x.max()),int(y.max())] if len(x) else None)
            if on_image:on_image(f.stem,a.copy())
        report["raster_placements"]=raster_resolution(p) if report["images"] else []
        report.update(publication_text_report(report["text"]))
        report["font_names"]=sorted({v.decode("ascii").split('+')[-1] for v in re.findall(rb"/BaseFont /([^\s/<>]+)",b)})
        reports.append(report)
        print(json.dumps(report,ensure_ascii=True),flush=True)
        t.close();p.close();d.close()
    return reports
