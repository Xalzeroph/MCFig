from mcfig.paths import LIGHTING
from mcfig.paths import ROOT, GAME_ROOT
"""Shared physical light and direct path export. No ShaderPack Bridge runtime."""
from pathlib import Path
import math, time, json, zlib
import bpy
import numpy as np
from mathutils import Vector
from bpy_extras.object_utils import world_to_camera_view
from mcfig import mc_vector_core as mc
root=ROOT

def apply_lighting(sc):
    if not sc.get('paper_lighting_applied'):
        with bpy.data.libraries.load(str(LIGHTING/'minecraft_paper_lighting.blend'),link=False) as (source,target):
            target.worlds=list(source.worlds)
            target.objects=list(source.objects)
        sc.world=target.worlds[0]
        for o in target.objects:sc.collection.objects.link(o)
        sc['paper_lighting_applied']=True
    sc.view_settings.view_transform='AgX'
    sc.view_settings.look='None'
    sc.view_settings.exposure=sc.world['paper_exposure']

def configure_cycles(sc,samples=64):
    sc.render.engine='CYCLES'
    prefs=bpy.context.preferences.addons['cycles'].preferences
    for backend in ('OPTIX','CUDA','HIP','METAL','ONEAPI'):
        try:prefs.compute_device_type=backend
        except (TypeError,ValueError,RuntimeError):continue
        prefs.refresh_devices()
        if not any(d.type==backend for d in prefs.devices):continue
        for d in prefs.devices:d.use=d.type==backend
        sc.cycles.device='GPU'
        break
    else:
        prefs.compute_device_type='NONE';sc.cycles.device='CPU'
    sc.cycles.samples=samples;sc.cycles.use_denoising=True
    apply_lighting(sc)

def mid(a,b):return tuple((x+y)*.5 for x,y in zip(a,b))
def area(t):
    a,b,c=t
    return abs((b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]))*.5
def gap(a,b):return max(abs(a[k]-b[k]) for k in (2,3,4))
def generate(t,tol,minarea):
    stack=[t]
    while stack:
        a,b,c=stack.pop()
        edges=((gap(a,b),a,b,c),(gap(b,c),b,c,a),(gap(c,a),c,a,b))
        d,u,v,w=max(edges,key=lambda e:e[0])
        if d<=tol or area((a,b,c))<=minarea:
            yield a,b,c
        else:
            q=mid(u,v)
            stack.extend(((u,q,w),(q,v,w)))
def screen_color(p,points,c):
    v=np.asarray(p)-points[0]
    # For arbitrary planar polygons interpolate on the original fan.
    for i in range(1,len(points)-1):
        e=points[i]-points[0];f=points[i+1]-points[0]
        ee=e@e;ff=f@f;ef=e@f;det=ee*ff-ef*ef
        if det<1e-20:continue
        u=((v@e)*ff-(v@f)*ef)/det
        w=((v@f)*ee-(v@e)*ef)/det
        if u>=-1e-6 and w>=-1e-6 and u+w<=1.000001:
            return tuple(np.clip((1-u-w)*c[0]+u*c[i]+w*c[i+1],0,1)*255)
    return tuple(np.clip(c.mean(axis=0),0,1)*255)


def read_display_image(path):
    image=bpy.data.images.load(str(path),check_existing=False);image.colorspace_settings.name='Non-Color'
    w,h=image.size;buf=np.empty(w*h*4,np.float32);image.pixels.foreach_get(buf)
    bpy.data.images.remove(image)
    return buf.reshape(h,w,4)[:,:,:3]*255

