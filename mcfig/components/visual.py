"""Independent reusable components; every shape uses the native PDF compositor."""
from ..mc_texture_data import native_palette,contrast_ratio,editorial_palette_spec
C=native_palette()

from dataclasses import dataclass
from pathlib import Path
from functools import lru_cache
import math
from ..layout import Rect,ordered_centers
from .base import route,sprite,ink,muted,teal,blue,warm
from .art import gradient
from .publication import surface,overlay_label

@dataclass(frozen=True,slots=True)
class View:
    path:Path
    crop:tuple|str|None=None
    fill:bool=False
    def _source(self,p):
        key=p.add_pdf(self.path) if Path(self.path).suffix.lower()=='.pdf' else p.add_image(self.path)
        _,w,h,*_=p.forms[key]
        crop=self.crop
        if isinstance(crop,str):
            path=Path(self.path)
            crop=_support_crop(path,path.stat().st_mtime_ns,crop)
        return key,(crop or (0,0,w,h))
    def draw(self,p,r):
        key,crop=self._source(p)
        return p.place(key,*r.args(),crop=crop,fill=self.fill)
    def detail(self,p,parent,box,target,*,color=teal,leader=True,via=()):
        """Magnify the same source region; retain exact source geometry and identity."""
        key,_=self._source(p)
        region=parent.region(box);crop=parent.source_region(box)
        target=target.fit((crop[2]-crop[0])/(crop[3]-crop[1]))
        # Highlight frame surrounds, but does not mask, the original geometry.
        route(p,[(region.x,region.y),(region.x+region.w,region.y),
                 (region.x+region.w,region.y+region.h),(region.x,region.y+region.h),(region.x,region.y)],
              color,.8,head=False)
        if leader:route(p,[region.port(via[0] if via else target.center),*via,target.port(via[-1] if via else region.center)],color,.65,head=False)
        body=p.frame('neutral',*target.args())
        placement=p.place(key,*body.args(),crop=crop)
        return placement
    def free_rect(self,placement,width,height,preferred,*,clearance=0):
        from ..review import free_rect
        return free_rect(self.path,placement,width,height,preferred,clearance=clearance)

@lru_cache(maxsize=64)
def _support_crop(path,mtime,mode):
    from ..review import support_bounds
    return support_bounds(path,background='white' if mode=='ink' else None)

def registered_views(p,views,rectangles,*,align='bottom'):
    """Shared physical scale for views rendered at a common source scale."""
    views=tuple(views);rectangles=tuple(rectangles)
    sources=[v._source(p) for v in views]
    factor=min(min(r.w/(box[2]-box[0]),r.h/(box[3]-box[1])) for r,(_,box) in zip(rectangles,sources))
    result=[]
    for r,(key,box) in zip(rectangles,sources):
        w=(box[2]-box[0])*factor;h=(box[3]-box[1])*factor
        y=r.y+r.h-h if align=='bottom' else r.y+(r.h-h)/2
        result.append(p.place(key,r.x+(r.w-w)/2,y,w,h,crop=box))
    return tuple(result)

@dataclass(frozen=True,slots=True)
class Item:
    identifier:str
    label:str=''
    quantity:str=''
    def _labels(self,p,r):
        return wrap_text(p,self.label,r.w,p.typography['item_label_pt']) if self.label else ()
    def _draw(self,p,r,labels,reserved):
        height=r.h-reserved
        box=Rect(r.x,r.y,r.w,height).fit(1)
        placement=item_mark(p,self.identifier,box.center[0],box.y,box.w)
        x,y,w,h,_=placement.geometry
        if self.quantity:
            size=p.typography['item_quantity_pt'];pad=p.typography['overlay_padding_pt']
            overlay_label(p,x+w-pad,y+h-size/2-pad,self.quantity,size=size,color=ink,bold=True,align='right')
        size=p.typography['item_label_pt'];leading=size*p.typography['leading_ratio']
        for i,label in enumerate(labels):p.centered(r.center[0],r.y+height+i*leading,label,size,ink)
        return Rect(x,y,w,h)
    def draw(self,p,r):
        labels=self._labels(p,r)
        return self._draw(p,r,labels,p.typography['item_label_pt']*p.typography['leading_ratio']*len(labels))

def _item_row(p,items,cells):
    labels=[item._labels(p,cell) for item,cell in zip(items,cells)]
    reserved=p.typography['item_label_pt']*p.typography['leading_ratio']*max(map(len,labels),default=0)
    return tuple(item._draw(p,cell,lines,reserved) for item,cell,lines in zip(items,cells,labels))

