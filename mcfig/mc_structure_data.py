from mcfig.paths import NATIVE_ASSETS
from mcfig.paths import ROOT, GAME_ROOT
from pathlib import Path
import sqlite3,zipfile,json,collections,struct,io,gzip
from functools import lru_cache
from mcfig.resolve_mc_assets import active_version,request_key,resolve_batch
root=ROOT
database=NATIVE_ASSETS/'asset_catalog.sqlite'

class NBT:
    def __init__(self,b):self.f=io.BytesIO(gzip.decompress(b) if b[:2]==b'\x1f\x8b' else b)
    def read(self,n):return self.f.read(n)
    def num(self,fmt):return struct.unpack('>'+fmt,self.read(struct.calcsize(fmt)))[0]
    def string(self):return self.read(self.num('H')).decode('utf8','replace')
    def val(self,t):
        if t in (1,2,3,4,5,6):return self.num({1:'b',2:'h',3:'i',4:'q',5:'f',6:'d'}[t])
        if t==7:return self.read(self.num('i'))
        if t==8:return self.string()
        if t==9:
            k=self.num('B');return [self.val(k) for _ in range(self.num('i'))]
        if t==10:
            d={}
            while (k:=self.num('B')):n=self.string();d[n]=self.val(k)
            return d
        if t in (11,12):return [self.num('i' if t==11 else 'q') for _ in range(self.num('i'))]
        raise ValueError(t)
    def root(self):t=self.num('B');self.string();return self.val(t)

def state_request(state):
    req={'kind':'block','id':state['Name'] if 'Name' in state else state['id']}
    props=state.get('Properties',state.get('properties'))
    if props:req['properties']=props
    return req

def palettes(data):
    return data['palettes'] if 'palettes' in data else [data['palette']]

def source_templates(version=None):
    with sqlite3.connect(database) as db:
        # Prefer the original JAR containing blockstates over the server
        # resource archive; both may contain identical structure files.
        rows=db.execute("""WITH rank AS (SELECT source,count(*) AS n FROM resource WHERE kind='assets/blockstates' GROUP BY source) SELECT s.version,s.path,r.namespace,r.resource_id,r.member
        FROM resource r JOIN source s ON r.source=s.id LEFT JOIN rank ON rank.source=s.id
        WHERE s.kind='client_jar' AND r.kind IN ('data/structure','data/structures')
        AND r.member LIKE '%.nbt' AND (? IS NULL OR s.version=?)
        ORDER BY s.version,rank.n DESC,s.id""",(version,version))
        # Catalog is small; avoid per-resource filesystem extraction.
        seen=set()
        for v,path,ns,rid,member in rows:
            ident=ns+':'+rid[:-4];key=(v,ident)
            if key not in seen:
                seen.add(key);yield v,path,ident,member

def load_structure(identifier,version=None,palette=0):
    version=version or active_version()
    if ':' not in identifier:identifier='minecraft:'+identifier
    with sqlite3.connect(database) as db:
        row=db.execute("""SELECT source_path,member FROM structure WHERE version=? AND id=?""",(version,identifier)).fetchone()
    if not row:raise KeyError((version,identifier))
    with zipfile.ZipFile(row[0]) as z:data=NBT(z.read(row[1])).root()
    return data,palettes(data)[palette]

def index_structures():
    db=sqlite3.connect(database)
    db.execute('CREATE TABLE IF NOT EXISTS structure(version TEXT,id TEXT,source_path TEXT,member TEXT,size_json TEXT,palettes INTEGER,blocks INTEGER,entities INTEGER,block_entities INTEGER,status TEXT,PRIMARY KEY(version,id)) WITHOUT ROWID')
    db.execute('CREATE TABLE IF NOT EXISTS structure_state(version TEXT,id TEXT,palette INTEGER,state INTEGER,request TEXT,PRIMARY KEY(version,id,palette,state)) WITHOUT ROWID')
    counts=collections.Counter();requests={};errors=[]
    active=active_version()
    templates=list(source_templates())
    with db:
        db.execute('DELETE FROM structure_state');db.execute('DELETE FROM structure')
        for path,group in __import__('itertools').groupby(sorted(templates,key=lambda x:x[1]),key=lambda x:x[1]):
            with zipfile.ZipFile(path) as z:
                for v,_,ident,member in group:
                    try:
                        data=NBT(z.read(member)).root();ps=palettes(data);blocks=data['blocks']
                        requests_by_palette=[[state_request(state) for state in pal] for pal in ps]
                        counts[v,'templates']+=1;counts[v,'blocks']+=len(blocks);counts[v,'palettes']+=len(ps)
                        db.execute('INSERT INTO structure VALUES(?,?,?,?,?,?,?,?,?,?)',(v,ident,path,member,json.dumps(data['size']),len(ps),len(blocks),len(data.get('entities',[])),sum('nbt' in b for b in blocks),'parsed'))
                        for pi,pal in enumerate(requests_by_palette):
                            for i,req in enumerate(pal):
                                key=request_key(req,v)
                                db.execute('INSERT INTO structure_state VALUES(?,?,?,?,?)',(v,ident,pi,i,key))
                                if v==active:requests[key]=req
                    except Exception as e:errors.append((v,ident,str(e)))
    summary={'versions':{v:{k:n for (v2,k),n in counts.items() if v2==v} for v in sorted({v for v,k in counts})},'errors':errors,'active_version':active,'active_unique_states':len(requests)}
    existing={x[0] for x in db.execute('SELECT key FROM resolved')};db.close()
    print('STRUCTURES',summary['versions'],'ERROR_COUNT',len(errors),'ACTIVE_STATES',len(requests),flush=True)
    (NATIVE_ASSETS/'structure_catalog_summary.json').write_text(json.dumps(summary,indent=2),encoding='utf8')
    missing=[req for key,req in requests.items() if key not in existing]
    print('STRUCTURE_NEW_STATES',len(missing),flush=True)
    resolve_batch(missing,active)
    with sqlite3.connect(database) as db:
        stats=db.execute('SELECT COALESCE(r.status,"unresolved"),count(DISTINCT s.request) FROM structure_state s LEFT JOIN resolved r ON s.request=r.key WHERE s.version=? GROUP BY r.status',(active,)).fetchall()
    print('STRUCTURE_STATE_COVERAGE',stats,flush=True)
if __name__=='__main__':index_structures()