def sky_samples(sc,out):
    # Sample the native Cycles world, without scene geometry. The resulting
    # directional radiance is encoded as a PDF sampled axial shading, not an image.
    hidden=[(o,o.hide_render) for o in sc.objects if o.type not in ('CAMERA','LIGHT')]
    percentage=sc.render.resolution_percentage
    path=sc.render.filepath;transparent=sc.render.film_transparent;samples=sc.cycles.samples
    target=out/'_sky_samples.png'
    try:
        for o,_ in hidden:o.hide_render=True
        sc.render.resolution_percentage=max(1,min(100,round(25600/sc.render.resolution_x)))
        sc.render.film_transparent=False;sc.cycles.samples=16
        sc.render.filepath=str(target)
        bpy.ops.render.render(write_still=True)
        img=read_display_image(target)
        rows=np.mean(img,axis=1)
        indices=np.linspace(0,len(rows)-1,32).round().astype(int)
        return np.rint(np.clip(rows[indices],0,255)).astype(np.uint8).tobytes()
    finally:
        for o,was in hidden:o.hide_render=was
        sc.render.resolution_percentage=percentage;sc.render.filepath=path
        sc.render.film_transparent=transparent;sc.cycles.samples=samples
        if target.exists():target.unlink()

def camera_radiance_parts(tri,field,W,H,tol):
    """Adaptive constant/axial radiance approximation over the true geometry.
    Fit the largest representable affine color field first, then subdivide
    only where a constant or rank-one gradient cannot meet the error budget."""
    h,w,_=field.shape;scale=np.array((w/W,h/H))
    start=tuple(np.asarray(q[:2],float)*scale for q in tri)
    stack=[start]
    def sample(q):
        return field[min(h-1,max(0,int(q[1]))),min(w-1,max(0,int(q[0])))]
    def flat(verts,color):
        return tuple((*tuple(q/scale),*color) for q in verts),None
    def fits(err):
        return float(np.sqrt(np.mean(err*err)))<=tol and float(np.quantile(err,.95))<=2*tol
    while stack:
        a,b,c=stack.pop();verts=(a,b,c)
        xmin=max(0,math.floor(min(a[0],b[0],c[0])));xmax=min(w,math.ceil(max(a[0],b[0],c[0])))
        ymin=max(0,math.floor(min(a[1],b[1],c[1])));ymax=min(h,math.ceil(max(a[1],b[1],c[1])))
        if xmin>=xmax or ymin>=ymax:continue
        if area(verts)<1:
            yield flat(verts,sample((a+b+c)/3));continue
        yy,xx=np.ogrid[ymin:ymax,xmin:xmax];xx=xx+.5;yy=yy+.5
        def side(u,v):return (v[0]-u[0])*(yy-u[1])-(v[1]-u[1])*(xx-u[0])
        z=side(a,b);u=side(b,c);v=side(c,a)
        mask=((z>=0)&(u>=0)&(v>=0))|((z<=0)&(u<=0)&(v<=0))
        data=field[ymin:ymax,xmin:xmax][mask]
        if not len(data):
            yield flat(verts,sample((a+b+c)/3));continue
        color=data.mean(axis=0);err=np.max(np.abs(data-color),axis=1)
        if len(data)<=1 or fits(err):
            yield flat(verts,color);continue
        # PDF axial gradients represent a rank-one RGB Jacobian. Fit in
        # page coordinates so anisotropic raster resolution does not skew
        # the gradient axis. All bounds are measured on the actual triangle.
        if len(data)>=12:
            iy,ix=np.nonzero(mask);xy=np.column_stack((ix+xmin+.5,iy+ymin+.5))/scale
            center=xy.mean(axis=0);X=xy-center
            G=np.linalg.lstsq(X,data-color,rcond=None)[0]
            u,d,v=np.linalg.svd(G,full_matrices=False)
            axis=u[:,0];gradient=d[0]*v[0];t=X@axis
            projected=(np.asarray(verts)/scale-center)@axis
            lo,hi=float(projected.min()),float(projected.max())
            if hi-lo>1e-6:
                C0=np.clip(color+lo*gradient,0,255);C1=np.clip(color+hi*gradient,0,255)
                pred=C0+(C1-C0)*((t-lo)/(hi-lo))[:,None]
                error=np.max(np.abs(data-pred),axis=1)
                if float(np.sqrt(np.mean(error*error)))<=tol*.6 and float(np.quantile(error,.95))<=tol:
                    ends=(*tuple(center+lo*axis),*tuple(center+hi*axis))
                    yield flat(verts,color)[0],(ends,C0,C1)
                    continue
        _,u,v,z=max(((float(np.dot(a-b,a-b)),a,b,c),(float(np.dot(b-c,b-c)),b,c,a),(float(np.dot(c-a,c-a)),c,a,b)),key=lambda k:k[0])
        m=(u+v)/2;stack.extend(((u,m,z),(m,v,z)))

