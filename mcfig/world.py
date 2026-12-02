"""Layered Minecraft geometry. All coordinates are in native block units."""
from dataclasses import dataclass
from typing import Mapping, Iterable

@dataclass(frozen=True,slots=True)
class Block:
    identifier: str
    position: tuple[float,float,float]
    properties: Mapping[str,str] | None = None
    climate: tuple[float,float] | None = None

class World:
    def __init__(self):
        self.layers={}
    def add(self,layer,position,identifier,properties=None,climate=None):
        position=tuple(position)
        self.layers.setdefault(layer,{})[position]=Block(identifier,position,properties,climate)
        return self
    def view(self,layers=None,*,omit=None,offsets=None):
        """Last layer at a location wins; exclude cells before applying offsets."""
        layers=self.layers if layers is None else layers
        offsets=offsets or {}
        cells={}
        for layer in layers:
            delta=offsets.get(layer,(0,0,0))
            for pos,block in self.layers[layer].items():
                if omit is not None and omit(layer,block):continue
                target=tuple(a+b for a,b in zip(pos,delta))
                cells[target]=Block(block.identifier,target,block.properties,block.climate)
        return tuple(cells.values())
    def geometry(self):
        return {layer:[dict(xyz=b.position,block=b.identifier,properties=b.properties) for b in cells.values()]
                for layer,cells in self.layers.items()}
