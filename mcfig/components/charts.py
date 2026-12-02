"""Vector statistical marks and common physical scales. No synthetic statistics."""
from ..mc_texture_data import native_palette,contrast_ratio,mix_color,mark_color,perceptual_mix
C=native_palette()

from dataclasses import dataclass
import math
from ..layout import Rect
from .base import route,ink,muted,teal
from .visual import category_labels
from .publication import heading_block

@dataclass(frozen=True,slots=True)
class Scale:
    lo:float
    hi:float
    start:float
    stop:float
    kind:str='linear'
    def transform(self,v):return math.log10(v) if self.kind=='log' else v
    def __call__(self,v):
        a,b=self.transform(self.lo),self.transform(self.hi)
        return self.start+(self.transform(v)-a)/(b-a)*(self.stop-self.start)

def numeric_ticks(domain,intervals=5,*,kind="linear"):
    """Nice decimal multiples inside the declared domain, including reversed axes."""
    a,b=domain;lo,hi=sorted(domain)
    if lo==hi:return (lo,)
    if kind=='log':
        ticks=tuple(10.**k for k in range(math.ceil(math.log10(lo)),math.floor(math.log10(hi))+1))
        return ticks if a<=b else ticks[::-1]
    raw=(hi-lo)/intervals;power=10**math.floor(math.log10(raw))
    step=next(v*power for v in (1,2,2.5,5,10) if v*power>=raw)
    first=math.ceil(math.nextafter(lo/step,-math.inf))
    last=math.floor(math.nextafter(hi/step,math.inf))
    ticks=tuple(float(f'{i*step:.15g}') for i in range(first,last+1))
    return ticks if a<=b else ticks[::-1]

def tick_label(value):
    """One numeric string authority for both measurement and rendering."""
    return f'{value:g}'.replace('-', '\u2212')

def tick_format(ticks,kind="linear"):
    ticks=tuple(ticks)
    if kind=="log":return tuple(tick_label(v) for v in ticks),0
    maximum=max((abs(v) for v in ticks),default=0)
    exponent=math.floor(math.log10(maximum)) if maximum else 0
    if -3<exponent<4:exponent=0
    factor=10.**exponent
    return tuple(tick_label(v/factor) for v in ticks),exponent

def exponent_label(p,x,y,exponent,size,*,align='left'):
    if exponent:p.inline(x,y,[('\u00d710','roman'),(str(exponent).replace('-','\u2212'),'sup')],size,muted,align=align)

def _ink_width(p,text,size):
    x0,_,x1,_=p.text_ink_bounds(text,size)
    return x1-x0

def axes(p,r,xdomain,ydomain,xticks=(),yticks=(),*,xkind='linear',ykind='linear'):
    x=Scale(*xdomain,r.x,r.x+r.w,xkind);y=Scale(*ydomain,r.y+r.h,r.y,ykind)
    if xticks is None:xticks=numeric_ticks(xdomain,kind=xkind)
    if yticks is None:yticks=numeric_ticks(ydomain,kind=ykind)
    p.rect(*r.args(),C['paper'])
    size=p.typography['tick_pt'];gap=p.typography['tick_gap_pt'];length=p.typography['tick_length_pt']
    yl,ye=tick_format(yticks,ykind);xl,xe=tick_format(xticks,xkind)
    exponent_label(p,r.x,r.y-size-gap,ye,size)
    exponent_label(p,r.x+r.w,r.y+r.h+gap+size,xe,size,align='right')
    for t,label in zip(yticks,yl):
        yy=y(t);route(p,[(r.x,yy),(r.x+r.w,yy)],C['grid'],.45,head=False)
        route(p,[(r.x-length,yy),(r.x,yy)],ink,.55,head=False)
        p.optical_text(r.x-gap,yy,label,size,muted,align='right')
    for t,label in zip(xticks,xl):
        xx=x(t);bottom=r.y+r.h
        route(p,[(xx,bottom),(xx,bottom+length)],ink,.55,head=False)
        p.centered(xx,bottom+gap,label,size,muted)
    route(p,[(r.x,r.y),(r.x,r.y+r.h),(r.x+r.w,r.y+r.h)],ink,.65,head=False)
    return x,y

def category_groups(p,cells,y,groups,*,size=None,draw=True):
    """Contiguous semantic groups below the measured category strip."""
    size=size or p.typography['category_pt']
    from .visual import wrap_text
    gap=p.typography['tight_gap_pt'];lead=size*p.typography['leading_ratio']
    depth=0
    for first,last,title,color in groups:
        a,b=cells[first].x,cells[last].x+cells[last].w
        lines=wrap_text(p,title,b-a,size,True)
        if draw:
            route(p,[(a,y),(a,y+gap),(b,y+gap),(b,y)],color,.65,head=False)
            for i,line in enumerate(lines):
                p.centered((a+b)/2,y+2*gap+i*lead,line,size,mark_color(color,C,4.5,'white'),True)
        depth=max(depth,2*gap+len(lines)*lead)
    return depth

def bars(p,r,categories,series,domain,ticks=(),baseline=0,*,icons=None,icon_size=12,slot=False,value_labels=False,label_size=7.5,groups=(),styles=None,category_size=None):
    """series: [(label, values, color)]. Domain and baseline supplied by caller.
    Optional native icons are category labels, never part of bar geometry.
    """
    _,y=axes(p,r,(0,len(categories)),domain,yticks=ticks)
    cells=r.split([1]*len(categories),gap=4)
    for i,cell in enumerate(cells):
        usable=cell.inset(2);slots=usable.split([1]*len(series),gap=2)
        for (name,values,color),mark in zip(series,slots):
            value=values[i]
            if not _finite(value):continue
            yy=min(r.y+r.h,max(r.y,y(value)))
            b=min(r.y+r.h,max(r.y,y(baseline)))
            _filled_mark(p,Rect(mark.x,min(yy,b),mark.w,abs(yy-b)),color if isinstance(color,str) else color[i],(styles or {}).get(name,{}))
            if value_labels and min(domain)<=value<=max(domain):
                label=f'{value:g}'
                top=min(yy,b)-label_size-2
                p.centered(mark.center[0],top,label,label_size,ink)
    strip=category_labels(p,[cell.center[0] for cell in cells],r.y+r.h+4,categories,icons,icon_size=icon_size,slot=slot,size=category_size)
    if groups:category_groups(p,cells,r.y+r.h+4+strip+p.typography['tight_gap_pt'],groups)
    return y

