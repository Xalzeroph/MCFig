"""Exact geometry summaries from an authored world, not benchmark results."""
from collections import Counter
from mcfig.api import World, Figure, Rect, mm, native_palette, heading_block, chart_area, bars, heatmap, colorbar, rule
from mcfig.paths import FIGURES

out=FIGURES/'Examples'/'Geometry_Statistics'
world=World()
for x in range(5):
    for y in range(5):
        world.add('foundation',(x,y,0),'stone_bricks')
        if x in (0,4) or y in (0,4):
            if (x,y)!=(2,0):
                for z in (1,2):
                    world.add('walls',(x,y,z),'oak_planks')
for x,y,block in [(1,3,'crafting_table'),(3,3,'furnace'),(3,1,'chest')]:
    world.add('stations',(x,y,1),block)
counts=Counter({layer:len(cells) for layer,cells in world.layers.items()})
columns=Counter((b.position[0],b.position[1]) for b in world.view())
matrix=[[columns[x,y] for x in range(5)] for y in reversed(range(5))]
palette=native_palette()
w=mm(165);p=Figure(w,220,directory=out)
heading_block(p,Rect(9,7,w-18,32),'Measuring authored world geometry',
              'Exact block counts and spatial occupancy; no empirical agent measurements.',material='stone_bricks',divider=True)
left,right=Rect(9,48,w-18,148).split([1.1,1],gap=22)
labels=['Base','Walls','Stations'];icons=['block/stone_bricks','block/oak_planks','block/crafting_table_front']
ticks=list(range(0, max(counts.values())+10,10))
plot=chart_area(p,left,title='A  Blocks by layer',yticks=ticks,categories=labels,icons=icons,icon_size=13,value_labels=True)
bars(p,plot,labels,[('Blocks',list(counts.values()),palette['primary'])],(0,ticks[-1]),ticks=ticks,icons=icons,icon_size=13,value_labels=True)
body=heading_block(p,right,'B  Occupied cells per column','Top-down x-y grid',panel_title=True)
r=Rect(body.x,body.y,body.w,body.h-22).fit(1)
maximum=max(columns.values())
heatmap(p,r,matrix,(0,maximum),annotate=True,fmt='.0f')
colorbar(p,Rect(r.x+r.w*.2,r.y+r.h+5,r.w*.6,5),(0,maximum))
rule(p,9,204,w-18)
p.text(9,209,f'{sum(counts.values())} authored records; {len(world.view())} unique occupied cells.',7.5)
p.write('geometry_statistics')