def inventory(p,r,items,columns=None,gap=3,framed=True,*,padding=3):
    items=tuple(items);columns=columns or len(items)
    cells=r.grid(columns,math.ceil(len(items)/columns),gap)
    for item,cell in zip(items,cells):
        if framed:p.frame('slot',*cell.args())
        if item is not None:item.draw(p,cell.inset(padding))
    return cells[:len(items)]

def sequence(p,r,items,gap=12,color=teal):
    items=tuple(items);cells=r.split([1]*len(items),gap=gap)
    marks=_item_row(p,items,cells)
    connect_items(p,marks,color)
    return cells

@dataclass(frozen=True,slots=True)
class Node:
    key:str
    rect:Rect
    title:str
    role:str='neutral'
    body:tuple[str,...]=()
    icon:Item|None=None
    title_color:str=ink
    def draw(self,p):
        p.frame(self.role,*self.rect.args())
        r=self.rect
        if self.icon:
            icon_r,text_r=r.inset(5).split([1,2.8],gap=5)
            self.icon.draw(p,icon_r)
        else:text_r=r.inset(4)
        ts=p.typography['node_title_pt'];bs=p.typography['node_body_pt']
        tl=ts*p.typography['leading_ratio'];bl=bs*p.typography['leading_ratio']
        title=wrap_text(p,self.title,text_r.w,ts,True)
        body=tuple(line for text in self.body for line in wrap_text(p,text,text_r.w,bs))
        height=tl*len(title)+bl*len(body)
        y=text_r.y+(text_r.h-height)/2
        for i,line in enumerate(title):p.centered(text_r.center[0],y+tl*i,line,ts,self.title_color,True)
        y+=tl*len(title)
        for i,line in enumerate(body):p.centered(text_r.center[0],y+bl*i,line,bs,ink)

@dataclass(frozen=True,slots=True)
class Edge:
    source:str
    target:str
    label:str=''
    color:str=teal
    dash:bool=False
    via:tuple[tuple[float,float],...]=()

def layered_graph(p,r,nodes,edges,*,direction='RIGHT',draw=True):
    """ELK layered layout with measured node and edge-label boxes."""
    from dataclasses import replace
    from ..publication_runtime import elk_layout
    nodes=tuple(nodes);edges=tuple(edges);t=p.typography;gap=t['group_gap_pt']
    children=[]
    for n in nodes:
        width=n.rect.w;height=n.rect.h
        text_w=width-8 if n.icon is None else (width-15)*2.8/3.8
        ts=t['node_title_pt'];bs=t['node_body_pt']
        text_h=(len(wrap_text(p,n.title,text_w,ts,True))*ts+
                sum(len(wrap_text(p,text,text_w,bs)) for text in n.body)*bs)*t['leading_ratio']
        children.append(dict(id=n.key,width=width,height=max(height,text_h+8)))
    data=dict(id='graph',layoutOptions={'elk.algorithm':'layered','elk.direction':direction,
              'elk.edgeRouting':'ORTHOGONAL','elk.spacing.nodeNode':str(2*gap),
              'elk.layered.spacing.nodeNodeBetweenLayers':str(3*gap)},
              children=children,edges=[dict(id=str(i),sources=[e.source],targets=[e.target],
              labels=[dict(text=e.label,width=p.text_width(e.label,t['detail_pt'])+2*t['overlay_padding_pt'],height=t['detail_pt']*t['leading_ratio']+2*t['overlay_padding_pt'])] if e.label else [])
              for i,e in enumerate(edges)])
    result=elk_layout(data)
    dx=r.x+max(0,(r.w-result['width'])/2);dy=r.y+max(0,(r.h-result['height'])/2)
    if not draw:return Rect(dx,dy,result['width'],result['height'])
    def pt(v):return dx+v['x'],dy+v['y']
    for layout in result['edges']:
        e=edges[int(layout['id'])]
        for section in layout['sections']:
            route(p,[pt(v) for v in (section['startPoint'],*section.get('bendPoints',()),section['endPoint'])],e.color,.85,e.dash)
        for label in layout.get('labels',()):
            x,y=pt(label);overlay_label(p,x+label['width']/2,y+label['height']/2,e.label,size=t['detail_pt'],color=e.color,align='center')
    lookup={n.key:n for n in nodes}
    for child in result['children']:
        x,y=pt(child);replace(lookup[child['id']],rect=Rect(x,y,child['width'],child['height'])).draw(p)
    return Rect(dx,dy,result['width'],result['height'])