def points(p,r,series,xdomain,ydomain,xticks=(),yticks=(),connect=False,*,radius=2,styles=None,xkind='linear',ykind='linear'):
    x,y=axes(p,r,xdomain,ydomain,xticks,yticks,xkind=xkind,ykind=ykind)
    # Clip connected geometry to the scientific domain. A mark whose center
    # lies inside the domain retains its full physical glyph at the boundary.
    for name,pairs,color in series:
        segment=[]
        style=(styles or {}).get(name,{})
        def draw():
            if connect and len(segment)>1:
                with _clip(p,r):route(p,segment,color,style.get('width',1.05),style.get('dash',False),head=False)
            if radius>0:
                for a,b in segment:
                    if r.x<=a<=r.x+r.w and r.y<=b<=r.y+r.h:
                        _mark(p,a,b,radius,color,style.get('marker','circle'))
            segment.clear()
        for a,b in pairs:
            if not _finite(a,b) or (xkind=="log" and a<=0) or (ykind=="log" and b<=0):draw()
            else:segment.append((x(a),y(b)))
        draw()
    return x,y

def color_scale(value,domain,colors):
    """Piecewise Oklab interpolation with the same explicit numeric knots."""
    from bisect import bisect_right
    if len(domain)==2 and len(colors)>2:
        lo,hi=domain
        domain=tuple(lo+(hi-lo)*i/(len(colors)-1) for i in range(len(colors)))
    i=max(0,min(len(colors)-2,bisect_right(domain,value)-1))
    q=max(0.,min(1.,(value-domain[i])/(domain[i+1]-domain[i])))
    return perceptual_mix(colors[i],colors[i+1],q)

def contrast_ink(color):
    if contrast_ratio(C['ink'],color)>=4.5:return C['ink']
    return max((C['white'],C['black']),key=lambda tone:contrast_ratio(tone,color))

def heatmap(p,r,values,domain,colors=(C['paper'],C['primary']),*,missing=None,annotate=False,fmt='.2f',bold_rows=(),size=7.5):
    n=len(values);m=len(values[0]);bold_rows=frozenset(bold_rows)
    cells=r.grid(m,n,1)
    for i,row in enumerate(values):
        cells_row=cells[i*m:(i+1)*m]
        for value,cell in zip(row,cells_row):
            if value is None or not math.isfinite(value):
                if missing is not None:p.rect(*cell.args(),missing)
                continue
            color=color_scale(value,domain,colors)
            p.rect(*cell.args(),color)
            if annotate:
                p.optical_text(*cell.center,fmt(value) if callable(fmt) else format(value,fmt),size,contrast_ink(color),i in bold_rows)
    return domain

def colorbar(p,r,domain,colors=(C['paper'],C['primary']),*,ticks=None,unit='',vertical=False):
    """The same numeric color transfer used by heatmap, with measured labels.
    Physical strips sample the transfer at half-point intervals; no cell gaps.
    """
    lo,hi=domain[0],domain[-1]
    if ticks is None:ticks=domain
    n=max(2,math.ceil(2*(r.h if vertical else r.w)))
    scale=Scale(lo,hi,r.y+r.h,r.y) if vertical else Scale(lo,hi,r.x,r.x+r.w)
    for i in range(n):
        a=lo+(hi-lo)*i/n;b=lo+(hi-lo)*(i+1)/n
        color=color_scale((a+b)/2,domain,colors)
        if vertical:p.rect(r.x,scale(b),r.w,scale(a)-scale(b),color)
        else:p.rect(scale(a),r.y,scale(b)-scale(a),r.h,color)
    for v in ticks:
        s=tick_label(v)
        if vertical:
            p.text(r.x+r.w+4,scale(v)-3.5,s,7,muted)
        else:
            p.centered(scale(v),r.y+r.h+3,s,7,muted)
    if unit:
        if vertical:p.text(r.x,r.y-10,unit,7,muted)
        else:p.centered(r.center[0],r.y-9,unit,7,muted)
    return scale

def legend(p,r,entries,*,icons=None,size=None,icon_size=10,align='center',draw=True,kind='square',styles=None):
    """Measured legend rows. An optional native icon identifies the category;
    the flat swatch alone encodes the plotted color.
    """
    from .base import sprite
    size=size or p.typography['legend_pt']
    swatch=size if kind=='square' else 2*size
    gap=p.typography['legend_gap_pt'];rows=[];row=[];width=0.
    line_h=max(size*p.typography['leading_ratio'],icon_size+3 if icons is not None else 0)+p.typography['tight_gap_pt']
    for i,(label,color) in enumerate(entries):
        icon=icons[i] if icons is not None else None
        icon_w=icon_size+3 if icons is not None else 0
        w=icon_w+swatch+3+_ink_width(p,label,size)
        extra=w+(gap if row else 0)
        if row and width+extra>r.w:
            rows.append((row,width));row=[];width=0.;extra=w
        row.append((label,color,w,icon,icon_w));width+=extra
    if row:rows.append((row,width))
    if draw:
        for i,(row,width) in enumerate(rows):
            x=r.x+(r.w-width)*({'left':0,'center':.5,'right':1}[align]);y=r.y+i*line_h
            for label,color,w,icon,icon_w in row:
                if icon is not None:sprite(p,icon,x,y+(line_h-icon_size)/2,icon_size)
                sx=x+icon_w;cy=y+line_h/2
                if kind=='line':
                    style=(styles or {}).get(label,{})
                    route(p,[(sx,cy),(sx+swatch,cy)],color,style.get('width',1.05),style.get('dash',False),head=False)
                    _mark(p,sx+swatch/2,cy,1.8,color,style.get('marker','circle'))
                else:_filled_mark(p,Rect(sx,cy-size/2,size,size),color,(styles or {}).get(label,{}))
                p.optical_text(sx+swatch+3,cy,label,size,ink,align='left')
                x+=w+gap
    return len(rows)*line_h

