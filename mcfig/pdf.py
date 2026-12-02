from mcfig.paths import EXTERNAL
from mcfig.paths import ROOT, GAME_ROOT
from mcfig.layout import Rect, Placement
from mcfig.mc_texture_data import native_palette
import sys,re,zlib,math,json,io,os
from pathlib import Path
sys.path.insert(0,str(ROOT))
import bpy
from mcfig import mc_vector_core as m
from bpy_extras.object_utils import world_to_camera_view
def read_pdf(path):
    b=Path(path).read_bytes()
    match=re.search(rb'/MediaBox \[0 0 ([\d.]+) ([\d.]+)\]',b)
    w,h=map(float,match.groups())
    # Input PDFs are produced by our own classic-xref writer. Use offsets to
    # read object bodies, so compressed streams are never parsed as PDF syntax.
    xref=int(re.search(rb'startxref\s+(\d+)\s+%%EOF',b).group(1))
    lines=b[xref:].splitlines();count=int(lines[1].split()[1])
    offsets=[int(line.split()[0]) for line in lines[3:count+2]]
    objects={}
    for i,offset in enumerate(offsets,1):
        end=offsets[i] if i<len(offsets) else xref
        raw=b[offset:end];header=raw.find(b'\n')
        objects[i]=raw[header+1:raw.rfind(b'\nendobj')]
    page=next(v for v in objects.values() if re.match(rb'<< /Type /Page /',v))
    res=page.split(b'/Resources ',1)[1].rsplit(b' /Contents ',1)[0]
    ref=int(re.search(rb'/Contents (\d+) 0 R',page).group(1))
    a=re.search(rb'/Length (\d+) /Filter /FlateDecode >>\nstream\n',objects[ref])
    c=objects[ref][a.end():a.end()+int(a.group(1))]
    return w,h,c,res,objects
def atlas_bounds(path):
    path=Path(path)
    bpy.ops.wm.open_mainfile(filepath=str(path.with_suffix('.blend')))
    sc=bpy.context.scene;cam=sc.camera
    w,h,*_=read_pdf(path);ret={}
    for o in sc.objects:
        if o.type!='MESH':continue
        uv=[world_to_camera_view(sc,cam,o.matrix_world@v.co) for v in o.data.vertices]
        p=(min(v.x for v in uv)*w-1.5,min(v.y for v in uv)*h-1.5,max(v.x for v in uv)*w+1.5,max(v.y for v in uv)*h+1.5)
        ret[o.name]=p
    return ret
def rgb(c):return ' '.join(f'{int(c[i:i+2],16)/255:.5f}' for i in (1,3,5))
def esc(s):return s.replace('\\','\\\\').replace('(','\\(').replace(')','\\)')

sys.path.insert(0,str(EXTERNAL/'font_tools'))
from fontTools.ttLib import TTFont
from fontTools import subset
from functools import lru_cache
sys.path.insert(0,str(EXTERNAL/'publication_runtime'/'python'))
import uharfbuzz as hb

@lru_cache(None)
def font_outline_source(path):
    data=Path(path).read_bytes();f=TTFont(io.BytesIO(data))
    face=hb.Face(data);font=hb.Font(face)
    hb.ot_font_set_funcs(font);font.scale=(face.upem,face.upem)
    return f,f.getGlyphSet(),font,face.upem

@lru_cache(maxsize=8192)
def shape_run(path,text):
    if not text:return ()
    f,glyphs,font,unit=font_outline_source(path)
    buf=hb.Buffer();buf.add_codepoints(list(map(ord,text)));buf.guess_segment_properties()
    hb.shape(font,buf)
    infos=buf.glyph_infos;positions=buf.glyph_positions
    starts=sorted({i.cluster for i in infos});ends=dict(zip(starts,starts[1:]+[len(text)]))
    seen=set();result=[];scale=1000/unit
    for i,p in zip(infos,positions):
        cluster=text[i.cluster:ends[i.cluster]] if i.cluster not in seen else ''
        seen.add(i.cluster)
        result.append((i.codepoint,cluster,p.x_advance*scale,p.y_advance*scale,p.x_offset*scale,p.y_offset*scale))
    return tuple(result)