def graph(p,nodes,edges,*,avoid=False,obstacles=(),clearance=None):
    """Authored physical nodes; route only non-explicit edges with libavoid when requested."""
    nodes=tuple(nodes);edges=tuple(edges);lookup={n.key:n for n in nodes}
    routed={}
    if avoid:
        from ..publication_runtime import avoid_routes
        selected=[(i,e) for i,e in enumerate(edges) if not e.via]
        if selected:
            rectangles={n.key:n.rect.args() for n in nodes}
            rectangles.update({f'__obstacle_{i}':r.args() for i,r in enumerate(obstacles)})
            requests=[]
            for i,e in selected:
                a,b=lookup[e.source].rect,lookup[e.target].rect
                requests.append(dict(source=e.source,target=e.target,sourcePort=a.routing_port(b.center),targetPort=b.routing_port(a.center)))
            if clearance is None:
                t=p.typography;gap=t['tight_gap_pt']
                # A horizontal route label needs its actual half ink height,
                # backing padding and gap clear of adjacent native frames.
                heights=[p.text_ink_bounds(e.label,t['detail_pt']) for i,e in selected if e.label]
                clearance=gap+max(((b[3]-b[1])/2+t['overlay_padding_pt'] for b in heights),default=0)
            paths=avoid_routes(rectangles,requests,clearance)
            routed={i:path for (i,e),path in zip(selected,paths)}
    for i,e in enumerate(edges):
        a,b=lookup[e.source].rect,lookup[e.target].rect
        path=routed.get(i)
        if path is None:path=[a.port(e.via[0] if e.via else b.center),*e.via,b.port(e.via[-1] if e.via else a.center)]
        route(p,path,e.color,.85,e.dash)
        if e.label:
            x,y=path[len(path)//2-1];u,v=path[len(path)//2]
            size=p.typography['detail_pt']
            if avoid:
                (x,y),(u,v)=max(zip(path,path[1:]),key=lambda q:(abs(q[0][1]-q[1][1])<1e-8,math.dist(*q)))
                overlay_label(p,(x+u)/2,(y+v)/2,e.label,size=size,color=e.color,align='center')
            else:p.centered((x+u)/2,(y+v)/2-size-3,e.label,size,e.color)
    for n in nodes:n.draw(p)

def timeline(p,r,lanes,domain,colors,labels=True):
    """lanes: (name, [(start,end,state), ...]); positions are actual times."""
    start,end=domain;rows=r.split([1]*len(lanes),'y',4)
    ts=p.typography['record_label_pt'];bs=p.typography['item_label_pt']
    label_width=max(p.text_width(n,ts,True) for n,_ in lanes)+8
    width=r.w-label_width
    mapx=lambda t:r.x+label_width+width*(t-start)/(end-start)
    for (name,events),row in zip(lanes,rows):
        p.text(row.x,row.y+2,name,ts,ink,True)
        p.rect(row.x+label_width,row.y,width,row.h,C['paper'])
        for a,b,state in events:
            p.rect(mapx(a),row.y,mapx(b)-mapx(a),row.h,colors[state])
            if labels and mapx(b)-mapx(a)>p.text_width(state,bs)+4:
                if contrast_ratio(ink,colors[state])<editorial_palette_spec()['text_contrast']:
                    overlay_label(p,(mapx(a)+mapx(b))/2,row.center[1],state,size=bs,align='center')
                else:p.optical_text((mapx(a)+mapx(b))/2,row.center[1],state,bs,ink)
    return mapx

def annotation(p,anchor,label,position,color=ink,size=None,*,marker='square',over_image=False):
    size=size or p.typography['detail_pt']
    x,y=position;w=p.text_width(label,size)
    route(p,[anchor,(x+w/2,y+size+3)],color,.7,head=False)
    if marker=='square':p.rect(anchor[0]-1,anchor[1]-1,2,2,color)
    elif marker=='circle':circle_mark(p,*anchor,2.4,C['white'],color)
    if over_image:overlay_label(p,x,y+size/2,label,size=size,color=color)
    else:p.text(x,y,label,size,color)

def wrap_text(p,text,width,size=9,bold=False):
    lines=[]
    for para in text.splitlines():
        words=para.split()
        line=[];advance=0.;space=p.text_width(' ',size,bold)
        for word in words:
            w=p.text_width(word,size,bold)
            added=w+(space if line else 0.)
            if line and advance+added>width:
                lines.append(' '.join(line));line=[word];advance=w
            else:
                line.append(word);advance+=added
        lines.append(' '.join(line))
    return tuple(lines)

def label_rail(p,r,entries,*,elbow,gap=7,title_size=None,body_size=None):
    """Place measured multi-line callouts on a common right-side rail.

    entries: (projected anchor, title, description, color).
    Anchor positions are unchanged; all diagonal leaders share two x coordinates.
    """
    title_size=title_size or p.typography["rail_title_pt"];body_size=body_size or p.typography["rail_body_pt"]
    rows=[]
    title_leading=title_size*1.2;body_leading=body_size*1.25
    for anchor,title,body,color in sorted(entries,key=lambda e:e[0][1]):
        title_lines=wrap_text(p,title,r.w,title_size,True)
        body_lines=wrap_text(p,body,r.w,body_size) if body else ()
        height=title_leading*len(title_lines)+body_leading*len(body_lines)
        rows.append((anchor,title_lines,body_lines,color,height))
    centers=ordered_centers([a[1] for a,*_ in rows],[row[-1] for row in rows],r.y,r.y+r.h,gap)
    join=(elbow+r.x)/2
    for (anchor,titles,bodies,color,height),cy in zip(rows,centers):
        ax,ay=anchor
        route(p,[(ax,ay),(elbow,ay),(join,cy),(r.x-3,cy)],color,.8,head=False)
        p.roundrect(ax-1.8,ay-1.8,3.6,3.6,1.8,color)
        y=cy-height/2
        for line in titles:
            p.text(r.x,y,line,title_size,color,True);y+=title_leading
        for line in bodies:
            p.text(r.x,y,line,body_size,muted);y+=body_leading
    return tuple(centers)

@dataclass(frozen=True,slots=True)
class Record:
    title:str
    fields:tuple[tuple[str,str],...]
    role:str='neutral'

    def draw(self,p,r,*,size=None,padding=6,leading=None):
        size=size or p.typography['record_label_pt'];leading=leading or size*p.typography['leading_ratio']
        surface(p,*r.args(),self.role)
        p.text(r.x+padding,r.y+padding,self.title,p.typography['record_title_pt'],ink,True)
        y=r.y+padding+leading+4
        label_width=max((p.text_width(k,size,True) for k,_ in self.fields),default=0)+padding
        for key,value in self.fields:
            p.text(r.x+padding,y,key,size,muted,True)
            lines=wrap_text(p,value,r.w-2*padding-label_width,size)
            for i,line in enumerate(lines):
                p.text(r.x+padding+label_width,y+i*leading,line,size,ink)
            y+=leading*max(1,len(lines))
        return y

def recipe(p,r,inputs,output,*,gap=4,color=teal):
    """Conjunctive ingredients, not a temporal sequence. No implied recipe validation."""
    inputs=tuple(inputs)
    weights=[]
    for i in range(len(inputs)):
        weights.append(1)
        if i<len(inputs)-1:weights.append(.23)
    weights.extend((.45,1.05))
    cells=r.split(weights,gap=gap)
    marks=_item_row(p,(*inputs,output),(*cells[:2*len(inputs):2],cells[-1]))
    y=marks[0].center[1]
    for i in range(len(inputs)-1):
        cell=cells[2*i+1]
        p.centered(cell.center[0],y-6,'+',12,color,True)
    arrow=cells[-2]
    route(p,[(arrow.x,y),(arrow.x+arrow.w,y)],color,1.05)

def item_mark(p,identifier,cx,y,size,*,slot=False):
    """Native asset at a declared center/top; all tight slots use one padding."""
    if slot:
        pad=p.typography['slot_padding_pt']
        p.frame('slot',cx-size/2-pad,y-pad,size+2*pad,size+2*pad)
    return sprite(p,identifier,cx-size/2,y,size)

def connect_items(p,marks,color=teal):
    for a,b in zip(marks,marks[1:]):
        gap=b.x-a.x-a.w
        pad=min(1.7,gap/3)
        route(p,[(a.x+a.w+pad,a.center[1]),(b.x-pad,b.center[1])],color,.85)

def category_labels(p,centers,y,labels,icons=None,*,icon_size=12,size=None,slot=False,widths=None,draw=True,connect=False,color=teal,leading=None):
    """Measure and draw a shared category baseline, retaining exact data centers."""
    size=size or p.typography['category_pt']
    centers=tuple(centers);labels=tuple(labels)
    if widths is None:
        distances=[b-a for a,b in zip(centers,centers[1:])]
        widths=[min(distances[max(0,i-1):i+1],default=math.inf)-p.typography['tight_gap_pt'] for i in range(len(centers))]
    lines=[wrap_text(p,label,w,size) if label else () for label,w in zip(labels,widths)]
    pad=p.typography['slot_padding_pt']
    icon_h=icon_size+(2*pad+2 if slot else 2) if icons is not None else 0
    optical=leading is not None
    leading=leading or size*p.typography['leading_ratio']
    if draw:
        marks=[]
        for i,(x,row) in enumerate(zip(centers,lines)):
            if icons is not None and icons[i] is not None:
                pl=item_mark(p,icons[i],x,y+(pad if slot else 0),icon_size,slot=slot)
                marks.append(Rect(*pl.geometry[:4]))
            for j,line in enumerate(row):
                if optical:p.optical_text(x,y+icon_h+(j+.5)*leading,line,size,ink)
                else:p.centered(x,y+icon_h+j*leading,line,size,ink)
        if connect:connect_items(p,marks,color)
    return max(map(len,lines),default=0)*leading+icon_h


def item_rail(p,centers,y,identifiers,*,labels=None,above=None,icon_size=21,
              label_size=None,slot=False,connect=False,color=teal):
    """Explicit category/step centers; labels and native identity share a rail."""
    centers=tuple(centers);identifiers=tuple(identifiers)
    if above is not None:
        fs=p.typography['sequence_step_pt']
        for x,label in zip(centers,above):p.centered(x,y-fs-3,label,fs,color,True)
    return category_labels(p,centers,y,labels if labels is not None else ('',)*len(centers),identifiers,
                           icon_size=icon_size,size=label_size,slot=slot,connect=connect,color=color)


def item_record(p,r,title,entries,description,*,role='positive',color=teal):
    from .publication import caption_block
    surface(p,*r.args(),role)
    t=p.typography;gap=t['compact_gap_pt'];ts=t['section_title_pt'];ds=t['detail_pt']
    titles=wrap_text(p,title,r.w-2*gap,ts,True);lead=ts*t['compact_leading_ratio'];dl=ds*t['compact_leading_ratio']
    for i,line in enumerate(titles):p.optical_text(r.x+gap,r.y+gap+(i+.5)*lead,line,ts,color,True,align='left')
    y=r.y+gap+len(titles)*lead+gap
    ids,labels=zip(*entries)
    cells=r.inset(gap).split([1]*len(entries));widths=[c.w-gap for c in cells]
    centers=[c.center[0] for c in cells]
    note=caption_block(p,Rect(r.x+gap,0,r.w-2*gap,0),description,size=ds,draw=False,leading=dl)
    label_h=max(len(wrap_text(p,label,w,ds)) for label,w in zip(labels,widths))*dl
    # The icon is a visual glyph, not a data mark. It can change size without altering values.
    icon_size=max(8,min(t['record_icon_pt'],min(widths)-2*t['slot_padding_pt'],r.h-(y-r.y)-note-2*gap-label_h-2*t['slot_padding_pt']-2))
    depth=category_labels(p,centers,y,labels,ids,icon_size=icon_size,size=ds,slot=True,widths=widths,leading=dl)
    note_y=max(r.y+r.h-gap-note,y+depth+gap)
    caption_block(p,Rect(r.x+gap,note_y,r.w-2*gap,note),description,size=ds,color=muted,leading=dl)
    return note_y+note-r.y

def item_conversion(p,x,y,source,target,quantity,*,step=45,size=17,color=teal):
    item_rail(p,(x,x+step),y,(source,target),icon_size=size,connect=True,color=color)
    p.text(x+step+size/2+2,y+3,quantity,p.typography['body_pt'],ink)

def circle_mark(p,x,y,radius,fill,color=None):
    p.roundrect(x-radius,y-radius,2*radius,2*radius,radius,fill,color)

def number_marker(p,x,y,value,*,radius=6,color=teal,fill=None,size=None):
    from .charts import contrast_ink
    fill=fill or color
    circle_mark(p,x,y,radius,fill,color)
    p.optical_text(x,y,str(value),size or p.typography['detail_pt'],contrast_ink(fill),True)

def circular_edge(p,a,b,*,radius=4,color=teal,dash=False,width=.85):
    d=math.dist(a,b)
    if d<=2*radius:return
    ux=(b[0]-a[0])/d;uy=(b[1]-a[1])/d
    route(p,[(a[0]+radius*ux,a[1]+radius*uy),(b[0]-radius*ux,b[1]-radius*uy)],color,width,dash)

def numbered_route(p,placement,points,*,color=teal,marker_color=blue,radius=5.7,width=2.1):
    points=placement.points(points)
    route(p,points,C['white'],width+1.8,head=False)
    route(p,points,color,width)
    for i,(x,y) in enumerate(points,1):
        number_marker(p,x,y,i,radius=radius,color=marker_color,fill=C['white'])
    return points
