# -*- coding: utf-8 -*-
"""فحص فعلي لكل تشيك بوكس في إعدادات الفريد: مسافة حقيقية، حفظ، إعادة فتح، أثر."""
import ctypes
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
SAVE_DIR = os.path.join(TMP, 'save')
os.makedirs(SAVE_DIR, exist_ok=True)
WAV = os.path.join(TMP, 't.wav')
n = 44100 * 3
t = np.arange(n) / 44100.0
sig = (0.4 * np.sin(2 * np.pi * 440 * t) + 0.3 * np.sin(2 * np.pi * 110 * t))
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

u32 = ctypes.windll.user32
WM_KEYDOWN, WM_KEYUP, VK_SPACE = 0x0100, 0x0101, 0x20

BOXES = [('chkAwake', 'keepAwake'), ('chkClose', 'confirmClose'),
         ('chkStartup', 'startWithWindows'), ('chkTray', 'runInBackground'),
         ('chkUpdNotify', 'updNotify'), ('chkUpdAuto', 'updAutoCheck'),
         ('chkDay', 'theme')]

def native_space(w):
    """مسافة حقيقية للنافذة نفسها: WM_KEYDOWN/WM_KEYUP على مقبض التشيك بوكس."""
    w.SetFocus()
    for _ in range(3):
        wx.Yield()
    h = w.GetHandle()
    u32.SendMessageW(h, WM_KEYDOWN, VK_SPACE, 0x00000001)
    u32.SendMessageW(h, WM_KEYUP, VK_SPACE, 0xC0000001)
    for _ in range(8):
        wx.Yield()
        time.sleep(0.06)

def store():
    try:
        return json.load(open(settings._path(), encoding='utf-8'))
    except Exception:
        return {}

print('=== 1) المسافة ===', flush=True)
space = {}
for name, _k in BOXES:
    chk = getattr(frame, name, None)
    if chk is None:
        print('%-12s MISSING' % name)
        continue
    before = chk.GetValue()
    native_space(chk)
    after = chk.GetValue()
    space[name] = (before != after)
    print('%-12s قبل=%-5s بعد=%-5s -> %s' % (name, before, after,
          'بتشتغل' if before != after else 'مش بتشتغل'))
    if before != after:
        chk.SetValue(before)

print('\n=== 1ب) هل البرنامج بياكل المسافة؟ ===', flush=True)
chk = frame.chkAwake
chk.SetFocus()
wx.Yield()
evt = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
evt.m_keyCode = wx.WXK_SPACE
try:
    frame.on_char_hook(evt)
    print('on_char_hook: skipped=%s (True = المفتاح عدّى للعنصر، مش متاكل)' % evt.GetSkipped())
except Exception as e:
    print('on_char_hook error:', e)

print('\n=== 2) الحفظ والإعادة ===', flush=True)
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
        ok = None  # بيتحفظ في الريجستري مش في الملف
    else:
        ok = str(s.get(key)) == ('1' if want else '0')
    print('%-12s المطلوب=%-5s المحفوظ=%-7r -> %s' % (
        name, want, s.get(key), 'بيتحفظ' if ok else ('في الريجستري' if ok is None else 'مش بيتحفظ')))

f2 = ui.MainFrame()
f2.Show(True)
for _ in range(5):
    wx.Yield()
    time.sleep(0.06)
for name, key in BOXES:
    chk = getattr(f2, name, None)
    if chk is not None:
        print('%-12s بعد إعادة الفتح = %s' % (name, chk.GetValue()))
f2.Hide()

print('\n=== 3) الأثر الفعلي ===', flush=True)
frame.chkDay.SetValue(False)
frame.on_save_settings()
wx.Yield()
dark_bg = frame.GetBackgroundColour().GetAsString(wx.C2S_HTML_SYNTAX)
frame.chkDay.SetValue(True)
frame.on_save_settings()
wx.Yield()
light_bg = frame.GetBackgroundColour().GetAsString(wx.C2S_HTML_SYNTAX)
print('المظهر: ليلي=%s نهاري=%s -> %s' % (dark_bg, light_bg,
      'بيتغير' if dark_bg != light_bg else 'مش بيتغير'))
frame.chkDay.SetValue(False)
frame.on_save_settings()

frame.chkStartup.SetValue(True)
frame.on_save_settings()
wx.Yield()
on = win.startup_get()
frame.chkStartup.SetValue(False)
frame.on_save_settings()
wx.Yield()
off = win.startup_get()
print('التشغيل مع ويندوز: بعد التشغيل=%s بعد الإلغاء=%s -> %s' % (
    on, off, 'بيشتغل' if (on and not off) else 'مش بيشتغل'))

