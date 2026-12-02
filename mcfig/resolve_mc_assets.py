from mcfig.paths import EXTERNAL, NATIVE_ASSETS
from mcfig.paths import ROOT, GAME_ROOT, GAME_WORLD, JAVA, pack_client_version
from pathlib import Path
import sqlite3,json,subprocess,os,zipfile,itertools,collections
r=ROOT;out=NATIVE_ASSETS;ext=EXTERNAL
import hashlib,zlib
from contextlib import closing
def active_version():
    return pack_client_version(GAME_ROOT,ext/'resources'/'base_resource_pack')
def request_key(req,version):
    return json.dumps(dict(req,version=version),sort_keys=True,separators=(',',':'))
def get_cached(req,version=None):
    version=version or active_version()
    with closing(sqlite3.connect(out/'asset_catalog.sqlite')) as db:
        row=db.execute('SELECT status,data FROM resolved JOIN asset_payload USING(digest) WHERE key=?',(request_key(req,version),)).fetchone()
    if row is None:return None
    a=json.loads(zlib.decompress(row[1]));a['request']=req
    return row[0],a
def missing_requests(requests,version=None):
    """Query only indexed keys, without opening or decompressing cached payloads."""
    version=version or active_version()
    pending={request_key(q,version):q for q in requests}
    if not pending:return []
    with closing(sqlite3.connect(out/'asset_catalog.sqlite')) as db:
        keys=list(pending)
        # SQLite's compiled bind limit determines each query batch.
        limit=db.getlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER)
        for offset in range(0,len(keys),limit):
            group=keys[offset:offset+limit]
            for key, in db.execute('SELECT key FROM resolved WHERE key IN ('+','.join('?' for _ in group)+')',group):
                pending.pop(key)
    return list(pending.values())

def store(db,asset,version,status):
    a=dict(asset);req=a.pop('request')
    for m in a.get('models',[]):
        m.pop('id',None)
        for f in m.get('faces',[]):f.pop('texture',None)
    raw=json.dumps(a,sort_keys=True,separators=(',',':')).encode()
    digest=hashlib.sha256(raw).digest()
    db.execute('INSERT OR IGNORE INTO asset_payload VALUES(?,?)',(digest,zlib.compress(raw,6)))
    db.execute('INSERT OR REPLACE INTO resolved VALUES(?,?,?,?)',(request_key(req,version),req['kind'],status,digest))
def resolve_batch(q,version=None):
    version=version or active_version()
    if version!=active_version():raise ValueError('Select the matching MiEx resource pack before resolving assets')
    if not q:return
    if GAME_WORLD is None:raise RuntimeError('Choose a Minecraft world with mcfig setup --world PATH')
    # Keep the existing MiEx protocol and transactional batch commits.
    cmds=[{'command':'loadWorld','world':str(GAME_WORLD),'loadWorldResourcePacks':False}]+[{'command':'resolveAssets','assets':q[i:i+64]} for i in range(0,len(q),64)]+[{'command':'quit'}]
    import tempfile
    with tempfile.NamedTemporaryFile(mode='w',encoding='utf8',prefix='resolve_',suffix='.json',dir=out,delete=False) as f:
        json.dump(cmds,f);path=Path(f.name)
    env=os.environ|{'MIEX_MINECRAFT_ROOT_DIR':str(GAME_ROOT),'MIEX_OFFLINE_MODE':'1','MIEX_SKIP_WORLD_RESOURCEPACK_CHECK':'1'}
    cp=os.pathsep.join(str(x) for x in (ext/'asset_cli',ext/'MiEx.jar'))
    command=[str(JAVA),'-cp',cp,'AssetCLI','-cli','-commandFile',str(path)]
    counts={}
    try:
        with closing(sqlite3.connect(out/'asset_catalog.sqlite')) as db, (out/'asset_resolve.log').open('w',encoding='utf8') as log:
            with subprocess.Popen(command,cwd=ext,env=env,stdout=subprocess.PIPE,stderr=log,encoding='utf8',errors='replace') as p:
                for line in p.stdout:
                    if not line.startswith('[COMMAND] '):
                        log.write(line);continue
                    d=json.loads(line[10:])
                    for a in d.get('assets',[]):
                        req=a['request'];kind=req['kind'];status=a['status']
                        if status=='success' and not any(m.get('faces') for m in a['models']) and not a.get('air'):status='empty'
                        if status=='success' and any(not f.get('texturePath') for m in a['models'] for f in m.get('faces',[])):status='missing_texture'
                        store(db,a,version,status)
                        counts[kind,status]=counts.get((kind,status),0)+1
                    if 'assets' in d:
                        db.commit()
                        print('RESOLVED',sum(counts.values()),counts,flush=True)
                code=p.wait()
                if code:raise subprocess.CalledProcessError(code,command)
    finally:path.unlink(missing_ok=True)
    print('SUMMARY',counts,flush=True)


