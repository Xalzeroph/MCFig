from mcfig.paths import NATIVE_ASSETS
from mcfig.paths import ROOT, GAME_ROOT
from pathlib import Path
import sys,bpy
from mathutils import Vector
r=ROOT;sys.path.insert(0,str(r))
from mcfig import mc_vector_core as mc
from mcfig import mc_native_assets as a
from mcfig.api import Scene
from mcfig.assets import icon_catalog
out=NATIVE_ASSETS/'Vector_Icons';out.mkdir(parents=True,exist_ok=True)
bpy.context.preferences.filepaths.save_version=0
version,icons=icon_catalog()
def state_for(name):
    return {'axis':'y'} if name.endswith('_log') else {'facing':'north','lit':'false'} if name=='furnace' else None
missing=[name for name in dict.fromkeys(icons.values()) if not (out/(name+'.pdf')).is_file()]
requests=[]
for name in missing:
    req={'kind':'block','id':'minecraft:'+name}
    state=state_for(name)
    if state: req['properties']=state
    requests.append(req)
a.prefetch_assets(requests,version=version)
for name in missing:
    state=state_for(name)
    builder=Scene()
    ob=a.append_asset(a.resolved_asset('block','minecraft:'+name,state,version=version),Vector((0,0,0)))
    builder.objects.append(ob)
    cam=builder.camera(Vector((10,-15,17)),(0,0,.5),256,256,orthographic=2)
    mc.fit_camera(cam,.04)
    builder.export(name,cam,out)
    print('NATIVE_3D_ICON',name,flush=True)