frame.chkTray.SetValue(True)
frame.on_save_settings()
wx.Yield()
tray_on = getattr(frame, 'tray', None) is not None
frame.chkTray.SetValue(False)
frame.on_save_settings()
wx.Yield()
tray_off = getattr(frame, 'tray', None) is not None
print('الخلفية: أيقونة بعد التشغيل=%s بعد الإلغاء=%s -> %s' % (
    tray_on, tray_off, 'بيشتغل' if (tray_on and not tray_off) else 'مش بيشتغل'))

# منع النوم على عملية حقيقية
calls = []
_orig = win.set_awake
def fake_awake(v):
    calls.append(bool(v))
    try:
        return _orig(v)
    except Exception:
        return None
win.set_awake = fake_awake

def run_job(keep):
    calls.clear()
    frame.chkAwake.SetValue(keep)
    frame.on_save_settings()
    wx.Yield()
    frame.start_job(alftools.get('fast'), WAV, os.path.join(TMP, 'out%d' % len(calls)))
    for _ in range(25):
        wx.Yield()
        time.sleep(0.1)
        if calls:
            break
    rec = list(calls)
    try:
        frame.job.stop()
    except Exception:
        pass
    time.sleep(0.6)
    wx.Yield()
    return rec

r1 = run_job(True)
r0 = run_job(False)
print('منع النوم: مع التشيك=%s بدون التشيك=%s -> %s' % (
    r1, r0, 'بيشتغل' if (True in r1 and True not in r0) else 'مش بيشتغل'))

# تأكيد الإغلاق: السؤال الأول دايمًا بيحصل، والتشيك بيحكم على سؤال العملية القائمة
frame.ask_close = lambda *a, **k: True
md_calls = []
class _FakeMD(object):
    def __init__(self, *a, **k):
        md_calls.append(a[1] if len(a) > 1 else '')
    def ShowModal(self):
        return wx.ID_NO
    def Destroy(self):
        pass
ui.wx.MessageDialog = _FakeMD

def close_test(confirm):
    md_calls.clear()
    frame.chkClose.SetValue(confirm)
    frame.on_save_settings()
    wx.Yield()
    frame._quit_requested = False
    frame.start_job(alftools.get('fast'), WAV, os.path.join(TMP, 'c%d' % confirm))
    time.sleep(1.2)
    wx.Yield()
    try:
        frame.on_close(None)
    except Exception as e:
        print('  on_close error:', e)
    wx.Yield()
    a = len(md_calls)
    try:
        frame.job.stop()
    except Exception:
        pass
    time.sleep(0.6)
    frame._quit_requested = False
    frame._closing = False
    return a

a1 = close_test(True)
a0 = close_test(False)
print('تأكيد الإغلاق: مع التشيك سُئل=%d بدون التشيك سُئل=%d -> %s' % (
    a1, a0, 'بيشتغل' if (a1 >= 1 and a0 == 0) else 'مش بيشتغل'))

# الإعلان عن التحديث
asked_u = []
frame._ask_update = lambda v: (asked_u.append(v), False)[1]
frame.announce = lambda *a, **k: None
def notify_test(flag_on):
    asked_u.clear()
    frame.chkUpdNotify.SetValue(flag_on)
    frame.on_save_settings()
    wx.Yield()
    frame._update_done({'ok': True, 'version': '9.9.9'}, True)
    wx.Yield()
    return len(asked_u)
n1 = notify_test(True)
n0 = notify_test(False)
print('الإعلان عن التحديث: مع التشيك سُئل=%d بدون التشيك سُئل=%d -> %s' % (
    n1, n0, 'بيشتغل' if (n1 >= 1 and n0 == 0) else 'مش بيشتغل'))

# التحقق التلقائي عند بدء التشغيل: نسجّل النداء المؤجل بدل ما نستنى المؤقت
later = []
_orig_later = wx.CallLater
def fake_later(delay, func, *a, **k):
    later.append((delay, func))
    return None
wx.CallLater = fake_later

def auto_test(flag_on):
    later.clear()
    frame.chkUpdAuto.SetValue(flag_on)
    frame.on_save_settings()
    wx.Yield()
    frame._startup_checks()
    wx.Yield()
    hits = [d for d, f in later if d == 1500]
    return len(hits)
au1 = auto_test(True)
au0 = auto_test(False)
wx.CallLater = _orig_later
print('التحقق التلقائي: مع التشيك اتعيّن مؤقت=%d بدون التشيك اتعيّن مؤقت=%d -> %s' % (
    au1, au0, 'بيشتغل' if (au1 >= 1 and au0 == 0) else 'مش بيشتغل'))

print('\nsettings:', settings._path(), os.path.isfile(settings._path()))