def main():
    db=sqlite3.connect(out/'asset_catalog.sqlite')
    pack=ext/'resources'/'base_resource_pack'
    # Resolve requested visual models against the active resource pack in one JVM.
    # Enumerate only original client entries for the matching game version.
    game_version=active_version()
    sid=db.execute("SELECT source.id FROM source JOIN resource ON source.id=resource.source WHERE source.kind='client_jar' AND version=? AND resource.kind='assets/blockstates' GROUP BY source.id ORDER BY count(*) DESC LIMIT 1",(game_version,)).fetchone()
    def names(kind):
     return [ns+':'+str(Path(n).with_suffix('')).replace('\\','/') for ns,n in db.execute('SELECT namespace,resource_id FROM resource WHERE source=? AND kind=? AND resource_id LIKE "%.json" ORDER BY resource_id',(sid[0],kind))]
    q=[{'kind':'block','id':id} for id in names('assets/blockstates')]
    q.extend({'kind':'item','id':id,'display':'gui'} for id in names('assets/models/item'))
    # Enumerate explicit visual variants, plus combinations of the properties
    # referenced by multipart selectors. Runtime state combinations not affecting
    # model selectors are deliberately not multiplied into the catalog.
    src=db.execute("SELECT path FROM source WHERE id=?",sid).fetchone()[0]
    defaults=json.loads((pack/'translation'/'minecraft'/'java'/'miex_general_block_properties.json').read_text(encoding='utf8'))
    def conditions(node,domain):
        if not isinstance(node,dict):return
        for k,v in node.items():
            if k in ('AND','OR'):
                for x in v:conditions(x,domain)
            else:domain[k].update(str(v).split('|'))
    with zipfile.ZipFile(src) as z:
        for ns,member in db.execute("SELECT namespace,member FROM resource WHERE source=? AND kind='assets/blockstates' AND member LIKE '%.json'",sid):
            data=json.loads(z.read(member));id=ns+':'+member.split('/blockstates/',1)[1][:-5]
            for variant in data.get('variants',{}):
                props=dict(part.split('=',1) for part in variant.split(',') if '=' in part)
                if props:q.append({'kind':'block','id':id,'properties':props})
            if 'multipart' in data:
                domain=collections.defaultdict(set)
                for part in data['multipart']:conditions(part.get('when',{}),domain)
                keys=sorted(domain)
                for k in keys:
                    values=domain[k]
                    if values&{'true','false'}:values.update(('true','false'))
                    else:
                        for x in defaults.get(k,[]):
                            if x in values or (x=='none' and values&{'low','tall','side','up'}):values.add(x)
                for values in itertools.product(*(sorted(domain[k]) for k in keys)):
                    if keys:q.append({'kind':'block','id':id,'properties':dict(zip(keys,values))})
    q.extend({'kind':'entity','id':'minecraft:'+p.stem} for p in (pack/'builtins'/'minecraft'/'entities').glob('*.json'))
    
    allq={request_key(req,game_version):req for req in q}
    existing={x[0] for x in db.execute('SELECT key FROM resolved')}
    q=[req for k,req in allq.items() if k not in existing]
    print('CATALOG_REQUESTS',len(allq),'NEW_REQUESTS',len(q),flush=True)
    db.close()
    resolve_batch(q,game_version)

if __name__=='__main__':main()
