"""Install MCFig's project-local runtime through the official CLI."""
import sys
from mcfig.cli import main
if __name__ == '__main__':
    raise SystemExit(main(['setup', *sys.argv[1:]]))
