from pathlib import Path
import os, json, shutil, zipfile
from functools import lru_cache
ROOT=Path(__file__).resolve().parents[1]
CONFIG_PATH=ROOT/'workspace.json'
CONFIG=json.loads(CONFIG_PATH.read_text(encoding='utf-8-sig')) if CONFIG_PATH.exists() else {}
def configured(key):
    value=os.environ.get('MCFIG_'+key.upper()) or CONFIG.get(key)
    return (ROOT/Path(value).expanduser()).resolve() if value else None

def discover_game():
    configured_root=configured('game_root')
    if configured_root is not None:return configured_root
    roots=[Path.home()/'.minecraft',Path.home()/'Library'/'Application Support'/'minecraft']
    if os.environ.get('APPDATA'):roots.insert(0,Path(os.environ['APPDATA'])/'.minecraft')
    return next((p for p in roots if (p/'versions').is_dir()),roots[0])

def executable(name):
    return name+'.exe' if os.name=='nt' else name

GAME_ROOT=discover_game()
@lru_cache(maxsize=None)
def client_version(jar):
    with zipfile.ZipFile(jar) as z:
        info=json.loads(z.read('version.json'))
        return info.get('id',info.get('name'))

def game_jars(root):
    versions={}
    def priority(path,version):
        return (path.stem!=version,not path.stem.startswith(version+'-'),str(path))
    for jar in sorted(set(root.glob('*/*.jar'))|set((root/'versions').glob('*/*.jar'))):
        try:
            with zipfile.ZipFile(jar) as z:
                if not any(n.startswith('assets/minecraft/blockstates/') for n in z.namelist()):continue
            version=client_version(jar)
            if version not in versions or priority(jar,version)<priority(versions[version],version):
                versions[version]=jar
        except (KeyError,OSError,zipfile.BadZipFile,ValueError):continue
    return versions

def pack_client_version(game,pack):
    info=pack/'packInfo.json'
    return _pack_client_version(game,info,info.stat().st_mtime_ns)

@lru_cache(maxsize=None)
def _pack_client_version(game,info,mtime):
    name=json.loads(info.read_text(encoding='utf8'))['version'].removeprefix('MC/')
    return client_version(next(p for p in (game/'versions'/name/(name+'.jar'),game/name/(name+'.jar')) if p.is_file()))

DEPENDENCIES=ROOT/'dependencies'
EXTERNAL=DEPENDENCIES/'External'
def discover_blender():
    path=configured('blender')
    if path is not None:return path
    candidates=sorted((DEPENDENCIES/'blender').glob('blender-*/'+executable('blender')),reverse=True)
    if candidates:return candidates[0]
    found=shutil.which('blender')
    if found:return Path(found)
    return DEPENDENCIES/'blender'/executable('blender')
BLENDER=discover_blender()
def discover_java():
    path=configured('java')
    if path is not None:return path
    candidates=[GAME_ROOT/'JAVA21'/'bin'/executable('java'),*sorted((DEPENDENCIES/'jdk').glob('*/bin/'+executable('java')),reverse=True)]
    if os.environ.get('JAVA_HOME'):candidates.insert(0,Path(os.environ['JAVA_HOME'])/'bin'/executable('java'))
    found=shutil.which('java')
    if found:candidates.append(Path(found))
    return next((p for p in candidates if p.with_name(executable('javac')).is_file()),candidates[0])
JAVA=discover_java()
JAVAC=JAVA.with_name(executable('javac'))
def discover_world():
    path=configured('world')
    if path is not None:return path
    world=GAME_ROOT/'world'
    if (world/'level.dat').is_file():return world
    saves=sorted(p.parent for p in (GAME_ROOT/'saves').glob('*/level.dat'))
    return saves[0] if len(saves)==1 else None
GAME_WORLD=discover_world()
TECTONIC=EXTERNAL/'publication_runtime'/executable('tectonic')
NODE=configured('node') or next(iter(sorted((DEPENDENCIES/'node').glob('node-*/'+executable('node')),reverse=True)),None) or next(iter(sorted((DEPENDENCIES/'node').glob('node-*/bin/node'),reverse=True)),None) or (Path(shutil.which('node')) if shutil.which('node') else None)
FONT_DIR=configured('font_dir') or EXTERNAL/'fonts'
_font_paths={}
def font_path(name):
    if name in _font_paths:return _font_paths[name]
    directories=[FONT_DIR,Path.home()/'.local/share/fonts',Path.home()/'.fonts',Path.home()/'Library/Fonts',Path('/Library/Fonts'),Path('/System/Library/Fonts'),Path('/usr/share/fonts'),Path('/usr/local/share/fonts')]
    if os.environ.get('WINDIR'):directories.insert(1,Path(os.environ['WINDIR'])/'Fonts')
    if os.environ.get('LOCALAPPDATA'):directories.insert(2,Path(os.environ['LOCALAPPDATA'])/'Microsoft/Windows/Fonts')
    for directory in directories:
        if (directory/name).is_file():
            _font_paths[name]=directory/name;return _font_paths[name]
    for directory in directories:
        if directory.is_dir():
            match=next(directory.rglob(name),None)
            if match:
                _font_paths[name]=match;return match
    return FONT_DIR/name
RECIPES=ROOT/'recipes'

ASSETS=ROOT/'assets'
NATIVE_ASSETS=ASSETS/'native'
LIGHTING=ASSETS/'lighting'
GAME_ASSETS=ASSETS/'game'
CACHE=ASSETS/'cache'
FIGURES=ROOT/'figures'
ASSET_STUDIES=FIGURES/'Asset_Studies'

ACL_PAPERS=FIGURES/'ACL_Paper_Figures'
ACL_SCENES=ACL_PAPERS/'Scenes'
ACL_DESIGN=ACL_PAPERS/'Paper_Design'
ACL_ATLAS=ACL_PAPERS/'Research_Atlas'

PAPER_REFERENCES=ROOT/'Paper_Figure_References'
