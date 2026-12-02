"""Project-local deployment, using the production resource and CLI owners."""
from pathlib import Path
import hashlib,json,os,platform,shutil,subprocess,sys,tarfile,tempfile,urllib.request,zipfile
from concurrent.futures import ThreadPoolExecutor
from urllib.error import HTTPError, URLError
from .paths import ROOT,CONFIG_PATH,CONFIG,DEPENDENCIES,EXTERNAL,NATIVE_ASSETS,LIGHTING,game_jars,pack_client_version

BLENDER_VERSION='4.5.15'
MIEX_TAG='v2.0.0.experimental-34'
MIEX_SHA256='e4951d44116fd2d90c14f52643b7cd66ddd7f64ac108b8a16705b379672de707'
MCPREP_TAG='3.6.3'
MCPREP_SHA256='8141c5ac003d14d90170a86f0313fb5938dbe171ac5085a65ebe638ec914030e'
# Upstream VNR predates GitHub release digests; pin the downloaded release bytes.
VNR_SHA256='c4accdca72b5a931b033604474ede81af621dbbee4d10dcc3b76a930d8ec4843'
GAME_MODEL_VERSION='1.20.1'
GAME_GUI_VERSION='1.21.5'

def request(url,headers=None):
    return urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'MCFig-Setup/1.0',**(headers or {})}),timeout=120)

def download(url,target,*,sha256=None):
    target=Path(target);target.parent.mkdir(parents=True,exist_ok=True)
    if target.is_file() and (not sha256 or digest(target)==sha256):return target
    partial=target.with_suffix(target.suffix+'.part')
    print('DOWNLOAD',url,flush=True)
    for attempt in range(3):
        try:
            offset=partial.stat().st_size if partial.is_file() and sha256 else 0
            if offset and digest(partial)==sha256:
                partial.replace(target);return target
            headers={'Range':f'bytes={offset}-'} if offset else {}
            with request(url,headers) as src:
                append=offset and src.status==206 and src.headers.get('Content-Range','').startswith(f'bytes {offset}-')
                if src.status==206 and not append:
                    partial.unlink(missing_ok=True)
                    raise OSError('Unexpected partial response')
                with partial.open('ab' if append else 'wb') as dst:
                    shutil.copyfileobj(src,dst,1024*1024)
            total=src.headers.get('Content-Range','').rsplit('/',1)[-1] if append else src.headers.get('Content-Length','')
            size=partial.stat().st_size
            if total.isdigit() and size!=int(total):
                if size>int(total):partial.unlink(missing_ok=True)
                raise OSError('Incomplete release archive')
            if sha256 and digest(partial)!=sha256:
                partial.unlink(missing_ok=True)
                raise OSError('Corrupt release archive')
            partial.replace(target);return target
        except (OSError,URLError) as error:
            if isinstance(error,HTTPError):
                if error.code==416:
                    partial.unlink(missing_ok=True)
                elif error.code not in (408,429,500,502,503,504):raise
            if attempt==2:raise
            print('RETRY_DOWNLOAD',url,str(error),flush=True)

def digest(path):
    with Path(path).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def extract(archive,target):
    target.mkdir(parents=True,exist_ok=True)
    if zipfile.is_zipfile(archive):
        with zipfile.ZipFile(archive) as z:
            for member in z.infolist():
                if not (target/member.filename).resolve().is_relative_to(target.resolve()):
                    raise RuntimeError('Archive path escapes destination')
            z.extractall(target)
    else:
        with tarfile.open(archive) as z:z.extractall(target,filter='data')

def release(repo,tag,filename,target,*,sha256):
    # Immutable versioned release URL; no GitHub REST quota is needed during installation.
    from urllib.parse import quote
    return download('https://github.com/'+repo+'/releases/download/'+quote(tag,safe='')+'/'+quote(filename),target,sha256=sha256)

def run(args,**kw):
    subprocess.run([str(x) for x in args],check=True,**kw)

