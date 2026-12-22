import os, sys
sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else (os.environ.get('ALF_ROOT') or os.getcwd()))
from alf import ttsengine
vs = ttsengine.voices() or []
key = ''
for v in vs:
    key = v.get('key') if isinstance(v, dict) else v
    if key:
        break
sys.stdout.write(str(key or ''))
