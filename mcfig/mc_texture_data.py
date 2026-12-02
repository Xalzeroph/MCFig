from mcfig.paths import EXTERNAL, NATIVE_ASSETS
from mcfig.paths import ROOT, GAME_ROOT
from pathlib import Path
import sqlite3,zipfile,json,functools,bisect
from mcfig.resolve_mc_assets import active_version
root=ROOT
pack=EXTERNAL/'resources'/'base_resource_pack'
cache=NATIVE_ASSETS/'original_textures'
@functools.lru_cache(None)
def source(version):
    with sqlite3.connect(NATIVE_ASSETS/'asset_catalog.sqlite') as db:
        return db.execute("""SELECT s.path FROM source s JOIN resource r ON r.source=s.id WHERE s.version=? AND r.kind='assets/blockstates' GROUP BY s.id ORDER BY count(*) DESC LIMIT 1""",(version,)).fetchone()[0]
@functools.lru_cache(None)
def archive(version):
    return zipfile.ZipFile(source(version))
@functools.lru_cache(None)
def texture_file(identifier,version=None):
    version=version or active_version()
    ns,name=identifier.split(':',1)
    member=f'assets/{ns}/textures/{name}.png'
    if ns=='minecraft':
        target=cache/version/member
        if not target.is_file():
            z=archive(version)
            try:raw=z.read(member)
            except KeyError:raw=None
            if raw is not None:
                target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(raw)
                try:meta=z.read(member+'.mcmeta')
                except KeyError:meta=None
                if meta is not None:target.with_suffix('.png.mcmeta').write_bytes(meta)
        if target.is_file():return target
    # MiEx's generated namespace is separate from original JAR content.
    # Legacy banner IDs are resolved against MiEx's actual generated path.
    generated=pack/'assets'/'miex'/'textures'/ns/(name+'.png')
    if generated.is_file():return generated
    direct=pack/member
    if direct.is_file():return direct
    raise FileNotFoundError(identifier)
@functools.lru_cache(None)
def opaque_colors(identifier,version=None):
    """Exact opaque sRGB texel frequencies from the original client JAR."""
    import bpy,numpy as np
    from collections import Counter
    version=version or active_version()
    # Require a real original member, not the generated resource-pack fallback.
    ns,name=identifier.split(':',1)
    archive(version).getinfo(f'assets/{ns}/textures/{name}.png')
    im=bpy.data.images.load(str(texture_file(identifier,version)),check_existing=False)
    try:
        im.colorspace_settings.name='Non-Color'
        rgba=np.rint(np.asarray(im.pixels[:]).reshape(-1,4)*255).astype('uint8')
    finally:bpy.data.images.remove(im)
    counts=Counter(map(tuple,rgba[rgba[:,3]==255,:3]))
    return tuple(('#'+''.join(f'{v:02x}' for v in c),n) for c,n in counts.most_common())

def color_rgb(color):
    return tuple(int(color[i:i+2],16) for i in (1,3,5))

def mix_color(a,b,t):
    return '#'+''.join(f'{round(x+(y-x)*t):02x}' for x,y in zip(color_rgb(a),color_rgb(b)))

@functools.lru_cache(None)
def inventory_colors(version=None):
    version=version or active_version()
    # The seven predominant opaque neutral texels encode the original GUI
    # surface hierarchy. Sort their intensity, not a hand-entered RGB table.
    ranked=[c for c,n in opaque_colors('minecraft:gui/container/inventory',version)
            if len(set(color_rgb(c)))==1][:7]
    black,ink,shadow,muted,slot,panel,white=sorted(ranked)
    return dict(black=black,ink=ink,shadow=shadow,muted=muted,slot=slot,panel=panel,white=white)

@functools.lru_cache(None)
def material_color(block,version=None):
    """Most frequent opaque original texel; no recoloring of game models."""
    return opaque_colors('minecraft:block/'+block,version)[0][0]

@functools.lru_cache(maxsize=4096)
def oklab(color):
    def linear(v):
        v=v/255
        return v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4
    r,g,b=map(linear,color_rgb(color))
    l=(.4122214708*r+.5363325363*g+.0514459929*b)**(1/3)
    m=(.2119034982*r+.6806995451*g+.1073969566*b)**(1/3)
    q=(.0883024619*r+.2817188376*g+.6299787005*b)**(1/3)
    return (.2104542553*l+.7936177850*m-.0040720468*q,
            1.9779984951*l-2.4285922050*m+.4505937099*q,
            .0259040371*l+.7827717662*m-.8086757660*q)

def perceptual_mix(a,b,t):
    if t<=0:return a
    if t>=1:return b
    L,A,B=(x+(y-x)*t for x,y in zip(oklab(a),oklab(b)))
    def rgb(chroma):
        x,y=A*chroma,B*chroma
        l=(L+.3963377774*x+.2158037573*y)**3
        m=(L-.1055613458*x-.0638541728*y)**3
        q=(L-.0894841775*x-1.2914855480*y)**3
        return (4.0767416621*l-3.3077115913*m+.2309699292*q,
                -1.2684380046*l+2.6097574011*m-.3413193965*q,
                -.0041960863*l-.7034186147*m+1.7076147010*q)
    values=rgb(1.)
    if not all(0<=v<=1 for v in values):
        lo,hi=0.,1.
        for _ in range(16):
            mid=(lo+hi)/2
            if all(0<=v<=1 for v in rgb(mid)):lo=mid
            else:hi=mid
        values=rgb(lo)
    def encode(v):
        v=max(0.,min(1.,v))
        return round(255*(12.92*v if v<=.0031308 else 1.055*v**(1/2.4)-.055))
    return '#'+''.join(f'{encode(v):02x}' for v in values)