def export_physical(name,cam,out,background=None,overlays=None,render=True,tolerance=32,optical_tolerance=6,native_field=None):
    t=time.monotonic();sc=mc.sc;out=Path(out);out.mkdir(exist_ok=True,parents=True)
    optical=[o for o in sc.objects if o.type=='MESH' and not o.hide_render and o.get('mc_optical')]
    if native_field is not None:
        # Native material transport is evaluated before texel conversion.
        # The same projected geometry / adaptive PDF shading machinery
        # represents the camera field; no diffuse rebake destroys optics.
        configure_cycles(sc)
        optical=[o for o in sc.objects if o.type=='MESH' and not o.hide_render and not o.get('mc_native_volume')]
        sky=sky_samples(sc,out) if background=='sky' else None
        field=native_field
        records=[]
    else:
        meshes=[o for o in sc.objects if o.type=='MESH' and not o.hide_render and not o.get('mc_optical')]
        prepared=len(meshes)==1 and 'Albedo' in meshes[0].data.color_attributes and 'CyclesLight' in meshes[0].data.color_attributes
        if prepared:
            ob=meshes[0];mesh=ob.data;b=mesh.color_attributes['CyclesLight']
        else:
            verts=[]; faces=[]; colors=[]; emissions=[]; owner=[]; names=[]; two_sided=[]
            for o in list(sc.objects):
                if o.type!='MESH' or o.hide_render or o.get('mc_optical'):continue
                offset=len(verts);mesh=o.data
                owner_id=len(names);names.append(o.name)
                is_two_sided=bool(o.get("mc_two_sided",False))
                verts.extend(tuple(o.matrix_world@v.co) for v in mesh.vertices)
                for f in mesh.polygons:
                    faces.append(tuple(offset+i for i in f.vertices))
                    colors.append(tuple(mesh.color_attributes["NativeAlbedo"].data[f.loop_start].color) if "NativeAlbedo" in mesh.color_attributes else tuple(mesh.materials[f.material_index].diffuse_color))
                    emissions.append(tuple(mesh.color_attributes["NativeEmission"].data[f.loop_start].color) if "NativeEmission" in mesh.color_attributes else (0.,0.,0.,1.))
                    owner.append(owner_id);two_sided.append(is_two_sided)
                bpy.data.objects.remove(o,do_unlink=True)
            mesh=bpy.data.meshes.new('Original Minecraft texels')
            mesh.from_pydata(verts,[],faces);mesh.update()
            ob=bpy.data.objects.new('Original Minecraft geometry',mesh);sc.collection.objects.link(ob)
            ob['mc_source_objects']=names
            mesh.attributes.new('source_object','INT','FACE').data.foreach_set('value',np.asarray(owner,dtype=np.int32))
            mesh.attributes.new('two_sided','BOOLEAN','FACE').data.foreach_set('value',np.asarray(two_sided,dtype=np.bool_))
            a=mesh.color_attributes.new(name='Albedo',type='FLOAT_COLOR',domain='CORNER')
            a.data.foreach_set('color',np.repeat(np.asarray(colors,dtype=np.float32),[len(f) for f in faces],axis=0).ravel())
            b=mesh.color_attributes.new(name='CyclesLight',type='FLOAT_COLOR',domain='CORNER')
            mat=bpy.data.materials.new('Vanilla albedo | physical diffuse');mat.use_nodes=True
            nodes=mat.node_tree.nodes;nodes.clear()
            attr=nodes.new('ShaderNodeVertexColor');attr.layer_name='Albedo'
            bsdf=nodes.new('ShaderNodeBsdfDiffuse');output=nodes.new('ShaderNodeOutputMaterial')
            mat.node_tree.links.new(attr.outputs['Color'],bsdf.inputs['Color'])
            if any(max(e[:3])>0 for e in emissions):
                e=mesh.color_attributes.new(name='NativeEmission',type='FLOAT_COLOR',domain='CORNER')
                e.data.foreach_set('color',np.repeat(np.asarray(emissions,dtype=np.float32),[len(f) for f in faces],axis=0).ravel())
                eattr=nodes.new('ShaderNodeVertexColor');eattr.layer_name='NativeEmission'
                emitter=nodes.new('ShaderNodeEmission')
                mat.node_tree.links.new(eattr.outputs['Color'],emitter.inputs['Color'])
                add=nodes.new('ShaderNodeAddShader')
                mat.node_tree.links.new(bsdf.outputs[0],add.inputs[0]);mat.node_tree.links.new(emitter.outputs[0],add.inputs[1])
                mat.node_tree.links.new(add.outputs[0],output.inputs['Surface'])
            else:mat.node_tree.links.new(bsdf.outputs[0],output.inputs['Surface'])
            mesh.materials.append(mat)
        configure_cycles(sc)
        sc.render.resolution_percentage=100;sc.render.film_transparent=background!='sky'
        sc.render.image_settings.file_format='PNG';sc.render.image_settings.color_mode='RGBA'
        sc.render.filepath=str(out/(name+'.png'))
        sky=sky_samples(sc,out) if background=='sky' else None
        field=None
        if render or optical:
            bpy.ops.render.render(write_still=True)
            if optical:field=read_display_image(sc.render.filepath)
        # Cycles evaluates diffuse color, direct and indirect light for every original face corner.
        bpy.ops.object.select_all(action='DESELECT');ob.select_set(True);bpy.context.view_layer.objects.active=ob
        mesh.color_attributes.active_color=b
        sc.render.bake.target='VERTEX_COLORS';sc.render.bake.use_pass_direct=True;sc.render.bake.use_pass_indirect=True;sc.render.bake.use_pass_color=True
        sc.cycles.samples=64
        if not prepared:bpy.ops.object.bake(type='DIFFUSE')
        values=np.empty(len(mesh.loops)*4,dtype=np.float32);b.data.foreach_get('color',values)
        values=values.reshape((-1,4))
        if 'NativeEmission' in mesh.color_attributes:
            emitted=np.empty(len(mesh.loops)*4,np.float32)
            mesh.color_attributes['NativeEmission'].data.foreach_get('color',emitted)
            values[:,:3]+=emitted.reshape(-1,4)[:,:3]
        print('BAKE_STATS',len(values),np.percentile(values[:,:3],[0,10,50,90,99,100]).tolist(),flush=True)
        # Use Blender's own OCIO display pipeline for the baked HDR corner values.
        # Temporary color-sample image is only a conversion buffer; no image enters PDF.
        N=len(values);width=1024;height=(N+width-1)//width
        sample=np.ones((width*height,4),dtype=np.float32);sample[:N,:3]=values[:,:3]
        lut=bpy.data.images.new('HDR sample buffer',width=width,height=height,alpha=True,float_buffer=True)
        lut.pixels.foreach_set(sample.ravel())
        sample_path=out/'_display_samples.png'
        old_mode=sc.render.image_settings.color_mode
        sc.render.image_settings.color_mode='RGBA'
        lut.save_render(str(sample_path),scene=sc)
        image=bpy.data.images.load(str(sample_path),check_existing=False)
        image.colorspace_settings.name='Non-Color'
        encoded=np.empty(width*height*4,dtype=np.float32);image.pixels.foreach_get(encoded)
        values=encoded.reshape((-1,4))[:N].copy()
        bpy.data.images.remove(image);bpy.data.images.remove(lut);sample_path.unlink()
        sc.render.image_settings.color_mode=old_mode
        print('AGX_DISPLAY_STATS',np.percentile(values[:,:3],[0,10,50,90,99,100]).tolist(),flush=True)
        records=[];view=cam.matrix_world.to_quaternion()@Vector((0,0,1))
        for f in mesh.polygons:
            d=(cam.location-f.center) if cam.data.type=="PERSP" else view
            if f.normal.dot(d)<=1e-7 and not mesh.attributes['two_sided'].data[f.index].value:continue
            vs=[tuple(mesh.vertices[i].co) for i in f.vertices]
            axis=max(range(3),key=lambda a:abs(f.normal[a]))
            if max(v[axis] for v in vs)-min(v[axis] for v in vs)>1e-6:axis=-1
            # This source scene consists of axis-aligned quads.
            points=np.array(vs,dtype=float);c=values[list(f.loop_indices),:3].astype(float)
            clipped=mc.near_clip(vs,cam)
            if len(clipped)>=3:records.append((axis,vs[0][axis],(points,c,False),clipped))

    for o in optical:
        eo=o.evaluated_get(bpy.context.evaluated_depsgraph_get());m=eo.to_mesh()
        for f in m.polygons:
            vs=[tuple(eo.matrix_world@m.vertices[i].co) for i in f.vertices]
            normal=(eo.matrix_world.to_3x3().inverted().transposed()@f.normal).normalized()
            if native_field is not None and not o.get('mc_two_sided'):
                view=(cam.location-eo.matrix_world@f.center) if cam.data.type=='PERSP' else cam.matrix_world.to_quaternion()@Vector((0,0,1))
                if normal.dot(view)<=1e-7:continue
            axis=max(range(3),key=lambda a:abs(normal[a]))
            if max(v[axis] for v in vs)-min(v[axis] for v in vs)>1e-6:axis=-1
            clipped=mc.near_clip(vs,cam)
            if len(clipped)>=3:records.append((axis,vs[0][axis],(None,None,True),clipped))
        eo.to_mesh_clear()

    W,H=sc.render.resolution_x*.75,sc.render.resolution_y*.75
    cmds=['q','0.09 w','1 j'];last=None;count=0;gradients=[];optical_count=0
    if sky:cmds.append('/Sky sh')
    elif background:
        cmds.extend((' '.join(f'{c/255:.5f}' for c in background)+' rg',f'0 0 {W} {H} re f'))
    projection=cam.calc_matrix_camera(bpy.context.evaluated_depsgraph_get(),x=sc.render.resolution_x,y=sc.render.resolution_y)@cam.matrix_world.inverted()
    # A native camera field is already the visible, composited radiance.
    # Every covering polygon samples that same field; painter ordering
    # cannot change the exact field and needlessly splits curved geometry.
    projected=records if native_field is not None else mc.ordered(records,cam)
    for _,_,(points,col,is_optical),vs in projected:
        original={} if is_optical else {tuple(p):tuple(c*255) for p,c in zip(points,col)}
        corners=[]
        for p in vs:
            q=projection@Vector((*p,1))
            color=original.get(p)
            if color is None:color=(0,0,0) if is_optical else screen_color(p,points,col)
            corners.append(((q.x/q.w+1)*W/2,(q.y/q.w+1)*H/2,*color))
        if max(p[0] for p in corners)<0 or min(p[0] for p in corners)>W or max(p[1] for p in corners)<0 or min(p[1] for p in corners)>H:continue
        # Reject zero-area projected faces; a PDF stroke must not turn a
        # degenerate face into an extraneous line.
        if abs(sum(a[0]*b[1]-a[1]*b[0] for a,b in zip(corners,corners[1:]+corners[:1])))<1e-6:continue
        # Avoid triangulating a constant-color convex source polygon.
        if is_optical:
            parts=(t for i in range(1,len(corners)-1) for t in camera_radiance_parts((corners[0],corners[i],corners[i+1]),field,W,H,optical_tolerance))
        elif max(max(p[k] for p in corners)-min(p[k] for p in corners) for k in (2,3,4))<=tolerance:
            parts=((corners,None),)
        else:
            parts=((t,None) for i in range(1,len(corners)-1) for t in generate((corners[0],corners[i],corners[i+1]),tolerance,.75**2))
        if is_optical:cmds.append('0.035 w')
        for part,gradient in parts:
            path=' '.join(f'{p[0]:.3f} {p[1]:.3f} '+('m' if i==0 else 'l') for i,p in enumerate(part))+' h'
            if is_optical:optical_count+=1
            if gradient is not None:
                ends,c0,c1=gradient
                coords=' '.join(f'{x:.4f}' for x in ends)
                c0=' '.join(f'{x/255:.5f}' for x in c0)
                c1=' '.join(f'{x/255:.5f}' for x in c1)
                gradients.append(f'<< /ShadingType 2 /ColorSpace /DeviceRGB /Coords [{coords}] /Function << /FunctionType 2 /Domain [0 1] /C0 [{c0}] /C1 [{c1}] /N 1 >> /Extend [true true] >>')
                # Cover antialiasing gaps with the same fitted mean color.
                base=' '.join(f'{sum(p[k] for p in part)/(255*len(part)):.5f}' for k in (2,3,4))
                cmds.append(f'q {base} rg {base} RG {path} B {path} W n /G{len(gradients)} sh Q')
                count+=1
                continue
            rgb=tuple(round(sum(p[k] for p in part)/len(part)) for k in (2,3,4))
            if rgb!=last:
                value=' '.join(f'{v/255:.5f}' for v in rgb)
                cmds.extend((value+' rg',value+' RG'));last=rgb
            cmds.append(path+' B')
            count+=1
        if is_optical:cmds.append('0.09 w')
    if overlays:cmds.extend(overlays(W,H))
    cmds.append('Q')
    stream=zlib.compress(('\n'.join(cmds)+'\n').encode('ascii'),9)
    objects=[b'<< /Type /Catalog /Pages 2 0 R >>',b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
    f'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {W} {H}] /Resources << >> /Contents 4 0 R >>'.encode(),
    f'<< /Length {len(stream)} /Filter /FlateDecode >>\nstream\n'.encode()+stream+b'\nendstream',
    b'<< /Title (Minecraft unified physical lighting) /Creator (Blender Cycles) >>']
    shading_refs=[]
    if sky:
        shading_refs.append('/Sky 6 0 R')
        objects.append(f'<< /ShadingType 2 /ColorSpace /DeviceRGB /Coords [0 0 0 {H}] /Function 7 0 R /Extend [true true] >>'.encode())
        objects.append(f'<< /FunctionType 0 /Domain [0 1] /Range [0 1 0 1 0 1] /Size [{len(sky)//3}] /BitsPerSample 8 /Length {len(sky)} >>\nstream\n'.encode()+sky+b'\nendstream')
    for i,g in enumerate(gradients,1):
        shading_refs.append(f'/G{i} {len(objects)+1} 0 R');objects.append(g.encode('ascii'))
    if shading_refs:
        resources=' /Shading << '+' '.join(shading_refs)+' >> '
        objects[2]=objects[2].replace(b'/Resources << >>',b'/Resources <<'+resources.encode()+b'>>')
    mc.write_pdf_objects(out/(name+'.pdf'),objects,5)
    print('OPTICAL_PATCHES',optical_count,'AXIAL_GRADIENTS',len(gradients),flush=True)
    bpy.context.preferences.filepaths.save_version=0
    bpy.ops.wm.save_as_mainfile(filepath=str(out/(name+'.blend')))
    print('UNIFIED_VECTOR',name,'paths',count,'bytes',(out/(name+'.pdf')).stat().st_size,'seconds',time.monotonic()-t,flush=True)
    return count

