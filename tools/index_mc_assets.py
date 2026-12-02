from mcfig.paths import EXTERNAL, NATIVE_ASSETS
from mcfig.paths import ROOT, GAME_ROOT
"""Index original visual/data resources without unpacking duplicate client JARs."""
from pathlib import Path
import json,zipfile,sqlite3,hashlib,collections
root=ROOT; mc=GAME_ROOT; out=NATIVE_ASSETS;out.mkdir(parents=True,exist_ok=True)
catalog=out/'asset_catalog.sqlite'
initial=not catalog.is_file()
working=catalog.with_suffix('.sqlite.part') if initial else catalog
if initial:working.unlink(missing_ok=True)
db=sqlite3.connect(working)
db.executescript('BEGIN IMMEDIATE; DROP TABLE IF EXISTS resource; DROP TABLE IF EXISTS source; CREATE TABLE source(id INTEGER PRIMARY KEY,version TEXT,path TEXT,sha256 TEXT UNIQUE,kind TEXT); CREATE TABLE resource(source INTEGER,namespace TEXT,kind TEXT,resource_id TEXT,member TEXT,size INTEGER,PRIMARY KEY(source,member)); CREATE INDEX lookup ON resource(kind,namespace,resource_id,source);')
def classify(n):
 p=n.split('/')
 if len(p)<4 or p[0] not in ('assets','data'):return None
 ns=p[1];kind=p[0]+'/'+p[2];parts=p[3:]
 if p[2] in ('models','textures','worldgen') and len(parts)>1:kind+='/'+parts.pop(0)
 return ns,kind,'/'.join(parts),n
def add(path,version,sha,kind,entries):
 sid=db.execute('INSERT INTO source(version,path,sha256,kind) VALUES(?,?,?,?)',(version,str(path),sha,kind)).lastrowid
 db.executemany('INSERT INTO resource VALUES(?,?,?,?,?,?)',((sid,*c,size) for n,size in entries if (c:=classify(n))))
seen=set()
for path in sorted(set(mc.glob('*/*.jar'))|set((mc/'versions').glob('*/*.jar'))):
 try:
  with zipfile.ZipFile(path) as z:
   ns=z.namelist()
   if 'version.json' not in ns or not any(n.startswith('assets/minecraft/') for n in ns):continue
   v=json.loads(z.read('version.json'));version=v.get('id',v.get('name',path.stem))
   with path.open('rb') as f:sha=hashlib.file_digest(f,'sha256').hexdigest()
   if sha in seen:continue
   seen.add(sha);add(path,version,sha,'client_jar',((i.filename,i.file_size) for i in z.infolist() if not i.is_dir()))
 except (OSError,zipfile.BadZipFile,ValueError):continue
pack=EXTERNAL/'resources'/'base_resource_pack'
info=json.loads((pack/'packInfo.json').read_text(encoding='utf8'))
add(pack,info['version'],'miex-base:'+info['version'],'miex_pack',((p.relative_to(pack).as_posix(),p.stat().st_size) for p in pack.rglob('*') if p.is_file()))
# Extra MiEx builtins include real entity and block handlers; index them without copying.
sid=db.execute('SELECT id FROM source WHERE kind="miex_pack"').fetchone()[0]
rows=[]
for p in (pack/'builtins').rglob('*'):
 if not p.is_file():continue
 n=p.relative_to(pack).as_posix();_,ns,k,*a=n.split('/')
 rows.append((sid,ns,'builtins/'+k,'/'.join(a),n,p.stat().st_size))
db.executemany('INSERT INTO resource VALUES(?,?,?,?,?,?)',rows)
# MCprep collection libraries and texture/animation assets, not fake game IDs.
rig=EXTERNAL/'MCprep'/'MCprep_addon'/'MCprep_resources'
sid=db.execute('INSERT INTO source(version,path,sha256,kind) VALUES(?,?,?,?)',('3.6.3',str(rig),'mcprep-3.6.3','mcprep')).lastrowid
db.executemany('INSERT INTO resource VALUES(?,?,?,?,?,?)',((sid,'mcprep','mcprep/'+p.relative_to(rig).parts[0],p.relative_to(rig).as_posix(),p.relative_to(rig).as_posix(),p.stat().st_size) for p in rig.rglob('*') if p.is_file()))
db.execute('CREATE TABLE IF NOT EXISTS asset_payload(digest BLOB PRIMARY KEY,data BLOB NOT NULL) WITHOUT ROWID')
db.execute('CREATE TABLE IF NOT EXISTS resolved(key TEXT PRIMARY KEY,kind TEXT NOT NULL,status TEXT NOT NULL,digest BLOB NOT NULL REFERENCES asset_payload(digest)) WITHOUT ROWID')
db.commit()
report={'sources':[dict(zip(('version','kind','count'),x)) for x in db.execute('SELECT version,source.kind,count(*) FROM source JOIN resource ON source.id=resource.source GROUP BY source.id')],'categories':dict(db.execute('SELECT resource.kind,count(*) FROM resource GROUP BY resource.kind')),'total':db.execute('SELECT count(*) FROM resource').fetchone()[0]}
(out/'asset_catalog_summary.json').write_text(json.dumps(report,indent=2),encoding='utf8')
db.close()
if initial:working.replace(catalog)
print(json.dumps(report,indent=2),flush=True)
