from mcfig.paths import EXTERNAL, LIGHTING, NATIVE_ASSETS
from pathlib import Path
import argparse, subprocess, sys, json
from .paths import ROOT, BLENDER, GAME_ROOT, GAME_WORLD, JAVA, JAVAC, TECTONIC, NODE, RECIPES

def recipes():
    return {p.relative_to(RECIPES).with_suffix('').as_posix():p
            for p in sorted(RECIPES.rglob('*.py')) if not p.name.startswith('_')}

def select(name):
    entries=recipes()
    if name in entries:return entries[name]
    matches=[p for p in entries.values() if p.stem==name]
    if len(matches)==1:return matches[0]
    raise SystemExit('Unknown or ambiguous recipe: '+name)

def blender_job(args):
    command=[str(BLENDER),'-b','--python-exit-code','1','--python',str(ROOT/'mcfig'/'worker.py'),'--',*map(str,args)]
    return subprocess.run(command,cwd=ROOT).returncode

def main(argv=None):
    p=argparse.ArgumentParser(prog='mcfig',description='Minecraft Agent scientific figure production')
    sub=p.add_subparsers(dest='action',required=True)
    setup=sub.add_parser('setup',help='Prepare a project-local runtime and game asset index')
    setup.add_argument('--game-root',type=Path)
    setup.add_argument('--world',type=Path)
    setup.add_argument('--blender',type=Path)
    setup.add_argument('--java',type=Path)
    setup.add_argument('--font-dir',type=Path)
    setup.add_argument('--reuse-only',action='store_true',help='Reuse installed dependencies without downloading')
    sub.add_parser('list',help='List registered source recipes')
    sub.add_parser('doctor',help='Report configured local production resources')
    run=sub.add_parser('run',help='Execute one or more figure recipes using Blender')
    run.add_argument('recipe',nargs='+')
    view=sub.add_parser('review',help='Render PDF previews and report publication properties')
    view.add_argument('directory',type=Path);view.add_argument('--pattern',default='*.pdf');view.add_argument('--scale',type=float,default=None,help='Override publication preview scale for diagnostic review')
    view.add_argument('--metadata-only',action='store_true',help='Inspect existing PDF placements without regenerating previews')
    tool=sub.add_parser('tool',help='Run a named resource or review tool')
    tool.add_argument('name');tool.add_argument('args',nargs=argparse.REMAINDER)
    args=p.parse_args(argv)
    if args.action=='setup':
        from .setup import setup_workspace
        return setup_workspace(args)
    if args.action=='list':
        print('\n'.join(recipes()));return 0
    if args.action=='doctor':
        paths={'blender':BLENDER,'game':GAME_ROOT,'asset_catalog':NATIVE_ASSETS/'asset_catalog.sqlite',
               'lighting':LIGHTING/'minecraft_paper_lighting.blend','font_tools':EXTERNAL/'font_tools',
               'pdfium':EXTERNAL/'pdf_renderer','publication_runtime':EXTERNAL/'publication_runtime'/'python',
               'tectonic':TECTONIC,'elkjs':EXTERNAL/'publication_runtime'/'node_modules'/'elkjs','libavoid':EXTERNAL/'publication_runtime'/'node_modules'/'libavoid-js','java':JAVA,'javac':JAVAC,'world':GAME_WORLD,'node':NODE}
        print(json.dumps({k:{'path':str(v),'present':v is not None and v.exists()} for k,v in paths.items()},indent=2));return 0
    if args.action=='review':
        return blender_job(['review',args.directory.resolve(),args.pattern,args.scale if args.scale is not None else '',int(not args.metadata_only)])
    if args.action=='tool':
        target=ROOT/'tools'/(args.name+'.py')
        if not target.is_file():raise SystemExit('Unknown tool: '+args.name)
        return blender_job(['run',target,*args.args])
    for name in args.recipe:
        code=blender_job(['run',select(name)])
        if code:return code
    return 0