from functools import lru_cache

@lru_cache(None)
def lighting_recipe(source=None):
    """Offline translated parameters; calibrated World and Sun remain authoritative."""
    if source is None:
        return json.loads((LIGHTING/'selection.json').read_text(encoding='utf8'))['recipe']
    packs=json.loads((LIGHTING/'source_recipes.json').read_text(encoding='utf8'))['packs']
    return next(p['recipe'] for p in packs if p['recipe']['pack_name']==source)

def light_groups(sc):
    layer=bpy.context.view_layer
    def assign(obj,name):
        if layer.lightgroups.get(name) is None:layer.lightgroups.add(name=name)
        obj.lightgroup=name
    assign(sc.world,'Sky')
    deps=bpy.context.evaluated_depsgraph_get()
    for ob in sc.objects:
        if ob.hide_render:continue
        if ob.type=='LIGHT':assign(ob,'Moon' if ob.get('mc_moon') else 'Sun' if ob.data.type=='SUN' else 'Local')
        elif ob.type=='MESH':
            mesh=ob.evaluated_get(deps).data if ob.get('mc_instance_count') else ob.data
            if any(m and m.get('mc_emission_strength',0) for m in mesh.materials):
                assign(ob,'Emission')
            elif ob.lightgroup=='Emission':ob.lightgroup=''

    return tuple(g.name for g in layer.lightgroups)