@lru_cache(None)
def glyph_ink_bounds(path,gid):
    from fontTools.pens.boundsPen import BoundsPen
    f,glyphs,font,unit=font_outline_source(path)
    pen=BoundsPen(glyphs);glyphs[f.getGlyphName(gid)].draw(pen)
    return tuple(v*1000/unit for v in pen.bounds) if pen.bounds else None

def shaped_width(path,text,size):
    return size*sum(g[2] for g in shape_run(path,text))/1000

def embed_font(obj,slot,path,used):
    """One compact CID font per face; Unicode text remains searchable."""
    import hashlib,struct
    chars=tuple(used)
    with TTFont(path) as f:
        head=f['head'];hhea=f['hhea'];os2=f['OS/2'];post=f['post']
        unit=head.unitsPerEm;scale=lambda v:round(1000*v/unit)
        names=[f.getGlyphName(gid) for gid,cluster in chars]
        widths=' '.join(str(scale(f['hmtx'].metrics[n][0])) for n in names)
        prefix=''.join(chr(65+(x%26)) for x in hashlib.sha256((path+str(sorted(chars))).encode()).digest()[:6])
        name=prefix+'+'+f['name'].getDebugName(6)
        options=subset.Options();options.recalc_timestamp=False;options.glyph_names=True
        for tag in ('FFTM','meta'):
            if tag in f:del f[tag]
        sub=subset.Subsetter(options=options);sub.populate(glyphs=names);sub.subset(f)
        gids=struct.pack('>'+str(len(chars)+1)+'H',0,*(f.getGlyphID(n) for n in names))
        stream=io.BytesIO();f.save(stream);raw=stream.getvalue()
        def add_stream(data,extra=''):
            compressed=zlib.compress(data,9)
            obj.append(f'<< /Length {len(compressed)} /Filter /FlateDecode {extra} >>\nstream\n'.encode()+compressed+b'\nendstream')
            return len(obj)
        file_id=add_stream(raw,f'/Length1 {len(raw)}')
        bbox=' '.join(str(scale(v)) for v in (head.xMin,head.yMin,head.xMax,head.yMax))
        obj.append(f'<< /Type /FontDescriptor /FontName /{name} /Flags {32 | (64 if post.italicAngle else 0)} /FontBBox [{bbox}] /ItalicAngle {post.italicAngle} /Ascent {scale(hhea.ascent)} /Descent {scale(hhea.descent)} /CapHeight {scale(getattr(os2,"sCapHeight",hhea.ascent))} /StemV {max(50,os2.usWeightClass//5)} /FontFile2 {file_id} 0 R >>'.encode())
        descriptor_id=len(obj)
        gid_id=add_stream(gids)
        mapping=['/CIDInit /ProcSet findresource begin','12 dict begin','begincmap','/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def','/CMapName /MCFigUnicode def','/CMapType 2 def','1 begincodespacerange','<0000> <FFFF>','endcodespacerange']
        pairs=[f'<{used[c]:04X}> <{c[1].encode("utf-16-be").hex().upper()}>' for c in chars if c[1]]
        for i in range(0,len(pairs),100):
            chunk=pairs[i:i+100];mapping.extend([f'{len(chunk)} beginbfchar',*chunk,'endbfchar'])
        mapping.extend(['endcmap','CMapName currentdict /CMap defineresource pop','end','end'])
        unicode_id=add_stream(('\n'.join(mapping)+'\n').encode('ascii'))
        obj.append(f'<< /Type /Font /Subtype /CIDFontType2 /BaseFont /{name} /CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> /FontDescriptor {descriptor_id} 0 R /CIDToGIDMap {gid_id} 0 R /DW 1000 /W [1 [{widths}]] >>'.encode())
        obj[slot-1]=f'<< /Type /Font /Subtype /Type0 /BaseFont /{name} /Encoding /Identity-H /DescendantFonts [{len(obj)} 0 R] /ToUnicode {unicode_id} 0 R >>'.encode()

@lru_cache(None)
def frame_styles():
    from mcfig.mc_texture_data import native_palette,style_config
    palette=native_palette()
    def resolve(value):
        if isinstance(value,str) and value.startswith('@'):return palette[value[1:]]
        if isinstance(value,list):return [resolve(v) for v in value]
        if isinstance(value,dict):return {k:resolve(v) for k,v in value.items()}
        return value
    return resolve(style_config())