def chart_area(p,r,*,title='',subtitle='',axis_title='',yticks=(),xticks=(),
               categories=(),icons=None,icon_size=12,category_size=None,slot=False,
               legend_entries=(),legend_icons=None,legend_position='bottom',
               legend_kind='square',note='',value_labels=False,value_size=7.5,
               left=0,right=0,draw=True,panel_title=True,groups=(),legend_styles=None,top_margin=0,bottom_margin=0,
               row_categories=(),row_icons=None,row_icon_size=12,category_gap=4,xkind="linear",ykind="linear"):
    """Allocate chart decorations once, from physical metrics.
    The remaining rectangle is the data area; callers retain arbitrary composition.
    Coordinates never depend on data magnitude except measured tick strings.
    """
    from .visual import wrap_text
    t=p.typography;category_size=category_size or t['category_pt'];gap=t['group_gap_pt'];small=t['tight_gap_pt'];lead=t['leading_ratio']
    body=heading_block(p,r,title,subtitle,panel_title=panel_title,draw=draw)
    top=body.y;bottom=r.y+r.h
    tick=t['tick_pt']
    yl,ye=tick_format(yticks,ykind);xl,xe=tick_format(xticks,xkind)
    left=max(left,max((_ink_width(p,v,tick) for v in yl),default=0)+(t['tick_gap_pt'] if yticks else 0))
    if row_categories:
        left=max(left,row_category_labels(p,r,row_categories,row_icons,icon_size=row_icon_size,size=category_size,draw=False))
    if xticks:
        left=max(left,p.text_width(xl[0],tick)/2)
        right=max(right,p.text_width(xl[-1],tick)/2)
    x=r.x+left;w=r.w-left-right
    shared=False
    if axis_title:
        size=t['axis_title_pt']
        lines=wrap_text(p,axis_title,w,size)
        if legend_entries and legend_position=='top' and len(lines)==1:
            tw=p.text_width(lines[0],size)+gap
            opts=dict(icons=legend_icons,kind=legend_kind,styles=legend_styles)
            if tw<w:
                full=legend(p,Rect(x,top,w,0),legend_entries,draw=False,**opts)
                lr=Rect(x+tw,top,w-tw,0)
                measured=legend(p,lr,legend_entries,draw=False,**opts)
                single=max(t['legend_pt']*lead,13 if legend_icons is not None else 0)+small
                if measured<=single+1e-6 and measured==full:
                    if draw:
                        p.text(x,top+(measured-size)/2,lines[0],size,ink)
                        legend(p,lr,legend_entries,align='right',**opts)
                    top+=measured+gap
                    shared=True
        if not shared:
            for line in lines:
                if draw:p.text(x,top,line,size,ink)
                top+=size*lead
            top+=gap
    if ye:top+=tick+t['tick_gap_pt']
    if value_labels:top+=value_size+small
    if note:
        size=t['note_pt'];lines=wrap_text(p,note,r.w,size)
        bottom-=size*lead*len(lines)
        if draw:
            for i,line in enumerate(lines):p.centered(r.center[0],bottom+i*size*lead,line,size,muted)
        bottom-=gap
    if legend_entries and not shared:
        lr=Rect(x,top,w,0)
        options=dict(icons=legend_icons,kind=legend_kind,styles=legend_styles)
        height=legend(p,lr,legend_entries,draw=False,**options)
        if legend_position=='top':
            if draw:legend(p,lr,legend_entries,**options)
            top+=height+gap
        else:
            bottom-=height
            if draw:legend(p,Rect(x,bottom,w,height),legend_entries,**options)
            bottom-=gap
    if categories:
        cells=Rect(x,top,w,0).split([1]*len(categories),gap=category_gap)
        bottom-=4+category_labels(p,[c.center[0] for c in cells],0,categories,icons,
             icon_size=icon_size,size=category_size,slot=slot,draw=False)
        if groups:bottom-=small+category_groups(p,cells,0,groups,draw=False)
    elif xticks:bottom-=t['tick_gap_pt']+tick*lead+(tick*lead if xe else 0)
    top=max(top,r.y+top_margin)
    bottom=min(bottom,r.y+r.h-bottom_margin)
    plot=Rect(x,top,w,bottom-top)
    return plot

