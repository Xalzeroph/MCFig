from mcfig.paths import EXTERNAL, NATIVE_ASSETS
from mcfig.paths import ROOT, GAME_ROOT
"""Native USD/MCprep assets to surface texel geometry, no screenshot tracing."""
from pathlib import Path
import re, math
import bpy,numpy as np
from mathutils import Vector
from mcfig import mc_vector_core as mc
root=ROOT

def clip(poly,axis,k,positive):
    return mc.clip_by_distances(poly,[p[axis]-k for p in poly],positive,eps=1e-8)

def image_pixels(im):
    w,h=im.size
    a=np.empty(w*h*4,np.float32);im.pixels.foreach_get(a)
    # Blender image buffers for byte images are encoded sRGB; convert albedo to linear.
    a=a.reshape(h,w,4)
    if not im.is_float and im.colorspace_settings.name=='sRGB':
        a[:,:,:3]=np.where(a[:,:,:3]<=.04045,a[:,:,:3]/12.92,((a[:,:,:3]+.055)/1.055)**2.4)
    return a

def compact_texel_grid(a):
    h,w,_=a.shape
    # The gcd of every transition boundary and the texture dimension is
    # the largest axis-aligned uniform texel stride. Exact for nearest
    # sampling; no resizing, averaging or loss of color information.
    xs=np.flatnonzero(np.any(a[:,1:]!=a[:,:-1],axis=(0,2)))+1
    ys=np.flatnonzero(np.any(a[1:]!=a[:-1],axis=(1,2)))+1
    sx=int(np.gcd.reduce(xs,initial=w));sy=int(np.gcd.reduce(ys,initial=h))
    return a[::sy,::sx].copy() if sx>1 or sy>1 else a

def albedo_node(mat):
    """Select the authored color texture, never an auxiliary optical map."""
    if not mat.node_tree:return None
    nodes=mat.node_tree.nodes
    explicit=nodes.get('MC albedo')
    if explicit:return explicit
    return next((n for n in nodes if n.type=='TEX_IMAGE' and n.image and n.image.colorspace_settings.name!='Non-Color' and not n.name.startswith(('LabPBR ','MiEx corner'))),None)

def texel_axis(n,m):
    """Merge two rational boundary sequences, without allocating their LCM grid."""
    if n==m:return np.arange(n),np.arange(n),None
    i=j=0;first=[];second=[];edges=[]
    while i<n and j<m:
        first.append(i);second.append(j)
        edges.append(max(i*m,j*n))
        a,b=(i+1)*m,(j+1)*n
        i+=a<=b;j+=b<=a
    # Coordinates use the merged cell count as period, like the uniform path.
    count=len(first)
    edge=None if n%m==0 or m%n==0 else np.asarray(edges+[n*m],float)*(count/(n*m))
    return np.asarray(first),np.asarray(second),edge

def common_texel_grid(base,overlay):
    """Smallest shared nearest-neighbor boundary partition of two UV grids."""
    h,w=base.shape[:2];oh,ow=overlay.shape[:2]
    if (h,w)==(oh,ow):return base,overlay,(None,None)
    x,ox,xe=texel_axis(w,ow);y,oy,ye=texel_axis(h,oh)
    return base[y[:,None],x],overlay[oy[:,None],ox],(xe,ye)

def texel_span(lo,hi,count,edges):
    if edges is None:return math.floor(lo+1e-6),math.ceil(hi-1e-6)
    def index(value,side):
        tile=math.floor(value/count)
        u=value-tile*count
        return tile*count+int(np.searchsorted(edges,u,side=side))
    return index(lo+1e-6,'right')-1,index(hi-1e-6,'left')

def texel_edge(i,count,edges):
    if edges is None:return i
    tile,local=divmod(i,count)
    return tile*count+edges[local]

def native_texels(objects,material_files,scale=1.0,*,native_optics=False):
    deps=bpy.context.evaluated_depsgraph_get();pixels={};overlays={};grid_edges={};alpha_flags={};run_cache={};total=0
    for o in objects:
        eo=o.evaluated_get(deps);m=eo.to_mesh();uv=m.uv_layers.active
        V=[];F=[];C=[];E=[];owners=[];transparent=False
        excluded=set(o.get("mc_hidden_faces",[]))
        for f in m.polygons:
            if f.index in excluded:continue
            if not m.materials:continue
            mat=m.materials[f.material_index]
            if mat is None:continue
            emission=float(mat.get("mc_emission_strength",0.))
            if mat.name not in pixels:
                source=albedo_node(mat)
                im=bpy.data.images.load(str(material_files[mat.name][0]),check_existing=True) if mat.name in material_files else source.image if source else None
                pixels[mat.name]=image_pixels(im) if im else None
                if im:
                    overlay_node=mat.node_tree.nodes.get('MC albedo overlay') if mat.node_tree else None
                    if overlay_node:
                        pixels[mat.name],overlays[mat.name],grid_edges[mat.name]=common_texel_grid(pixels[mat.name],image_pixels(overlay_node.image))
                    elif mat.name in material_files and len(material_files[mat.name])>1:
                        ov=bpy.data.images.load(str(material_files[mat.name][1]),check_existing=True)
                        pixels[mat.name],overlays[mat.name],grid_edges[mat.name]=common_texel_grid(pixels[mat.name],image_pixels(ov))
                    else:
                        old=pixels[mat.name].shape
                        pixels[mat.name]=compact_texel_grid(pixels[mat.name])
                        if pixels[mat.name].shape!=old:print('LOSSLESS_TEXEL_GRID',mat.name,old[:2],pixels[mat.name].shape[:2],flush=True)
                if native_optics and im and mat.node_tree and mat.node_tree.nodes.get('MC glass coverage'):
                    # Native dielectric coverage is not a hole in the geometry.
                    pixels[mat.name][:,:,3]=1.
                alpha_flags[mat.name]=bool(np.any(pixels[mat.name][:,:,3]<.5)) if im else False
            if pixels[mat.name] is None:
                # Native legacy diffuse colors and modern constant BSDF inputs
                # require no UV raster sampling: keep the original face.
                color=tuple(mat.diffuse_color)
                if mat.node_tree:
                    for n in mat.node_tree.nodes:
                        if n.type in ('BSDF_DIFFUSE','BSDF_PRINCIPLED'):
                            pin=n.inputs.get('Base Color') or n.inputs.get('Color')
                            if pin and not pin.is_linked:color=tuple(pin.default_value);break
                off=len(V);V.extend(tuple(eo.matrix_world@m.vertices[i].co) for i in f.vertices)
                F.append(tuple(range(off,off+len(f.vertices))));C.append(color);E.append(tuple(x*emission for x in color[:3])+(1.,));continue
            if not uv:
                raise ValueError(f'Textured material {mat.name} has no UV on {o.name}')
            tex=pixels[mat.name];h,w,_=tex.shape
            transparent|=alpha_flags[mat.name]
            overlay=overlays.get(mat.name)
            xe,ye=grid_edges.get(mat.name,(None,None))
            if mat.name not in run_cache:
                changed=np.any(tex!=np.roll(tex,-1,axis=1),axis=2)
                if overlay is not None:
                    changed|=np.any(overlay!=np.roll(overlay,-1,axis=1),axis=2)
                tiled=np.tile(changed,(1,2))
                ix=np.arange(2*w)[None,:]
                nxt=np.minimum.accumulate(np.where(tiled,ix,2*w)[:,::-1],axis=1)[:,::-1][:,:w]
                run_cache[mat.name]=np.where(changed.any(axis=1)[:,None],nxt-np.arange(w)[None,:]+1,0)
            runs=run_cache[mat.name]
            def albedo(rgba,x,y,tint):
                if overlay is None:return np.clip(rgba[:3]*tint,0,1)
                ov=overlay[y%overlay.shape[0],x%overlay.shape[1]]
                return np.clip(rgba[:3]*(1-ov[3])+ov[:3]*tint*ov[3],0,1)
            # UV cell coordinates, actual evaluated world-space point, actual biome color.
            cd=m.color_attributes.get('Cd')
            arr=[]
            for li in f.loop_indices:
                q=uv.data[li].uv;xyz=eo.matrix_world@m.vertices[m.loops[li].vertex_index].co
                rgb=cd.data[li].color[:3] if cd else (1.,1.,1.)
                arr.append(np.array((q.x*w,q.y*h,*xyz,*rgb),dtype=float))
            P=np.asarray(arr)
            # Snap only floating-point noise at actual integer texel boundaries.
            # The source UVs are float32; scale their representable error by the texture size.
            xy=P[:,:2];rounded=np.rint(xy)
            limit=np.finfo(np.float32).eps*8*max(w,h,float(np.abs(xy).max()))
            if xe is None:xy[:,0]=np.where(np.abs(xy[:,0]-rounded[:,0])<=limit,rounded[:,0],xy[:,0])
            if ye is None:xy[:,1]=np.where(np.abs(xy[:,1]-rounded[:,1])<=limit,rounded[:,1],xy[:,1])
            arr=list(P)
            lo,hi=P[:,:2].min(axis=0),P[:,:2].max(axis=0)
            xmin,xmax=texel_span(lo[0],hi[0],w,xe);ymin,ymax=texel_span(lo[1],hi[1],h,ye)
            # Rectangular affine UV faces are the common Minecraft case; vectorized grid.
            rect=xe is None and ye is None and len(arr)==4 and abs((xmax-xmin)*(ymax-ymin)-abs(sum(a[0]*b[1]-a[1]*b[0] for a,b in zip(arr,arr[1:]+arr[:1])))/2)<1e-4 and np.max(np.abs(P[:,0]-np.round(P[:,0])))<1e-4 and np.max(np.abs(P[:,1]-np.round(P[:,1])))<1e-4
            if rect and xmax>xmin and ymax>ymin:
                # Derive affine map including biome interpolation, preserve face winding.
                a,b,c,d=arr
                ex=b[:2]-a[:2];ey=d[:2]-a[:2]
                uvdet=ex[0]*ey[1]-ex[1]*ey[0]
                inv=np.linalg.inv(np.stack((ex,ey),axis=1))
                for y in range(ymin,ymax):
                    x=xmin
                    while x<xmax:
                        rgba=tex[y%h,x%w]
                        if rgba[3]<.5:x+=1;continue
                        run=int(runs[y%h,x%w]);end=min(x+run,xmax) if run else xmax
                        qs=np.array(((x,y),(end,y),(end,y+1),(x,y+1)),float)
                        if uvdet<0:qs=qs[::-1]
                        q=(qs-a[:2])@inv.T
                        pts=a[2:]+q[:,0:1]*(b[2:]-a[2:])+q[:,1:2]*(d[2:]-a[2:])
                        off=len(V);V.extend(pts[:,:3]);F.append(tuple(range(off,off+4)))
                        C.append(tuple(albedo(rgba,x,y,pts[:,3:].mean(axis=0)))+(1.,));E.append(tuple(x*emission for x in C[-1][:3])+(1.,))
                        x=end
            else:
                for y in range(ymin,ymax):
                    row=clip(clip(arr,1,texel_edge(y,h,ye),True),1,texel_edge(y+1,h,ye),False)
                    if len(row)<3:continue
                    for x in range(xmin,xmax):
                        rgba=tex[y%h,x%w]
                        if rgba[3]<.5:continue
                        q=clip(clip(row,0,texel_edge(x,w,xe),True),0,texel_edge(x+1,w,xe),False)
                        if len(q)<3:continue
                        pts=np.array(q)
                        if np.linalg.norm(np.cross(pts[1,2:5]-pts[0,2:5],pts[2,2:5]-pts[0,2:5]))<1e-10:continue
                        off=len(V);V.extend(pts[:,2:5]);F.append(tuple(range(off,off+len(q))))
                        C.append(tuple(albedo(rgba,x,y,pts[:,5:].mean(axis=0)))+(1.,));E.append(tuple(x*emission for x in C[-1][:3])+(1.,))
        eo.to_mesh_clear()
        if not F:continue
        mesh=bpy.data.meshes.new(o.name+' | UV cells');mesh.from_pydata(V,[],F);mesh.update()
        ob=bpy.data.objects.new(o.name+' | UV cells',mesh);mc.sc.collection.objects.link(ob)
        # Preserve exact linear albedo rather than repeated sRGB conversion.
        attr=mesh.color_attributes.new(name='NativeAlbedo',type='FLOAT_COLOR',domain='CORNER')
        attr.data.foreach_set('color',np.repeat(np.asarray(C,dtype=np.float32),[len(f) for f in F],axis=0).ravel())
        if any(max(e[:3])>0 for e in E):
            em=mesh.color_attributes.new(name='NativeEmission',type='FLOAT_COLOR',domain='CORNER')
            em.data.foreach_set('color',np.repeat(np.asarray(E,dtype=np.float32),[len(f) for f in F],axis=0).ravel())
        ob['mc_two_sided']=transparent
        total+=len(F);print('UV_SURFACE',o.name,len(F),flush=True)
    for o in objects:bpy.data.objects.remove(o,do_unlink=True)
    print('NATIVE_VECTOR_SURFACES',total,flush=True)
    return total