def install_blender():
    root=DEPENDENCIES/'blender'
    system=platform.system();machine=platform.machine().lower()
    if system=='Windows' and machine in ('amd64','x86_64'):
        name=f'blender-{BLENDER_VERSION}-windows-x64.zip'
        binary=root/name.removesuffix('.zip')/'blender.exe'
    elif system=='Linux' and machine in ('amd64','x86_64'):
        name=f'blender-{BLENDER_VERSION}-linux-x64.tar.xz'
        binary=root/name.removesuffix('.tar.xz')/'blender'
    else:raise RuntimeError('Install Blender 4.5 LTS for your platform and pass --blender PATH')
    base='https://download.blender.org/release/Blender4.5/'
    if not binary.exists():
        with request(base+f'blender-{BLENDER_VERSION}.sha256') as f:checks=f.read().decode().splitlines()
        expected=next(line.split()[0] for line in checks if line.split()[-1].lstrip('*')==name)
        extract(download(base+name,DEPENDENCIES/'downloads'/name,sha256=expected),root)
    return binary

def install_node():
    version='22.22.1'
    system=platform.system();machine=platform.machine().lower()
    if machine not in ('amd64','x86_64') or system not in ('Windows','Linux'):
        raise RuntimeError('Install Node.js LTS for your platform first')
    arch='win-x64' if system=='Windows' else 'linux-x64'
    folder=f'node-v{version}-{arch}';name=folder+('.zip' if system=='Windows' else '.tar.xz')
    root=DEPENDENCIES/'node';base=f'https://nodejs.org/dist/v{version}/'
    binary=root/folder/('node.exe' if system=='Windows' else 'bin/node')
    if binary.is_file():return binary
    with request(base+'SHASUMS256.txt') as f:expected=next(x.split()[0] for x in f.read().decode().splitlines() if x.split()[-1]==name)
    extract(download(base+name,DEPENDENCIES/'downloads'/name,sha256=expected),root)
    return binary

def install_java():
    system=platform.system();machine=platform.machine().lower()
    if machine not in ('amd64','x86_64') or system not in ('Windows','Linux'):
        raise RuntimeError('Install JDK 21 for your platform first')
    os_name='windows' if system=='Windows' else 'linux'
    url=f'https://api.adoptium.net/v3/assets/latest/21/hotspot?architecture=x64&image_type=jdk&os={os_name}&vendor=eclipse'
    root=DEPENDENCIES/'jdk'
    binary='java.exe' if system=='Windows' else 'java'
    for java in sorted(root.glob('*/bin/'+binary),reverse=True):
        if java.with_name('javac.exe' if system=='Windows' else 'javac').is_file():return java
    with request(url) as f:package=json.load(f)[0]['binary']['package']
    extract(download(package['link'],DEPENDENCIES/'downloads'/package['name'],sha256=package['checksum']),root)
    binary='java.exe' if system=='Windows' else 'java'
    return next(p for p in sorted(root.glob('*/bin/'+binary),reverse=True) if p.with_name('javac.exe' if system=='Windows' else 'javac').is_file())

def install_fonts(target):
    from .paths import font_path
    families=[
      ('https://github.com/liberation-fonts/liberation-fonts/releases/download/2.1.5/liberation-fonts-ttf-2.1.5.tar.gz',('LiberationSans-Regular.ttf','LiberationSans-Bold.ttf','LiberationSans-Italic.ttf','LiberationSans-BoldItalic.ttf')),
      ('https://github.com/dejavu-fonts/dejavu-fonts/releases/download/version_2_37/dejavu-fonts-ttf-2.37.tar.bz2',('DejaVuMathTeXGyre.ttf',)),
    ]
    for url,names in families:
        if all(font_path(n).is_file() or (target/n).is_file() for n in names):continue
        archive=download(url,DEPENDENCIES/'downloads'/url.rsplit('/',1)[-1])
        with tempfile.TemporaryDirectory(dir=DEPENDENCIES) as tmp:
            folder=Path(tmp);extract(archive,folder);target.mkdir(parents=True,exist_ok=True)
            for name in names:
                if not (target/name).is_file() and not font_path(name).is_file():
                    shutil.copyfile(next(folder.rglob(name)),target/name)
    fonts=json.loads((ROOT/'mcfig'/'styles.json').read_text(encoding='utf8'))['editorial']['fonts']
    missing=sorted({name for names in fonts.values() for name in names if not font_path(name).is_file() and not (target/name).is_file()})
    if missing:print('VENUE_FONT_FILES_NOT_INSTALLED',', '.join(missing),flush=True)