def aligned_chart_areas(p,rows,*,draw=True,equal_gutters=False):
    """Equalize column gutters and row plot bounds for a rectangular chart grid.
    rows contains rows of (outer Rect, chart_area keyword dict). No data is altered.
    Each column takes max measured left/right; each row takes max top/bottom.
    """
    rows=tuple(tuple(row) for row in rows)
    measured=[[chart_area(p,r,**opts,draw=False) for r,opts in row] for row in rows]
    columns=list(zip(*rows));metrics=list(zip(*measured))
    gutters=[(max(q.x-r.x for (r,_),q in zip(col,m)),
              max(r.x+r.w-q.x-q.w for (r,_),q in zip(col,m)))
             for col,m in zip(columns,metrics)]
    if equal_gutters:
        gutters=[(max(a for a,b in gutters),max(b for a,b in gutters))]*len(gutters)
    result=[]
    for row in rows:
        opts_row=[dict(opts,left=left,right=right) for (_,opts),(left,right) in zip(row,gutters)]
        boxes=[chart_area(p,r,**opts,draw=False) for (r,_),opts in zip(row,opts_row)]
        top=max(q.y-r.y for (r,_),q in zip(row,boxes))
        bottom=max(r.y+r.h-q.y-q.h for (r,_),q in zip(row,boxes))
        result.append(tuple(chart_area(p,r,**dict(opts,top_margin=top,bottom_margin=bottom),draw=draw)
                            for (r,_),opts in zip(row,opts_row)))
    return tuple(result)

# The following marks share the existing Figure, Rect, scales and connector
# geometry. Statistical estimators and scientific grouping remain caller inputs.
from contextlib import contextmanager

@contextmanager
def _clip(p,r):
    p.cmd.append(f'q {r.x:.4f} {p.h-r.y-r.h:.4f} {r.w:.4f} {r.h:.4f} re W n')
    try:yield
    finally:p.cmd.append('Q')

def _filled_mark(p,r,color,style):
    """Flat exact-area mark with optional native-neutral redundant identity."""
    if r.w<=0 or r.h<=0:return
    p.rect(*r.args(),color)
    pattern=style.get('fill_pattern','solid')
    if pattern=='solid':return
    # Physical pitch, invariant to data values and matched by legend swatches.
    pitch=p.typography['pattern_pitch_pt'];weight=p.typography['pattern_line_pt']
    tone=mix_color(color,contrast_ink(color),p.typography['pattern_contrast_mix'])
    with _clip(p,r):
        if pattern=='horizontal':
            for j in range(math.floor(r.y/pitch),math.ceil((r.y+r.h)/pitch)):
                y=(j+.5)*pitch
                route(p,[(r.x,y),(r.x+r.w,y)],tone,weight,head=False)
        elif pattern=='diagonal':
            lo=math.floor((r.x-r.y-r.h)/pitch)
            hi=math.ceil((r.x+r.w-r.y)/pitch)
            for j in range(lo,hi+1):
                offset=(j+.5)*pitch
                route(p,[(r.y+offset,r.y),(r.y+r.h+offset,r.y+r.h)],tone,weight,head=False)
        elif pattern=='pixel':
            size=weight*1.65
            for j in range(math.floor(r.y/pitch),math.ceil((r.y+r.h)/pitch)):
                for i in range(math.floor(r.x/pitch),math.ceil((r.x+r.w)/pitch)):
                    p.rect((i+.5)*pitch-size/2,(j+.5)*pitch-size/2,size,size,tone)

def _finite(*values):
    return all(v is not None and math.isfinite(v) for v in values)

def _dot(p,x,y,r,color):
    p.roundrect(x-r,y-r,2*r,2*r,r,color,None)

def _mark(p,x,y,r,color,shape='circle'):
    # Match nominal filled area; markers are categorical, not a size encoding.
    if shape=='square':
        s=r*math.sqrt(math.pi)/2
        p.rect(x-s,y-s,2*s,2*s,color)
    elif shape=='diamond':
        s=r*math.sqrt(math.pi/2)
        p.poly([(x,y-s),(x+s,y),(x,y+s),(x-s,y)],color)
    elif shape=='pixel':
        # Five-square cross, inspired by native pixel glyphs; equal nominal area.
        s=r*math.sqrt(math.pi/5)/2
        p.poly([(x-s,y-3*s),(x+s,y-3*s),(x+s,y-s),(x+3*s,y-s),
                (x+3*s,y+s),(x+s,y+s),(x+s,y+3*s),(x-s,y+3*s),
                (x-s,y+s),(x-3*s,y+s),(x-3*s,y-s),(x-s,y-s)],color)
    else:_dot(p,x,y,r,color)

def row_category_labels(p,r,labels,icons=None,*,icon_size=12,size=8,draw=True,gap=4):
    """Shared left-side identity rail, measured and drawn by the same function."""
    from .base import sprite
    space=p.typography['tick_gap_pt']
    icon_w=icon_size+p.typography['tight_gap_pt'] if icons is not None else 0
    widths=[_ink_width(p,label,size) for label in labels]
    if draw:
        cells=r.split([1]*len(labels),'y',gap)
        for i,(label,cell,w) in enumerate(zip(labels,cells,widths)):
            cy=cell.center[1]
            p.optical_text(r.x-space-icon_w,cy,label,size,ink,align='right')
            if icons is not None and icons[i] is not None:
                sprite(p,icons[i],r.x-space-icon_size,cy-icon_size/2,icon_size)
    return max(widths,default=0)+icon_w+space

def horizontal_bars(p,r,categories,series,domain,ticks=(),baseline=0,*,icons=None,icon_size=12,category_size=8,gap=4):
    """Grouped horizontal bars; category order is supplied, not inferred."""
    x,_=axes(p,r,domain,(0,len(categories)),xticks=ticks)
    with _clip(p,r):
        for i,cell in enumerate(r.split([1]*len(categories),'y',gap)):
            for (_,values,color),slot in zip(series,cell.inset(1).split([1]*len(series),'y',1)):
                v=values[i]
                if _finite(v):
                    p.rect(min(x(v),x(baseline)),slot.y,abs(x(v)-x(baseline)),slot.h,color)
    row_category_labels(p,r,categories,icons,icon_size=icon_size,size=category_size,gap=gap)
    return x

