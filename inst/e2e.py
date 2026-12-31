# -*- coding: utf-8 -*-
"""الفحص الكامل على المثبت: مسافة، زر حفظ حقيقي، قراءة من القرص، عملية جديدة،
وأربع حالات للإغلاق (تشيك مفتوح/مقفول × عملية قائمة/مش قائمة)."""
import ctypes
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
from alf import settings, tools as alftools, ui  # noqa: E402

FILE = settings._path()
u32 = ctypes.windll.user32
WM_KEYDOWN, WM_KEYUP, VK_SPACE, BM_CLICK = 0x0100, 0x0101, 0x20, 0x00F5

def disk(tag):
    try:
        d = json.load(open(FILE, encoding='utf-8'))
        print('  [%s] الملف على القرص: confirmClose=%r | حجم=%d' % (
            tag, d.get('confirmClose'), os.path.getsize(FILE)))
        return d
    except Exception as e:
        print('  [%s] تعذّر قراءة الملف: %s' % (tag, e))
        return {}

if MODE == 'read':
    print('=== قراءة من عملية جديدة (زي فتح البرنامج من جديد) ===')
    print('  الملف =', FILE, '| موجود =', os.path.isfile(FILE))
    print('  settings.get(confirmClose) =', repr(settings.get('confirmClose')))
    app = wx.App(False)
    f = ui.MainFrame()
    f.Show(True)
    for _ in range(6):
        wx.Yield()
        time.sleep(0.05)
    print('  النافذة: chkClose =', f.chkClose.GetValue(),
          '| نصه =', f.chkClose.GetLabel())
    sys.exit(0)

TMP = tempfile.mkdtemp(prefix='e2e-')
SAVE_DIR = os.path.join(TMP, 'save')
os.makedirs(SAVE_DIR, exist_ok=True)
WAV = os.path.join(TMP, 't.wav')
n = 44100 * 3
t = np.arange(n) / 44100.0
with wave.open(WAV, 'wb') as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(44100)
    w.writeframes(np.repeat((0.4 * np.sin(2 * np.pi * 440 * t) * 32767).astype('<i2')[:, None], 2, axis=1).tobytes())

app = wx.App(False)
frame = ui.MainFrame()
frame.Show(True)
frame.Raise()
frame._save_dir = SAVE_DIR
for _ in range(6):
    wx.Yield(); time.sleep(0.1)

print('=== ١) تشغيل البرنامج ===')
print('  ملف الإعدادات =', FILE)
disk('قبل')

print('\n=== ٢) مسافة على «تأكيد قبل إغلاق البرنامج» ===')
frame.notebook.SetSelection(0)
for _ in range(3):
    wx.Yield()
frame.chkClose.SetFocus()
wx.Yield()
before = frame.chkClose.GetValue()
h = frame.chkClose.GetHandle()
u32.SendMessageW(h, WM_KEYDOWN, VK_SPACE, 0x00000001)
u32.SendMessageW(h, WM_KEYUP, VK_SPACE, 0xC0000001)
for _ in range(6):
    wx.Yield(); time.sleep(0.05)
after = frame.chkClose.GetValue()
print('  قبل=%s بعد=%s -> %s' % (before, after, 'اتقلب' if before != after else 'ما اتقلبش'))
print('  نص التشيك =', frame.chkClose.GetLabel())
disk('بعد المسافة قبل الحفظ')

print('\n=== ٣) نقرة حقيقية على زر «حفظ الإعدادات» ===')
btn = frame.btnSaveSettings
print('  الزر: ظاهر=%s مفعّل=%s نص=%r' % (btn.IsShown(), btn.IsEnabled(), btn.GetLabel()))
tab0 = frame.notebook.GetSelection()
u32.SendMessageW(btn.GetHandle(), BM_CLICK, 0, 0)
for _ in range(10):
    wx.Yield(); time.sleep(0.1)
tab1 = frame.notebook.GetSelection()
print('  التبويب قبل=%s بعد=%s -> %s' % (tab0, tab1, 'الزر اتنفّذ' if tab0 != tab1 else 'الزر ما اتنفّذش'))
disk('بعد الحفظ بالزر')

print('\n=== ٤) قفل البرنامج ===')
frame.ask_close = lambda *a, **k: True
frame._quit_requested = True
try:
    frame.on_close(None)
except Exception as e:
    print('  on_close:', e)
for _ in range(5):
    wx.Yield(); time.sleep(0.1)
disk('بعد القفل')

print('\n=== ٥) عملية جديدة تقرا الملف ===')
r = subprocess.run([sys.executable, os.path.abspath(__file__), ROOT, 'read'],
                   capture_output=True, text=True, encoding='utf-8', errors='replace')
print(r.stdout.strip())
if r.returncode != 0:
    print('  stderr:', (r.stderr or '')[-400:])

print('\n=== ٦) أربع حالات للإغلاق ===')
frame2 = ui.MainFrame()
frame2.Show(True)
frame2._save_dir = SAVE_DIR
for _ in range(5):
    wx.Yield(); time.sleep(0.05)

quit_asks = []
md_calls = []
class _MD(object):
    def __init__(self, *a, **k):
        md_calls.append(a[1] if len(a) > 1 else '')
    def ShowModal(self):
        return wx.ID_NO
    def Destroy(self):
        pass
ui.wx.MessageDialog = _MD
# لازم نجاوب «نعم» على سؤال القفل العادي، وإلا الدالة بترجع قبل سؤال العملية
frame2.ask_close = lambda *a, **k: (quit_asks.append(1), True)[1]
# ما نسمحش للنافذة تتقفل فعلًا بين الحالات، وإلا باقي الحالات تنهار
frame2.Destroy = lambda *a, **k: None
frame2.Hide = lambda *a, **k: None

def case(confirm, job):
    quit_asks.clear(); md_calls.clear()
    frame2.chkClose.SetValue(confirm)
    settings.set('confirmClose', '1' if confirm else '0')
    frame2._quit_requested = False
    frame2._closing = False
    frame2._quitting = False
    started = False
    if job:
        frame2.start_job(alftools.get('fast'), WAV, os.path.join(TMP, 'o%d%d' % (confirm, job)))
        time.sleep(1.2)
        wx.Yield()
        started = bool(frame2.job is not None and frame2.job.running)
    try:
        frame2.on_close(None)
    except Exception as e:
        print('  on_close:', e)
    wx.Yield()
    q, m = len(quit_asks), len(md_calls)
    frame2._quit_requested = False
    frame2._closing = False
    frame2._quitting = False
    if started:
        try:
            frame2.job.stop()
        except Exception:
            pass
        time.sleep(0.8)
        wx.Yield()
    return q, m, started

for confirm, job, label in ((False, False, 'تشيك مقفول، مفيش عملية'),
                            (True, False, 'تشيك مفتوح، مفيش عملية'),
                            (False, True, 'تشيك مقفول، فيه عملية'),
                            (True, True, 'تشيك مفتوح، فيه عملية')):
    q, m, started = case(confirm, job)
    print('  %-26s | سؤال القفل العادي=%d | سؤال العملية=%d | العملية كانت شغالة=%s' % (
        label, q, m, started))
