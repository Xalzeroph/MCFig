"""Install project-local publication dependencies through the official CLI."""
from pathlib import Path
from mcfig.paths import EXTERNAL,BLENDER,NODE,TECTONIC,executable
import sys,subprocess,json,zipfile,tarfile,shutil,os
from mcfig.setup import release
from importlib import metadata
import bpy
root=EXTERNAL/'publication_runtime';root.mkdir(parents=True,exist_ok=True)
# Blender's embedded CPython, not the Windows system Python.
python=next(p for p in (Path(bpy.app.binary_path).parent/f'{bpy.app.version[0]}.{bpy.app.version[1]}'/'python'/'bin').glob('python*') if p.is_file() and p.name in ('python.exe',f'python{sys.version_info.major}.{sys.version_info.minor}'))
env=os.environ|{"PATH":str(NODE.parent)+os.pathsep+os.environ.get("PATH","")}
def run(args):subprocess.run(list(map(str,args)),check=True,env=env)
if subprocess.run([str(python),"-m","pip","--version"],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode:
    run([python,"-m","ensurepip"])
requirements={'uharfbuzz':'0.57.0','pypdf':'7.2.0','kiwisolver':'1.5.1'}
installed={d.metadata['Name'].lower():d.version for d in metadata.distributions(path=[str(root/'python')])}
needed=[f'{name}=={version}' for name,version in requirements.items() if installed.get(name)!=version]
if needed:run([python,'-m','pip','install','--disable-pip-version-check','--upgrade','--target',root/'python',*needed])
for directory,package,version in ((EXTERNAL/'font_tools','fonttools','4.69.1'),(EXTERNAL/'pdf_renderer','pypdfium2','5.15.2')):
    installed={d.metadata['Name'].lower():d.version for d in metadata.distributions(path=[str(directory)])}
    if installed.get(package)!=version:run([python,'-m','pip','install','--disable-pip-version-check','--upgrade','--target',directory,f'{package}=={version}'])
from shutil import which
npm=str(NODE.with_name('npm.cmd' if os.name=='nt' else 'npm'))
elk=root/'node_modules'/'elkjs'/'package.json'
if not elk.exists() or json.loads(elk.read_text())['version']!='0.12.2':
    run([npm,'install','--prefix',root,'--no-audit','--no-fund','--save-exact','elkjs@0.12.2'])
avoid=root/'node_modules'/'libavoid-js'/'package.json'
if not avoid.exists() or json.loads(avoid.read_text())['version']!='0.5.0-beta.8':run([npm,'install','--prefix',root,'--no-audit','--no-fund','--save-exact','libavoid-js@0.5.0-beta.8'])
print('LIBAVOID_VERSION',json.loads(avoid.read_text())['version'],flush=True)
if not TECTONIC.exists():
    version='0.16.9'
    name=f'tectonic-{version}-x86_64-pc-windows-msvc.zip' if os.name=='nt' else f'tectonic-{version}-x86_64-unknown-linux-gnu.tar.gz'
    tag='tectonic@'+version
    checksum='131a24604785a9600989a3d91225f597df52ac06f00aeffe86fd529f99ee5cdd' if os.name=='nt' else 'f3c825128095dc3399ea11c08c18035b33050a216930c295c79e8eb11bd21de4'
    archive=release('tectonic-typesetting/tectonic',tag,name,root/name,sha256=checksum)
    if archive.suffix=='.zip':
        with zipfile.ZipFile(archive) as z:
            member=next(n for n in z.namelist() if Path(n).name==executable('tectonic'))
            with z.open(member) as src,TECTONIC.open('wb') as dst:shutil.copyfileobj(src,dst)
    else:
        with tarfile.open(archive) as z:
            member=next(n for n in z.getmembers() if Path(n.name).name==executable('tectonic'))
            with z.extractfile(member) as src,TECTONIC.open('wb') as dst:shutil.copyfileobj(src,dst)
    (root/'tectonic-release.json').write_text(json.dumps({'tag':tag,'asset':name},indent=2))
    archive.unlink()
TECTONIC.chmod(0o755)
run([TECTONIC,'--version'])
print('PUBLICATION_RUNTIME_READY',root,flush=True)