def import_world(path,*,corner_strength=1):
    before=set(mc.sc.objects)
    bpy.ops.wm.usd_import(filepath=str(path))
    objects=[o for o in mc.sc.objects if o not in before and o.type=='MESH']
    # MiEx export coordinate units are sixteen per block.
    from mathutils import Matrix
    for o in objects:o.matrix_world=Matrix.Scale(1/16,4)@o.matrix_world
    material_file=next(Path(path).parent.glob('*_materials.usd'))
    s=material_file.read_text(encoding='utf8')
    mapping={}
    for m in re.finditer(r'def Material "([^"]+)"(.*?)(?=def Material "|\Z)',s,re.S):
        files=re.findall(r'asset inputs:file = @([^@]+)@',m[2])
        if files:mapping[m[1]]=tuple(Path(f) for f in files)
    configured=set()
    for o in objects:
        if o.data.uv_layers.get('st'):
            o.data.uv_layers.active=o.data.uv_layers['st']
            o.data.uv_layers['st'].active_render=True
        for mat in o.data.materials:
            if mat in configured:continue
            configured.add(mat)
            files=mapping[mat.name];mat.use_nodes=True
            def texture_id(file):
                parts=file.parts
                if 'textures' not in parts:return None
                k=parts.index('textures')
                return parts[k-1]+':'+Path(*parts[k+1:]).with_suffix('').as_posix()
            ident=texture_id(files[0])
            if ident:mat['mc_texture_id']=ident
            if len(files)>1:
                overlay_id=texture_id(files[1])
                if overlay_id:mat['mc_overlay_texture_id']=overlay_id

            n=mat.node_tree.nodes;n.clear();l=mat.node_tree.links
            t=n.new('ShaderNodeTexImage');t.name='MC albedo';t.image=bpy.data.images.load(str(files[0]),check_existing=True);t.interpolation='Closest'
            uv=n.new('ShaderNodeUVMap');uv.uv_map=o.data.uv_layers.active.name;l.new(uv.outputs[0],t.inputs[0])
            color=t.outputs['Color']
            if 'Cd' in o.data.color_attributes:
                a=n.new('ShaderNodeVertexColor');a.layer_name='Cd'
                mult=n.new('ShaderNodeMixRGB');mult.blend_type='MULTIPLY';mult.inputs[0].default_value=1
                l.new(a.outputs['Color'],mult.inputs[2])
                if len(files)>1:
                    ov=n.new('ShaderNodeTexImage');ov.name='MC albedo overlay';ov.image=bpy.data.images.load(str(files[1]),check_existing=True);ov.interpolation='Closest';l.new(uv.outputs[0],ov.inputs[0])
                    l.new(ov.outputs['Color'],mult.inputs[1]);mix=n.new('ShaderNodeMixRGB');l.new(ov.outputs['Alpha'],mix.inputs[0]);l.new(color,mix.inputs[1]);l.new(mult.outputs[0],mix.inputs[2]);color=mix.outputs[0]
                else:l.new(color,mult.inputs[1]);color=mult.outputs[0]
            bsdf=n.new('ShaderNodeBsdfPrincipled');l.new(color,bsdf.inputs['Base Color']);bsdf.inputs['Specular IOR Level'].default_value=0
            l.new(t.outputs['Alpha'],bsdf.inputs['Alpha'])
            if ident and material_matches(ident,'emit'):
                mat['mc_emission_strength']=1.
                bsdf.inputs['Emission Strength'].default_value=1.
                l.new(color,bsdf.inputs['Emission Color'])
            output=n.new('ShaderNodeOutputMaterial');l.new(bsdf.outputs[0],output.inputs['Surface'])
    # MiEx has already computed adjacency, corner selection and partial-face
    # subdivisions. Consume its own corner atlas and second UV set directly.
    corners={m for o in objects if o.data.uv_layers.get('uvCornerST') for m in o.data.materials if m}
    if corners:
        from .mc_texture_data import texture_file
        atlas=bpy.data.images.load(str(texture_file('miex:corner_atlas')),check_existing=True)
        atlas.colorspace_settings.name='Non-Color';atlas.pack()
        for mat in corners:
            n=mat.node_tree.nodes;l=mat.node_tree.links
            bsdf=next(x for x in n if x.type=='BSDF_PRINCIPLED')
            uv=n.get('MiEx corner coordinates') or n.new('ShaderNodeUVMap');uv.name='MiEx corner coordinates';uv.uv_map='uvCornerST'
            t=n.get('MiEx corner atlas') or n.new('ShaderNodeTexImage');t.name='MiEx corner atlas';t.image=atlas;t.interpolation='Linear';t.extension='EXTEND'
            nm=n.get('MiEx corner normal') or n.new('ShaderNodeNormalMap');nm.name='MiEx corner normal';nm.uv_map='uvCornerST'
            nm.inputs['Strength'].default_value=corner_strength
            l.new(uv.outputs[0],t.inputs[0]);l.new(t.outputs['Color'],nm.inputs['Color']);l.new(nm.outputs['Normal'],bsdf.inputs['Normal'])
        print('MIEX_CORNER_ATLAS',len(corners),'materials',tuple(atlas.size),flush=True)
    return objects,mapping

