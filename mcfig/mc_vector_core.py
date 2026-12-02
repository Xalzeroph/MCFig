from mcfig.paths import ROOT, GAME_ROOT
import bpy, math, random, zipfile, zlib
from pathlib import Path
from mathutils import Vector
from bpy_extras.object_utils import world_to_camera_view
from collections import Counter
from xml.sax.saxutils import escape
root=ROOT
def reset_scene():
    global sc, materials, rng
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc=bpy.context.scene
    rng=random.Random(42)
    materials={}
    return sc
sc=None; materials={}; rng=random.Random(42)
def srgb(c):
    return c/12.92 if c<=0.04045 else ((c+0.055)/1.055)**2.4
def material(rgb, shade):
    c=tuple(max(0,min(255,round(v*shade))) for v in rgb)
    if c not in materials:
        h='#%02x%02x%02x'%c
        m=bpy.data.materials.new(h); m['svg_color']=h
        linear=tuple(srgb(v/255) for v in c)+(1,)
        m.diffuse_color=linear; m.use_nodes=True
        nodes=m.node_tree.nodes; nodes.clear()
        em=nodes.new('ShaderNodeEmission'); em.inputs[0].default_value=linear
        out=nodes.new('ShaderNodeOutputMaterial'); m.node_tree.links.new(em.outputs[0],out.inputs['Surface'])
        materials[c]=m
    return materials[c]
P={'grass':(116,155,77),'dirt':(142,105,70),'stone':(142,147,145),'leaf':(83,134,65),'log':(139,103,62),'sand':(197,175,124),'ore':(139,147,149),'plank':(181,135,83),'skin':(191,143,109),'hair':(83,58,44),'shirt':(52,153,153),'pants':(73,86,144),'boot':(79,77,81),'black':(48,49,50),'white':(243,238,227),'eye':(61,73,119),'diamond':(88,207,199),'wood':(121,87,58)}
axes=[(0,1,1,1,2,1),(0,-1,1,-1,2,1),(1,1,0,-1,2,1),(1,-1,0,1,2,1),(2,1,0,1,1,1),(2,-1,0,1,1,-1)]
# Actual Minecraft client resources, converted into colored mesh polygons.
from mcfig.mc_texture_data import archive,texture_file
client=archive('1.21.5')
cache={}
def tex(path):
    if path not in cache:
        dest=texture_file('minecraft:'+path,'1.21.5')
        im=bpy.data.images.load(str(dest),check_existing=False)
        im.colorspace_settings.name='Non-Color'
        w,h=im.size
        pixels=list(im.pixels)
        cache[path]=(w,h,pixels)
        bpy.data.images.remove(im)
    return cache[path]
def pixel(path,x,y):
    w,h,data=tex(path)
    x=max(0,min(w-1,x));y=max(0,min(h-1,y))
    k=((h-1-y)*w+x)*4
    return tuple(round(v*255) for v in data[k:k+4])
def blend(a,b):
    t=b[3]/255
    return tuple(round(x*(1-t)+y*t) for x,y in zip(a[:3],b[:3]))
def tint(c,t):
    return tuple(round(a*b/255) for a,b in zip(c[:3],t))+(c[3],)
def skin_region(kind,axis,sign):
    # atlas box unfolded as right/front/left/back with top/bottom above
    bases={'head':(0,0,8,8,8),'shirt':(16,16,8,12,4),
           'arm_right':(40,16,4,12,4),'arm_left':(32,48,4,12,4),
           'leg_right':(0,16,4,12,4),'leg_left':(16,48,4,12,4)}
    x,y,w,h,d=bases[kind]
    if axis==2:return (x+d+(w if sign==-1 else 0),y,w,d)
    if axis==1:return (x+d+(w+d if sign==1 else 0),y+d,w,h)
    return (x+(d+w if sign==1 else 0),y+d,d,h)
