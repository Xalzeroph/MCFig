"""Native Blender authoring operations. Assets and rendering remain in their existing authorities."""
from pathlib import Path
import bpy
from .mc_physical_vector import configure_cycles,light_groups,grade_socket,relight_socket

def point_instances(prototype,positions):
    """One native prototype and a point domain, realized only at evaluation."""
    prototype.hide_render=True
    prototype.hide_set(True)
    mesh=bpy.data.meshes.new(prototype.name+' point domain')
    mesh.from_pydata(tuple(positions),[],[]);mesh.update()
    obj=bpy.data.objects.new(prototype.name+' instances',mesh)
    bpy.context.scene.collection.objects.link(obj)
    group=bpy.data.node_groups.get('MC | point instances')
    if group is None:
        group=bpy.data.node_groups.new('MC | point instances','GeometryNodeTree')
        for direction in ('INPUT','OUTPUT'):
            group.interface.new_socket(name='Geometry',in_out=direction,socket_type='NodeSocketGeometry')
        model=group.interface.new_socket(name='Prototype',in_out='INPUT',socket_type='NodeSocketObject')
        n=group.nodes;l=group.links
        source=n.new('NodeGroupInput');source.location=(-420,100)
        info=n.new('GeometryNodeObjectInfo');info.location=(-420,-80)
        info.inputs['As Instance'].default_value=True
        inst=n.new('GeometryNodeInstanceOnPoints');inst.location=(-130,100)
        realize=n.new('GeometryNodeRealizeInstances');realize.location=(90,100)
        target=n.new('NodeGroupOutput');target.location=(310,100)
        l.new(source.outputs['Prototype'],info.inputs['Object'])
        l.new(source.outputs['Geometry'],inst.inputs['Points'])
        l.new(info.outputs['Geometry'],inst.inputs['Instance'])
        l.new(inst.outputs['Instances'],realize.inputs['Geometry'])
        l.new(realize.outputs['Geometry'],target.inputs['Geometry'])
        group.asset_mark()
    model=next(s for s in group.interface.items_tree if s.item_type=='SOCKET' and s.name=='Prototype')
    modifier=obj.modifiers.new('Native point instances','NODES');modifier.node_group=group
    modifier[model.identifier]=prototype
    obj['mc_instance_count']=len(mesh.vertices)
    return obj