def append_rig(name,position=(0,0,0),scale=1.0):
    import json
    from mathutils import Matrix
    resources=EXTERNAL/'MCprep'/'MCprep_addon'/'MCprep_resources'/'rigs'
    catalog=json.loads((NATIVE_ASSETS/'mcprep_rig_catalog.json').read_text())
    entry=next(x for x in catalog if x['key']==name or x['name'].casefold()==name.casefold())
    path,collection=entry['key'].split(':/:',1)
    with bpy.data.libraries.load(str(resources/path),link=False) as (src,dst):
        dst.collections=[collection]
    c=dst.collections[0];mc.sc.collection.children.link(c)
    objects=set(c.all_objects)
    transform=Matrix.Translation(Vector(position))@Matrix.Scale(scale,4)
    for o in objects:
        if o.parent not in objects:o.matrix_world=transform@o.matrix_world
    meshes=[o for o in objects if o.type=='MESH' and not o.hide_render]
    for mat in {m for o in meshes for m in o.data.materials if m}:
        node=albedo_node(mat)
        if node:
            print('RIG_ALBEDO',mat.name,node.image.name,tuple(node.image.size),node.interpolation,flush=True)
            node.name='MC albedo';node.interpolation='Closest'
    bpy.context.view_layer.update()
    return meshes

def arm_chain(rig):
    upper=rig.pose.bones['Arm:Right:Upper']
    lower=rig.pose.bones['Arm:Right:Lower']
    limit=next(c for c in lower.constraints if c.type=='LIMIT_ROTATION' and c.use_limit_x)
    a,b=upper.bone.length,lower.bone.length
    bend=max(abs(limit.min_x),abs(limit.max_x))
    rmin=math.sqrt(max(0,a*a+b*b+2*a*b*math.cos(bend)))
    return upper,lower,a,b,rmin,limit

def arm_plane(upper,direction,state=None,key=None):
    # Rest downward axis is a natural elbow pole; use another rest axis
    # only at the collinear singularity.
    rot=upper.bone.matrix_local.to_quaternion()
    candidates=[rot@Vector(v) for v in ((0,1,0),(0,0,1),(1,0,0))]
    if state is not None and key in state:
        previous,pole=state[key]
        pole=previous.rotation_difference(direction)@pole
        pole-=direction*pole.dot(direction)
    else:pole=candidates[0]-direction*candidates[0].dot(direction)
    if pole.length_squared<1e-12:
        pole=max((v-direction*v.dot(direction) for v in candidates[1:]),key=lambda v:v.length_squared)
    pole.normalize()
    if state is not None:state[key]=(direction.copy(),pole.copy())
    return pole

def aim_arm(rig,target,state=None):
    """Closed-form two-link MCprep reach with the original elbow rotation limit."""
    from mathutils import Matrix,Quaternion
    upper,lower,a,b,rmin,limit=arm_chain(rig)
    shoulder=upper.head.copy()
    delta=rig.matrix_world.inverted()@Vector(target)-shoulder
    direction=delta.normalized() if delta.length_squared else (upper.bone.tail_local-upper.bone.head_local).normalized()
    r=min(a+b,max(rmin,delta.length))
    theta=-math.acos(max(-1.,min(1.,(r*r-a*a-b*b)/(2*a*b))))
    theta=max(limit.min_x,min(limit.max_x,theta))
    # Use the lower bone rest transform relative to the upper.  Its local
    # X rotation is the only articulated elbow degree of freedom.
    relative=(upper.bone.matrix_local.inverted()@lower.bone.matrix_local).to_quaternion()
    rest_elbow=upper.bone.matrix_local.inverted()@lower.bone.head_local
    local_end=rest_elbow+relative@(Quaternion((1,0,0),theta)@Vector((0,b,0)))
    axis=local_end.normalized()
    elbow=rest_elbow-axis*rest_elbow.dot(axis)
    if elbow.length_squared<1e-12:
        # Use the limiting bend-plane orientation at a straight elbow.
        elbow=relative@Vector((0,0,1))
        elbow-=axis*elbow.dot(axis)
    e=elbow.normalized();pole=arm_plane(upper,direction,state,'elbow')
    src=Matrix((axis,e,axis.cross(e))).transposed()
    dst=Matrix((direction,pole,direction.cross(pole))).transposed()
    q=(dst@src.transposed()).to_quaternion()
    upper.rotation_mode='QUATERNION'
    upper.matrix=Matrix.Translation(shoulder)@q.to_matrix().to_4x4()
    lower.rotation_mode='QUATERNION'
    lower.rotation_quaternion=Quaternion((1,0,0),theta)
    bpy.context.view_layer.update()
    return lower

def tool_pose(rig,item,target,state=None):
    """Exact reachable tip placement, with an intact bone-parented grip."""
    from mathutils import Matrix
    upper,lower,a,b,rmin,_=arm_chain(rig)
    grip=Vector(item['mc_grip_local']);tip=Vector(item['mc_tip_local'])
    length=(tip-grip).length
    shoulder=rig.matrix_world@upper.head
    scale=rig.matrix_world.to_scale().x
    lo,hi=rmin*scale,(a+b)*scale
    delta=Vector(target)-shoulder
    axis=delta.normalized() if delta.length_squared else rig.matrix_world.to_quaternion()@(upper.bone.tail_local-upper.bone.head_local).normalized()
    d=min(hi+length,max(0.,length-hi,lo-length,delta.length))
    effective=shoulder+axis*d
    r=max(lo,abs(d-length))
    r=min(hi,r,d+length)
    if d:
        x=(d*d+r*r-length*length)/(2*d)
        pole=rig.matrix_world.to_quaternion()@arm_plane(upper,rig.matrix_world.to_quaternion().inverted()@axis,state,'wrist')
        wrist=shoulder+axis*x+pole*math.sqrt(max(0.,r*r-x*x))
    else:wrist=shoulder+axis*r
    hand=aim_arm(rig,wrist,state)
    origin=rig.matrix_world@hand.tail
    rotation=(rig.matrix_world@hand.matrix).to_quaternion()
    direction=effective-origin
    if direction.length_squared:
        rotation=(rotation@(tip-grip)).rotation_difference(direction)@rotation
    item.matrix_world=Matrix.Translation(origin)@rotation.to_matrix().to_4x4()@Matrix.Translation(-grip)
    bpy.context.view_layer.update()
    return {'target':list(target),'actual_tip':list(item.matrix_world@tip),'error':(item.matrix_world@tip-Vector(target)).length,'grip_error':(item.matrix_world@grip-origin).length,'reachable':abs(d-delta.length)<1e-6}

def motion_targets(targets):
    """Linearly interpolate authored Cartesian targets on the animation frame grid."""
    points=sorted((int(f),Vector(t)) for f,t in targets.items())
    for (a,p),(b,q) in zip(points,points[1:]):
        for frame in range(a,b):
            yield frame,p.lerp(q,(frame-a)/(b-a))
    yield points[-1]

def player_action(objects,name,targets):
    """Bake Cartesian reach on every frame using the same native contact solver."""
    rig=next(o.parent for o in objects if o.parent and o.parent.type=='ARMATURE')
    tool=next((o for o in objects if 'mc_tip_local' in o),None)
    sc=bpy.context.scene;previous=sc.frame_current
    bones=arm_chain(rig)[:2]
    rig.animation_data_clear()
    if tool:tool.animation_data_clear();tool.rotation_mode='QUATERNION'
    records=[];state={};rotations={}
    for frame,target in motion_targets(targets):
        sc.frame_set(frame)
        if tool:records.append({'frame':frame,**tool_pose(rig,tool,target,state)})
        else:
            hand=aim_arm(rig,target,state)
            actual=rig.matrix_world@hand.tail
            records.append({'frame':frame,'target':list(target),'actual_hand':list(actual),'error':(actual-target).length})
        for obj in (*bones,*((tool,) if tool else ())):
            q=obj.rotation_quaternion.copy()
            if obj.name in rotations:q.make_compatible(rotations[obj.name])
            obj.rotation_quaternion=q;rotations[obj.name]=q.copy()
            for prop in ('location','rotation_quaternion','scale'):
                obj.keyframe_insert(data_path=prop,frame=frame,group=obj.name)
    action=rig.animation_data.action;action.name=name;action.asset_mark()
    actions=[action]
    if tool:
        ta=tool.animation_data.action;ta.name=name+' | held tool';ta.asset_mark();actions.append(ta)
    for act in actions:
        for curve in act.fcurves:
            for point in curve.keyframe_points:point.interpolation='LINEAR'
    sc.frame_set(previous)
    print('NATIVE_CONTACT',records,flush=True)
    return action

