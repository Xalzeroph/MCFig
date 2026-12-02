"""A self-contained scientific illustration with native Minecraft geometry."""
from mcfig.api import Scene, World, Figure, Rect, View, mm, rule
from mcfig.paths import FIGURES
out=FIGURES/'Examples'/'Overview'
world=World()
for x in range(3):
    for y in range(3):
        world.add('ground',(x,y,-1),'grass_block')
world.add('station',(1,1,0),'crafting_table')
world.add('resources',(0,1,0),'oak_log',{'axis':'y'})
world.add('resources',(2,1,0),'oak_planks')
scene=Scene()
scene.populate(world.view(),climate=(0.7,0.4))
camera=scene.camera((8,-10,9),(1,1,.0),720,540,orthographic=6,margin=.05)
scene.export('workshop',camera,out)
width=mm(90)
figure=Figure(width,185,directory=out)
figure.text(9,6,'A native crafting workspace',11,bold=True)
figure.text(9,22,'Conceptual illustration; not an observed episode.',7.5)
rule(figure,9,35,width-18)
View(out/'workshop.pdf').draw(figure,Rect(9,39,width-18,125))
figure.text(9,169,'Original assets | physical lighting | vector geometry',7.5)
figure.write('overview')