def stacked_bars(p,r,categories,series,domain,ticks=(),*,normalize=False,styles=None):
    """Nonnegative additive components; incomplete columns are missing."""
    _,y=axes(p,r,(0,len(categories)),domain,yticks=ticks)
    cells=r.split([1]*len(categories),gap=4)
    with _clip(p,r):
        for i,cell in enumerate(cells):
            values=[v[i] for _,v,_ in series]
            if not _finite(*values):continue
            denominator=sum(values) if normalize else 1
            if denominator==0:continue
            prev=0
            for value,(name,_,color) in zip(values,series):
                end=prev+value/denominator
                _filled_mark(p,Rect(cell.x+2,y(end),cell.w-4,y(prev)-y(end)),color,(styles or {}).get(name,{}))
                prev=end
    for name,cell in zip(categories,cells):p.centered(cell.center[0],r.y+r.h+4,name,8,ink)
    return y

def paired(p,r,categories,rows,domain,ticks=(),*,baseline=None,icons=None,icon_size=12,category_size=8,gap=4,markers=('circle','circle')):
    """Paired endpoints or one endpoint with a reference stem.
    rows contain (first, second, first_color, second_color); None is missing.
    """
    x,_=axes(p,r,domain,(0,len(categories)),xticks=ticks)
    cells=r.split([1]*len(categories),'y',gap)
    with _clip(p,r):
        for cell,(a,b,ca,cb) in zip(cells,rows):
            y=cell.center[1];start=baseline if baseline is not None else a
            if _finite(start,b):route(p,[(x(start),y),(x(b),y)],muted,.7,head=False)
            if baseline is None and _finite(a):_mark(p,x(a),y,2.2,ca,markers[0])
            if _finite(b):_mark(p,x(b),y,2.4,cb,markers[1])
    row_category_labels(p,r,categories,icons,icon_size=icon_size,size=category_size,gap=gap)
    return x

def bands(p,r,series,xdomain,ydomain,xticks=(),yticks=(),*,step=False):
    """Explicit (x, lower, upper) bounds, with gaps. No invented uncertainty.
    Right-continuous step means the preceding value holds until next x.
    """
    x,y=axes(p,r,xdomain,ydomain,xticks,yticks)
    with _clip(p,r):
        for name,triples,color in series:
            upper=[];lower=[]
            def flush():
                if len(upper)>1:p.poly([*upper,*reversed(lower)],color)
                upper.clear();lower.clear()
            for t,lo,hi in triples:
                if not _finite(t,lo,hi):
                    flush();continue
                xx=x(t);a=y(lo);b=y(hi)
                if step and upper:
                    upper.append((xx,upper[-1][1]));lower.append((xx,lower[-1][1]))
                upper.append((xx,b));lower.append((xx,a))
            flush()
    return x,y

def steps(p,r,series,xdomain,ydomain,xticks=(),yticks=()):
    """Right-continuous step functions; no smoothing or bridging missing."""
    x,y=axes(p,r,xdomain,ydomain,xticks,yticks)
    with _clip(p,r):
        for name,pairs,color in series:
            path=[]
            for t,v in pairs:
                if not _finite(t,v):
                    if len(path)>1:route(p,path,color,1.05,head=False)
                    path=[];continue
                q=(x(t),y(v))
                if path:path.append((q[0],path[-1][1]))
                path.append(q)
            if len(path)>1:route(p,path,color,1.05,head=False)
    return x,y

def waterfall(p,r,categories,deltas,domain,ticks=(),*,start=0,positive=teal,negative=C['negative']):
    """Signed increments, accumulated from the declared start."""
    _,y=axes(p,r,(0,len(categories)),domain,yticks=ticks)
    cells=r.split([1]*len(categories),gap=6)
    value=start
    with _clip(p,r):
        for i,(cell,delta) in enumerate(zip(cells,deltas)):
            end=value+delta
            p.rect(cell.x,min(y(value),y(end)),cell.w,abs(y(end)-y(value)),positive if delta>=0 else negative)
            if i+1<len(cells):
                route(p,[(cell.x+cell.w,y(end)),(cells[i+1].x,y(end))],muted,.55,head=False)
            value=end
    for name,cell in zip(categories,cells):p.centered(cell.center[0],r.y+r.h+4,name,8,ink)
    return y

def histogram(p,r,edges,heights,domain,ticks=(),*,color=teal,xticks=()):
    """Caller provides bin edges and counts or densities in declared units."""
    x,y=axes(p,r,(edges[0],edges[-1]),domain,xticks,yticks=ticks)
    with _clip(p,r):
        for a,b,v in zip(edges,edges[1:],heights):
            if _finite(v):p.rect(x(a),min(y(0),y(v)),x(b)-x(a),abs(y(v)-y(0)),color)
    return x,y

def intervals(p,r,categories,rows,domain,ticks=(),*,reference=None):
    """Forest/interval plot: (estimate, lower, upper, color); interval type is external."""
    x,_=axes(p,r,domain,(0,len(categories)),xticks=ticks)
    cells=r.split([1]*len(categories),'y')
    with _clip(p,r):
        if reference is not None:route(p,[(x(reference),r.y),(x(reference),r.y+r.h)],muted,.65,True,False)
        for cell,(value,lo,hi,color) in zip(cells,rows):
            y=cell.center[1]
            if _finite(lo,hi):
                route(p,[(x(lo),y),(x(hi),y)],color,.85,head=False)
                for v in (lo,hi):route(p,[(x(v),y-2.5),(x(v),y+2.5)],color,.85,head=False)
            if _finite(value):_dot(p,x(value),y,2.8,color)
    for name,cell in zip(categories,cells):p.text(r.x-5-p.text_width(name,8),cell.center[1]-4,name,8,ink)
    return x

