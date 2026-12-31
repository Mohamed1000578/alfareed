# -*- coding: utf-8 -*-
"""فحص فعلي لكل تشيك بوكس في إعدادات الفريد: مسافة، حفظ، إعادة فتح، وأثر."""
import json
import os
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
sys.path.insert(0, ROOT)
_src = open(os.path.join(ROOT, 'alfareed.pyw'), encoding='utf-8').read()
exec(_src.split('def main(')[0])
_load_blobs()
_install()

import wx  # noqa: E402
from alf import settings, tools as alftools, ui, win  # noqa: E402

TMP = tempfile.mkdtemp(prefix='chk-')
SAVE_DIR = os.path.join(TMP, 'حفظ')
os.makedirs(SAVE_DIR, exist_ok=True)
WAV = os.path.join(TMP, 't.wav')
n = 44100 * 3
t = np.arange(n) / 44100.0
sig = (0.4 * np.sin(2 * np.pi * 440 * t) + 0.3 * np.sin(2 * np.pi * 110 * t))
with wave.open(WAV, 'wb') as w:
    w.setnchannels(2)
    w.setsampwidth(2)
    w.setframerate(44100)
    w.writeframes((np.repeat((sig * 32767).astype('<i2')[:, None], 2, axis=1)).tobytes())

app = wx.App(False)
frame = ui.MainFrame()
frame.Show(True)
frame.Raise()
frame._save_dir = SAVE_DIR
for _ in range(5):
    wx.Yield()
    time.sleep(0.1)

BOXES = [
    ('chkAwake', 'keepAwake'),
    ('chkClose', 'confirmClose'),
    ('chkStartup', 'startWithWindows'),
    ('chkTray', 'runInBackground'),
    ('chkUpdNotify', 'updNotify'),
    ('chkUpdAuto', 'updAutoCheck'),
    ('chkDay', 'theme'),
]

def key_space(w):
    w.SetFocus()
    for _ in range(3):
        wx.Yield()
    sim = wx.UIActionSimulator()
    sim.KeyDown(wx.WXK_SPACE)
    sim.KeyUp(wx.WXK_SPACE)
    for _ in range(6):
        wx.Yield()
        time.sleep(0.05)

def store():
    try:
        return json.load(open(settings._path(), encoding='utf-8'))
    except Exception:
        return {}

print('=== 1) المسافة بتقلب التشيك بوكس؟ ===', flush=True)
space = {}
for name, _k in BOXES:
    chk = getattr(frame, name, None)
    if chk is None:
        print('%-12s MISSING' % name)
        continue
    before = chk.GetValue()
    key_space(chk)
    after = chk.GetValue()
    space[name] = (before != after)
    print('%-12s قبل=%-5s بعد=%-5s -> %s' % (name, before, after,
          'بتشتغل' if before != after else 'مش بتشتغل'))
    if before != after:
        chk.SetValue(before)

print('\n=== 2) الحفظ والإعادة ===', flush=True)
persist = {}
for name, key in BOXES:
    chk = getattr(frame, name, None)
    if chk is None:
        continue
    want = not chk.GetValue()
    chk.SetValue(want)
    frame.on_save_settings()
    wx.Yield()
    s = store()
    if key == 'theme':
        ok = str(s.get('theme')) == ('light' if want else 'dark')
    elif key == 'startWithWindows':
        ok = (str(s.get(key)) == ('1' if want else '0'))
    else:
        ok = str(s.get(key)) == ('1' if want else '0')
    persist[name] = ok
    print('%-12s المطلوب=%-5s المحفوظ=%-6r -> %s' % (name, want, s.get(key),
          'بيتحفظ' if ok else 'مش بيتحفظ'))

f2 = ui.MainFrame()
f2.Show(True)
for _ in range(4):
    wx.Yield()
    time.sleep(0.05)
for name, key in BOXES:
    chk = getattr(f2, name, None)
    if chk is None:
        continue
    print('%-12s بعد إعادة الفتح = %s' % (name, chk.GetValue()))
f2.Hide()

print('\n=== 3) الأثر الفعلي ===', flush=True)
# المظهر
dark_bg = None
frame.chkDay.SetValue(False)
frame.on_save_settings()
wx.Yield()
dark_bg = frame.GetBackgroundColour().GetAsString(wx.C2S_HTML_SYNTAX)
frame.chkDay.SetValue(True)
frame.on_save_settings()
wx.Yield()
light_bg = frame.GetBackgroundColour().GetAsString(wx.C2S_HTML_SYNTAX)
print('المظهر: ليلي=%s | نهاري=%s -> %s' % (dark_bg, light_bg,
      'المظهر بيتغير' if dark_bg != light_bg else 'المظهر مش بيتغير'))