@lru_cache(None)
def texture_form(identifier,version):
    from mcfig.mc_texture_data import texture_file
    import numpy as np
    name='texture:'+version+':'+identifier
    im=bpy.data.images.load(str(texture_file(identifier,version)),check_existing=False)
    im.colorspace_settings.name='Non-Color'
    w,h=im.size;pixels=list(im.pixels);bpy.data.images.remove(im)
    mask=np.rint(np.asarray(pixels[3::4]).reshape(h,w)*255)>0
    ys,xs=np.nonzero(mask)
    bounds=(int(xs.min()),int(ys.min()),int(xs.max())+1,int(ys.max())+1) if len(xs) else (0,0,w,h)
    m.cache[name]=(w,h,pixels)
    states={}
    try:
        commands=m.pdf_tex_quad(name,[(0,h),(w,h),(w,0),(0,0)],alpha_states=states)
    finally:
        del m.cache[name]
    resources=b'<< /ExtGState << '+b' '.join(f'/{n} {i} 0 R'.encode() for i,n in enumerate(states.values(),1))+b' >> >>'
    objects={i:f'<< /Type /ExtGState /ca {a/255:.6f} /CA {a/255:.6f} >>'.encode() for i,a in enumerate(states,1)}
    return (w,h,zlib.compress(('\n'.join(commands)+'\n').encode(),9),resources,objects),bounds

def publication_fonts(family):
    from .paths import font_path
    return tuple(font_path(name) for name in frame_styles()['editorial']['fonts'][family])

def stepped_outline(x,y,w,h,k):
    k=max(0,min(k,w/2,h/2))
    return [(x+k,y),(x+w-k,y),(x+w-k,y+k),(x+w,y+k),
            (x+w,y+h-k),(x+w-k,y+h-k),(x+w-k,y+h),
            (x+k,y+h),(x+k,y+h-k),(x,y+h-k),(x,y+k),(x+k,y+k)]

