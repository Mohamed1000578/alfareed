import os, sys
root = sys.argv[1] if len(sys.argv) > 1 else (os.environ.get('ALF_ROOT') or os.getcwd())
sys.path.insert(0, root)
import alfboot
alfboot.load(root)
from alf import ttsengine
vs = ttsengine.voices() or []
key = ''
for v in vs:
    key = v[0] if isinstance(v, (tuple, list)) else (v.get('key') if isinstance(v, dict) else v)
    if key:
        break
sys.stdout.write(str(key or ''))