def surface_optics(objects,recipe,*,edge_radius=0,bump_distance=0,translucent=0,translucent_textures=(),prepared=()):
    """Use the original material graph, original texture and MCprep classification."""
    from .mc_native_assets import material_matches,image_pixels,albedo_node
    mats={m for ob in objects if ob.type=='MESH' for m in ob.data.materials if m and 'mc_texture_id' in m and m not in prepared}
    for mat in mats:
        ident=mat['mc_texture_id'];n=mat.node_tree.nodes;l=mat.node_tree.links
        bsdf=next(x for x in n if x.type=='BSDF_PRINCIPLED')
        tex=albedo_node(mat)
        cutout=bool(np.any(image_pixels(tex.image)[:,:,3]<1.))
        reflective=material_matches(ident,'reflective') or material_matches(ident,'metallic')
        bsdf.inputs['Metallic'].default_value=float(material_matches(ident,'metallic'))
        if reflective and not cutout:bsdf.inputs['Specular IOR Level'].default_value=.5
        if mat.get('mc_emission_strength',0):
            mat['mc_emission_strength']=recipe['emissive_strength']
            bsdf.inputs['Emission Strength'].default_value=recipe['emissive_strength']
        if material_matches(ident,'glass'):
            # Keep the opaque native border; transparent texels are coverage,
            # not a blanket instruction to turn the entire texture into glass.
            transmission=n.get('MC glass coverage') or n.new('ShaderNodeMath')
            transmission.name='MC glass coverage';transmission.operation='SUBTRACT'
            transmission.inputs[0].default_value=1.
            l.new(tex.outputs['Alpha'],transmission.inputs[1])
            l.new(transmission.outputs[0],bsdf.inputs['Transmission Weight'])
        if ident in translucent_textures:
            bsdf.inputs['Subsurface Weight'].default_value=translucent
        if cutout or mat.get('mc_emission_strength',0):continue
        normal=bsdf.inputs['Normal']
        if bump_distance:
            bump=n.get('MC generated relief') or n.new('ShaderNodeBump')
            bump.name='MC generated relief';bump.inputs['Distance'].default_value=bump_distance
            l.new(tex.outputs['Color'],bump.inputs['Height'])
            corner=n.get('MiEx corner normal')
            if corner:l.new(corner.outputs['Normal'],bump.inputs['Normal'])
            l.new(bump.outputs['Normal'],normal)
        if edge_radius and not n.get('MiEx corner normal'):
            bevel=n.get('MC edge normals') or n.new('ShaderNodeBevel')
            bevel.name='MC edge normals';bevel.inputs['Radius'].default_value=edge_radius
            if normal.is_linked and normal.links[0].from_node!=bevel:
                l.new(normal.links[0].from_socket,bevel.inputs['Normal'])
            l.new(bevel.outputs['Normal'],normal)
    if mats:print('NATIVE_OPTICAL_MATERIALS',len(mats),flush=True)
    return mats