def face_grid(kind,axis,sign,n):
    if kind in ('head','shirt','arm_right','arm_left','leg_right','leg_left'):
        x,y,w,h=skin_region(kind,axis,sign)
        return w,h,lambda i,j:pixel('entity/player/wide/steve',x+i,y+h-1-j)[:3]
    if kind.startswith('sprite:'):
        rgb=tuple(map(int,kind.split(':')[1].split(',')))
        return 1,1,lambda i,j:rgb
    if kind=='grass':
        name='grass_block_top' if axis==2 and sign==1 else 'dirt' if axis==2 else 'grass_block_side'
    elif kind=='leaf':name='oak_leaves'
    elif kind=='log':name='oak_log_top' if axis==2 else 'oak_log'
    elif kind=='ore':name='diamond_ore'
    elif kind=='craft':name='crafting_table_top' if axis==2 and sign==1 else 'oak_planks' if axis==2 else 'crafting_table_front' if axis==1 else 'crafting_table_side'
    elif kind=='plank':name='oak_planks'
    elif kind=='furnace' or kind=='furnace_on':
        name='furnace_top' if axis==2 else ('furnace_front_on' if kind.endswith('_on') else 'furnace_front') if axis==1 and sign==-1 else 'furnace_side'
    elif kind.endswith('_log'):name=kind+'_top' if axis==2 else kind
    elif kind=='water':name='water_still'
    elif kind=='farmland':name='farmland_moist' if axis==2 and sign==1 else 'dirt'
    elif kind=='grass_path':name='dirt_path_top' if axis==2 and sign==1 else 'dirt_path_side'
    elif kind=='hay_block':name='hay_block_top' if axis==2 else 'hay_block_side'
    else:name=kind
    def color(i,j):
        c=pixel('block/'+name,i,15-j)
        if name=='grass_block_top':c=tint(c,(145,189,89))
        elif name.endswith('_leaves'):
            if c[3]<128:c=(100,117,77,255)
            c=tint(c,(155,161,72) if name=='acacia_leaves' else (119,171,47))
        elif name=='grass_block_side':
            c=blend(c,tint(pixel('block/grass_block_side_overlay',i,15-j),(145,189,89)))+(255,)
        elif name=='water_still':c=tint(c,(82,135,220))
        return c[:3]
    res=max(1,min(16,n))
    def sampled(i,j):
        # Box filter for distant geometry, preserving average original texture color.
        q=16//res
        cells=[color(u,v) for u in range(i*q,(i+1)*q) for v in range(j*q,(j+1)*q)]
        return tuple(round(sum(c[k] for c in cells)/len(cells)) for k in range(3))
    return res,res,sampled
def box(name,lo,hi,kind,n=16,skip=()):
    verts=[]; faces=[]; mats=[]; slots={}
    for axis,sg,uaxis,us,vaxis,vs in axes:
        if (axis,sg) in skip: continue
        shade=1.0
        def point(u,v):
            p=[0.,0.,0.]; p[axis]=hi[axis] if sg==1 else lo[axis]
            p[uaxis]=lo[uaxis]+(hi[uaxis]-lo[uaxis])*(u if us==1 else 1-u)
            p[vaxis]=lo[vaxis]+(hi[vaxis]-lo[vaxis])*(v if vs==1 else 1-v)
            return tuple(p)
        nu,nv,color=face_grid(kind,axis,sg,n)
        for j in range(nv):
            i=0
            while i<nu:
                rgb=color(i,j); end=i+1
                while end<nu and color(end,j)==rgb: end+=1
                ix=len(verts); a=i/nu;b=end/nu;c=j/nv;d=(j+1)/nv
                i=end
                verts.extend([point(a,c),point(b,c),point(b,d),point(a,d)])
                faces.append((ix,ix+1,ix+2,ix+3))
                m=material(rgb,shade)
                if m.name not in slots: slots[m.name]=len(mats); mats.append(m)
                # material index recorded separately below
                faces[-1]=(faces[-1],slots[m.name])
    mesh=bpy.data.meshes.new(name); mesh.from_pydata(verts,[],[f for f,_ in faces]); mesh.update()
    for m in mats: mesh.materials.append(m)
    for face,(_,i) in zip(mesh.polygons,faces): face.material_index=i
    obj=bpy.data.objects.new(name,mesh); sc.collection.objects.link(obj)
    return obj

