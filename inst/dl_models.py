import os, sys, traceback
from urllib.parse import urlparse
root = sys.argv[1] if len(sys.argv) > 1 else (os.environ.get('ALF_ROOT') or os.getcwd())
sys.path.insert(0, root)
print('root=%s alf=%s' % (root, os.path.isdir(os.path.join(root, 'alf'))), flush=True)
print('sys.path[:4]=%r' % (sys.path[:4],), flush=True)
from alf import models, download, ttsengine  # noqa

def show(tag, items):
    for it in items:
        try:
            host = urlparse(it.get('url') or '').netloc
        except Exception:
            host = '?'
        print('  SRC %-12s %s %s %s' % (tag, host, it.get('name'), it.get('size')), flush=True)

for t in ['stems6', 'dereverb', 'dereverb2', 'breath', 'denoise', 'transcribe']:
    try:
        items = models.all_items(t)
        print('TOOL %s items=%d missing=%d' % (t, len(items), len(models.plan_missing(t))), flush=True)
        show(t, items)
        download.fetch_all(items, models.tool_model_dir(t))
        print('  DL %s ok missing_now=%d' % (t, len(models.plan_missing(t))), flush=True)
    except Exception as e:
        print('  DL %s FAIL %s: %s' % (t, type(e).__name__, str(e)[:300]), flush=True)
        traceback.print_exc()

try:
    print('TTS voices: %r' % (ttsengine.voices(),), flush=True)
except Exception as e:
    print('TTS voices FAIL %s' % e, flush=True)
try:
    print('TTS current: %r' % (ttsengine.current(),), flush=True)
except Exception as e:
    print('TTS current FAIL %s' % e, flush=True)
try:
    eng = ttsengine.engine_items()
    print('ENGINE items=%d' % len(eng), flush=True)
    show('engine', eng)
    download.fetch_all(eng, models.engine_dir())
    print('  DL engine ok', flush=True)
except Exception as e:
    print('  DL engine FAIL %s: %s' % (type(e).__name__, str(e)[:300]), flush=True)
    traceback.print_exc()
try:
    vs = ttsengine.voices() or []
    key = ''
    for v in vs:
        key = v.get('key') if isinstance(v, dict) else v
        if key:
            break
    print('PICKED voice=%r' % (key,), flush=True)
    if key:
        vi = ttsengine.voice_items(key)
        show('voice', vi)
        download.fetch_all(vi, models.engine_dir())
        print('  DL voice ok state=%r' % (ttsengine.voice_state(key),), flush=True)
except Exception as e:
    print('  DL voice FAIL %s: %s' % (type(e).__name__, str(e)[:300]), flush=True)
    traceback.print_exc()