def install_assets(reuse):
    def need(path,action):
        if not path.exists():
            if reuse:raise RuntimeError('Missing dependency: '+str(path))
            action()
    mcprep=EXTERNAL/'MCprep'/'MCprep_addon'/'MCprep_resources'
    def install_mcprep():
        name=f'MCprep_addon_{MCPREP_TAG}.zip'
        archive=release('Moo-Ack-Productions/MCprep',MCPREP_TAG,name,DEPENDENCIES/'downloads'/name,sha256=MCPREP_SHA256)
        extract(archive,EXTERNAL/'MCprep')
    pack=EXTERNAL/'Vanilla-Normals-Renewed-1.20.zip'
    jobs=[(EXTERNAL/'MiEx.jar',lambda:release('BramStoutProductions/MiEx',MIEX_TAG,'MiEx.jar',EXTERNAL/'MiEx.jar',sha256=MIEX_SHA256)),
          (mcprep,install_mcprep),
          (pack,lambda:release('Poudingue/Vanilla-Normals-Renewed','1.20','VNR-1.20.0.zip',pack,sha256=VNR_SHA256))]
    with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
        for job in [pool.submit(need,path,action) for path,action in jobs]:job.result()
    if not mcprep.is_dir():raise RuntimeError('Unexpected MCprep archive layout')

def miex_commands(java,game,commands):
    EXTERNAL.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w',encoding='utf8',suffix='.json',dir=EXTERNAL,delete=False) as f:
        json.dump([*commands,{'command':'quit'}],f);path=Path(f.name)
    env=os.environ|{'MIEX_MINECRAFT_ROOT_DIR':str(game),'MIEX_OFFLINE_MODE':'1','MIEX_SKIP_WORLD_RESOURCEPACK_CHECK':'1'}
    try:
        result=subprocess.run([str(java),'-jar',str(EXTERNAL/'MiEx.jar'),'-cli','-commandFile',str(path)],cwd=EXTERNAL,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,encoding='utf8',errors='replace',check=True)
        responses=[json.loads(line[10:]) for line in result.stdout.splitlines() if line.startswith('[COMMAND] ')]
        errors=[r for r in responses if r.get('status')=='error']
        if errors:raise RuntimeError(str(errors))
        return responses
    finally:path.unlink(missing_ok=True)