frame.chkDay.SetValue(False)
frame.on_save_settings()

# التشغيل مع ويندوز
frame.chkStartup.SetValue(True)
frame.on_save_settings()
wx.Yield()
on = win.startup_get()
frame.chkStartup.SetValue(False)
frame.on_save_settings()
wx.Yield()
off = win.startup_get()
print('التشغيل مع ويندوز: بعد التشغيل=%s | بعد الإلغاء=%s -> %s' % (
    on, off, 'بيشتغل' if (on and not off) else 'مش بيشتغل'))

# أيقونة التخزين (runInBackground)
frame.chkTray.SetValue(True)
frame.on_save_settings()
wx.Yield()
tray_on = getattr(frame, 'tray', None) is not None
frame.chkTray.SetValue(False)
frame.on_save_settings()
wx.Yield()
tray_off = getattr(frame, 'tray', None) is not None
print('الخلفية: أيقونة بعد التشغيل=%s | بعد الإلغاء=%s -> %s' % (
    tray_on, tray_off, 'بيشتغل' if (tray_on and not tray_off) else 'مش بيشتغل'))

# منع النوم + تأكيد الإغلاق على عملية حقيقية
calls = []
_orig = win.set_awake
def fake_awake(v):
    calls.append(bool(v))
    try:
        return _orig(v)
    except Exception:
        return None
win.set_awake = fake_awake
asked = []
_ask0 = frame._ask
def fake_ask(*a, **k):
    asked.append(1)
    return False
frame._ask = fake_ask

def run_job(keep):
    calls.clear()
    frame.chkAwake.SetValue(keep)
    frame.on_save_settings()
    wx.Yield()
    frame.start_job(alftools.get('fast'), WAV, os.path.join(TMP, 'out'))
    for _ in range(20):
        wx.Yield()
        time.sleep(0.1)
        if calls:
            break
    rec = list(calls)
    try:
        frame.job.stop()
    except Exception as e:
        print('  (تعذّر الإيقاف: %s)' % e)
    time.sleep(0.5)
    wx.Yield()
    return rec

r1 = run_job(True)
print('منع النوم: مع التشيك=%s -> %s' % (r1, 'بيشتغل' if True in r1 else 'مش بيشتغل'))
r0 = run_job(False)
print('منع النوم: بدون التشيك=%s -> %s' % (r0, 'مش بيشتغل' if True not in r0 else 'بيشتغل برضه'))

# تأكيد الإغلاق: نشغّل عملية ونسأل
asked.clear()
frame.chkClose.SetValue(True)
frame.on_save_settings()
wx.Yield()
frame.start_job(alftools.get('fast'), WAV, os.path.join(TMP, 'out2'))
time.sleep(1.0)
wx.Yield()
try:
    frame.on_close()
except Exception as e:
    print('  on_close error:', e)
wx.Yield()
a1 = len(asked)
try:
    frame.job.stop()
except Exception:
    pass
time.sleep(0.5)
asked.clear()
frame.chkClose.SetValue(False)
frame.on_save_settings()
wx.Yield()
frame.start_job(alftools.get('fast'), WAV, os.path.join(TMP, 'out3'))
time.sleep(1.0)
wx.Yield()
try:
    frame.on_close()
except Exception as e:
    print('  on_close error:', e)
wx.Yield()
a0 = len(asked)
try:
    frame.job.stop()
except Exception:
    pass
print('تأكيد الإغلاق: مع التشيك سُئل=%d | بدون التشيك سُئل=%d -> %s' % (
    a1, a0, 'بيشتغل' if (a1 == 1 and a0 == 0) else 'مش بيشتغل'))

# التحديث: قراءة المستهلك
import inspect
src_all = inspect.getsource(ui)
for key in ('updNotify', 'updAutoCheck'):
    lines = [i + 1 for i, ln in enumerate(src_all.splitlines()) if key in ln]
    print('مستهلك %s في ui.py: %s' % (key, lines[:6]))

print('\nsettings file:', settings._path(), os.path.isfile(settings._path()))
log = os.path.join(os.environ.get('LOCALAPPDATA') or '', 'الفريد', 'alfareed.log')
if os.path.isfile(log):
    print('--- آخر سطور السجل ---')
    for line in open(log, encoding='utf-8', errors='replace').read().splitlines()[-15:]:
        print(line[:180])
