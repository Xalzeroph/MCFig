from pathlib import Path
from .paths import EXTERNAL
import bpy
from mathutils import Vector
from bpy_extras.object_utils import world_to_camera_view
from . import mc_vector_core as mc
from . import mc_native_assets as a

def scene_style():
    from .mc_texture_data import style_config
    return style_config()['scene']

class Scene:
    def __init__(self):
        self.cells={};self.objects=[];self.cache={};self.material_files={}
        self.reset()
    def reset(self):
        sc=mc.reset_scene()
        from .mc_physical_vector import apply_lighting
        apply_lighting(sc)
        self._optics_profile=None
        self._optics_materials=set()
        self.cells.clear();self.objects.clear();self.cache.clear();self.material_files.clear()
        return self
    def block(self,identifier,position,properties=None,climate=None):
        key=(identifier,tuple(sorted((properties or {}).items())))
        if key not in self.cache:
            self.cache[key]=a.resolved_asset('block',identifier,properties)
        obj=a.append_asset(self.cache[key],position,update=False,climate=climate)
        self.cells[position]=obj;self.objects.append(obj)
        return obj
    def item(self,identifier,position,scale=.88,kind='item'):
        key=(kind,identifier)
        if key not in self.cache:self.cache[key]=a.resolved_asset(kind,identifier)
        obj=a.append_asset(self.cache[key],position,scale=scale,update=False)
        self.objects.append(obj)
        return obj
    def populate(self,blocks,*,climate=None):
        blocks=tuple(blocks)
        requests={}
        for b in blocks:
            key=(b.identifier,tuple(sorted((b.properties or {}).items())))
            if key in self.cache or key in requests:continue
            q={'kind':'block','id':b.identifier if ':' in b.identifier else 'minecraft:'+b.identifier}
            if b.properties:q['properties']=dict(b.properties)
            requests[key]=q
        if requests:a.prefetch_assets(list(requests.values()))
        for b in blocks:
            self.block(b.identifier,b.position,b.properties,b.climate if b.climate is not None else climate)
        return self
    def instances(self,identifier,positions,*,properties=None,climate=None):
        """Sparse repeated native models. Adjacent terrain cells use populate."""
        from .blender_native import point_instances
        key=(identifier,tuple(sorted((properties or {}).items())))
        if key not in self.cache:self.cache[key]=a.resolved_asset('block',identifier,properties)
        prototype=a.append_asset(self.cache[key],update=False,climate=climate)
        obj=point_instances(prototype,positions)
        self.objects.append(obj)
        return obj
    def lighting(self,source=None,*,edge_radius=None,bump_distance=None,translucent=0,translucent_textures=(),material_pack=True,wetness=0,relief_depth=0):
        """Default optical profile; explicit parameters are scientific overrides."""
        from .mc_physical_vector import lighting_recipe
        spec=scene_style()
        recipe=lighting_recipe(source)
        self._optics_profile=dict(recipe=recipe,edge_radius=spec['edge_radius'] if edge_radius is None else edge_radius,
            bump_distance=spec['bump_distance'] if bump_distance is None else bump_distance,
            translucent=translucent,translucent_textures=tuple(translucent_textures),
            material_pack=EXTERNAL/spec['material_pack'] if material_pack is True else material_pack,
            wetness=wetness,relief_depth=relief_depth)
        self._optics_materials.clear()
        self._prepare_optics()
        return recipe
    def _prepare_optics(self):
        if self._optics_profile is None:
            self.lighting()
            return
        from .mc_physical_vector import surface_optics
        profile=self._optics_profile
        objects=bpy.context.scene.objects
        mats=surface_optics(objects,profile['recipe'],edge_radius=profile['edge_radius'],
            bump_distance=profile['bump_distance'],translucent=profile['translucent'],
            translucent_textures=profile['translucent_textures'],prepared=self._optics_materials)
        if mats and profile['material_pack'] is not None:
            a.apply_labpbr(mats,profile['material_pack'],profile['recipe']['emissive_strength'],profile['wetness'])
        if profile['relief_depth']:a.material_relief(objects,profile['relief_depth'])
        self._optics_materials.update(mats)
    def environment(self,elevation,azimuth=None,*,solar_energy=None,sky_multiplier=1,temperature=None,moon=None,night_ambient=None,frame=None):
        """Author a native sun, sky and moon state; all angles are degrees."""
        import math
        from .mc_physical_vector import apply_lighting
        sc=bpy.context.scene
        apply_lighting(sc)
        sun=next(o for o in sc.objects if o.type=='LIGHT' and o.data.type=='SUN' and not o.get('mc_moon'))
        if 'mc_calibrated_energy' not in sun.data:
            sun.data['mc_calibrated_energy']=sun.data.energy
            sun.data['mc_calibrated_color']=list(sun.data.color)
        if azimuth is None:
            d=sun.matrix_world.to_quaternion()@Vector((0,0,1))
            azimuth=math.degrees(math.atan2(d.y,d.x))
        def direction(e,a):
            e,a=map(math.radians,(e,a))
            return Vector((math.cos(e)*math.cos(a),math.cos(e)*math.sin(a),math.sin(e)))
        def point(light,e,a,energy,temp):
            light.rotation_mode='QUATERNION';light.rotation_quaternion=(-direction(e,a)).to_track_quat('-Z','Y')
            light.data.energy=energy;light.data.use_temperature=temp is not None
            if temp is not None:
                light.data.temperature=temp;light.data.color=(1,1,1)
            elif 'mc_calibrated_color' in light.data:
                light.data.color=light.data['mc_calibrated_color']
            if frame is not None:
                light.keyframe_insert(data_path='rotation_quaternion',frame=frame)
                for prop in ('energy','color','use_temperature','temperature'):
                    light.data.keyframe_insert(data_path=prop,frame=frame)
        point(sun,elevation,azimuth,(solar_energy if solar_energy is not None else sun.data['mc_calibrated_energy']) if elevation>0 else 0,temperature)
        world=sc.world;nodes=world.node_tree.nodes;links=world.node_tree.links
        for node in nodes:
            if node.type=='TEX_SKY' and node.sky_type=='NISHITA':
                node.sun_elevation=math.radians(elevation)
                node.sun_rotation=(math.radians(azimuth)-math.pi/2)%(2*math.pi)
                if frame is not None:
                    node.keyframe_insert(data_path='sun_elevation',frame=frame);node.keyframe_insert(data_path='sun_rotation',frame=frame)
            if node.type=='BACKGROUND' and node.name!='MC night ambient':
                strength=node.inputs['Strength']
                if 'mc_calibrated_strength' not in node:node['mc_calibrated_strength']=strength.default_value
                strength.default_value=node['mc_calibrated_strength']*sky_multiplier
                if frame is not None:strength.keyframe_insert(data_path='default_value',frame=frame)
        ambient=nodes.get('MC night ambient')
        if night_ambient is not None or ambient is not None:
            if ambient is None:
                ambient=nodes.new('ShaderNodeBackground');ambient.name='MC night ambient'
                output=next(n for n in nodes if n.type=='OUTPUT_WORLD' and n.is_active_output)
                original=output.inputs['Surface'].links[0].from_socket
                add=nodes.new('ShaderNodeAddShader');add.name='MC nocturnal ambient addition'
                links.new(original,add.inputs[0]);links.new(ambient.outputs[0],add.inputs[1]);links.new(add.outputs[0],output.inputs['Surface'])
            color,strength=night_ambient if night_ambient is not None else ((0,0,0),0)
            ambient.inputs['Color'].default_value=(*color,1);ambient.inputs['Strength'].default_value=strength
            if frame is not None:
                for pin in ('Color','Strength'):ambient.inputs[pin].keyframe_insert(data_path='default_value',frame=frame)
        moonlight=next((o for o in sc.objects if o.get('mc_moon')),None)
        if moon is not None or moonlight is not None:
            if moonlight is None:
                data=bpy.data.lights.new('MC Moon','SUN');moonlight=bpy.data.objects.new(data.name,data)
                sc.collection.objects.link(moonlight);moonlight['mc_moon']=True
            e,a,power,temp=moon if moon is not None else (0,0,0,None)
            point(moonlight,e,a,power,temp)
        bpy.context.view_layer.update()
        return {'solar_elevation':elevation,'solar_azimuth':azimuth,'solar_energy':sun.data.energy,'sky_multiplier':sky_multiplier,'moon':moon,'night_ambient':night_ambient}
    def water(self,bounds,*,tick=0,recipe=True,depth=0,absorption_distance=0,wave_height=0,wave_scale=1,wave_source=None,wave_frames=()):
        if recipe is True:
            from .mc_physical_vector import lighting_recipe
            recipe=lighting_recipe()
        if wave_height and wave_source is None:wave_source=scene_style()["wave_source"]
        return a.water_surface(bounds,tick=tick,recipe=recipe,depth=depth,absorption_distance=absorption_distance,wave_height=wave_height,wave_scale=wave_scale,wave_source=wave_source,wave_frames=wave_frames)
    def atmosphere(self,name,center,size,recipe,*,cloud=None,wind_frames=(),wind_scale=1):
        from .mc_physical_vector import atmosphere_volume
        ob=atmosphere_volume(name,center,size,recipe,cloud=cloud)
        if cloud is not None and wind_frames:
            import math
            tree=ob.data.materials[0].node_tree;n=tree.nodes;l=tree.links
            noise=next(x for x in n if x.type=='TEX_NOISE')
            original=noise.inputs['Vector'].links[0].from_socket
            offset=n.new('ShaderNodeVectorMath');offset.operation='ADD';offset.label='Cloud advection'
            l.new(original,offset.inputs[0]);l.new(offset.outputs[0],noise.inputs['Vector'])
            angle=math.radians(cloud['wind_angle_degrees'])
            speed=cloud['wind_speed']*wind_scale
            for frame,seconds in wind_frames:
                offset.inputs[1].default_value=(-math.cos(angle)*speed*seconds/size[0],-math.sin(angle)*speed*seconds/size[1],0)
                offset.inputs[1].keyframe_insert(data_path='default_value',frame=frame)
        return ob
    def render_channels(self,name,camera,directory,*,depth_range,subject=(),focus=None,samples=64,grade=None,groups=True,relight=None,native_optics=True):
        if native_optics:self._prepare_optics()
        from .blender_native import render_channels
        return render_channels(name,camera,directory,depth_range=depth_range,subject=subject,focus=focus,samples=samples,grade=grade,groups=groups,relight=relight)
    def line_art(self,camera):
        from .blender_native import line_art
        return line_art(camera)
    def mob(self,name,position,scale=1.0):
        objects=a.append_rig(name,position,scale)
        self.objects.extend(objects)
        return objects
    def import_world(self,path,*,corner_strength=1):
        objects,mapping=a.import_world(path,corner_strength=corner_strength)
        self.objects.extend(objects);self.material_files.update(mapping)
        return objects
    def structure(self,identifier,position=(0,0,0),palette=0):
        objects,metadata=a.append_structure(identifier,position,palette)
        self.objects.extend(objects)
        return metadata
    def player(self,position,look_at=None,reach=None,*,held=None,grip_uv=None,tip_uv=None):
        objects=a.append_player(position,look_at,reach,held=held,grip_uv=grip_uv,tip_uv=tip_uv)
        self.objects.extend(objects)
        return objects
    def player_action(self,objects,name,targets):
        return a.player_action(objects,name,targets)
    def render_frames(self,name,camera,directory,frames,*,samples=32,native_optics=True):
        if native_optics:self._prepare_optics()
        from .blender_native import render_frames
        return render_frames(name,camera,directory,frames,samples=samples)
    def slab(self,name,center,size,rgb):
        if isinstance(rgb,str):
            from .mc_texture_data import native_palette,color_rgb
            rgb=color_rgb(native_palette()[rgb])
        bpy.ops.mesh.primitive_cube_add(size=1,location=center)
        obj=bpy.context.object;obj.name=name;obj.dimensions=size
        bpy.ops.object.transform_apply(location=False,rotation=False,scale=True)
        # Editorial synthetic geometry must receive physical shadows, not emit
        # its paper color. Native game materials remain unchanged.
        key='MC | editorial surface '+''.join(f'{v:02x}' for v in rgb)
        mat=bpy.data.materials.get(key)
        if mat is None:
            mat=bpy.data.materials.new(key);mat.use_nodes=True
            linear=tuple(mc.srgb(v/255) for v in rgb)+(1.,)
            mat.diffuse_color=linear
            bsdf=next(n for n in mat.node_tree.nodes if n.type=='BSDF_PRINCIPLED')
            bsdf.inputs['Base Color'].default_value=linear
            bsdf.inputs['Roughness'].default_value=scene_style()['slab_roughness']
        obj.data.materials.append(mat)
        return obj
    @staticmethod
    def model_bounds(obj):
        corners=obj.bound_box
        return (Vector(tuple(min(v[k] for v in corners) for k in range(3))),
                Vector(tuple(max(v[k] for v in corners) for k in range(3))))

    def record_board(self,name,center,size,material):
        """Native-material-bound presentation board, not a game block."""
        from math import ceil
        x,y,z=center;w,h,d=size
        self.slab(name+' | backing',center,size,'frame_edge')
        self.slab(name+' | page',(x,y,z+d*.46),(w-.16,h-.16,d*.14),'panel_surface')
        n=ceil(w);step=w/n
        for i in range(n):
            ob=self.item(material,(0,0,0),kind='block')
            lo,hi=self.model_bounds(ob)
            sc=Vector((step/(hi.x-lo.x),.12/(hi.y-lo.y),d/(hi.z-lo.z)))
            ob.scale=sc;midpoint=(lo+hi)*.5
            ob.location=Vector((x-w/2+(i+.5)*step,y-h/2-.06,z))-Vector(tuple(sc[k]*midpoint[k] for k in range(3)))
        return z+d*.53

    def place_item(self,identifier,center,scale,kind='item'):
        """Align actual model bounds to the supporting plane; return 3D center."""
        x,y,z=center
        ob=self.item(identifier,(0,0,0),scale,kind)
        lo,hi=self.model_bounds(ob)
        ob.location=Vector(center)-Vector(((lo.x+hi.x)*scale/2,(lo.y+hi.y)*scale/2,lo.z*scale))
        return x,y,z+(hi.z-lo.z)*scale/2

    def camera(self,location,target,width,height,orthographic=None,fov=70,margin=None,*,print_box=None,crop_to_geometry=False):
        camera=mc.camera(location,target,width,height,orthographic,fov,print_box=print_box,crop_margin=margin if crop_to_geometry else None)
        if margin is not None:mc.fit_camera(camera,margin)
        return camera
    @staticmethod
    def project(camera,points):
        return [(v.x,1-v.y) for v in (world_to_camera_view(bpy.context.scene,camera,Vector(p)) for p in points)]
    @staticmethod
    def visible_anchors(camera,points,*,tolerance):
        """First-hit geometric visibility for actual world surface anchors.
        Transparent/volumetric optical visibility is not equivalent to this test.
        """
        sc=bpy.context.scene;depsgraph=bpy.context.evaluated_depsgraph_get()
        forward=camera.matrix_world.to_quaternion()@Vector((0,0,-1))
        origin=camera.matrix_world.translation
        result=[]
        for point,uv in zip(points:=tuple(points),Scene.project(camera,points)):
            p=Vector(point)
            ray_origin=origin if camera.data.type!='ORTHO' else p-forward*((p-origin).dot(forward))
            delta=p-ray_origin;distance=delta.length
            inside=0<=uv[0]<=1 and 0<=uv[1]<=1 and delta.dot(forward)>0
            if inside and distance>0:
                hit,loc,*_=sc.ray_cast(depsgraph,ray_origin,delta/distance,distance=max(0.,distance-tolerance))
                inside=not hit
            result.append((uv[0],uv[1],inside))
        return tuple(result)
    @staticmethod
    def project_file(path,points):
        """Project a saved original scene without constructing/resetting Scene."""
        path=Path(path).resolve()
        if Path(bpy.data.filepath).resolve()!=path:bpy.ops.wm.open_mainfile(filepath=str(path))
        return Scene.project(bpy.context.scene.camera,points)

    def export(self,name,camera,directory,background=None,*,native_optics=True):
        if isinstance(background,str) and background!="sky":
            from .mc_texture_data import native_palette,color_rgb
            background=color_rgb(native_palette()[background])
        directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
        bpy.context.view_layer.update();a.cull_internal_faces(self.cells)
        bpy.context.preferences.filepaths.save_version=0
        field=None
        if native_optics:
            self._prepare_optics()
            from .mc_physical_vector import configure_cycles,read_display_image
            sc=bpy.context.scene;sc.camera=camera;configure_cycles(sc)
            sc.use_nodes=False;sc.render.resolution_percentage=100
            sc.render.film_transparent=background!='sky'
            sc.render.image_settings.file_format='PNG';sc.render.image_settings.color_mode='RGBA'
            sc.render.filepath=str(directory/(name+'.png'))
            bpy.ops.wm.save_as_mainfile(filepath=str(directory/(name+'_source.blend')))
            bpy.ops.render.render(write_still=True)
            field=read_display_image(sc.render.filepath)
        else:bpy.ops.wm.save_as_mainfile(filepath=str(directory/(name+'_source.blend')))
        a.native_texels(self.objects,self.material_files,native_optics=native_optics)
        from .mc_physical_vector import export_physical
        return export_physical(name,camera,directory,background=background,render=True,native_field=field)
