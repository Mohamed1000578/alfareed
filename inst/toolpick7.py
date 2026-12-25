# -*- coding: utf-8 -*-
"""فحص أداة واحدة في عملية لوحدها: هل زر اختيار الملف بيفتح المنتقي؟

الدليل المطلوب هو إن المنتقي يتفتح فعلًا (الفشل القديم كان «غير متاح»).
بعد ما المنتقي يتفتح بنسجّل النتيجة ونخرج فورًا، فما بنستناش معالجة الملف.
"""
import os
import sys
import threading
import time
import traceback

try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = (os.environ.get('ALF_TOOL') or '0').strip()
OUT = os.path.join(os.environ.get('TEMP') or '.', 'tp7-%s.txt' % TOOL)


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
from alf import ui, tools  # noqa: E402

frame = ui.MainFrame()
frame.Show()
for _ in range(20):
    wx.Yield()
    time.sleep(0.02)
try:
    frame._ask = lambda *a, **k: False
except Exception:
    pass
STUB = str(os.environ.get('ALF_STUB_MODELS') or '1').strip() != '0'
asked = {'n': 0, 'q': ''}
if STUB:
    # بوابات النماذج مش موضوع الفحص: بنعدّيها عشان نشوف المنتقي نفسه
    for name in ('ensure_stt_model', 'ensure_tool_model'):
        try:
            setattr(frame, name, lambda *a, **k: True)
        except Exception:
            pass
else:
    def _ask(*a, **k):
        asked['n'] += 1
        asked['q'] = str(a[0] if a else k.get('text') or '')[:120]
        return False
    try:
        frame._ask = _ask
        frame.ask_download = _ask
        frame._confirm_download = _ask
    except Exception:
        pass

count = len(tools.COMBO)
say('COUNT=%d' % count)
try:
    idx = int(TOOL)
except Exception:
    idx = -1
if idx < 0 or idx >= count:
    say('FAIL no such tool index (count=%d)' % count)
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

state = {'opened': False, 'kind': '', 'err': ''}


class FakeFile(object):
    def __init__(self, *a, **k):
        state['opened'] = True
        state['kind'] = 'file'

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
        state['opened'] = True
        state['kind'] = 'folder'

    def ShowModal(self):
        return wx.ID_OK

    def GetPath(self):
        return folder

    def Destroy(self):
        pass


wx.FileDialog = FakeFile
wx.DirDialog = FakeDir


before_windows = set()
try:
    before_windows = set(int(w.GetHandle()) for w in wx.GetTopLevelWindows())
except Exception:
    pass


def work():
    try:
        frame.on_pick_file(None, why='فحص')
    except Exception:
        state['err'] = traceback.format_exc()[-900:]


th = threading.Thread(target=work, daemon=True)
th.start()
deadline = time.time() + 20
while time.time() < deadline and not state['opened'] and not state['err']:
    time.sleep(0.1)
new_win = 0
try:
    new_win = len([w for w in wx.GetTopLevelWindows() if int(w.GetHandle()) not in before_windows])
except Exception:
    new_win = -1
say('OPENED=%s KIND=%s NEW_WINDOWS=%s' % (state['opened'], state['kind'] or '-', new_win))
say('ERR=%s' % (state['err'] or 'none'))
if STUB:
    ok = (not state['err']) and (state['opened'] or new_win > 0)
else:
    # في وضع «النموذج ناقص» المطلوب: سؤال يظهر، ومفيش انهيار، والتطبيق عايش
    ok = (not state['err']) and (asked['n'] > 0 or state['opened'])
try:
    import os as _os
    lg = _os.path.join(_os.environ.get('LOCALAPPDATA') or '.', 'الفريد', 'alfareed.log')
    if _os.path.isfile(lg):
        tail = open(lg, encoding='utf-8', errors='replace').read().splitlines()[-6:]
        for line in tail:
            say('LOG %s' % line[-160:])
except Exception:
    pass
say('ASKED=%d Q=%s' % (asked['n'], asked['q'] or '-'))
say('RESULT=%s' % ('PASS' if ok else 'FAIL'))
os._exit(0 if ok else 4)