def setup_workspace(args):
    from . import paths
    scratch=DEPENDENCIES/'temp';scratch.mkdir(parents=True,exist_ok=True)
    os.environ.setdefault('PIP_CACHE_DIR',str(DEPENDENCIES/'pip-cache'))
    os.environ.setdefault('npm_config_cache',str(DEPENDENCIES/'npm-cache'))
    os.environ.update(TEMP=str(scratch),TMP=str(scratch),TMPDIR=str(scratch))
    tempfile.tempdir=str(scratch)
    game=(args.game_root or paths.GAME_ROOT).expanduser().resolve()
    world=args.world or (paths.configured('world') if game==paths.GAME_ROOT else None) or (game/'world' if (game/'world'/'level.dat').is_file() else None)
    if world is None:
        saves=sorted(p.parent for p in (game/'saves').glob('*/level.dat'))
        world=saves[0] if len(saves)==1 else None
    if world is None or not (world/'level.dat').is_file():
        raise SystemExit('Minecraft Java world required: mcfig setup --game-root PATH --world PATH (a local singleplayer save or server world)')
    versions=game_jars(game)
    missing={GAME_MODEL_VERSION,GAME_GUI_VERSION}-versions.keys()
    if missing:raise SystemExit('Install these Minecraft Java client versions in the selected launcher first: '+', '.join(sorted(missing)))
    java=args.java or paths.configured('java') or (game/'JAVA21'/'bin'/paths.executable('java') if (game/'JAVA21'/'bin'/paths.executable('java')).is_file() else paths.JAVA)
    java=java.expanduser().resolve()
    if not java.is_file() or not java.with_name(paths.executable('javac')).is_file():
        if args.reuse_only or args.java:raise SystemExit('Install JDK 21 and pass --java PATH_TO_JAVA or set JAVA_HOME.')
        java=install_java()
    node=paths.NODE
    if node is None or not node.is_file():
        if args.reuse_only:raise SystemExit('Node.js is missing')
        node=install_node()
    if not node.with_name('npm.cmd' if os.name=='nt' else 'npm').exists():
        raise SystemExit('Install Node.js LTS including npm.')
    blender=(args.blender or paths.BLENDER).expanduser().resolve()
    if not blender.is_file():
        if args.reuse_only or args.blender:raise SystemExit('Blender executable not found: '+str(blender))
        blender=install_blender()
    # Local config is not a distributable source file. All subsequent workers reload it.
    config=dict(CONFIG,game_root=str(game),world=str(world.resolve()),blender=str(blender),java=str(java),node=str(node))
    if args.font_dir:config['font_dir']=str(args.font_dir.expanduser().resolve())
    CONFIG_PATH.write_text(json.dumps(config,indent=2)+'\n',encoding='utf8')
    EXTERNAL.mkdir(parents=True,exist_ok=True)
    install_assets(args.reuse_only)
    base_pack=EXTERNAL/'resources'/'base_resource_pack'
    if not (base_pack/'packInfo.json').is_file() or pack_client_version(game,base_pack)!=GAME_MODEL_VERSION:
        if args.reuse_only:raise RuntimeError('MiEx base resource pack is missing')
        response=miex_commands(java,game,[{'command':'getMinecraftVersions'}])
        available=next(r['versions'] for r in response if 'versions' in r)
        from urllib.parse import unquote,urlparse
        selected_jar=versions[GAME_MODEL_VERSION]
        def matches(r):
            candidate=unquote(urlparse(r.get('path','')).path)
            if os.name=='nt':candidate=candidate.lstrip('/')
            return Path(candidate).resolve()==selected_jar.resolve()
        candidates=[r for r in available if matches(r)]
        if not candidates:raise RuntimeError('MiEx cannot discover Minecraft '+GAME_MODEL_VERSION)
        selected=next((r for r in candidates if r['name']=='MC/'+GAME_MODEL_VERSION),candidates[0])
        miex_commands(java,game,[{'command':'updateBaseResourcePack','version':selected['name']}])
    source=ROOT/'tools'/'asset_cli'/'AssetCLI.java'
    classes=EXTERNAL/'asset_cli';classes.mkdir(parents=True,exist_ok=True)
    if not (classes/'AssetCLI.class').is_file() or (classes/'AssetCLI.class').stat().st_mtime<source.stat().st_mtime:
        run([java.with_name(paths.executable('javac')),'-encoding','UTF-8','-cp',EXTERNAL/'MiEx.jar','-d',classes,source])
    for name in ('selection.json','minecraft_paper_lighting.blend'):
        if not (LIGHTING/name).is_file():raise RuntimeError('Missing project-authored lighting asset: '+name)
    if not args.reuse_only:
        run([sys.executable,'-m','mcfig','tool','bootstrap_publication'],cwd=ROOT)
        install_fonts(Path(config.get('font_dir',str(paths.FONT_DIR))))
    catalog=NATIVE_ASSETS/'asset_catalog.sqlite'
    if not catalog.is_file():
        run([sys.executable,'-m','mcfig','tool','index_mc_assets'],cwd=ROOT)
    # Preserve the existing asset catalog; on-demand model resolution is the only cache authority.
    from .assets import icon_catalog
    _,icons=icon_catalog()
    if any(not (NATIVE_ASSETS/'Vector_Icons'/(name+'.pdf')).is_file() for name in set(icons.values())):
        run([sys.executable,'-m','mcfig','run','assets/build_vector_icons'],cwd=ROOT)
    run([sys.executable,'-m','mcfig','doctor'],cwd=ROOT)
    print('MCFIG_SETUP_READY',flush=True)
    return 0

