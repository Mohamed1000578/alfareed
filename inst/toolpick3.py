# -*- coding: utf-8 -*-
"""فحص أداة واحدة في عملية لوحدها: تفتح، وتختار ملف، وتخرج.

ALF_TOOL: فهرس الأداة أو مفتاحها. كل عملية بتكتب ملفًا باسمها وبعدها تخرج
خروجًا صريحًا، فما فيهاش تعليق ولا تراكم نوافذ.
"""
import os
import sys
import time
import traceback

try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = (os.environ.get('ALF_TOOL') or '0').strip()
OUT = os.path.join(os.environ.get('TEMP') or '.', 'tp3-%s.txt' % TOOL)


def say(s):
    try:
        with open(OUT, 'a', encoding='utf-8') as f:
            f.write('%s\n' % s)
    except Exception:
        pass
    try:
        print(s)
        sys.stdout.flush()
    except Exception:
        pass


src = open(os.path.join(HERE, 'alfareed.pyw'), encoding='utf-8').read()
exec(src.split('def main(')[0])
_load_blobs()
_install()

import wx  # noqa: E402

say('START tool=%s' % TOOL)
app = wx.App(False)
from alf import ui, tools, settings, logs  # noqa: E402

frame = ui.MainFrame()
frame.Show()
for _ in range(20):
    wx.Yield()
    time.sleep(0.02)
try:
    frame._ask = lambda *a, **k: False
except Exception:
    pass

idx = None
for i, t in enumerate(tools.COMBO):
    if str(i) == TOOL or str(t.get('key')) == TOOL:
        idx = i
        break
say('COUNT=%d IDX=%s' % (len(tools.COMBO), idx))
if idx is None:
    say('FAIL unknown tool')
    os._exit(2)

try:
    frame.set_tool(idx)
    for _ in range(10):
        wx.Yield()
        time.sleep(0.02)
    cur = frame.current_tool()
    say('KEY=%s SRC=%s KIND=%s' % (cur.get('key'), frame.current_src(), cur.get('kind')))
except Exception:
    say('FAIL set_tool %s' % traceback.format_exc()[-500:])
    os._exit(3)

wav = os.path.join(os.environ.get('TEMP') or '.', 'probe.wav')
if not os.path.isfile(wav):
    import wave
    with wave.open(wav, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b'\x00\x00' * 16000)
folder = os.environ.get('TEMP') or '.'


class FakeFile(object):
    def __init__(self, *a, **k):
        pass

    def ShowModal(self):
        return wx.ID_OK

    def GetPath(self):
        return wav

    def SetTitle(self, *a):
        pass

    def Destroy(self):
        pass


class FakeDir(object):
    def __init__(self, *a, **k):
        pass

    def ShowModal(self):
        return wx.ID_OK

    def GetPath(self):
        return folder

    def Destroy(self):
        pass


wx.FileDialog = FakeFile
wx.DirDialog = FakeDir
say('dialogs faked')

err = ''
t0 = time.time()
try:
    frame.on_pick_any(None)
except Exception:
    err = traceback.format_exc()[-900:]
say('PICK elapsed=%.1fs err=%s' % (time.time() - t0, err or 'none'))

sel = ''
try:
    sel = str(getattr(ui, 'SELECTED', {}).get('path') or '')
except Exception:
    sel = ''
say('SELECTED=%s' % sel[:120])
say('ALIVE=%s' % (not err))
say('OK' if not err else 'FAIL')
os._exit(0 if not err else 4)