def atmosphere_volume(name,center,size,recipe,*,cloud=None):
    """Bounded world-space participating medium, not screen-space fog."""
    bpy.ops.mesh.primitive_cube_add(size=1,location=center)
    ob=bpy.context.object;ob.name=name;ob.dimensions=size
    bpy.ops.object.transform_apply(location=False,rotation=False,scale=True)
    mat=bpy.data.materials.new(name);mat.use_nodes=True
    ob.data.materials.append(mat);n=mat.node_tree.nodes;l=mat.node_tree.links;n.clear()
    volume=n.new('ShaderNodeVolumeScatter');out=n.new('ShaderNodeOutputMaterial')
    l.new(volume.outputs[0],out.inputs['Volume'])
    if cloud is None:
        volume.inputs['Color'].default_value=(*recipe['fog_color'],1)
        volume.inputs['Density'].default_value=recipe['fog_density']
        volume.inputs['Anisotropy'].default_value=recipe['fog_anisotropy']
    else:
        volume.inputs['Color'].default_value=(*cloud['color'],1)
        volume.inputs['Anisotropy'].default_value=cloud['anisotropy']
        tex=n.new('ShaderNodeTexCoord');noise=n.new('ShaderNodeTexNoise')
        noise.inputs['Scale'].default_value=cloud['scale']
        noise.inputs['Detail'].default_value=cloud['detail']
        l.new(tex.outputs['Generated'],noise.inputs['Vector'])
        shape=n.new('ShaderNodeMapRange');shape.clamp=True
        shape.inputs['From Min'].default_value=1-cloud['coverage']
        shape.inputs['From Max'].default_value=1.
        shape.inputs['To Min'].default_value=0.
        shape.inputs['To Max'].default_value=cloud['density']
        l.new(noise.outputs['Fac'],shape.inputs['Value'])
        # Taper every axis of the bounded cloud before scattering.
        sep=n.new('ShaderNodeSeparateXYZ');l.new(tex.outputs['Generated'],sep.inputs[0])
        envelope=shape.outputs[0]
        for axis in ('X','Y','Z'):
            center=n.new('ShaderNodeMath');center.operation='SUBTRACT';center.inputs[1].default_value=.5
            l.new(sep.outputs[axis],center.inputs[0])
            absolute=n.new('ShaderNodeMath');absolute.operation='ABSOLUTE';l.new(center.outputs[0],absolute.inputs[0])
            fade=n.new('ShaderNodeMapRange');fade.interpolation_type='SMOOTHSTEP';fade.clamp=True
            fade.inputs['From Min'].default_value=.25;fade.inputs['From Max'].default_value=.5
            fade.inputs['To Min'].default_value=1.;fade.inputs['To Max'].default_value=0.
            l.new(absolute.outputs[0],fade.inputs['Value'])
            mul=n.new('ShaderNodeMath');mul.operation='MULTIPLY'
            l.new(envelope,mul.inputs[0]);l.new(fade.outputs[0],mul.inputs[1]);envelope=mul.outputs[0]
        l.new(envelope,volume.inputs['Density'])
    ob['mc_native_volume']=True
    return ob