def distributions(p,r,categories,rows,domain,ticks=(),*,mode='box',density_max=None,ties='separate'):
    """Rows: (samples, five-number summary, density pairs, color).
    Summary/estimator definitions belong to the caller. Shared density scale.
    """
    x,_=axes(p,r,domain,(0,len(categories)),xticks=ticks)
    cells=r.split([1]*len(categories),'y',4)
    if mode in ('violin','raincloud') and density_max is None:
        density_max=max((v for _,_,density,_ in rows for _,v in density),default=0)
    with _clip(p,r):
        for cell,(samples,summary,density,color) in zip(cells,rows):
            y=cell.center[1];h=cell.h
            if mode in ('violin','raincloud') and density and density_max:
                baseline=y if mode=='violin' else cell.y+h*.43
                upper=[(x(v),baseline-h*.38*d/density_max) for v,d in density]
                lower=[(x(v),baseline+h*.38*d/density_max if mode=='violin' else baseline) for v,d in density]
                p.poly([*upper,*reversed(lower)],color)
            if mode in ('box','raincloud') and summary:
                lo,q1,med,q3,hi=summary
                by=y if mode=='box' else cell.y+h*.58
                bh=min(9,h*.24)
                route(p,[(x(lo),by),(x(hi),by)],color,.7,head=False)
                for v in (lo,hi):route(p,[(x(v),by-bh/2),(x(v),by+bh/2)],color,.7,head=False)
                p.rect(x(q1),by-bh/2,x(q3)-x(q1),bh,color)
                # Collapsed quartiles are real values, not invisible white marks.
                route(p,[(x(med),by-bh/2),(x(med),by+bh/2)],C['white'] if q3>q1 and q1<med<q3 else color,.9,head=False)
            if mode in ('strip','raincloud'):
                by=y if mode=='strip' else cell.y+h*.85
                # Exact ties are vertically separated within the non-data axis.
                from collections import Counter
                counts=Counter(v for v in samples if _finite(v))
                if ties=='count':
                    for v,count in counts.items():
                        _dot(p,x(v),by,1.8,color)
                        if count>1:p.text(x(v)+3,by-3.6,str(count),7,color)
                else:
                    radius=min(1.9,h*.12/max(counts.values(),default=1))
                    for v,count in counts.items():
                        for j in range(count):_dot(p,x(v),by+(j-(count-1)/2)*radius*2,radius,color)
    for name,cell in zip(categories,cells):p.text(r.x-5-p.text_width(name,8),cell.center[1]-4,name,8,ink)
    return x

def bubbles(p,r,series,xdomain,ydomain,xticks=(),yticks=(),*,area_scale=1):
    x,y=axes(p,r,xdomain,ydomain,xticks,yticks)
    with _clip(p,r):
        for name,triples,color in series:
            for a,b,area in triples:
                if _finite(a,b,area) and area>0:_dot(p,x(a),y(b),math.sqrt(area*area_scale/math.pi),color)
    return x,y

def parallel(p,r,dimensions,rows):
    """dimensions: (label, lo, hi); rows: (values, color)."""
    xs=[cell.center[0] for cell in r.split([1]*len(dimensions))]
    for x,(label,lo,hi) in zip(xs,dimensions):
        route(p,[(x,r.y),(x,r.y+r.h)],muted,.55,head=False)
        p.centered(x,r.y-11,str(hi),7.5,muted)
        p.centered(x,r.y+r.h+3,str(lo),7.5,muted)
        p.centered(x,r.y+r.h+14,label,8,ink)
    for values,color in rows:
        path=[]
        for x,v,(_,lo,hi) in zip(xs,values,dimensions):
            if _finite(v):path.append((x,r.y+r.h*(hi-v)/(hi-lo)))
            else:
                if len(path)>1:route(p,path,color,.85,head=False)
                path=[]
        if len(path)>1:route(p,path,color,.85,head=False)

def radial(p,r,labels,rows,domain,ticks=()):
    """Radar coordinates with one common declared scale, no area inference."""
    cx,cy=r.center;radius=min(r.w,r.h)/2
    angles=[-math.pi/2+i*math.tau/len(labels) for i in range(len(labels))]
    lo,hi=domain
    def point(angle,v):
        a=radius*(v-lo)/(hi-lo)
        return cx+a*math.cos(angle),cy+a*math.sin(angle)
    for t in ticks:
        q=[point(a,t) for a in angles]
        route(p,[*q,q[0]],C['grid'],.5,head=False)
        p.text(cx+3,cy-radius*(t-lo)/(hi-lo)-3,str(t),7,muted)
    for a,label in zip(angles,labels):
        q=point(a,hi);route(p,[(cx,cy),q],muted,.55,head=False)
        xx=cx+(radius+10)*math.cos(a);yy=cy+(radius+10)*math.sin(a)
        p.centered(xx,yy-4,label,8,ink)
    for values,color in rows:
        q=[point(a,v) for a,v in zip(angles,values)]
        route(p,[*q,q[0]],color,1,head=False)
        for x,y in q:_dot(p,x,y,1.9,color)

def _arc(cx,cy,r,a,b):
    # Bound sagitta by a tenth of a physical PDF point.
    if r<=0:return [(cx,cy)]
    n=max(3,math.ceil(abs(b-a)/(2*math.acos(max(-1,1-.1/r)))))
    return [(cx+r*math.cos(a+(b-a)*i/n),cy+r*math.sin(a+(b-a)*i/n)) for i in range(n+1)]

def donut(p,r,entries,*,inner=.55):
    cx,cy=r.center;radius=min(r.w,r.h)/2
    total=sum(v for _,v,_ in entries);angle=-math.pi/2
    if total==0:return
    for label,value,color in entries:
        end=angle+math.tau*value/total
        if value>0:p.poly([*_arc(cx,cy,radius,angle,end),*_arc(cx,cy,radius*inner,end,angle)],color)
        angle=end