def append_player(position,look_at=None,reach=None,*,held=None,grip_uv=None,tip_uv=None):
    """Normalize MCprep's editable player rig to the vanilla 32-pixel model."""
    from mathutils import Matrix
    objects=append_rig('Simple Player',position,1.)
    rig=next(o.parent for o in objects if o.parent and o.parent.type=='ARMATURE')
    inner=next(o for o in objects if o.name.startswith('SimplePlayer.Body.Layer1'))
    dg=bpy.context.evaluated_depsgraph_get();eo=inner.evaluated_get(dg);m=eo.to_mesh()
    z=[(eo.matrix_world@v.co).z for v in m.vertices];eo.to_mesh_clear()
    # Vanilla player rendering scales the 32-pixel model by 0.9375.
    height=32/16*.9375
    factor=height/(max(z)-min(z))
    anchor=Vector((position[0],position[1],min(z)))
    angle=0.
    if look_at is not None:
        delta=Vector(look_at)-Vector(position)
        angle=math.atan2(delta.x,-delta.y)
    rig.matrix_world=Matrix.Translation(Vector(position))@Matrix.Rotation(angle,4,'Z')@Matrix.Scale(factor,4)@Matrix.Translation(-anchor)@rig.matrix_world
    bpy.context.view_layer.update()
    if reach is not None:aim_arm(rig,reach)
    if held:
        item=append_asset(resolved_asset('item',held,display='thirdperson_righthand'),update=False)
        hand=rig.pose.bones.get('Arm:Right:Lower') or rig.pose.bones['Arm:Right:Upper']
        hand_world=rig.matrix_world@hand.matrix
        origin=rig.matrix_world@hand.tail
        rotation=hand_world.to_quaternion()
        def uv_anchor(uv):
            # Same UV identity on both sides of an extruded sprite: average
            # the nearest model vertices, including its actual thickness.
            distances=[(item.data.uv_layers.active.data[l.index].uv-Vector(uv)).length_squared for l in item.data.loops]
            best=min(distances)
            vertices={l.vertex_index for l,d in zip(item.data.loops,distances) if abs(d-best)<1e-9}
            return sum((item.data.vertices[i].co for i in vertices),Vector((0,0,0)))/len(vertices)
        local_grip=uv_anchor(grip_uv) if grip_uv is not None else Vector((.5,-.5,.5))
        grip=Matrix.Translation(origin)@rotation.to_matrix().to_4x4()@Matrix.Translation(-local_grip)
        item.parent=rig;item.parent_type='BONE';item.parent_bone=hand.name
        item.matrix_world=grip
        item['mc_grip_local']=list(local_grip)
        if tip_uv is not None:item['mc_tip_local']=list(uv_anchor(tip_uv))
        objects.append(item)
        bpy.context.view_layer.update()
        if reach is not None and tip_uv is not None:tool_pose(rig,item,reach)
    print('PLAYER_NATIVE_SCALE',height,factor,flush=True)
    return objects


def resolved_asset(kind,id,properties=None,display="gui",version=None):
    from mcfig.resolve_mc_assets import active_version,get_cached,resolve_batch
    active=active_version();version=version or active
    if version!=active:raise ValueError(f'Active MiEx resource pack is {active}, requested {version}')
    req={'kind':kind,'id':id if ':' in id else 'minecraft:'+id}
    if properties:req['properties']=properties
    if kind=='item':req['display']=display
    result=get_cached(req,version)
    if result is None:
        resolve_batch([req],version);result=get_cached(req,version)
    if result is None or result[0]!='success':raise ValueError(f'{req}: {result[0] if result else "unresolved"}')
    return result[1]

def prefetch_assets(requests,version=None):
    from mcfig.resolve_mc_assets import active_version,get_cached,resolve_batch
    version=version or active_version()
    missing=[q for q in requests if get_cached(q,version) is None]
    resolve_batch(missing,version)

