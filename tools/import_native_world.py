from mcfig.paths import EXTERNAL, NATIVE_ASSETS
from mcfig.paths import ROOT, GAME_ROOT, GAME_WORLD, JAVA
from pathlib import Path
import subprocess,json,os,argparse
root=ROOT;ext=EXTERNAL
parser=argparse.ArgumentParser()
parser.add_argument('--output',type=Path,default=NATIVE_ASSETS)
args=parser.parse_args()
out=args.output.resolve();out.mkdir(exist_ok=True,parents=True)
config=ext/'resources'/'base_resource_pack'/'miex_config.json'
settings=json.loads(config.read_text(encoding='utf8'))
settings.update(calculateCornerUVs=True,subdivideModelsForCorners=True)
config.write_text(json.dumps(settings,indent=2,ensure_ascii=False),encoding='utf8')
env=os.environ|{'MIEX_MINECRAFT_ROOT_DIR':str(GAME_ROOT),'MIEX_OFFLINE_MODE':'1','MIEX_SKIP_WORLD_RESOURCEPACK_CHECK':'1'}
commands=[{'command':'updateBaseResourcePack','version':'MC/1.20.1-Fabric 0.18.4'},{'command':'loadWorld','world':str(GAME_WORLD),'loadWorldResourcePacks':False},{'command':'applyExportSettings','settings':{'exportRegions':{'Region 1':{'name':'Region 1','minX':-6,'maxX':5,'minY':68,'maxY':86,'minZ':-6,'maxZ':5,'offsetX':0,'offsetY':68,'offsetZ':0,'enableLOD':False}},'runOptimiser':True,'removeCaves':False}},{'command':'getExportSettings'},{'command':'export','path':str(out/'world.usda')},{'command':'quit'}]
f=out/'commands.json';f.write_text(json.dumps(commands),encoding='utf8')
with (out/'miex.log').open('w',encoding='utf8') as log:
 p=subprocess.run([str(JAVA),'-jar',str(ext/'MiEx.jar'),'-cli','-commandFile',str(f)],cwd=ext,env=env,stdout=log,stderr=subprocess.STDOUT)
print('Miex exit',p.returncode,flush=True)
for l in (out/'miex.log').read_text(encoding='utf8',errors='replace').splitlines():
 if l.startswith('[COMMAND]'):print(l[:600])
print([(p.name,p.stat().st_size) for p in out.iterdir()])
