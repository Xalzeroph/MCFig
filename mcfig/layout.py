"""Physical-page geometry. Coordinates use PDF points, with y increasing downwards."""
from dataclasses import dataclass

def mm(value):return value*72/25.4

@dataclass(frozen=True,slots=True)
class Rect:
    x:float
    y:float
    w:float
    h:float
    @property
    def center(self):return self.x+self.w/2,self.y+self.h/2
    def inset(self,margin):
        return Rect(self.x+margin,self.y+margin,self.w-2*margin,self.h-2*margin)
    def anchor(self,u=.5,v=.5):return self.x+self.w*u,self.y+self.h*v
    def split(self,weights,axis='x',gap=0):
        weights=tuple(weights);total=sum(weights);extent=(self.w if axis=='x' else self.h)-gap*(len(weights)-1)
        cursor=self.x if axis=='x' else self.y
        result=[]
        for weight in weights:
            size=extent*weight/total
            result.append(Rect(cursor,self.y,size,self.h) if axis=='x' else Rect(self.x,cursor,self.w,size))
            cursor+=size+gap
        return tuple(result)
    def grid(self,columns,rows,gap=0):
        return tuple(cell for row in self.split([1]*rows,'y',gap) for cell in row.split([1]*columns,'x',gap))
    def fit(self,aspect):
        w=min(self.w,self.h*aspect);h=w/aspect
        return Rect(self.x+(self.w-w)/2,self.y+(self.h-h)/2,w,h)
    def port(self,target):
        cx,cy=self.center;dx,dy=target[0]-cx,target[1]-cy
        if not dx and not dy:return cx,cy
        k=min(self.w/2/abs(dx) if dx else float('inf'),self.h/2/abs(dy) if dy else float('inf'))
        return cx+k*dx,cy+k*dy
    def routing_port(self,target):
        x,y=self.port(target);u=(x-self.x)/self.w;v=(y-self.y)/self.h
        # Determine the side from the actual radial boundary intersection.
        side=min(((abs(u),'Left'),(abs(1-u),'Right'),(abs(v),'Up'),(abs(1-v),'Down')))[1]
        if side=='Left':u=0
        elif side=='Right':u=1
        elif side=='Up':v=0
        else:v=1
        return u,v,side
    def args(self):return self.x,self.y,self.w,self.h

def ordered_centers(targets,heights,top,bottom,gap=0,weights=None):
    """Exact weighted L2 projection of ordered label centers into a fixed rail.

    Targets are in anchor order; bounds apply to the complete label boxes.
    PAVA takes linear time and space, including variable label heights.
    """
    targets=tuple(targets);heights=tuple(heights)
    n=len(targets)
    if not n:return ()
    weights=(1.,)*n if weights is None else weights
    offsets=[0.]
    for a,b in zip(heights,heights[1:]):
        offsets.append(offsets[-1]+(a+b)/2+gap)
    lo=top+heights[0]/2
    hi=bottom-heights[-1]/2-offsets[-1]
    if lo>hi:raise ValueError('Label rail needs more height')
    blocks=[]
    for i,(target,offset,weight) in enumerate(zip(targets,offsets,weights)):
        blocks.append((i,i+1,weight,(target-offset)*weight))
        while len(blocks)>1:
            a,b=blocks[-2:]
            if a[3]*b[2]<=b[3]*a[2]:break
            blocks[-2:]=[(a[0],b[1],a[2]+b[2],a[3]+b[3])]
    result=[]
    for start,stop,weight,total in blocks:
        center=max(lo,min(hi,total/weight))
        result.extend(center+offsets[i] for i in range(start,stop))
    return tuple(result)

def constrained_rects(bounds,rectangles,*,separations=(),alignments=()):
    """Solve fixed-order physical geometry with Cassowary/Kiwi.
    separations: (before,after,axis,gap); alignments: (a,b,axis,anchor).
    """
    import sys
    from .paths import EXTERNAL
    sys.path.insert(0,str(EXTERNAL/'publication_runtime'/'python'))
    import kiwisolver as k
    solver=k.Solver();items={}
    for key,r in rectangles.items():
        x=k.Variable(str(key)+'.x');y=k.Variable(str(key)+'.y')
        items[key]=(x,y,r)
        for constraint in (x>=bounds.x,y>=bounds.y,x+r.w<=bounds.x+bounds.w,y+r.h<=bounds.y+bounds.h):
            solver.addConstraint(constraint)
        solver.addConstraint((x==r.x)|k.strength.weak);solver.addConstraint((y==r.y)|k.strength.weak)
    for a,b,axis,gap in separations:
        ax,ay,ar=items[a];bx,by,br=items[b]
        solver.addConstraint((bx>=ax+ar.w+gap) if axis=='x' else (by>=ay+ar.h+gap))
    for a,b,axis,anchor in alignments:
        ax,ay,ar=items[a];bx,by,br=items[b]
        solver.addConstraint((ax+anchor*ar.w==bx+anchor*br.w) if axis=='x' else (ay+anchor*ar.h==by+anchor*br.h))
    solver.updateVariables()
    return {key:Rect(x.value(),y.value(),r.w,r.h) for key,(x,y,r) in items.items()}

@dataclass(frozen=True,slots=True)
class Placement:
    target: Rect
    source_width: float
    source_height: float
    crop: tuple | None = None
    fill: bool = False

    @property
    def source_box(self):
        return self.crop or (0,0,self.source_width,self.source_height)

    @property
    def geometry(self):
        a,b,c,d=self.source_box
        r=self.target
        scale=(max if self.fill else min)(r.w/(c-a),r.h/(d-b))
        w,h=(c-a)*scale,(d-b)*scale
        x,y=r.x+(r.w-w)/2,r.y+(r.h-h)/2
        return x,y,w,h,scale

    def point(self,u,v):
        """Normalized source coordinates, top-left origin, mapped into page points."""
        x,y,w,h,s=self.geometry
        a,b,c,d=self.source_box
        return x+(u*self.source_width-a)*s,y+(d-(1-v)*self.source_height)*s
    def points(self,points):return tuple(self.point(u,v) for u,v in points)
    def region(self,box):
        """Map a normalized source rectangle into the page using the actual transform."""
        u,v,w,h=box
        x,y=self.point(u,v);right,bottom=self.point(u+w,v+h)
        return Rect(x,y,right-x,bottom-y)
    def source_region(self,box):
        """Source PDF crop (bottom-left coordinates) of a normalized top-left box."""
        u,v,w,h=box
        return (u*self.source_width,(1-v-h)*self.source_height,
                (u+w)*self.source_width,(1-v)*self.source_height)