def texture_image(identifier,tick=0,version=None):
    from mcfig.mc_texture_data import texture_file,animation_spec,frame_at
    path=texture_file(identifier,version)
    base=bpy.data.images.load(str(path),check_existing=True)
    w,h=base.size;spec=animation_spec(path,w,h)
    if spec is None:return base
    fw,fh,_,_=spec;first,second,mix=frame_at(spec,tick)
    key=f'{identifier}@{version or "active"}:{first}:{second if mix else first}:{mix:.8g}'
    import hashlib
    name='MC frame '+hashlib.sha256(key.encode()).hexdigest()[:40]
    existing=bpy.data.images.get(name)
    if existing:return existing
    # Original image row order in Blender is bottom-to-top; game frame
    # indices are top-to-bottom, left-to-right.
    raw=image_pixels(base)
    def crop(i):
        x=(i%(w//fw))*fw;y=h-(i//(w//fw)+1)*fh
        return raw[y:y+fh,x:x+fw].copy()
    pix=crop(first)
    if mix:
        other=crop(second)
        # Minecraft interpolates encoded RGB, retaining current-frame alpha.
        def enc(x):return np.where(x<=.0031308,x*12.92,1.055*np.maximum(x,0)**(1/2.4)-.055)
        def dec(x):return np.where(x<=.04045,x/12.92,((x+.055)/1.055)**2.4)
        pix[:,:,:3]=dec((1-mix)*enc(pix[:,:,:3])+mix*enc(other[:,:,:3]))
    im=bpy.data.images.new(name,width=fw,height=fh,alpha=True,float_buffer=True)
    im.pixels.foreach_set(pix.astype(np.float32).ravel());im.pack()
    im['mc_texture_id']=identifier;im['mc_frame']=first;im['mc_tick']=tick
    return im

def face_tint(asset,face,climate=None):
    index=face.get('tintIndex',-1)
    if index<0:return (1.,1.,1.,1.)
    tint=asset.get('tint',{})
    layers=tint.get('layers',[])
    value=(layers[index] if isinstance(layers,list) and index<len(layers) else None) or tint.get('defaultValue',{})
    if 'color' in value:return (*value['color'][:3],1.)
    if 'colorMap' in value and climate is not None:
        temp,rain=climate
        temp=np.clip(temp,0,1);rain=np.clip(rain,0,1)*temp
        ns,ident=value['colorMap'].split(':',1)
        from mcfig.mc_texture_data import texture_file
        try:path=texture_file(ns+':colormap/'+ident)
        except FileNotFoundError:return (1.,1.,1.,1.)
        im=bpy.data.images.load(str(path),check_existing=True);a=image_pixels(im);h,w,_=a.shape
        return (*a[h-1-int((1-rain)*(h-1)),int((1-temp)*(w-1)),:3],1.)
    return (1.,1.,1.,1.)

from functools import lru_cache
@lru_cache(None)
def material_categories():
    import json
    path=EXTERNAL/'MCprep'/'MCprep_addon'/'MCprep_resources'/'mcprep_data.json'
    return json.loads(path.read_text(encoding='utf8'))['blocks']

@lru_cache(None)
def material_matches(identifier,category):
    from fnmatch import fnmatchcase
    path=identifier.split(':',1)[-1]
    name=path.rsplit('/',1)[-1]
    return any(fnmatchcase(path,p) or fnmatchcase(name,p) for p in material_categories()[category])

@lru_cache(None)
def labpbr_metals():
    import json
    return {int(k):v for k,v in json.loads(Path(__file__).with_name('labpbr_metals.json').read_text(encoding='utf8'))['metals'].items()}

def conductor_reflectance(n,k,cosine):
    # Unpolarized complex Fresnel at a real incident direction.
    eta=np.asarray(n)+1j*np.asarray(k)
    c=float(cosine);q=np.sqrt(eta*eta-(1-c*c))
    rs=(c-q)/(c+q);rp=(eta*eta*c-q)/(eta*eta*c+q)
    return (np.abs(rs)**2+np.abs(rp)**2)*.5

def labpbr_conductor_channels(codes):
    """Lookup the standard conductor table and two angular reflectances."""
    metals=labpbr_metals()
    f0=np.zeros((*codes.shape,4),np.float32);f82=f0.copy()
    for code in np.unique(codes):
        if int(code) not in metals:continue
        m=metals[int(code)];mask=codes==code
        f0[mask,:3]=conductor_reflectance(m['n'],m['k'],1.)
        f82[mask,:3]=conductor_reflectance(m['n'],m['k'],math.cos(math.radians(82)))
        f0[mask,3]=1;f82[mask,3]=1
    return f0,f82

def apply_labpbr(materials,archive_path,emission_scale,wetness=0):
    """Decode LabPBR 1.3 data into the existing Principled material graph."""
    import zipfile,hashlib
    path=Path(archive_path)
    digest=hashlib.sha256(path.read_bytes()).hexdigest()
    records={}
    with zipfile.ZipFile(path) as pack:
        members={n[n.index('assets/'):]:n for n in pack.namelist() if 'assets/' in n and not n.endswith('/')}
        metadata=pack.read(members['assets/minecraft/optifine/texture.properties']).decode()
        if 'format=lab-pbr/1.3' not in metadata.splitlines():
            raise ValueError('Expected LabPBR 1.3 source: '+str(path))
        def source(identifier,suffix):
            ns,name=identifier.split(':',1)
            member=f'assets/{ns}/textures/{name}{suffix}.png'
            if member not in members:return None
            dest=NATIVE_ASSETS/'pbr_maps'/digest/member
            if not dest.exists():
                dest.parent.mkdir(parents=True,exist_ok=True)
                dest.write_bytes(pack.read(members[member]))
            im=bpy.data.images.load(str(dest),check_existing=True)
            im.colorspace_settings.name='Non-Color';im.alpha_mode='CHANNEL_PACKED'
            return im
        def data_image(name,rgba):
            h,w,_=rgba.shape
            im=bpy.data.images.get(name)
            if im is None:
                im=bpy.data.images.new(name,width=w,height=h,alpha=True,float_buffer=True,is_data=True)
                im.alpha_mode='CHANNEL_PACKED'
                im.pixels.foreach_set(np.ascontiguousarray(rgba,dtype=np.float32).ravel())
                im.pack()
            return im
        for mat in sorted(materials,key=lambda m:m.name):
            ident=mat['mc_texture_id'];n=mat.node_tree.nodes;l=mat.node_tree.links
            bsdf=next(x for x in n if x.type=='BSDF_PRINCIPLED')
            normal,sp=source(ident,'_n'),source(ident,'_s')
            tex=albedo_node(mat)
            base_size=tuple(tex.image.size)
            overlay_id=mat.get('mc_overlay_texture_id')
            overlay=n.get('MC albedo overlay')
            mask=None
            if overlay_id and overlay and tuple(overlay.image.size)==base_size:
                coverage=image_pixels(overlay.image)[:,:,3]
                if np.all((coverage==0)|(coverage==1)):mask=coverage.astype(bool)
            def layer_data(base,suffix):
                if mask is None or base is None:return base,None
                upper=source(overlay_id,suffix)
                if upper is None or tuple(upper.size)!=base_size or tuple(base.size)!=base_size:return base,None
                raw=np.where(mask[:,:,None],image_pixels(upper),image_pixels(base))
                merged=data_image('LabPBR '+digest[:16]+' '+ident+' '+overlay_id+' '+suffix,raw)
                return merged,int(mask.sum())
            normal,normal_overlay=layer_data(normal,'_n')
            sp,specular_overlay=layer_data(sp,'_s')
            if normal is None and sp is None:continue
            def node(kind,name):
                ob=n.get(name) or n.new(kind);ob.name=name;ob.label=name
                return ob
            def image_node(name,im):
                t=node('ShaderNodeTexImage',name);t.image=im;t.interpolation='Closest'
                if tex.inputs['Vector'].is_linked:l.new(tex.inputs['Vector'].links[0].from_socket,t.inputs['Vector'])
                return t
            def separate(name,socket):
                t=node('ShaderNodeSeparateColor',name);l.new(socket,t.inputs[0]);return t
            def math_node(name,op,socket,value,reverse=False):
                t=node('ShaderNodeMath',name);t.operation=op
                l.new(socket,t.inputs[int(reverse)]);t.inputs[int(not reverse)].default_value=value
                return t.outputs[0]
            info={'normal':False,'specular':False}
            key='LabPBR '+digest[:16]+' '+ident+(' '+overlay_id if normal_overlay is not None or specular_overlay is not None else '')+' '
            if normal_overlay is not None:info['overlay_normal_texels']=normal_overlay
            if specular_overlay is not None:info['overlay_specular_texels']=specular_overlay
            if normal is not None and tuple(normal.size)==base_size:
                raw=image_pixels(normal)
                x=2*raw[:,:,0]-1;y=1-2*raw[:,:,1]
                z=np.sqrt(np.maximum(0,1-x*x-y*y))
                v=np.stack((x,y,z),axis=-1)
                v/=np.maximum(np.linalg.norm(v,axis=-1,keepdims=True),np.finfo(np.float32).tiny)
                rgba=np.concatenate((v*.5+.5,np.ones_like(raw[:,:,:1])),axis=-1)
                t=image_node('LabPBR tangent normal',data_image(key+'normal',rgba))
                source_node=image_node('LabPBR AO and height source',normal);normal.pack()
                nm=node('ShaderNodeNormalMap','LabPBR normal decode');nm.space='TANGENT'
                if tex.inputs['Vector'].is_linked:
                    uvnode=tex.inputs['Vector'].links[0].from_node
                    if uvnode.type=='UVMAP':nm.uv_map=uvnode.uv_map
                l.new(t.outputs['Color'],nm.inputs['Color'])
                detail=nm.outputs['Normal']
                corner=n.get('MiEx corner normal')
                if corner:
                    # Shortest rotation mapping geometric normal g to corner c:
                    # R(v)=v+k?v+k?(k?v)/(1+g?c), k=g?c.
                    geom=node('ShaderNodeNewGeometry','MC geometric shading normal').outputs['Normal']
                    def vec(name,op,a,b=None):
                        v=node('ShaderNodeVectorMath',name);v.operation=op
                        l.new(a,v.inputs[0])
                        if b is not None:l.new(b,v.inputs['Scale'] if op=='SCALE' else v.inputs[1])
                        return v.outputs['Value'] if op=='DOT_PRODUCT' else v.outputs['Vector']
                    c=corner.outputs['Normal']
                    k=vec('MC corner rotation axis','CROSS_PRODUCT',geom,c)
                    q=vec('MC corner detail cross','CROSS_PRODUCT',k,detail)
                    qq=vec('MC corner detail second cross','CROSS_PRODUCT',k,q)
                    cos=vec('MC corner angle cosine','DOT_PRODUCT',geom,c)
                    den=math_node('MC corner rotation denominator','ADD',cos,1.)
                    inv=math_node('MC corner rotation reciprocal','DIVIDE',den,1.,True)
                    correction=vec('MC corner detail correction','SCALE',qq,inv)
                    detail=vec('MC combined corner detail normal','NORMALIZE',vec('MC corner detail sum','ADD',vec('MC corner first sum','ADD',detail,q),correction))
                bevel=n.get('MC edge normals')
                l.new(detail,bevel.inputs['Normal'] if bevel else bsdf.inputs['Normal'])
                relief=n.get('MC generated relief')
                if relief:n.remove(relief)
                info['normal']=True
                info['ao_range']=[float(raw[:,:,2].min()),float(raw[:,:,2].max())]
                info['height_range']=[float(raw[:,:,3].min()),float(raw[:,:,3].max())]
            if sp is not None and tuple(sp.size)==base_size:
                raw=image_pixels(sp)
                bits=np.rint(raw*255).astype(np.int32)
                metal=bits[:,:,1]>=230
                f0_hcm,f82_hcm=labpbr_conductor_channels(bits[:,:,1])
                f0=np.where(metal,.04,raw[:,:,1])
                emission=np.where(bits[:,:,3]==255,0,bits[:,:,3]/254)
                sss=np.maximum(bits[:,:,2]-65,0)/190
                data=np.stack((1-raw[:,:,0],metal,f0,emission),axis=-1)
                packed=image_node('LabPBR roughness metal F0 emission',data_image(key+'specular',data))
                rgb=separate('LabPBR surface channels',packed.outputs['Color'])
                l.new(rgb.outputs['Red'],bsdf.inputs['Roughness'])
                l.new(rgb.outputs['Green'],bsdf.inputs['Metallic'])
                root_f=math_node('LabPBR sqrt F0','POWER',rgb.outputs['Blue'],.5)
                plus=math_node('LabPBR IOR numerator','ADD',root_f,1.)
                minus=math_node('LabPBR IOR denominator','SUBTRACT',root_f,1.,True)
                div=node('ShaderNodeMath','LabPBR dielectric IOR');div.operation='DIVIDE'
                l.new(plus,div.inputs[0]);l.new(minus,div.inputs[1]);l.new(div.outputs[0],bsdf.inputs['IOR'])
                bsdf.inputs['Specular IOR Level'].default_value=.5
                aux=np.stack((np.minimum(bits[:,:,2],64)/64*(bits[:,:,2]<=64),sss,np.zeros_like(sss),np.ones_like(sss)),axis=-1)
                aux_tex=image_node('LabPBR porosity SSS',data_image(key+'aux',aux))
                aux_rgb=separate('LabPBR auxiliary channels',aux_tex.outputs['Color'])
                l.new(aux_rgb.outputs['Green'],bsdf.inputs['Subsurface Weight'])
                # Porosity-dependent absorption and a native water-index coat.
                # Wetness is an authored exposure, not a simulated rain rate.
                pane=n.get('MC glass color')
                base=pane.inputs[2] if pane else bsdf.inputs['Base Color']
                wet=node('ShaderNodeMixRGB','LabPBR wet surface')
                wet.blend_type='MULTIPLY';wet.inputs[0].default_value=1.
                dry=wet.inputs[1].links[0].from_socket if wet.inputs[1].is_linked else base.links[0].from_socket
                l.new(dry,wet.inputs[1])
                porosity=aux_rgb.outputs['Red']
                absorption=math_node('LabPBR absorbed moisture','MULTIPLY',porosity,-wetness)
                attenuation=node('ShaderNodeMath','LabPBR wet attenuation');attenuation.operation='EXPONENT'
                l.new(absorption,attenuation.inputs[0]);l.new(attenuation.outputs[0],wet.inputs[2])
                l.new(wet.outputs[0],base)
                film=math_node('LabPBR surface moisture','SUBTRACT',porosity,1.,True)
                l.new(math_node('LabPBR water coverage','MULTIPLY',film,wetness),bsdf.inputs['Coat Weight'])
                bsdf.inputs['Coat IOR'].default_value=1.333
                l.new(math_node('LabPBR wet coat roughness','MULTIPLY',rgb.outputs['Red'],1-wetness),bsdf.inputs['Coat Roughness'])
                source_node=image_node('LabPBR original specular source',sp);sp.pack()
                if np.any(emission):
                    l.new(math_node('LabPBR emission strength','MULTIPLY',packed.outputs['Alpha'],emission_scale),bsdf.inputs['Emission Strength'])
                    l.new(dry,bsdf.inputs['Emission Color'])
                    mat['mc_emission_strength']=emission_scale
                else:
                    for link in list(bsdf.inputs['Emission Strength'].links):l.remove(link)
                    bsdf.inputs['Emission Strength'].default_value=0
                    mat['mc_emission_strength']=0.
                if np.any(f0_hcm[:,:,3]):
                    # F82 is the native Cycles angular fit. The original
                    # albedo tints the exact complex-IOR samples at 0 and 82 degrees.
                    f0_node=image_node('LabPBR conductor F0',data_image(key+'hcm_f0',f0_hcm))
                    f82_node=image_node('LabPBR conductor F82',data_image(key+'hcm_f82',f82_hcm))
                    metal_node=node('ShaderNodeBsdfMetallic','LabPBR predefined conductor')
                    metal_node.fresnel_type='F82'
                    for label,src,target in [('normal incidence',f0_node,'Base Color'),('grazing incidence',f82_node,'Edge Tint')]:
                        tint=node('ShaderNodeMixRGB','LabPBR conductor '+label)
                        tint.blend_type='MULTIPLY';tint.inputs[0].default_value=1
                        l.new(src.outputs['Color'],tint.inputs[1]);l.new(dry,tint.inputs[2]);l.new(tint.outputs[0],metal_node.inputs[target])
                    l.new(rgb.outputs['Red'],metal_node.inputs['Roughness'])
                    normal_pin=bsdf.inputs['Normal']
                    if normal_pin.is_linked:l.new(normal_pin.links[0].from_socket,metal_node.inputs['Normal'])
                    out=next(x for x in n if x.type=='OUTPUT_MATERIAL')
                    mix=node('ShaderNodeMixShader','LabPBR conductor selection')
                    l.new(f0_node.outputs['Alpha'],mix.inputs[0]);l.new(bsdf.outputs[0],mix.inputs[1]);l.new(metal_node.outputs[0],mix.inputs[2])
                    l.new(mix.outputs[0],out.inputs['Surface'])
                info['predefined_metal_texels']=int(np.count_nonzero(f0_hcm[:,:,3]))
                info['specular']=True
                info['metal_codes']=np.unique(bits[:,:,1][metal]).tolist()
                info['emission_texels']=int(np.count_nonzero(emission))
                info['sss_texels']=int(np.count_nonzero(sss))
                info['porous_texels']=int(np.count_nonzero(aux[:,:,0]))
            if info['normal'] or info['specular']:
                mat['mc_labpbr_source']=digest;records[ident]=info
    print('LABPBR_MATERIALS',records,flush=True)
    return records

def material_relief(objects,depth):
    """Source height field on native quad geometry, with fixed face boundaries."""
    import hashlib
    converted={}
    maps={}
    for ob in objects:
        if ob.type!='MESH' or not ob.data.materials:continue
        mesh=ob.data
        original=bpy.data.meshes.get(mesh.get('mc_relief_source',mesh.name))
        if original is None:continue
        if original not in converted:
            name='MC relief '+hashlib.sha256((original.name+str(depth)+str(tuple(m.get('mc_labpbr_source','') for m in original.materials))).encode()).hexdigest()[:40]
            target=bpy.data.meshes.get(name)
            if target is None:
                V=[];F=[];U={layer.name:[] for layer in original.uv_layers};C=[];M=[];smooth=[];changed=0;vertex_count=0
                uv=original.uv_layers.active
                cd=original.color_attributes.get('Cd')
                if not uv:continue
                for f in original.polygons:
                    mat=original.materials[f.material_index]
                    if mat not in maps:
                        src=mat.node_tree.nodes.get('LabPBR AO and height source') if mat and mat.node_tree else None
                        maps[mat]=image_pixels(src.image)[:,:,3] if src and src.image else None
                    height=maps[mat]
                    points=np.array([original.vertices[i].co[:] for i in f.vertices])
                    face_uvs={layer.name:np.array([layer.data[i].uv[:] for i in f.loop_indices]) for layer in original.uv_layers}
                    uvs=face_uvs[uv.name]
                    colors=np.array([cd.data[i].color[:] if cd else (1,1,1,1) for i in f.loop_indices])
                    if len(points)!=4 or height is None or np.ptp(height)==0 or not depth:
                        off=vertex_count;vertex_count+=len(points);V.append(points);F.append(tuple(range(off,off+len(points))));C.append(colors);M.append(f.material_index);smooth.append(f.use_smooth)
                        for key,values in face_uvs.items():U[key].append(values)
                        continue
                    h,w=height.shape
                    # Sample once per native texel interval; hold every face edge at its source position.
                    nu=max(2,math.ceil(np.linalg.norm((uvs[1]-uvs[0])*[w,h])))
                    nv=max(2,math.ceil(np.linalg.norm((uvs[3]-uvs[0])*[w,h])))
                    a,b=np.meshgrid(np.linspace(0,1,nu+1),np.linspace(0,1,nv+1))
                    a=a.ravel();b=b.ravel()
                    weights=np.column_stack(((1-a)*(1-b),a*(1-b),a*b,(1-a)*b))
                    pos=weights@points;coords=weights@uvs;tints=weights@colors
                    grids={key:weights@values for key,values in face_uvs.items()}
                    pix=coords*np.array([w,h])-.5
                    ij=np.floor(pix).astype(int);frac=pix-ij
                    x,y=ij.T;u,v=frac.T
                    value=(1-v)*((1-u)*height[y%h,x%w]+u*height[y%h,(x+1)%w])+v*((1-u)*height[(y+1)%h,x%w]+u*height[(y+1)%h,(x+1)%w])
                    edge=np.minimum.reduce((a*nu,(1-a)*nu,b*nv,(1-b)*nv,np.ones_like(a)))
                    pos+=((value-1)*depth*edge)[:,None]*np.array(f.normal[:])
                    off=vertex_count;vertex_count+=len(pos);V.append(pos)
                    stride=nu+1
                    k=(np.arange(nv)[:,None]*stride+np.arange(nu)).ravel()
                    indices=np.column_stack((k,k+1,k+stride+1,k+stride))
                    F.extend((indices+off).tolist())
                    C.append(tints[indices].reshape(-1,4))
                    M.extend([f.material_index]*len(indices));smooth.extend([False]*len(indices))
                    for key,values in grids.items():U[key].append(values[indices].reshape(-1,2))
                    changed+=1
                if changed:
                    target=bpy.data.meshes.new(name);target.from_pydata(np.concatenate(V).tolist(),[],F);target.update()
                    for m in original.materials:target.materials.append(m)
                    target.polygons.foreach_set('material_index',np.array(M,np.int32))
                    target.polygons.foreach_set('use_smooth',np.array(smooth,bool))
                    for key,values in U.items():
                        target.uv_layers.new(name=key).data.foreach_set('uv',np.concatenate(values).astype(np.float32).ravel())
                    target.uv_layers.active=target.uv_layers[uv.name]
                    target.uv_layers[uv.name].active_render=True
                    target.color_attributes.new(name='Cd',type='FLOAT_COLOR',domain='CORNER').data.foreach_set('color',np.concatenate(C).astype(np.float32).ravel())
                    target['mc_relief_source']=original.name;target['mc_relief_faces']=changed
                    original.use_fake_user=True
                else:target=original
            converted[original]=target
        ob.data=converted[original]
        if 'mc_hidden_faces' in ob:del ob['mc_hidden_faces']
    print('NATIVE_RELIEF',[(a.name,len(a.polygons),len(b.polygons),b.get('mc_relief_faces',0)) for a,b in converted.items() if a!=b],flush=True)

def append_asset(asset,position=(0,0,0),scale=1.0,update=True,tick=0,climate=None,emission_scale=1.0):
    """Instantiate exactly the MiEx-resolved faces and per-face texture paths.
    Shared meshes use a content signature; transform is independent per instance."""
    import hashlib,json
    from mathutils import Matrix
    request=asset['request']
    signature=hashlib.sha256(json.dumps([tick,climate,emission_scale,asset.get('tint'),[[{k:f[k] for k in ('points','uvs','texturePath','tintIndex','doubleSided','shadingMode')} for f in m['faces']] for m in asset['models']]],sort_keys=True,separators=(',',':')).encode()).hexdigest()
    mesh_name='MC | '+signature[:48]
    m=bpy.data.meshes.get(mesh_name)
    if m is None:
        V=[];F=[];U=[];indices=[];materials={};tints=[]
        pack=EXTERNAL/'resources'/'base_resource_pack'
        for model in asset['models']:
            for f in model['faces']:
                points=np.asarray(f['points']).reshape(-1,3)
                if len(points)<3:continue
                off=len(V)
                V.extend((x/16,-z/16,y/16) for x,y,z in points)
                F.append(tuple(range(off,off+len(points))))
                U.extend((u/16,v/16) for u,v in np.asarray(f['uvs']).reshape(-1,2))
                path=f['texturePath'];tints.extend([face_tint(asset,f,climate)]*len(points))
                if path not in materials:
                    image=texture_image(path,tick)
                    strength=emission_scale if material_matches(path,'emit') else 0.
                    matname='MC | '+hashlib.sha256((image.name+str(strength)).encode()).hexdigest()[:40]
                    mat=bpy.data.materials.get(matname)
                    if mat is None:
                        mat=bpy.data.materials.new(matname);mat.use_nodes=True
                        mat['mc_texture_id']=path
                        t=mat.node_tree.nodes.new('ShaderNodeTexImage')
                        t.name='MC albedo';t.image=image;t.interpolation='Closest'
                        bsdf=next(n for n in mat.node_tree.nodes if n.type=='BSDF_PRINCIPLED')
                        bsdf.inputs['Specular IOR Level'].default_value=0
                        a=mat.node_tree.nodes.new('ShaderNodeVertexColor');a.layer_name='Cd'
                        mix=mat.node_tree.nodes.new('ShaderNodeMixRGB');mix.blend_type='MULTIPLY';mix.inputs[0].default_value=1
                        mat.node_tree.links.new(t.outputs['Color'],mix.inputs[1]);mat.node_tree.links.new(a.outputs['Color'],mix.inputs[2])
                        mat.node_tree.links.new(mix.outputs[0],bsdf.inputs['Base Color'])
                        if strength:
                            mat['mc_emission_strength']=strength
                            bsdf.inputs['Emission Strength'].default_value=strength
                            mat.node_tree.links.new(mix.outputs[0],bsdf.inputs['Emission Color'])
                        mat.node_tree.links.new(t.outputs['Alpha'],bsdf.inputs['Alpha'])
                    materials[path]=(len(materials),mat)
                indices.append(materials[path][0])
        if not F:return None
        m=bpy.data.meshes.new(mesh_name);m.from_pydata(V,[],F);m.update()
        uv=m.uv_layers.new(name='st');uv.data.foreach_set('uv',np.asarray(U,np.float32).ravel())
        for i,mat in materials.values():m.materials.append(mat)
        m.polygons.foreach_set('material_index',np.asarray(indices,np.int32))
        attr=m.color_attributes.new(name='Cd',type='FLOAT_COLOR',domain='CORNER');attr.data.foreach_set('color',np.asarray(tints,np.float32).ravel())
    ob=bpy.data.objects.new(request['id'],m);mc.sc.collection.objects.link(ob)
    ob.location=position;ob.scale=(scale,)*3
    ob['mc_asset_request']=json.dumps(request,sort_keys=True)
    if update:bpy.context.view_layer.update()
    return ob

def append_structure(identifier,position=(0,0,0),palette=0):
    """Instantiate native NBT palette models, not substitute cubes.
    Return editable block instances and record omitted technical markers.
    Coordinates follow the asset authority: (X,Y,Z)_MC -> (X,-Z,Y)_Blender.
    """
    import json,collections
    from mcfig.mc_structure_data import load_structure,state_request
    from mcfig.resolve_mc_assets import get_cached,request_key,active_version
    data,states=load_structure(identifier,palette=palette)
    reqs=[state_request(state) for state in states]
    prefetch_assets(reqs)
    parsed=[get_cached(q) for q in reqs]
    objects=[];cells={};meta=collections.Counter()
    # Technical template markers are not rendered in normal survival mode.
    # Jigsaw replacement state belongs to the procedural generation system.
    markers={'minecraft:jigsaw','minecraft:structure_void'}
    for b in data['blocks']:
        q=reqs[b['state']];status,asset=parsed[b['state']]
        if asset.get('air') or q['id'] in markers:
            meta['air_or_marker']+=1;continue
        if status!='success':
            meta['unresolved:'+q['id']]+=1;continue
        x,y,z=b['pos'];cell=(x,-z,y)
        loc=tuple(a+b for a,b in zip(position,cell))
        ob=append_asset(asset,loc,update=False)
        if ob is None:
            meta['empty:'+q['id']]+=1;continue
        cells[cell]=ob;objects.append(ob)
        if 'nbt' in b:meta['block_entity_nbt_not_applied']+=1
    bpy.context.view_layer.update()
    meta['instances']=len(objects);meta['entities_not_applied']=len(data.get('entities',[]))
    meta.update(cull_internal_faces(cells))
    print('STRUCTURE_INSTANCE',identifier,dict(meta),'unique_meshes',len({o.data for o in objects}),flush=True)
    return objects,dict(meta)


def cull_internal_faces(cells):
    import collections
    meta=collections.Counter()
    # Remove only faces hidden by a directly adjacent fully opaque boundary.
    # Classification is cached per shared mesh, not per block or texel.
    alpha={};boundaries={}
    def info(mesh):
        if mesh in boundaries:return boundaries[mesh]
        full=set();faces={}
        for f in mesh.polygons:
            xyz=np.asarray([mesh.vertices[i].co[:] for i in f.vertices])
            for axis,lo in enumerate((0,-1,0)):
                for side in (-1,1):
                    plane=lo+(side>0)
                    if np.max(np.abs(xyz[:,axis]-plane))>1e-6 or f.normal[axis]*side<.999999:continue
                    direction=tuple(side if k==axis else 0 for k in range(3))
                    faces[f.index]=direction
                    mat=mesh.materials[f.material_index]
                    if mat not in alpha:
                        img=albedo_node(mat).image
                        rgba=np.empty(img.size[0]*img.size[1]*4,np.float32);img.pixels.foreach_get(rgba)
                        alpha[mat]=bool(np.all(rgba[3::4]>=1-1e-6))
                    other=[k for k in range(3) if k!=axis]
                    if alpha[mat] and abs(f.area-1)<1e-6 and all(abs(xyz[:,k].min()-(0,-1,0)[k])<1e-6 and abs(xyz[:,k].max()-((0,-1,0)[k]+1))<1e-6 for k in other):
                        full.add(direction)
        boundaries[mesh]=(full,faces);return full,faces
    # Boundary culling preserves editable source meshes; only native_texels uses the mask.
    for cell,ob in cells.items():
        _,faces=info(ob.data);hidden=[]
        for fi,d in faces.items():
            neighbor=cells.get(tuple(x+y for x,y in zip(cell,d)))
            if neighbor and tuple(-x for x in d) in info(neighbor.data)[0]:hidden.append(fi)
        if hidden:ob['mc_hidden_faces']=hidden;meta['hidden_faces']+=len(hidden)
        elif 'mc_hidden_faces' in ob:del ob['mc_hidden_faces']
        meta['source_faces']+=len(ob.data.polygons)
    return dict(meta)

@lru_cache(None)
def water_generator():
    import sys
    sys.path.insert(0,str(EXTERNAL/'MCprep'))
    from MCprep_addon.materials import generate
    from MCprep_addon.mcprep_ui import MCprepNodeProps
    # Register the vendor's native node data type, without registering UI handlers.
    bpy.utils.register_class(MCprepNodeProps)
    bpy.types.Node.mnp=bpy.props.PointerProperty(type=MCprepNodeProps)
    return generate

@lru_cache(None)
def bliss_wave_source(name):
    """Read the actual selected shader's noise texture, not a generated substitute."""
    import json,zipfile
    from mcfig.paths import LIGHTING
    entry=next(p for p in json.loads((LIGHTING/'source_recipes.json').read_text(encoding='utf8'))['packs'] if p['recipe']['pack_name']==name)
    with zipfile.ZipFile(entry['path']) as z:
        shader=next(n for n in z.namelist() if n.endswith('/waterBump.glsl'))
        program=z.read(shader).decode('utf8')
        props=next(n for n in z.namelist() if n.endswith('/shaders.properties'))
        noise_name=re.search(r'^texture\.noise\s*=\s*(\S+)',z.read(props).decode('utf8'),re.M)[1]
        member=props.rsplit('/',1)[0]+'/'+noise_name
        target=NATIVE_ASSETS/'shader_noise'/entry['sha256']/Path(member).name
        if not target.exists():
            target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(z.read(member))
    im=bpy.data.images.load(str(target),check_existing=True)
    im.colorspace_settings.name='Non-Color'
    noise=image_pixels(im)[:,:,2]
    # The source declares the three anisotropic wave scales and rotation.
    sizes=re.search(r'wave_size\[\d+\]\s*=\s*vec2\[\]\((.*?)\);',program,re.S)[1]
    scales=np.array(re.findall(r'vec2\(\s*([\d.]+)\s*,\s*([\d.]+)\s*\)',sizes),float)
    angle=float(re.search(r'float radiance\s*=\s*([\d.]+)',program)[1])
    movement=float(re.search(r'frameTimeCounter\s*\*\s*([\d.]+)',program)[1])
    return noise,scales,angle,movement,entry['sha256']

def bliss_wave_heights(xy,source,scale,tick):
    noise,scales,angle,movement,_=source
    h,w=noise.shape
    def sample(uv):
        p=uv*np.array((w,h))-.5
        ij=np.floor(p).astype(np.int64);f=p-ij
        x,y=ij.T;u,v=f.T
        return (1-v)*((1-u)*noise[y%h,x%w]+u*noise[y%h,(x+1)%w])+v*((1-u)*noise[(y+1)%h,x%w]+u*noise[(y+1)%h,(x+1)%w])
    # Scale the source's shortest texture-domain wavelength for a miniature.
    pos=xy*(scale*scales.min()/max(w,h))
    large=sample(pos/600.)
    envelope=(1-(1-large)**2.5)**4.5
    rot=np.array(((math.cos(angle),math.sin(angle)),(-math.sin(angle),math.cos(angle))))
    total=np.zeros(len(xy))
    for wave in scales:
        pos=pos@rot.T
        total+=sample(pos/wave+envelope[:,None]*.5+tick/20*movement)
    field=total/4.5*np.maximum(envelope,.3)
    return field-field.mean()

def water_surface(bounds,*,tick=0,recipe=None,depth=0,absorption_distance=0,wave_height=0,wave_scale=1,wave_source=None,wave_frames=()):
    """MCprep water on exact rectangular bounds; optional closed absorbing body."""
    generate=water_generator()
    mat=bpy.data.materials.new('water_still');mat.use_nodes=True
    im=texture_image('minecraft:block/water_still',tick=tick)
    generate.matgen_special_water(mat,{'diffuse':im,'normal':None})
    x0,y0,z,x1,y1=bounds
    nx=max(1,math.ceil((x1-x0)*wave_scale*4)) if wave_height else 1
    ny=max(1,math.ceil((y1-y0)*wave_scale*4)) if wave_height else 1
    xs,ys=np.meshgrid(np.linspace(x0,x1,nx+1),np.linspace(y0,y1,ny+1))
    xy=np.column_stack((xs.ravel(),ys.ravel()))
    top_count=len(xy)
    source=bliss_wave_source(wave_source or recipe['pack_name']) if wave_height else None
    wave_frames=tuple(wave_frames)
    fields={t:bliss_wave_heights(xy,source,wave_scale,t) for t in dict.fromkeys([tick,*[t for _,t in wave_frames]])} if source is not None else {}
    amplitude=max((float(np.max(np.abs(f))) for f in fields.values()),default=0.)
    factor=wave_height/amplitude if amplitude else 0.
    def heights(t):
        return z+factor*fields[t] if source is not None else np.full(top_count,z)
    top=np.column_stack((xy,heights(tick)))
    stride=nx+1
    faces=[(j*stride+i,j*stride+i+1,(j+1)*stride+i+1,(j+1)*stride+i) for j in range(ny) for i in range(nx)]
    top_faces=len(faces)
    verts=top
    if depth:
        boundary=list(range(stride))+[j*stride+nx for j in range(1,ny+1)]+[ny*stride+i for i in range(nx-1,-1,-1)]+[j*stride for j in range(ny-1,0,-1)]
        bottom=np.column_stack((xy[boundary],np.full(len(boundary),z-depth)))
        verts=np.concatenate((top,bottom))
        faces.append(tuple(reversed(range(top_count,len(verts)))))
        for i,t in enumerate(boundary):
            j=(i+1)%len(boundary)
            faces.append((top_count+i,top_count+j,boundary[j],t))
    m=bpy.data.meshes.new('Water surface');m.from_pydata(verts.tolist(),[],faces);m.update()
    if wave_height:
        smooth=np.zeros(len(faces),dtype=bool);smooth[:top_faces]=True
        m.polygons.foreach_set('use_smooth',smooth)
    uv=m.uv_layers.new(name='UVMap')
    for f in m.polygons:
        for i in f.loop_indices:
            v=m.vertices[m.loops[i].vertex_index].co
            uv.data[i].uv=(v.x-x0,v.y-y0)
    m.materials.append(mat)
    ob=bpy.data.objects.new('MCprep water',m);mc.sc.collection.objects.link(ob);ob['mc_optical']=True
    if source is not None:
        ob['mc_wave_source']=source[-1]
        ob['mc_wave_vertices']=top_count
        if wave_frames:
            ob.shape_key_add(name='Basis')
            frames=tuple(wave_frames)
            for i,(frame,t) in enumerate(frames):
                key=ob.shape_key_add(name=f'Wave {t}')
                coords=verts.copy();coords[:top_count,2]=heights(t)
                key.data.foreach_set('co',coords.astype(np.float32).ravel())
                for k in range(max(0,i-1),min(len(frames),i+2)):
                    key.value=float(k==i);key.keyframe_insert(data_path='value',frame=frames[k][0])
            for curve in ob.data.shape_keys.animation_data.action.fcurves:
                for point in curve.keyframe_points:point.interpolation='LINEAR'
    if recipe is not None:
        n=mat.node_tree.nodes;l=mat.node_tree.links
        glass=next(x for x in n if x.type=='BSDF_GLASS')
        glass.inputs['Roughness'].default_value=recipe['water_roughness']
        glass.inputs['IOR'].default_value=recipe['water_ior']
        if depth:
            # Closed dielectric: no nonphysical transparent bypass.
            out=next(x for x in n if x.type=='OUTPUT_MATERIAL')
            l.new(glass.outputs[0],out.inputs['Surface'])
            glass.inputs['Color'].default_value=(1,1,1,1)
            for link in list(glass.inputs['Color'].links):l.remove(link)
            if absorption_distance:
                # Interpret the source hue as relative transmission at the
                # authored reference path length. The shader stores extinction
                # as density times (1-color), not as the displayed water color.
                tint=np.asarray(recipe['water_tint'],dtype=float)
                sigma=-np.log(np.maximum(tint/tint.max(),np.finfo(float).tiny))/absorption_distance
                density=float(sigma.max())
                volume=n.new('ShaderNodeVolumeAbsorption')
                volume.inputs['Color'].default_value=(*tuple(1-sigma/density if density else np.ones(3)),1)
                volume.inputs['Density'].default_value=density
                l.new(volume.outputs[0],out.inputs['Volume'])
    return ob
