# -*- coding: utf-8 -*-
"""فحص فعلي لكل تشيك بوكس في نافذة الإعدادات: مسافة، حفظ، وإعادة فتح."""
import json
import os
import sys
import time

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
from alf import settings, ui  # noqa: E402

app = wx.App(False)
frame = ui.MainFrame()
frame.Show(False)
wx.Yield()

BOXES = [
    ('chkAwake', 'keepAwake'),
    ('chkClose', 'confirmClose'),
    ('chkStartup', None),
    ('chkTray', 'runInBackground'),
    ('chkUpdNotify', 'updNotify'),
    ('chkUpdAuto', 'updAutoCheck'),
    ('chkDay', 'theme'),
]

def key_space(w):
    """مسافة حقيقية على العنصر اللي عليه التركيز."""
    w.SetFocus()
    wx.Yield()
    sim = wx.UIActionSimulator()
    sim.KeyDown(wx.WXK_SPACE)
    sim.KeyUp(wx.WXK_SPACE)
    wx.Yield()
    time.sleep(0.15)
    wx.Yield()

print('=== space toggles ===')
space_ok = {}
for name, _key in BOXES:
    chk = getattr(frame, name, None)
    if chk is None:
        print('%-12s MISSING' % name)
        continue
    before = chk.GetValue()
    key_space(chk)
    after = chk.GetValue()
    space_ok[name] = (before != after)
    print('%-12s before=%s after=%s -> %s' % (name, before, after,
          'TOGGLED' if before != after else 'NO CHANGE'))
    if before != after:
        chk.SetValue(before)

print()
print('=== save + reload ===')
for name, key in BOXES:
    chk = getattr(frame, name, None)
    if chk is None or not key:
        continue
    before = chk.GetValue()
    chk.SetValue(not before)
    frame.on_save_settings()
    wx.Yield()
    if key == 'theme':
        stored = str(settings.get('theme') or '')
        ok = (stored == ('light' if (not before) else 'dark'))
    else:
        stored = str(settings.get(key) or '')
        ok = (stored == ('1' if (not before) else '0'))
    print('%-12s set=%s stored=%r -> %s' % (name, not before, stored, 'SAVED' if ok else 'NOT SAVED'))
    chk.SetValue(before)

print()
print('=== reload in a fresh frame ===')
frame2 = ui.MainFrame()
frame2.Show(False)
wx.Yield()
for name, key in BOXES:
    if not key:
        continue
    chk = getattr(frame2, name, None)
    if chk is None:
        continue
    print('%-12s after reopen=%s' % (name, chk.GetValue()))

print()
print('settings file:', settings._path() if hasattr(settings, '_path') else '?')
try:
    print(json.dumps(json.load(open(settings._path(), encoding='utf-8')), ensure_ascii=False)[:600])
except Exception as e:
    print('cannot read settings:', e)