def mosaic(p,r,rows):
    """rows: (label, [(label, nonnegative count, color), ...]).
    Both dimensions preserve joint counts; no gutters in quantitative areas.
    """
    sums=[sum(v for _,v,_ in values) for _,values in rows]
    active=[(row,total) for row,total in zip(rows,sums) if total>0]
    for ((label,values),total),cell in zip(active,r.split([t for _,t in active])):
        positive=[(n,v,c) for n,v,c in values if v>0]
        for (name,value,color),slot in zip(positive,cell.split([v for _,v,_ in positive],'y')):
            p.rect(*slot.args(),color)
            if slot.w>p.text_width(str(value),7)+4 and slot.h>10:p.centered(slot.center[0],slot.center[1]-4,str(value),7,contrast_ink(color),True)
        if cell.w>p.text_width(label,8):p.centered(cell.center[0],r.y+r.h+3,label,8,ink)

def partition(p,r,entries,*,axis='x',levels=None):
    """Hierarchical slice-and-dice treemap or icicle. Entries: (label, value, color, children).
    Children use their own totals; for hierarchy, supply additive values.
    """
    def draw(rect,items,depth,direction):
        items=[e for e in items if e[1]>0]
        if not items:return
        for (label,value,color,children),cell in zip(items,rect.split([e[1] for e in items],direction)):
            if levels:
                row=Rect(cell.x,r.y+depth*r.h/levels,cell.w,r.h/levels)
                p.rect(*row.args(),color)
                if row.w>p.text_width(label,7)+3:p.centered(row.center[0],row.center[1]-4,label,7,contrast_ink(color))
                if children and depth+1<levels:draw(cell,children,depth+1,'x')
            elif children:draw(cell,children,depth+1,'y' if direction=='x' else 'x')
            else:
                p.rect(*cell.args(),color)
                if cell.w>p.text_width(label,7)+4 and cell.h>12:p.centered(cell.center[0],cell.center[1]-4,label,7,contrast_ink(color))
    draw(r,entries,0,'x' if levels else axis)

def alluvial(p,r,stages,paths,*,gap=7,node_width=8):
    """Conserved multistage cohorts, one physical width scale and exact path identity.
    stages: node tuples (key,label,color); paths: (tuple of keys,value,color).
    """
    from collections import Counter
    from ..pdf import rgb
    counts=[Counter() for _ in stages]
    paths=tuple((keys,v,c) for keys,v,c in paths if v>0)
    total=sum(v for _,v,_ in paths)
    if not total:return tuple({} for _ in stages)
    for keys,v,_ in paths:
        for counter,key in zip(counts,keys):counter[key]+=v
    active=[tuple(node for node in stage if counter[node[0]]>0) for stage,counter in zip(stages,counts)]
    k=(r.h-gap*(max(map(len,active))-1))/total
    xs=[r.x+i*(r.w-node_width)/(len(stages)-1) for i in range(len(stages))]
    maps=[]
    for stage,counter in zip(active,counts):
        y=r.y+(r.h-k*total-gap*(len(stage)-1))/2;slots={}
        for key,label,color in stage:
            h=counter[key]*k;slots[key]=(y,h,label,color);y+=h+gap
        maps.append(slots)
    offsets=[{key:row[0] for key,row in slots.items()} for slots in maps]
    H=p.h
    for keys,v,color in paths:
        ys=[offset[key] for offset,key in zip(offsets,keys)]
        h=v*k
        for offset,key in zip(offsets,keys):offset[key]+=h
        for i,(y,z) in enumerate(zip(ys,ys[1:])):
            x=xs[i]+node_width;u=xs[i+1];m=(u-x)*.45
            p.cmd.append(f'{rgb(color)} rg {x} {H-y} m {x+m} {H-y} {u-m} {H-z} {u} {H-z} c {u} {H-z-h} l {u-m} {H-z-h} {x+m} {H-y-h} {x} {H-y-h} c h f')
    for slots,x in zip(maps,xs):
        for y,h,label,color in slots.values():p.rect(x,y,node_width,h,color)
    return tuple(maps)

def flows(p,r,left,right,links,*,gap=7,node_width=8):
    return alluvial(p,r,(left,right),[((a,b),v,c) for a,b,v,c in links],gap=gap,node_width=node_width)

def event_raster(p,r,lanes,domain,ticks=()):
    """Instantaneous events (time,color), not durations."""
    x,_=axes(p,r,domain,(0,len(lanes)),xticks=ticks)
    cells=r.split([1]*len(lanes),'y')
    with _clip(p,r):
        for (_,events),cell in zip(lanes,cells):
            for time,color in events:
                if _finite(time):route(p,[(x(time),cell.y+2),(x(time),cell.y+cell.h-2)],color,.8,head=False)
    for (name,_),cell in zip(lanes,cells):p.text(r.x-5-p.text_width(name,8),cell.center[1]-4,name,8,ink)
    return x

def waffle(p,r,entries,columns,*,gap=1):
    """Exact integer units; each occupied square is one count."""
    total=sum(v for _,v,_ in entries)
    if not total:return
    rows=math.ceil(total/columns)
    cells=iter(r.fit(columns/rows).grid(columns,rows,gap))
    for label,value,color in entries:
        for _ in range(value):p.rect(*next(cells).args(),color)

def sunburst(p,r,entries,levels,*,inner=.15):
    """Additive tree shares the same entry schema as partition."""
    cx,cy=r.center;radius=min(r.w,r.h)/2
    unit=radius*(1-inner)/levels
    # Keep parent span immutable during sibling iteration.
    def visit(items,a,b,depth):
        total=sum(e[1] for e in items)
        if not total:return
        span=b-a;r0=radius*inner+depth*unit;r1=r0+unit
        for label,value,color,children in items:
            end=a+span*value/total
            if value>0:
                p.poly([*_arc(cx,cy,r1,a,end),*_arc(cx,cy,r0,end,a)],color)
                if children and depth+1<levels:visit(children,a,end,depth+1)
            a=end
    visit(entries,-math.pi/2,3*math.pi/2,0)