def relight_socket(tree,source,weights):
    """Adjust native linear light contributions, retaining the original alpha."""
    n=tree.nodes;l=tree.links;result=source.outputs['Image']
    for name,weight in weights.items():
        delta=weight-1
        if not delta:continue
        mix=n.new('CompositorNodeMixRGB');mix.blend_type='ADD' if delta>0 else 'SUBTRACT'
        mix.inputs[0].default_value=abs(delta)
        l.new(result,mix.inputs[1]);l.new(source.outputs['Combined_'+name],mix.inputs[2])
        result=mix.outputs[0]
    alpha=n.new('CompositorNodeSetAlpha');alpha.mode='REPLACE_ALPHA'
    l.new(result,alpha.inputs['Image']);l.new(source.outputs['Alpha'],alpha.inputs['Alpha'])
    return alpha.outputs[0]

def grade_socket(tree,image,recipe):
    """Native compositor grade; preserve raw Combined and EXR separately."""
    n=tree.nodes;l=tree.links
    grade=n.new('CompositorNodeHueSat');grade.label='Converted saturation'
    grade.inputs['Saturation'].default_value=recipe['saturation'];l.new(image,grade.inputs['Image'])
    contrast=n.new('CompositorNodeBrightContrast')
    contrast.inputs['Contrast'].default_value=(recipe['contrast']-1)*100
    l.new(grade.outputs[0],contrast.inputs['Image']);result=contrast.outputs[0]
    if recipe['bloom_enabled']:
        glow=n.new('CompositorNodeGlare');glow.glare_type='FOG_GLOW'
        glow.inputs['Threshold'].default_value=recipe['bloom_threshold']
        glow.inputs['Strength'].default_value=recipe['bloom_strength']
        l.new(result,glow.inputs['Image']);result=glow.outputs['Image']
    return result
