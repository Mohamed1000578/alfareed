# -*- coding: utf-8 -*-
"""تجربة من الأول للآخر على المثبت: مسافة، زر حفظ حقيقي، قراءة الملف من القرص،
ثم عملية جديدة تمامًا (process جديد) تقرأ القيمة، ثم إغلاق أثناء عملية."""
import json
import os
import subprocess
import sys
import tempfile
import time
import wave

import numpy as np

try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

ROOT = sys.argv[1]
MODE = sys.argv[2] if len(sys.argv) > 2 else 'run'
sys.path.insert(0, ROOT)
_src = open(os.path.join(ROOT, 'alfareed.pyw'), encoding='utf-8').read()
exec(_src.split('def main(')[0])
_load_blobs()
_install()

import wx  # noqa: E402
from alf import paths, settings, ui  # noqa: E402

FILE = settings._path()

def raw_file(tag):
    try:
        d = json.load(open(FILE, encoding='utf-8'))
        print('  [%s] الملف على القرص: confirmClose=%r keepAwake=%r theme=%r | حجم=%d' % (
            tag, d.get('confirmClose'), d.get('keepAwake'), d.get('theme'),
            os.path.getsize(FILE)))
        return d
    except Exception as e:
        print('  [%s] تعذّر قراءة الملف: %s' % (tag, e))
        return {}

if MODE == 'read':
    # عملية جديدة تمامًا: تقرأ الملف من القرص وتفتح النافذة زي التشغيل العادي
    print('=== قراءة من عملية جديدة ===')
    print('  settings file =', FILE, '| موجود =', os.path.isfile(FILE))
    print('  settings.get(confirmClose) =', settings.get('confirmClose'))
    print('  settings.get(keepAwake) =', settings.get('keepAwake'))
    print('  settings.get(theme) =', settings.get('theme'))
    app = wx.App(False)
    f = ui.MainFrame()
    f.Show(True)
    for _ in range(5):
        wx.Yield()
        time.sleep(0.05)
    print('  النافذة: chkClose =', f.chkClose.GetValue(),
          '| chkAwake =', f.chkAwake.GetValue(),
          '| chkDay =', f.chkDay.GetValue())
    sys.exit(0)

TMP = tempfile.mkdtemp(prefix='e2e-')
SAVE_DIR = os.path.join(TMP, 'save')
os.makedirs(SAVE_DIR, exist_ok=True)
WAV = os.path.join(TMP, 't.wav')
n = 44100 * 3
t = np.arange(n) / 44100.0
sig = 0.4 * np.sin(2 * np.pi * 440 * t)
with wave.open(WAV, 'wb') as w:
    w.setnchannels(2)
    w.setsampwidth(2)
    w.setframerate(44100)
    w.writeframes(np.repeat((sig * 32767).astype('<i2')[:, None], 2, axis=1).tobytes())

app = wx.App(False)
frame = ui.MainFrame()
frame.Show(True)
frame.Raise()
frame._save_dir = SAVE_DIR
for _ in range(6):
    wx.Yield()
    time.sleep(0.1)

print('=== ١) تشغيل البرنامج ===')
print('  ملف الإعدادات =', FILE)
raw_file('قبل أي حاجة')

print('\n=== ٢) مسافة على «تأكيد الإغلاق» ===')
frame.notebook.SetSelection(0)
for _ in range(3):
    wx.Yield()
frame.chkClose.SetFocus()
wx.Yield()
before = frame.chkClose.GetValue()
import ctypes
u32 = ctypes.windll.user32
h = frame.chkClose.GetHandle()
u32.SendMessageW(h, 0x0100, 0x20, 0x00000001)
u32.SendMessageW(h, 0x0101, 0x20, 0xC0000001)
for _ in range(6):
    wx.Yield()
    time.sleep(0.05)
after = frame.chkClose.GetValue()
print('  قبل=%s بعد=%s -> %s' % (before, after, 'اتقلب' if before != after else 'ما اتقلبش'))
raw_file('بعد المسافة، قبل الحفظ')

print('\n=== ٣) زر «حفظ الإعدادات» نفسه (نقرة حقيقية على الزر) ===')
btn = getattr(frame, 'btnSaveSettings', None)
print('  الزر موجود =', btn is not None, '| ظاهر =', btn.IsShown() if btn else None,
      '| مفعّل =', btn.IsEnabled() if btn else None,
      '| اسمه =', btn.GetLabel() if btn else None)
tab_before = frame.notebook.GetSelection()
u32.SendMessageW(btn.GetHandle(), 0x00F5, 0, 0)   # BM_CLICK
for _ in range(8):
    wx.Yield()
    time.sleep(0.1)
tab_after = frame.notebook.GetSelection()
print('  التبويب قبل=%s بعد=%s -> %s' % (tab_before, tab_after,
      'الزر اتنفّذ' if tab_after != tab_before else 'الزر ما اتنفّذش'))
print('  قيمة التشيك بعد الحفظ =', frame.chkClose.GetValue())
raw_file('بعد الحفظ بالزر')

print('\n=== ٤) قفل البرنامج ===')
try:
    frame.ask_close = lambda *a, **k: True
    frame._quit_requested = True
    frame.on_close(None)
except Exception as e:
    print('  on_close:', e)
for _ in range(6):
    wx.Yield()
    time.sleep(0.1)
raw_file('بعد القفل')

print('\n=== ٥) عملية جديدة تقرأ ===')
r = subprocess.run([sys.executable, os.path.abspath(__file__), ROOT, 'read'],
                   capture_output=True, text=True, encoding='utf-8', errors='replace')
print(r.stdout.strip())
if r.returncode != 0:
    print('  stderr:', (r.stderr or '')[-500:])