def flat_sprite(path, origin, right, up, size, name=None, shade=1.0, tint_rgb=None):
    w,h,_=tex(path)
    origin=Vector(origin); right=Vector(right)*size/w; up=Vector(up)*size/h
    verts=[];faces=[];mats=[];slots={};indices=[]
    for j in range(h):
        i=0
        while i<w:
            c=pixel(path,i,h-1-j)
            if c[3]<128:i+=1;continue
            end=i+1
            while end<w and pixel(path,end,h-1-j)==c:end+=1
            a=len(verts)
            verts.extend((origin+right*i+up*j,origin+right*end+up*j,origin+right*end+up*(j+1),origin+right*i+up*(j+1)))
            faces.append((a,a+1,a+2,a+3))
            m=material(tint(c,tint_rgb)[:3] if tint_rgb else c[:3],shade)
            if m.name not in slots:slots[m.name]=len(mats);mats.append(m)
            indices.append(slots[m.name]);i=end
    mesh=bpy.data.meshes.new(name or path);mesh.from_pydata(verts,[],faces);mesh.update()
    for m in mats:mesh.materials.append(m)
    for f,i in zip(mesh.polygons,indices):f.material_index=i
    o=bpy.data.objects.new(name or path,mesh);o["mc_two_sided"]=True;sc.collection.objects.link(o)
    return o

def player(position,holding=None,scale=.9375/16):
    x,y,z=position
    def body(name,lo,hi,kind):
        return box(name,tuple(t+v*scale for t,v in zip(position,lo)),tuple(t+v*scale for t,v in zip(position,hi)),kind)
    body('Right leg',(-4,-2,0),(0,2,12),'leg_right')
    body('Left leg',(0,-2,0),(4,2,12),'leg_left')
    body('Torso',(-4,-2,12),(4,2,24),'shirt')
    body('Right arm',(-8,-2,12),(-4,2,24),'arm_right')
    body('Left arm',(4,-2,12),(8,2,24),'arm_left')
    body('Head',(-4,-4,24),(4,4,32),'head')
    if holding:
        flat_sprite('item/'+holding,(x+.27,y-.20,z+.58),(1,0,0),(0,0,1),scale*16,holding)

def terrain(blocks,resolution=8):
    for (x,y,z),kind in sorted(blocks.items()):
        skip=[]
        for a in range(3):
            for sign in (-1,1):
                q=[x,y,z];q[a]+=sign
                if tuple(q) in blocks:skip.append((a,sign))
        if len(skip)==6:continue
        r=resolution((x,y,z),kind) if callable(resolution) else resolution
        box(f'{kind}_{x}_{y}_{z}',(x,y,z),(x+1,y+1,z+1),kind,r,skip)

def clip_by_distances(vertices,distances,positive=True,eps=1e-6):
    # Use the same signed distances for classification and interpolation.
    # Snap near-plane distances to zero, and only intersect strict crossings.
    ds=[0.0 if abs(d)<=eps else (d if positive else -d) for d in distances]
    out=[]
    for p,q,d,e in zip(vertices,vertices[1:]+vertices[:1],ds,ds[1:]+ds[:1]):
        if d>=0:out.append(p)
        if (d>0 and e<0) or (d<0 and e>0):
            t=d/(d-e)
            out.append(tuple(x+t*(y-x) for x,y in zip(p,q)))
    return out
def split(v,a,k,positive):
    return clip_by_distances(v,[p[a]-k for p in v],positive)