def pareto(p,r,pairs,xdomain,ydomain,xticks=(),yticks=(),*,maximize_x=True,maximize_y=True,color=teal):
    """Two-objective nondominance, O(n log n); ties share a frontier coordinate."""
    vals=set((a,b) for a,b in pairs if _finite(a,b))
    sx=1 if maximize_x else -1;sy=1 if maximize_y else -1
    order=sorted(vals,key=lambda t:(-sx*t[0],-sy*t[1]))
    front=[];best=-math.inf
    for a,b in order:
        if sy*b>best:front.append((a,b));best=sy*b
    x,y=points(p,r,[('Candidates',sorted(vals),C['slot'])],xdomain,ydomain,xticks,yticks)
    with _clip(p,r):
        if len(front)>1:route(p,[(x(a),y(b)) for a,b in front],color,1,head=False)
        for a,b in front:_dot(p,x(a),y(b),2.9,color)
    return tuple(front)

def upset(p,r,sets,columns,*,color=teal):
    """columns: (exact membership tuple, count); sets in caller order."""
    top,bottom=r.split([1.1,1],axis='y',gap=3)
    cells=top.split([1]*len(columns),gap=3)
    matrix=bottom.split([1]*len(sets),'y',gap=2)
    maximum=max((count for _,count in columns),default=0)
    if not maximum:return
    for cell,(membership,count) in zip(cells,columns):
        h=(top.h-12)*count/maximum
        p.rect(cell.x+cell.w*.2,top.y+top.h-h,cell.w*.6,h,color)
        p.centered(cell.center[0],top.y+top.h-h-10,str(count),7.5,ink)
        ys=[row.center[1] for row,active in zip(matrix,membership) if active]
        if ys:route(p,[(cell.center[0],min(ys)),(cell.center[0],max(ys))],ink,.75,head=False)
        for row,active in zip(matrix,membership):_dot(p,cell.center[0],row.center[1],2.4,ink if active else C['grid'])
    for name,row in zip(sets,matrix):p.text(r.x-5-p.text_width(name,7.5),row.center[1]-4,name,7.5,ink)

def contours(p,r,xs,ys,values,levels,colors,xticks=(),yticks=()):
    """Piecewise-linear scalar field on a triangulated regular grid.
    A fixed diagonal resolves cell topology; no inferred smoothing.
    """
    from bisect import bisect_left,bisect_right
    x,y=axes(p,r,(xs[0],xs[-1]),(ys[0],ys[-1]),xticks,yticks)
    levels=tuple(levels)
    with _clip(p,r):
        for j in range(len(ys)-1):
            for i in range(len(xs)-1):
                a=(xs[i],ys[j],values[j][i]);b=(xs[i+1],ys[j],values[j][i+1])
                c=(xs[i+1],ys[j+1],values[j+1][i+1]);d=(xs[i],ys[j+1],values[j+1][i])
                for triangle in ((a,b,c),(a,c,d)):
                    if not _finite(*(v[2] for v in triangle)):continue
                    lo=min(v[2] for v in triangle);hi=max(v[2] for v in triangle)
                    for k in range(bisect_left(levels,lo),bisect_right(levels,hi)):
                        level=levels[k];pts=[]
                        for u,v in zip(triangle,(*triangle[1:],triangle[0])):
                            if min(u[2],v[2])<=level<max(u[2],v[2]):
                                f=(level-u[2])/(v[2]-u[2])
                                pts.append((x(u[0]+f*(v[0]-u[0])),y(u[1]+f*(v[1]-u[1]))))
                        if len(pts)==2:route(p,pts,colors[k],.9,head=False)
    return x,y

def dendrogram(p,r,tree):
    """Left-facing linkage tree; leaves are integer row indices.
    Internal nodes are (left,right,merge distance); returns row order.
    """
    order=[]
    def leaves(t):
        if isinstance(t,int):order.append(t)
        else:leaves(t[0]);leaves(t[1])
    leaves(tree)
    cells=r.split([1]*len(order),'y',gap=1)
    ys={key:cell.center[1] for key,cell in zip(order,cells)}
    right=r.x+r.w;maximum=tree[2] if not isinstance(tree,int) else 0
    def visit(t):
        if isinstance(t,int):return right,ys[t]
        a,b,d=t
        ax,ay=visit(a);bx,by=visit(b)
        xx=right-r.w*d/maximum if maximum else right
        route(p,[(ax,ay),(xx,ay),(xx,by),(bx,by)],muted,.8,head=False)
        return xx,(ay+by)/2
    visit(tree)
    return tuple(order)

def arc_network(p,r,nodes,edges,*,width=1.0):
    """Undirected relationship graph with fixed node order.
    edges contain (source index,target index,color); width is not a count.
    """
    from ..pdf import rgb
    cells=r.split([1]*len(nodes))
    xs=[cell.center[0] for cell in cells];base=r.y+r.h-13
    span=max(xs)-min(xs)
    for i,j,color in edges:
        if i==j:continue
        a,b=sorted((xs[i],xs[j]));h=(base-r.y)*(b-a)/span
        H=p.h
        p.cmd.append(f'q {rgb(color)} RG {width} w {a} {H-base} m {a} {H-base+h*1.333333} {b} {H-base+h*1.333333} {b} {H-base} c S Q')
    for x,(label,color) in zip(xs,nodes):
        _dot(p,x,base,3,color);p.centered(x,base+5,label,7.5,ink)