def render_channels(name,camera,directory,*,depth_range,subject=(),focus=None,samples=64,grade=None,groups=False,relight=None):
    """Native render before geometric conversion: linear EXR and display previews."""
    sc=bpy.context.scene;directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    sc.camera=camera;configure_cycles(sc,samples)
    sc.render.film_transparent=True
    layer=bpy.context.view_layer
    layer.use_pass_z=True;layer.use_pass_normal=True;layer.use_pass_cryptomatte_object=True
    layer.use_pass_diffuse_color=True
    if groups or relight:group_names=light_groups(sc)
    sc.use_nodes=True;tree=sc.node_tree;tree.nodes.clear();n=tree.nodes;l=tree.links
    src=n.new('CompositorNodeRLayers');src.location=(-540,100)
    comp=n.new('CompositorNodeComposite');comp.location=(520,180)
    l.new(src.outputs['Image'],comp.inputs['Image'])
    output=n.new('CompositorNodeOutputFile');output.location=(520,-60)
    output.base_path=str(directory);output.format.file_format='PNG';output.format.color_mode='RGBA'
    output.file_slots.clear()
    def slot(label,socket):
        output.file_slots.new(name+'_'+label+'_')
        l.new(socket,output.inputs[-1])
    slot('beauty',src.outputs['Image'])
    if groups or relight:
        print('LIGHT_GROUP_SOCKETS',tuple(s.name for s in src.outputs if s.enabled),flush=True)
        for key in group_names:slot('light_'+key.lower(),src.outputs['Combined_'+key])
    original=src.outputs['Image']
    if relight:
        original=relight_socket(tree,src,relight)
        slot('relit',original)
        l.new(original,comp.inputs['Image'])
    if grade is not None:
        graded=grade_socket(tree,original,grade)
        slot('graded',graded)
        l.new(graded,comp.inputs['Image'])
    depth=n.new('CompositorNodeMapRange');depth.location=(-230,120)
    depth.inputs['From Min'].default_value=depth_range[0];depth.inputs['From Max'].default_value=depth_range[1]
    depth.inputs['To Min'].default_value=1.;depth.inputs['To Max'].default_value=0.;depth.use_clamp=True
    l.new(src.outputs['Depth'],depth.inputs['Value']);slot('depth',depth.outputs[0])
    normal=n.new('CompositorNodeMixRGB')
    normal.blend_type='MIX';normal.inputs[0].default_value=.5;normal.inputs[2].default_value=(1,1,1,1)
    normal.location=(-230,-60);l.new(src.outputs['Normal'],normal.inputs[1]);slot('normal',normal.outputs[0])
    slot('albedo',src.outputs['DiffCol'])
    if subject:
        crypto=n.new('CompositorNodeCryptomatteV2');crypto.location=(-230,-260);crypto.source='RENDER';crypto.scene=sc
        crypto.layer_name=layer.name+'.CryptoObject'
        crypto.matte_id=','.join(o.name for o in subject)
        l.new(src.outputs['Image'],crypto.inputs['Image']);slot('subject',crypto.outputs['Matte'])
        if focus is not None:
            quiet=n.new('CompositorNodeHueSat');quiet.location=(0,-180)
            quiet.inputs['Saturation'].default_value=focus[0]
            quiet.inputs['Value'].default_value=focus[1]
            l.new(src.outputs['Image'],quiet.inputs['Image'])
            blend=n.new('CompositorNodeMixRGB');blend.location=(245,-180)
            l.new(crypto.outputs['Matte'],blend.inputs[0])
            l.new(quiet.outputs['Image'],blend.inputs[1]);l.new(src.outputs['Image'],blend.inputs[2])
            slot('focus',blend.outputs[0])
    sc.render.image_settings.file_format='OPEN_EXR_MULTILAYER';sc.render.image_settings.color_depth='32'
    sc.render.filepath=str(directory/(name+'.exr'))
    bpy.context.preferences.filepaths.save_version=0
    bpy.ops.wm.save_as_mainfile(filepath=str(directory/(name+'_channels.blend')))
    bpy.ops.render.render(write_still=True)
    sc.use_nodes=False
    sc.render.image_settings.file_format='PNG';sc.render.image_settings.color_mode='RGBA'
    layer.use_pass_z=False;layer.use_pass_normal=False;layer.use_pass_cryptomatte_object=False;layer.use_pass_diffuse_color=False
    print('NATIVE_CHANNELS',name,flush=True)

def line_art(camera):
    """Native camera-dependent visible linework, read from evaluated Grease Pencil strokes."""
    from bpy_extras.object_utils import world_to_camera_view
    sc=bpy.context.scene;sc.camera=camera
    bpy.ops.object.grease_pencil_add(type='LINEART_SCENE',use_in_front=False)
    obj=bpy.context.object;obj.name='Native camera line art'
    mod=next(m for m in obj.modifiers if m.type=='LINEART')
    mod.use_contour=True;mod.use_crease=True;mod.use_intersection=False
    bpy.context.view_layer.update()
    evaluated=obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    paths=[]
    for layer in evaluated.data.layers:
        frame=layer.current_frame()
        if frame is None:continue
        for stroke in frame.drawing.strokes:
            path=[world_to_camera_view(sc,camera,evaluated.matrix_world@pt.position) for pt in stroke.points]
            if len(path)>1:paths.append([(v.x,1-v.y) for v in path])
    return obj,paths

def render_frames(name,camera,directory,frames,*,samples=32):
    """Sample an authored animation with one camera and shared Cycles data."""
    sc=bpy.context.scene;directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    sc.camera=camera;configure_cycles(sc,samples)
    old_frame=sc.frame_current;old_persistent=sc.render.use_persistent_data
    sc.render.use_persistent_data=True
    sc.render.film_transparent=True;sc.render.image_settings.file_format='PNG'
    sc.render.image_settings.color_mode='RGBA'
    try:
        for frame in frames:
            sc.frame_set(frame);sc.render.filepath=str(directory/f'{name}_{frame:04d}.png')
            bpy.ops.render.render(write_still=True)
    finally:
        sc.frame_set(old_frame);sc.render.use_persistent_data=old_persistent
    bpy.ops.wm.save_as_mainfile(filepath=str(directory/(name+'_animation.blend')))