def ordered(rs,cam):
    # Use median coordinate partition for axis-aligned surfaces; preserve true
    # plane orientation for rotated assets rather than assigning false axis planes.
    if not rs:return
    if len(rs)==1:
        yield rs[0];return
    counts=Counter(r[0] for r in rs if r[0]>=0)
    if not counts:
        # General BSP only for the residual oblique polygons. Split actual planes.
        import numpy as np
        index=len(rs)//2;pivot=rs[index];v=pivot[3]
        xyz=np.asarray(v,dtype=np.float64)
        n=np.cross(xyz[1]-xyz[0],xyz[-1]-xyz[0]);norm=np.linalg.norm(n)
        if norm<1e-12:
            yield from ordered(rs[:index]+rs[index+1:],cam);yield pivot;return
        n/=norm;k=float(n@xyz[0]);neg=[];pos=[];cop=[pivot]
        for i,r in enumerate(rs):
            if i==index:continue
            a,b,col,vs=r;d=[float(n@q-k) for q in vs]
            if min(d)>=-1e-6 and max(d)<=1e-6:cop.append(r)
            elif max(d)<=1e-6:neg.append(r)
            elif min(d)>=-1e-6:pos.append(r)
            else:
                for dest,positive in ((pos,True),(neg,False)):
                    q=clip_by_distances(vs,d,positive)
                    if len(q)>=3:dest.append((a,b,col,q))
        side=float(n@cam.location-k) if cam.data.type=='PERSP' else float(n@(cam.matrix_world.to_quaternion()@Vector((0,0,1))))
        far,near=(neg,pos) if side>0 else (pos,neg)
        yield from ordered(far,cam);yield from cop;yield from ordered(near,cam);return
    a=max(counts,key=counts.get)
    ks=sorted(r[1] for r in rs if r[0]==a);k=ks[len(ks)//2]
    neg=[];pos=[];cop=[]
    for r in rs:
        b,c,col,v=r;lo=min(p[a] for p in v);hi=max(p[a] for p in v)
        if lo>=k-1e-6 and hi<=k+1e-6:cop.append(r)
        elif hi<=k+1e-6:neg.append(r)
        elif lo>=k-1e-6:pos.append(r)
        else:
            for dest,positive in [(neg,False),(pos,True)]:
                f=split(v,a,k,positive)
                if len(f)>=3:dest.append((b,c,col,f))
    far,near=(neg,pos) if (cam.location[a]>k if cam.data.type=="PERSP" else (cam.matrix_world.to_quaternion()@Vector((0,0,1)))[a]>0) else (pos,neg)
    yield from ordered(far,cam);yield from cop;yield from ordered(near,cam)
def write_pdf_objects(path,objects,info_id):
    with Path(path).open('wb') as f:
        f.write(b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n')
        offsets=[0]
        for i,obj in enumerate(objects,1):
            offsets.append(f.tell())
            f.write(f'{i} 0 obj\n'.encode('ascii')+obj+b'\nendobj\n')
        xref=f.tell()
        f.write(f'xref\n0 {len(offsets)}\n0000000000 65535 f \n'.encode('ascii'))
        for offset in offsets[1:]:f.write(f'{offset:010d} 00000 n \n'.encode('ascii'))
        f.write(f'trailer\n<< /Size {len(offsets)} /Root 1 0 R /Info {info_id} 0 R >>\nstartxref\n{xref}\n%%EOF\n'.encode('ascii'))

def write_vector_pdf(path, polygons, width, height, cam, background=None, overlays=None):
    scale=0.75  # 96 px/in reference coordinates -> PDF points (72 pt/in)
    commands=['q','1 J','1 j',f'{0.72*scale:.6f} w']
    if background:
        commands.extend((' '.join(f'{v/255:.6f}' for v in background)+' rg',f'0 0 {width*scale:.4f} {height*scale:.4f} re f'))
    previous=None
    count=0
    for _,_,col,vs in polygons:
        if col!=previous:
            rgb=' '.join(f'{int(col[i:i+2],16)/255:.6f}' for i in (1,3,5))
            commands.extend((rgb+' rg',rgb+' RG'))
            previous=col
        uv=[world_to_camera_view(sc,cam,Vector(v)) for v in vs]
        points=[f'{v.x*width*scale:.4f} {v.y*height*scale:.4f}' for v in uv]
        commands.append(points[0]+' m')
        commands.extend(point+' l' for point in points[1:])
        commands.append('h B')
        count+=1
    if overlays:
        commands.extend(overlays(width*scale,height*scale))
    commands.append('Q')
    content=zlib.compress(('\n'.join(commands)+'\n').encode('ascii'),9)
    objects=[
        b'<< /Type /Catalog /Pages 2 0 R >>',
        b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
        f'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {width*scale:.4f} {height*scale:.4f}] /Resources << >> /Contents 4 0 R >>'.encode('ascii'),
        f'<< /Length {len(content)} /Filter /FlateDecode >>\nstream\n'.encode('ascii')+content+b'\nendstream',
        b'<< /Title (Minecraft Agent) /Creator (Blender native mesh projection) /Producer (Direct vector PDF exporter) >>'
    ]
    write_pdf_objects(path,objects,5)
    return count

def render_sampling(width,height,*,print_box=None,crop_margin=None):
    if print_box is not None:
        from .venues import render_dimensions
        width,height=render_dimensions(width,height,print_box,crop_margin=crop_margin)
    sc.render.resolution_x=width;sc.render.resolution_y=height
    sc.render.resolution_percentage=100
    sc.render.pixel_aspect_x=sc.render.pixel_aspect_y=1.
    print('RENDER_SAMPLING',width,height,'print_box_bp',print_box,flush=True)
    return width,height

def camera(location,target,width,height,orthographic=None,fov=70,*,print_box=None,crop_margin=None):
    data=bpy.data.cameras.new('Camera');c=bpy.data.objects.new('Camera',data);sc.collection.objects.link(c)
    c.location=location;c.rotation_euler=(Vector(target)-c.location).to_track_quat('-Z','Y').to_euler()
    sc.camera=c;render_sampling(width,height,print_box=print_box,crop_margin=crop_margin)
    if orthographic is not None:data.type='ORTHO';data.ortho_scale=orthographic
    else:data.type='PERSP';data.sensor_fit='HORIZONTAL';data.angle=math.radians(fov);data.clip_start=.05
    bpy.context.view_layer.update()
    return c

def fit_camera(c,margin=.045):
    """Fit evaluated visible geometry exactly for a fixed camera orientation."""
    import numpy as np
    bpy.context.view_layer.update()
    dg=bpy.context.evaluated_depsgraph_get()
    inverse=c.matrix_world.inverted()
    frame=np.asarray([tuple(v) for v in c.data.view_frame(scene=sc)],dtype=float)
    perspective=c.data.type=='PERSP'
    xy=frame[:,:2]/(-frame[:,2,None]) if perspective else frame[:,:2]
    lo=xy.min(axis=0);hi=xy.max(axis=0)
    center=(lo+hi)/2
    half=(hi-lo)*(.5-margin)
    lo=center-half;hi=center+half
    lower=np.full(2,-np.inf);upper=np.full(2,np.inf);nearest=np.inf
    for ob in sc.objects:
        if ob.type!='MESH' or ob.hide_render:continue
        obj=ob.evaluated_get(dg)
        mesh=obj.data
        if not len(mesh.vertices):continue
        points=np.empty(len(mesh.vertices)*3,np.float32)
        mesh.vertices.foreach_get('co',points)
        m=np.asarray(inverse@obj.matrix_world,dtype=float)
        q=points.reshape(-1,3)@m[:3,:3].T+m[:3,3]
        d=-q[:,2]
        nearest=min(nearest,float(d.min()))
        if perspective:
            lower=np.maximum(lower,(q[:,:2]-d[:,None]*hi).max(axis=0))
            upper=np.minimum(upper,(q[:,:2]-d[:,None]*lo).min(axis=0))
        else:
            lower=np.maximum(lower,q[:,:2].max(axis=0))
            upper=np.minimum(upper,q[:,:2].min(axis=0))
    if not np.isfinite(nearest):return
    if perspective:
        retreat=max(float(np.max((lower-upper)/(hi-lo))),c.data.clip_start-nearest)
        shift=(lower-hi*retreat+upper-lo*retreat)/2
    else:
        ratio=float(np.max((lower-upper)/(hi-lo)))
        shift=(lower+upper)/2-center*ratio
        c.data.ortho_scale*=ratio
        retreat=max(0.,c.data.clip_start-nearest)
    c.location+=c.matrix_world.to_quaternion()@Vector((*shift,retreat))
    bpy.context.view_layer.update()

def near_clip(vertices,cam):
    if cam.data.type!='PERSP':return vertices
    inv=cam.matrix_world.inverted()
    ds=[-(inv@Vector(v)).z-cam.data.clip_start for v in vertices]
    if min(ds)>=0:return vertices
    if max(ds)<0:return []
    return clip_by_distances(vertices,ds,eps=0.)

def export_scene(name,cam,out,background=None,overlays=None,render=True,physical=False):
    if physical:
        from mcfig.mc_physical_vector import export_physical
        return export_physical(name,cam,out,background,overlays,render)
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    view=cam.matrix_world.to_quaternion()@Vector((0,0,1))
    records=[]; deps=bpy.context.evaluated_depsgraph_get()
    for o in sc.objects:
        if o.type!='MESH':continue
        eo=o.evaluated_get(deps);mesh=eo.to_mesh();matrix=eo.matrix_world
        for p in mesh.polygons:
            normal=matrix.to_3x3()@p.normal
            d=(cam.location-matrix@p.center) if cam.data.type=='PERSP' else view
            if normal.dot(d)<=1e-7:continue
            v=[tuple(matrix@mesh.vertices[i].co) for i in p.vertices]
            axis=max(range(3),key=lambda a:abs(normal[a]))
            k=v[0][axis];v=near_clip(v,cam)
            if len(v)<3:continue
            records.append((axis,k,mesh.materials[p.material_index]['svg_color'],v))
        eo.to_mesh_clear()
    W,H=sc.render.resolution_x,sc.render.resolution_y
    count=write_vector_pdf(out/(name+'.pdf'),ordered(records,cam),W,H,cam,background,overlays)
    sc.render.engine='CYCLES';sc.cycles.samples=8;sc.cycles.use_denoising=False
    sc.render.film_transparent=True;sc.view_settings.view_transform='Standard'
    sc.render.image_settings.file_format='PNG';sc.render.image_settings.color_mode='RGBA'
    sc.render.filepath=str(out/(name+'.png'))
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type=='VIEW_3D':
                area.spaces.active.region_3d.view_perspective='CAMERA'
                area.spaces.active.shading.color_type='MATERIAL'
    bpy.context.preferences.filepaths.save_version=0
    bpy.ops.wm.save_as_mainfile(filepath=str(out/(name+'.blend')))
    if render:bpy.ops.render.render(write_still=True)
    print('EXPORTED',name,'MESHES',sum(o.type=='MESH' for o in sc.objects),'PDF_PATHS',count,flush=True)
    return count


def pdf_tex_quad(path,quad,region=None,shade=1.,alpha_threshold=96,alpha_states=None):
    """Merge equal texel runs across rows; optional native vector opacity."""
    w,h,_=tex(path)
    x0,y0,nx,ny=region or (0,0,w,h)
    tl,tr,br,bl=[Vector(p) for p in quad]
    def point(u,v):
        return (tl*(1-u)+tr*u)*(1-v)+(bl*(1-u)+br*u)*v
    cmd=['q','0.08 w','1 j'];last=None;last_alpha=None;active={}
    def emit(key,y,end):
        nonlocal last,last_alpha
        i,k,col=key
        color=tuple(min(1.,max(0.,c*shade/255)) for c in col[:3])
        if color!=last:
            v=' '.join(f'{c:.5f}' for c in color)
            cmd.extend((v+' rg',v+' RG'));last=color
        if alpha_states is not None and col[3]!=last_alpha:
            opacity=col[3];state=alpha_states.setdefault(opacity,'A'+str(opacity))
            cmd.append('/'+state+' gs');last_alpha=opacity
        ps=[point(i/nx,y/ny),point(k/nx,y/ny),point(k/nx,end/ny),point(i/nx,end/ny)]
        cmd.append(' '.join(f'{p.x:.4f} {p.y:.4f} '+('m' if n==0 else 'l') for n,p in enumerate(ps))+' h '+('f' if alpha_states is not None else 'B'))
    for j in range(ny):
        runs={};i=0
        while i<nx:
            col=pixel(path,x0+i,y0+j)
            if col[3]<(1 if alpha_states is not None else alpha_threshold):i+=1;continue
            k=i+1
            while k<nx and pixel(path,x0+k,y0+j)==col:k+=1
            runs[(i,k,col)]=None;i=k
        for key,y in active.items():
            if key not in runs:emit(key,y,j)
        active={key:active.get(key,j) for key in runs}
    for key,y in active.items():emit(key,y,ny)
    cmd.append('Q')
    return cmd
def pdf_sprite(path,x,y,w,h,shade=1.,alpha_threshold=96):
    return pdf_tex_quad(path,[(x,y+h),(x+w,y+h),(x+w,y),(x,y)],shade=shade,alpha_threshold=alpha_threshold)
def pdf_survival_hud(w,h,selected=0,items=(),show_health=False,show_hand=True):
    # GUI pixel unit derived from the reference frame's 182px hotbar proportion.
    unit=w*.365/182
    x=(w-182*unit)/2;y=0
    prefix='gui/sprites/hud/'
    cmds=[]
    if show_hand:
        # Three connected faces of the foreshortened vanilla right forearm;
        # lower-arm UV region of Steve's 64x64 skin. No solid-color polygon.
        skin='entity/player/wide/steve'
        a=(w*.758,h*.217);b=(w*.826,h*.267);c=(w*.895,h*.207);d=(w*.829,h*.157)
        e=(w*.927,-h*.028);f=(w*.999,h*.016);g=(w*1.032,-h*.07)
        cmds+=pdf_tex_quad(skin,[a,b,c,d],(44,28,4,4),.88)
        cmds+=pdf_tex_quad(skin,[a,d,e,(w*.843,-h*.047)],(44,24,4,8),.66)
        cmds+=pdf_tex_quad(skin,[d,c,f,e],(48,24,4,8),.80)
    cmds+=pdf_sprite(prefix+'hotbar',x,y,182*unit,22*unit,alpha_threshold=48)
    cmds+=pdf_sprite(prefix+'hotbar_selection',x+(selected*20-1)*unit,y-1*unit,24*unit,24*unit,alpha_threshold=48)
    for i,item in enumerate(items):
        if item:cmds+=pdf_sprite('item/'+item,x+(3+i*20)*unit,y+3*unit,16*unit,16*unit)
    if show_health:
        for i in range(10):
            cmds+=pdf_sprite(prefix+'heart/container',x+i*8*unit,y+29*unit,9*unit,9*unit)
            cmds+=pdf_sprite(prefix+'heart/full',x+i*8*unit,y+29*unit,9*unit,9*unit)
            cmds+=pdf_sprite(prefix+'food_full',x+(173-i*8)*unit,y+29*unit,9*unit,9*unit)
    cmds+=pdf_sprite(prefix+'crosshair',w/2-5*unit,h/2-5*unit,10*unit,10*unit,alpha_threshold=48)
    return cmds
