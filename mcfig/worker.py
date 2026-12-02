"""Blender-side entry point for the official CLI."""
import sys,runpy
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
args=sys.argv[sys.argv.index('--')+1:]
if args[0]=='run':
    target=Path(args[1]);sys.argv=[str(target),*args[2:]]
    runpy.run_path(str(target),run_name='__main__')
elif args[0]=='review':
    from mcfig.review import review
    review(Path(args[1]),args[2],scale=float(args[3]) if args[3] else None,preview=bool(int(args[4])))
else:
    raise ValueError(args[0])
