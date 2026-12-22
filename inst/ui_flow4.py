import os, sys, time
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
import uiautomation as auto

ROOT, SPEECH = sys.argv[1], sys.argv[2]


def log(*a):
    print(' '.join(str(x) for x in a), flush=True)


def windows():
    out = []
    for w in auto.GetRootControl().GetChildren():
        try:
            out.append((w.ControlTypeName, w.Name or '', getattr(w, 'ClassName', ''), w))
        except Exception:
            pass
    return out


def walk(ctrl, depth=0, maxdepth=8, out=None):
    out = [] if out is None else out
    if depth > maxdepth:
        return out
    try:
        kids = ctrl.GetChildren()
    except Exception:
        kids = []
    for k in kids:
        try:
            out.append((depth, k.ControlTypeName, k.Name or '', k))
        except Exception:
            continue
        walk(k, depth + 1, maxdepth, out)
    return out


def find(ctrl, kinds, words):
    for _d, ct, name, c in walk(ctrl):
        if ct in kinds and any(w in name for w in words):
            return c
    return None


def popup(button_words, timeout=20):
    """أي نافذة فيها زر بالمسمى ده — نصوصها وزرها."""
    for i in range(timeout):
        for ct, name, cls, w in windows():
            if ct != 'WindowControl' or not name:
                continue
            if 'الفريد' in name or 'python.exe' in name or 'HostedCompute' in name:
                continue
            b = find(w, ('ButtonControl',), button_words)
            if b is not None:
                texts = [n for _d, kct, n, _c in walk(w) if kct == 'TextControl' and n]
                log('POPUP %r after %ds -> %s' % (name, i + 1, ' / '.join(texts)))
                return w, b
        time.sleep(1.0)
    return None, None


def app():
    for ct, name, cls, w in windows():
        if ct == 'WindowControl' and 'الفريد' in name:
            return w
    return None


def data_mb():
    d = os.path.join(os.environ.get('LOCALAPPDATA', ''), 'الفريد')
    n = t = 0
    for base, _dirs, files in os.walk(d):
        for f in files:
            n += 1
            try:
                t += os.path.getsize(os.path.join(base, f))
            except Exception:
                pass
    return n, round(t / 1048576.0, 1)


def pick(win, label):
    combo = find(win, ('ComboBoxControl',), ('نوع العملية',))
    combo.Click(simulateMove=False)
    time.sleep(1.2)
    item = None
    for ct, name, cls, w in windows():
        for _d, kct, kname, c in walk(w, 0, 4):
            if kct in ('ListItemControl', 'MenuItemControl') and label in kname:
                item = c
                break
        if item:
            break
    if item is None:
        log('item %r not found' % label)
        return False
    item.Click(simulateMove=False)
    time.sleep(2.0)
    return True


win = app()
log('window=%r data=%r' % (win.Name if win else None, data_mb()))

# ١) اختيار الأداة الناقصة ثم الرفض
pick(win, 'إزالة الضجيج')
w, b = popup(('تنزيل',), 25)
if b is not None:
    cancel = find(w, ('ButtonControl',), ('إلغاء',))
    log('refusing download; cancel button=%r' % (cancel.Name if cancel else None,))
    if cancel is not None:
        cancel.Click(simulateMove=False)
    time.sleep(3.0)
    log('data after refuse=%r' % (data_mb(),))
    log('status after refuse: %s' % (' | '.join(n for _d, ct, n, _c in walk(win) if ct == 'TextControl' and n)[:300],))

# ٢) اختيار ملف ثم بدء بدون ملفات
btn = find(win, ('ButtonControl',), ('اختر ملفًا', 'اختر ملفا'))
if btn is not None:
    btn.Click(simulateMove=False)
    dlg = None
    for i in range(25):
        time.sleep(1.0)
        for ct, name, cls, w2 in windows():
            if ct == 'WindowControl' and cls == '#32770':
                dlg = w2
                break
        if dlg is not None:
            break
    log('file dialog=%r' % (dlg.Name if dlg else None,))
    if dlg is not None:
        edits = [c for _d, kct, _n, c in walk(dlg, 0, 6) if kct == 'EditControl']
        if edits:
            edits[0].Click(simulateMove=False)
            edits[0].SendKeys(SPEECH, waitTime=0.01)
            time.sleep(0.8)
        ok = find(dlg, ('ButtonControl',), ('Open', 'فتح'))
        if ok is not None:
            ok.Click(simulateMove=False)
        else:
            auto.SendKeys('{ENTER}')
        time.sleep(4.0)
    go = None
    for _i in range(20):
        go = find(win, ('ButtonControl',), ('بدء',))
        if go is not None:
            break
        time.sleep(1.0)
    log('start=%r' % (go.Name if go else None,))
    if go is not None:
        go.Click(simulateMove=False)
        time.sleep(3.0)
        w2, b2 = popup(('موافق', 'نعم', 'تنزيل'), 20)
        log('dialog after start: %r' % ((b2.Name if b2 else None),))
        if b2 is not None:
            b2.Click(simulateMove=False)
            time.sleep(3.0)
        w3, b3 = popup(('تنزيل',), 15)
        if b3 is not None:
            log('second download question appeared')
            c3 = find(w3, ('ButtonControl',), ('إلغاء',))
            if c3 is not None:
                c3.Click(simulateMove=False)
                time.sleep(3.0)
        log('status now: %s' % (' | '.join(n for _d, ct, n, _c in walk(win) if ct == 'TextControl' and n)[:400],))
        log('data now=%r' % (data_mb(),))

# ٣) الموافقة على التنزيل
pick(win, 'إزالة الضجيج')
w4, b4 = popup(('تنزيل',), 25)
if b4 is not None:
    log('approving download: %r' % (b4.Name,))
    b4.Click(simulateMove=False)
    for i in range(12):
        time.sleep(5.0)
        log('poll %d data=%r status=%s' % (i, data_mb(), ' | '.join(n for _d, ct, n, _c in walk(win) if ct == 'TextControl' and n)[:160]))
log('done data=%r' % (data_mb(),))
