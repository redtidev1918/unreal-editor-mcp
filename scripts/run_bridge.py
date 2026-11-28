"""Start a Python stdio bridge with its entry directory as cwd."""
import os
from pathlib import Path
import runpy
import sys

if len(sys.argv) < 2:
    raise SystemExit("usage: run_bridge.py ENTRY.py [ARG ...]")

entry = Path(sys.argv[1]).resolve(strict=True)
os.chdir(entry.parent)
sys.path[0] = str(entry.parent)
sys.argv = [str(entry), *sys.argv[2:]]
runpy.run_path(str(entry), run_name="__main__")