def relative_luminance(color):
    def linear(v):
        v=v/255
        return v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4
    return sum(w*linear(v) for w,v in zip((.2126,.7152,.0722),color_rgb(color)))

def contrast_ratio(a,b):
    x,y=sorted((relative_luminance(a),relative_luminance(b)))
    return (y+.05)/(x+.05)

@functools.lru_cache(None)
def style_config():
    return json.loads(Path(__file__).with_name('styles.json').read_text(encoding='utf8'))

def editorial_palette_spec():
    return style_config()['editorial']['palette']

def mark_color(raw,base,minimum=None,background="paper"):
    """Retain native mark color whenever its scientific contrast is sufficient."""
    minimum=editorial_palette_spec()['mark_contrast'] if minimum is None else minimum
    target=base[background]
    if contrast_ratio(raw,target)>=minimum:return raw
    lo,hi=0.,1.
    # The paper is light; darker marks use the original GUI black endpoint.
    for _ in range(16):
        t=(lo+hi)/2
        color=mix_color(raw,base['black'],t)
        if contrast_ratio(color,target)>=minimum:hi=t
        else:lo=t
    return mix_color(raw,base['black'],hi)

def content_surface(color,base=None):
    """Light content carrier only: not for data marks, original textures or borders."""
    base=native_palette() if base is None else base
    floor=base[editorial_palette_spec()['content_minimum']]
    if relative_luminance(color)>=relative_luminance(floor) and contrast_ratio(color,base['ink'])>=editorial_palette_spec()['text_contrast']:
        return color
    lo,hi=0.,1.
    for _ in range(16):
        t=(lo+hi)/2
        tone=mix_color(color,base['white'],t)
        if relative_luminance(tone)>=relative_luminance(floor) and contrast_ratio(tone,base['ink'])>=editorial_palette_spec()['text_contrast']:hi=t
        else:lo=t
    return mix_color(color,base['white'],hi)

@functools.lru_cache(None)
def native_palette(version=None):
    version=version or active_version()
    raw=inventory_colors(version);c=dict(raw);s=editorial_palette_spec()
    c.update(paper=mix_color(raw['white'],raw['panel'],s['paper_panel_fraction']),
             grid=mix_color(raw['white'],raw['panel'],s['grid_panel_fraction']),
             light=mix_color(raw['white'],raw['panel'],s['light_panel_fraction']),
             panel_surface=mix_color(raw['white'],raw['panel'],s['panel_surface_fraction']),
             slot_surface=mix_color(raw['white'],raw['slot'],s['slot_surface_fraction']),
             frame_edge=raw['shadow'],bevel_shadow=raw['muted'],
             soft_shadow=raw['slot'])
    c['border']=c['frame_edge']
    c['ink']=raw['ink']
    c['muted']=raw['muted']
    c['neutral_data']=raw['shadow']
    materials={'oak':'oak_planks','stone':'stone','iron':'iron_block','diamond':'diamond_block',
               'emerald':'emerald_block','redstone':'redstone_block','lapis':'lapis_block',
               'gold':'gold_block','copper':'copper_block','obsidian':'obsidian','purple':'amethyst_block','deepslate':'deepslate'}
    for role,block in materials.items():
        color=material_color(block,version)
        c[role+'_raw']=color
        c[role]=mark_color(color,c)
        c[role+'_text']=mark_color(color,c,s['text_contrast'],'panel_surface')
        c[role+'_pale']=mix_color(c['white'],color,s['pale_fraction'])
        c[role+'_tint']=mix_color(c['white'],color,s['tint_fraction'])
    c.update(primary=c['diamond'],positive=c['emerald'],negative=c['redstone'],
             information=c['lapis'],warm=c['oak_text'],teal=c['diamond_text'],blue=c['lapis_text'],
             baseline=mark_color(raw['slot'],c),primary_text=c['diamond_text'],
             positive_text=c['emerald_text'],negative_text=c['redstone_text'],information_text=c['lapis_text'])
    return c


def material_mark(block,version=None):
    """Publication mark from the actual material, on the native paper surface."""
    return mark_color(material_color(block,version),native_palette(version))

def animation_spec(path,w,h):
    meta=path.with_suffix(path.suffix+'.mcmeta')
    if not meta.is_file():return None
    a=json.loads(meta.read_text(encoding='utf8')).get('animation')
    if a is None:return None
    fw=a.get('width',w if 'height' in a else min(w,h))
    fh=a.get('height',h if 'width' in a else min(w,h))
    frames=a.get('frames',list(range((w//fw)*(h//fh))))
    schedule=[(f,a.get('frametime',1)) if isinstance(f,int) else (f['index'],f.get('time',a.get('frametime',1))) for f in frames]
    return fw,fh,schedule,bool(a.get('interpolate',False))
def frame_at(spec,tick):
    w,h,schedule,interp=spec
    ends=[];total=0
    for _,duration in schedule:total+=duration;ends.append(total)
    t=tick%total;i=bisect.bisect_right(ends,t);start=ends[i-1] if i else 0
    return schedule[i][0],schedule[(i+1)%len(schedule)][0],(t-start)/schedule[i][1] if interp else 0.
