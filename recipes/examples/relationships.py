"""Conceptual agent dependency graph and native crafting recipe; no experiment data."""
from mcfig.api import Figure, Rect, Item, Node, Edge, mm, heading_block, layered_graph, recipe, rule
from mcfig.paths import FIGURES

out=FIGURES/'Examples'/'Relationships'
w=mm(165)
p=Figure(w,242,directory=out)
heading_block(p,Rect(9,7,w-18,32),'From resources to executable skills',
              'Conceptual dependency graph; not an observed agent trace.',material='oak_planks',divider=True)
p.text(9,47,'A  Task dependency structure',10,bold=True)
shape=Rect(0,0,88,48)
nodes=[
    Node('wood',shape,'Gather wood','world',('Resource',),Item('block/oak_log')),
    Node('table',shape,'Crafting table','world',('Station',),Item('block/crafting_table_front')),
    Node('planks',shape,'Prepare planks','action',('Ingredient',),Item('block/oak_planks')),
    Node('sticks',shape,'Prepare sticks','action',('Ingredient',),Item('item/stick')),
    Node('tool',shape,'Craft pickaxe','craft',('Skill output',),Item('item/wooden_pickaxe')),
]
edges=[Edge('wood','planks'),Edge('planks','sticks'),Edge('planks','tool'),Edge('sticks','tool'),Edge('table','tool')]
layered_graph(p,Rect(9,64,w-18,112),nodes,edges)
rule(p,9,181,w-18)
p.text(9,188,'B  Conjunctive recipe',10,bold=True)
recipe(p,Rect(75,201,w-150,31),
       [Item('block/oak_planks','3 planks'),Item('item/stick','2 sticks')],
       Item('item/wooden_pickaxe','1 pickaxe'))
p.write('relationships')
