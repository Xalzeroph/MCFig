"""Publication engines, used by the existing native PDF compositor."""
from pathlib import Path
from .paths import EXTERNAL,ROOT,TECTONIC,NODE
import sys,subprocess,json,io,zlib,hashlib
from functools import lru_cache
RUNTIME=EXTERNAL/'publication_runtime'
sys.path.insert(0,str(RUNTIME/'python'))

def elk_layout(graph):return _elk_layout(json.dumps(graph,sort_keys=True))

@lru_cache(maxsize=64)
def _elk_layout(source):
    result=subprocess.run([str(NODE),str(ROOT/'mcfig'/'elk_layout.cjs'),str(RUNTIME)],
                          input=source,text=True,capture_output=True,check=True,encoding='utf8')
    return json.loads(result.stdout)

def avoid_routes(rectangles,edges,clearance):
    source=json.dumps(dict(rectangles=rectangles,edges=edges,clearance=clearance))
    result=subprocess.run([str(NODE),str(ROOT/'mcfig'/'avoid_routes.mjs'),str(RUNTIME)],
                          input=source,text=True,capture_output=True,check=True,encoding='utf8')
    return json.loads(result.stdout)

def compile_tex(path):
    path=Path(path).resolve()
    subprocess.run([str(TECTONIC),str(path),'--keep-logs'],cwd=path.parent,check=True)
    return path.with_suffix('.pdf')

def external_pdf(path):
    """Import an external unrotated PDF first page as a reusable Form."""
    from pypdf import PdfReader
    from pypdf.generic import IndirectObject,DictionaryObject,ArrayObject,StreamObject
    reader=PdfReader(path);page=reader.pages[0]
    ids={};objects={}
    def serialize(v):
        if isinstance(v,IndirectObject):
            k=(v.idnum,v.generation)
            if k not in ids:
                i=len(ids)+1;ids[k]=i;objects[i]=b''
                objects[i]=serialize(v.get_object())
            return f'{ids[k]} 0 R'.encode()
        if isinstance(v,StreamObject):
            data=v._data
            header=b'<< '+b' '.join(serialize(k)+b' '+serialize(val) for k,val in v.items() if str(k)!='/Length')
            return header+f' /Length {len(data)} >>\nstream\n'.encode()+data+b'\nendstream'
        if isinstance(v,DictionaryObject):
            return b'<< '+b' '.join(serialize(k)+b' '+serialize(val) for k,val in v.items())+b' >>'
        if isinstance(v,ArrayObject):return b'[ '+b' '.join(map(serialize,v))+b' ]'
        out=io.BytesIO();v.write_to_stream(out);return out.getvalue()
    box=page.mediabox;w,h=float(box.width),float(box.height)
    content=page.get_contents().get_data()
    content=f'q 1 0 0 1 {-float(box.left)} {-float(box.bottom)} cm\n'.encode()+content+b'\nQ\n'
    resources=serialize(page['/Resources'])
    return w,h,zlib.compress(content,9),resources,objects

def formula_pdf(formula,preamble='',size=11):
    source=(r'\documentclass[border=0pt]{standalone}'+'\n'+r'\usepackage{amsmath,amssymb}'+'\n'+preamble+'\n'+
            r'\begin{document}\fontsize{'+str(size*72.27/72)+'}{'+str(size*1.4)+r'}\selectfont $\displaystyle '+formula+r'$\end{document}'+'\n')
    root=RUNTIME/'formula_cache';root.mkdir(parents=True,exist_ok=True)
    path=root/(hashlib.sha256(source.encode()).hexdigest()+'.tex')
    if not path.with_suffix('.pdf').exists():
        path.write_text(source,encoding='utf8');compile_tex(path)
    return path.with_suffix('.pdf')