class Figure:
    def __init__(self,w,h,fonts=None,*,directory,typography=None):
        self.directory=Path(directory)
        self.directory.mkdir(parents=True,exist_ok=True)
        self.w=w;self.h=h;self.cmd=['q'];self.forms={};self._sprite_bounds={};self.raster_placements=[]
        if fonts is None:fonts=publication_fonts('sans')
        self.fonts=tuple(map(str,fonts));self.used=[{} for _ in self.fonts]
        self.typography=typography if typography is not None else frame_styles()['editorial']['typography']
    def text_width(self,text,size=11,bold=False,*,italic=False):
        return shaped_width(self.fonts[int(bold)+2*int(italic)],text,size)
    def text(self,x,y,text,size=11,color=None,bold=False,*,italic=False):
        self._face_text(x,y,text,size,color,int(bold)+2*int(italic))
    def _face_text(self,x,y,text,size,color,face):
        if color is None:color=frame_styles()['editorial']['ink']
        cids=self.used[face];run=shape_run(self.fonts[face],text)
        if not run:return
        scale=size/1000;cx=cy=0.
        self.cmd.append(f'BT /F{face+1} {size} Tf {rgb(color)} rg')
        if all(not (ay or dx or dy) for gid,cluster,ax,ay,dx,dy in run):
            f,_,_,unit=font_outline_source(self.fonts[face]);parts=[];chunk=[]
            for gid,cluster,ax,ay,dx,dy in run:
                code=cids.setdefault((gid,cluster),len(cids)+1)
                chunk.append(f'{code:04X}')
                nominal=round(1000*f['hmtx'].metrics[f.getGlyphName(gid)][0]/unit)
                adjustment=nominal-ax
                if abs(adjustment)>1e-5:
                    parts.extend(['<'+''.join(chunk)+'>',f'{adjustment:.5f}']);chunk.clear()
            if chunk:parts.append('<'+''.join(chunk)+'>')
            self.cmd.append(f'1 0 0 1 {x:.4f} {self.h-y-size:.4f} Tm ['+' '.join(parts)+'] TJ')
        else:
            for gid,cluster,ax,ay,dx,dy in run:
                code=cids.setdefault((gid,cluster),len(cids)+1)
                self.cmd.append(f'1 0 0 1 {x+(cx+dx)*scale:.4f} {self.h-y-size+(cy+dy)*scale:.4f} Tm <{code:04X}> Tj')
                cx+=ax;cy+=ay
        self.cmd.append('ET')
    def centered(self,x,y,text,size=11,color=None,bold=False,*,italic=False):
        self.text(x-self.text_width(text,size,bold,italic=italic)/2,y,text,size,color,bold,italic=italic)
    def text_ink_bounds(self,text,size=11,bold=False,*,italic=False):
        """Actual outline bounds relative to the PDF baseline and text origin."""
        path=self.fonts[int(bold)+2*int(italic)]
        cx=cy=0.;box=None
        for gid,cluster,ax,ay,dx,dy in shape_run(path,text):
            b=glyph_ink_bounds(path,gid)
            if b is not None:
                x0,y0,x1,y1=b
                q=(cx+dx+x0,cy+dy+y0,cx+dx+x1,cy+dy+y1)
                box=q if box is None else (min(box[0],q[0]),min(box[1],q[1]),max(box[2],q[2]),max(box[3],q[3]))
            cx+=ax;cy+=ay
        return tuple(v*size/1000 for v in (box or (0,0,cx,0)))
    def optical_text(self,x,cy,text,size=11,color=None,bold=False,align='center',*,italic=False):
        """Place the ink center vertically, and left/right/center horizontally."""
        x0,y0,x1,y1=self.text_ink_bounds(text,size,bold,italic=italic)
        anchor={'left':x0,'center':(x0+x1)/2,'right':x1}[align]
        self.text(x-anchor,cy+(y0+y1)/2-size,text,size,color,bold,italic=italic)
    def inline(self,x,y,runs,size=11,color=None,bold=False,*,align='left',draw=True):
        """Measured roman, var, sub, subvar, sup, supvar and operator runs."""
        t=self.typography;parts=[]
        for text,role in runs:
            face=4 if role=='operator' else int(bold)+2*int(role in ('var','subvar','supvar'))
            fs=size*t['script_scale'] if role.startswith(('sub','sup')) else size
            dy=(size*t['subscript_drop_ratio'] if role.startswith('sub') else
                -size*t['superscript_rise_ratio'] if role.startswith('sup') else 0)
            w=shaped_width(self.fonts[face],text,fs)
            parts.append((text,face,fs,dy,w))
        total=sum(part[-1] for part in parts)
        if draw:
            cursor=x-{'left':0,'center':total/2,'right':total}[align]
            for text,face,fs,dy,w in parts:
                self._face_text(cursor,y+size-fs+dy,text,fs,color,face)
                cursor+=w
        return total
    def lines(self,x,y,lines,size=11,leading=13,color=None):
        for i,t in enumerate(lines):self.text(x,y+i*leading,t,size,color)
    def roundrect(self,x,y,w,h,r,fill=native_palette()['paper'],stroke=None):
        y=self.h-y-h;r=min(r,w/2,h/2);k=.55228475*r
        p=f'{x+r} {y} m {x+w-r} {y} l {x+w-r+k} {y} {x+w} {y+r-k} {x+w} {y+r} c {x+w} {y+h-r} l {x+w} {y+h-r+k} {x+w-r+k} {y+h} {x+w-r} {y+h} c {x+r} {y+h} l {x+r-k} {y+h} {x} {y+h-r+k} {x} {y+h-r} c {x} {y+r} l {x} {y+r-k} {x+r-k} {y} {x+r} {y} c h'
        self.cmd.append(f'{rgb(fill)} rg '+(f'{rgb(stroke)} RG .7 w ' if stroke else '')+p+(' B' if stroke else ' f'))
    def card(self,x,y,w,h):
        self.roundrect(x+4,y+5,w,h,10,native_palette()['soft_shadow']);self.roundrect(x,y,w,h,10,native_palette()['white'])
    def _route(self,points,color,lw,dash,head):
        # One connector geometry for straight and routed edges.
        points=list(points)
        while len(points)>1 and points[-1]==points[-2]:points.pop()
        if len(points)<2:return
        style=frame_styles()['editorial']
        color=style['ink'] if color is None else color
        spec=style['connector']
        tip=None
        if head:
            a,b=points[-2],points[-1]
            dx,dy=b[0]-a[0],b[1]-a[1]
            d=math.hypot(dx,dy)
            ux,uy=dx/d,dy/d
            length=min(spec['head_length_ratio']*lw,spec['terminal_fraction']*d)
            half=length*math.tan(spec['head_half_angle'])
            cx,cy=b[0]-ux*length,b[1]-uy*length
            points[-1]=(cx,cy)
            tip=(b,(cx-uy*half,cy+ux*half),(cx+uy*half,cy-ux*half))
        pattern='['+' '.join(f'{lw*v:.4f}' for v in spec['dash_ratios'])+'] 0 d ' if dash else '[] 0 d '
        cap=0 if head else 1
        path=' '.join(f'{x:.4f} {self.h-y:.4f} '+('m' if i==0 else 'l') for i,(x,y) in enumerate(points))
        self.cmd.append(f'q {rgb(color)} RG {lw} w {cap} J 1 j '+pattern+path+' S Q')
        if tip:self.poly(tip,color)
    def arrow(self,x1,y1,x2,y2,color=None,lw=1.5):
        self._route(((x1,y1),(x2,y2)),color,lw,False,True)
    def add_pdf(self,path,key=None):
        path=Path(path).resolve();key=key or str(path)
        if key not in self.forms:self.forms[key]=(len(self.forms)+1,*read_pdf(path))
        return key
    def add_external_pdf(self,path):
        from .publication_runtime import external_pdf
        path=Path(path).resolve();key=('external_pdf',str(path))
        if key not in self.forms:self.forms[key]=(len(self.forms)+1,*external_pdf(path))
        return key
    def add_image(self,path):
        """Embed an original raster observation or render with its native alpha.
        Reuse the same Form resources and placement transform as vector views."""
        import numpy as np
        path=Path(path).resolve();key=('image',str(path))
        if key in self.forms:return key
        image=bpy.data.images.load(str(path),check_existing=False)
        image.colorspace_settings.name='Non-Color'
        w,h=image.size;pixels=np.empty(w*h*4,np.float32)
        image.pixels.foreach_get(pixels);bpy.data.images.remove(image)
        rgba=np.rint(np.clip(pixels.reshape(h,w,4)[::-1],0,1)*255).astype(np.uint8)
        def stream(data,space,extra=b''):
            data=zlib.compress(data,9)
            return (f'<< /Type /XObject /Subtype /Image /Width {w} /Height {h} /ColorSpace /{space} /BitsPerComponent 8 /Interpolate false /Filter /FlateDecode /Length {len(data)} '.encode()+extra+b' >>\nstream\n'+data+b'\nendstream')
        source={}
        mask=b''
        if np.any(rgba[:,:,3]!=255):
            source[2]=stream(rgba[:,:,3].tobytes(),'DeviceGray')
            mask=b'/SMask 2 0 R'
        source[1]=stream(rgba[:,:,:3].tobytes(),'DeviceRGB',mask)
        command=zlib.compress(f'q {w} 0 0 {h} 0 0 cm /Raster Do Q\n'.encode(),9)
        self.forms[key]=(len(self.forms)+1,w,h,command,b'<< /XObject << /Raster 1 0 R >> >>',source)
        return key
    def place(self,name,x,y,w,h,crop=None,fill=False):
        if name not in self.forms:self.forms[name]=(len(self.forms)+1,*read_pdf(self.directory/(name+'.pdf')))
        i,sw,sh,*_=self.forms[name]
        placement=Placement(Rect(x,y,w,h),sw,sh,crop,fill)
        a,b,c,d=placement.source_box
        dx,top,dw,dh,s=placement.geometry;dy=self.h-top-dh
        if isinstance(name,tuple) and name[0]=='image':
            self.raster_placements.append({'source':name[1],'pixels':[sw,sh],'placed_bp':[dw,dh],'effective_ppi':72/s})
        # Clip to actual target box and source box; reuse form with native vector commands.
        self.cmd.append(f'q {x:.4f} {self.h-y-h:.4f} {w:.4f} {h:.4f} re W n {dx:.4f} {dy:.4f} {dw:.4f} {dh:.4f} re W n {s:.8f} 0 0 {s:.8f} {dx-a*s:.4f} {dy-b*s:.4f} cm /X{i} Do Q')
        return placement
    def rect(self,x,y,w,h,fill):
        if w>0 and h>0:self.cmd.append(f'{rgb(fill)} rg {x:.4f} {self.h-y-h:.4f} {w:.4f} {h:.4f} re f')
    def poly(self,points,fill):
        self.cmd.append(f'{rgb(fill)} rg '+' '.join(f'{x:.4f} {self.h-y:.4f} '+('m' if not i else 'l') for i,(x,y) in enumerate(points))+' h f')
    def sprite_form(self,identifier,version):
        name='texture:'+version+':'+identifier
        if name not in self.forms:
            form,bounds=texture_form(identifier,version)
            self.forms[name]=(len(self.forms)+1,*form)
            self._sprite_bounds[name]=bounds
        return name
    def sprite_bounds(self,name):
        return self._sprite_bounds[name]
    def sprite_piece(self,name,x,y,w,h,source,unit_x,unit_y,repeat_x=False,repeat_y=False,phase=None):
        if w<=0 or h<=0:return
        i,sw,sh,*_=self.forms[name];a,b,c,d=source
        tw=(c-a)*unit_x if repeat_x else w;th=(d-b)*unit_y if repeat_y else h
        if tw<=0 or th<=0:return
        sx=tw/(c-a);sy=th/(d-b)
        self.cmd.append(f'q {x:.5f} {self.h-y-h:.5f} {w:.5f} {h:.5f} re W n')
        # A common phase keeps the native texel grid continuous across material rails.
        ox,oy=phase if phase is not None else (x,y)
        start_x=x-((x-ox)%tw) if repeat_x else x
        start_y=y-((y-oy)%th) if repeat_y else y
        for j in range(math.ceil((y+h-start_y)/th)):
            for k in range(math.ceil((x+w-start_x)/tw)):
                dx=start_x+k*tw;dy=self.h-start_y-(j+1)*th
                self.cmd.append(f'q {dx:.5f} {dy:.5f} {tw:.5f} {th:.5f} re W n {sx:.7f} 0 0 {sy:.7f} {dx-a*sx:.5f} {dy-(sh-d)*sy:.5f} cm /X{i} Do Q')
        self.cmd.append('Q')
    def nine_slice(self,sprite,version,x,y,w,h,unit=1.,*,content=None):
        from mcfig.mc_texture_data import archive
        ident='minecraft:gui/sprites/'+sprite
        name=self.sprite_form(ident,version);_,sw,sh,*_=self.forms[name]
        meta=json.loads(archive(version).read('assets/minecraft/textures/gui/sprites/'+sprite+'.png.mcmeta'))['gui']['scaling']
        border=meta['border'];l,t,r,b=[border if isinstance(border,int) else border[k] for k in ('left','top','right','bottom')]
        mw,mh=meta['width'],meta['height']
        ax=(0,l*sw/mw,(mw-r)*sw/mw,sw);ay=(0,t*sh/mh,(mh-b)*sh/mh,sh)
        u=min(unit,w/(l+r) if l+r else unit,h/(t+b) if t+b else unit)
        dx=(x,x+l*u,x+w-r*u,x+w);dy=(y,y+t*u,y+h-b*u,y+h)
        repeat=not meta.get('stretch_inner',False)
        for j in range(3):
            for i in range(3):
                if i==j==1 and content is not None:
                    self.rect(dx[i],dy[j],dx[i+1]-dx[i],dy[j+1]-dy[j],content)
                else:self.sprite_piece(name,dx[i],dy[j],dx[i+1]-dx[i],dy[j+1]-dy[j],(ax[i],ay[j],ax[i+1],ay[j+1]),u*mw/sw,u*mh/sh,repeat and i==1,repeat and j==1)
        return Rect(dx[1],dy[1],dx[2]-dx[1],dy[2]-dy[1])
    def frame(self,role,x,y,w,h):
        st=frame_styles()[role]
        if 'sprite' in st:
            return self.nine_slice(st['sprite'],st['version'],x,y,w,h,st['unit_pt'],content=st.get('content'))
        outer,light,shadow,fill=st['palette']
        d=min(st['depth_pt'],w/5,h/5)
        k=min(st['corner_pt'],w/4,h/4)
        def contour(inset):
            return stepped_outline(x+inset,y+inset,w-2*inset,h-2*inset,max(0,k-inset))
        boundary=contour(0);bevel=contour(d);inside=contour(2*d)
        self.poly(boundary,outer)
        # All edge facets share the same vertices. Raised and recessed roles
        # differ only by their configured light/shadow order.
        for i,(a,b) in enumerate(zip(bevel,bevel[1:]+bevel[:1])):
            c=inside[(i+1)%len(inside)];e=inside[i]
            if a==b:continue
            dx,dy=b[0]-a[0],b[1]-a[1]
            self.poly((a,b,c,e),light if dx>0 or dy<0 else shadow)
        self.poly(inside,fill)
        if 'material' in st:
            ix,iy=x+2*d,y+2*d;iw,ih=w-4*d,h-4*d
            rail=min(st['rail_pt'],iw/3,ih/3)
            name=self.sprite_form(st['material'],st['version'])
            _,sw,sh,*_=self.forms[name];u=st['tile_pt']/sw
            # The four strips do not overlap, and use one texture origin.
            for a,b,c,e in [(ix,iy,iw,rail),(ix,iy+ih-rail,iw,rail),
                            (ix,iy+rail,rail,ih-2*rail),(ix+iw-rail,iy+rail,rail,ih-2*rail)]:
                self.sprite_piece(name,a,b,c,e,(0,0,sw,sh),u,u,True,True,phase=(ix,iy))
            return Rect(ix+rail,iy+rail,iw-2*rail,ih-2*rail)
        return Rect(x+2*d,y+2*d,w-4*d,h-4*d)
    def heart(self,x,y,size):
        name=self.sprite_form('minecraft:gui/sprites/hud/heart/full','1.21.5')
        self.place(name,x,y,size,size,crop=self.sprite_bounds(name))
    def write(self,name,*,directory=None):
        destination=Path(directory) if directory is not None else self.directory
        destination.mkdir(parents=True,exist_ok=True)
        data=zlib.compress(('\n'.join([*self.cmd,'Q'])+'\n').encode('ascii'),9)
        active=[i for i,used in enumerate(self.used) if used]
        form_base=4+len(active)
        font_res=' '.join(f'/F{i+1} {5+j} 0 R' for j,i in enumerate(active))
        res=' '.join(f'/X{i} {form_base+i} 0 R' for i,*_ in self.forms.values())
        obj=[b'<< /Type /Catalog /Pages 2 0 R >>',
             b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
             f'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {self.w} {self.h}] /Resources << /Font << {font_res} >> /XObject << {res} >> >> /Contents 4 0 R >>'.encode(),
             f'<< /Length {len(data)} /Filter /FlateDecode >>\nstream\n'.encode()+data+b'\nendstream',
             ]
        # Reserve form IDs before importing the dependency graph of each source.
        obj.extend([b'']*(len(active)+len(self.forms)))
        for i,sw,sh,c,resources,source in self.forms.values():
            ids={}
            def copy_ref(match):
                old=int(match.group(1))
                if old not in ids:
                    new=len(obj)+1;ids[old]=new;obj.append(b'')
                    raw=source[old]
                    header,sep,stream=raw.partition(b'\nstream\n')
                    header=re.sub(rb'(\d+) 0 R',copy_ref,header)
                    obj[new-1]=header+sep+stream
                return f'{ids[old]} 0 R'.encode()
            resources=re.sub(rb'(\d+) 0 R',copy_ref,resources)
            obj[form_base+i-1]=f'<< /Type /XObject /Subtype /Form /FormType 1 /BBox [0 0 {sw} {sh}] /Resources '.encode()+resources+f' /Length {len(c)} /Filter /FlateDecode >>\nstream\n'.encode()+c+b'\nendstream'
        for j,i in enumerate(active):embed_font(obj,5+j,self.fonts[i],self.used[i])
        obj.append(f'<< /Title ({esc(name.replace(chr(95),chr(32)))}) /Creator (Blender mesh vector assets) >>'.encode('ascii'))
        m.write_pdf_objects(destination/(name+'.pdf'),obj,len(obj))
        if self.raster_placements:print('RASTER_PLACEMENTS',name,json.dumps(self.raster_placements,ensure_ascii=True),flush=True)
        print('COMPOSED',name,'forms',len(self.forms),flush=True)
