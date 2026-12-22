import os, sys, time
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
import uiautomation as auto

ROOT, SPEECH = sys.argv[1], sys.argv[2]
SEEN = set()


def log(*a):
    print(' '.join(str(x) for x in a), flush=True)


def kids(ctrl, depth=0, maxdepth=6, out=None):
    out = [] if out is None else out
    if depth > maxdepth:
        return out
    try:
        ks = ctrl.GetChildren()
    except Exception:
        ks = []
    for k in ks:
        try:
            out.append((depth, k.ControlTypeName, k.Name or '', k))
        except Exception:
            continue
        kids(k, depth + 1, maxdepth, out)
    return out


def tops():
    out = []
    try:
        for w in auto.GetRootControl().GetChildren():
            out.append(w)
    except Exception:
        pass
    return out


def skip(name):
    return (not name) or any(b in name for b in ('الفريد', 'python.exe', 'HostedCompute', 'Taskbar', 'Program Manager', 'System Properties'))


def snapshot(tag=''):
    for w in tops():
        try:
            ct, name, cls = w.ControlTypeName, w.Name or '', getattr(w, 'ClassName', '')
        except Exception:
            continue
        if ct != 'WindowControl' or skip(name):
            continue
        key = (name, cls)
        if key in SEEN:
            continue
        SEEN.add(key)
        texts = [n for _d, kct, n, _c in kids(w) if kct in ('TextControl', 'ButtonControl') and n]
        log('WINDOW%s: %r -> %s' % ((' ' + tag) if tag else '', name, ' / '.join(texts)))


def find(ctrl, kinds, words):
    for _d, ct, name, c in kids(ctrl):
        if ct in kinds and any(x in name for x in words):
            return c
    return None


def app():
    for w in tops():
        try:
            if w.ControlTypeName == 'WindowControl' and 'الفريد' in (w.Name or ''):
                return w
        except Exception:
            pass
    return None


def win_named(part):
    for w in tops():
        try:
            if w.ControlTypeName == 'WindowControl' and part in (w.Name or ''):
                return w
        except Exception:
            pass
    return None


def poll(secs, tag):
    end = time.time() + secs
    while time.time() < end:
        snapshot(tag)
        time.sleep(2.0)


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
    if combo is None:
        log('no combo')
        return False
    combo.Click(simulateMove=False)
    time.sleep(1.5)
    item = None
    for w in tops() + [win]:
        for _d, kct, kname, c in kids(w, 0, 4):
            if kct in ('ListItemControl', 'MenuItemControl') and label in kname:
                item = c
                break
        if item:
            break
    if item is None:
        log('item %r not found' % label)
        auto.SendKeys('{ESC}')
        return False
    item.Click(simulateMove=False)
    log('picked %r' % label)
    time.sleep(2.0)
    return True


win = app()
log('window=%r data=%r' % (win.Name if win else None, data_mb()))
snapshot('start')

pick(win, 'إزالة الضجيج')
poll(12, 'after-pick')

# رفض التنزيل
dlg = win_named('تنزيل')
if dlg is not None:
    c = find(dlg, ('ButtonControl',), ('إلغاء',))
    log('refuse download: %r' % (c.Name if c else None,))
    if c is not None:
        c.Click(simulateMove=False)
    time.sleep(3.0)
    log('data after refuse=%r' % (data_mb(),))
    log('status=%s' % (' | '.join(n for _d, ct, n, _c in kids(win) if ct == 'TextControl' and n)[:200],))

# اختيار الملف
btn = find(win, ('ButtonControl',), ('اختر ملفًا', 'اختر ملفا'))
if btn is not None:
    btn.Click(simulateMove=False)
    fd = None
    end = time.time() + 45
    while time.time() < end:
        fd = win_named('اختيار مقطع')
        if fd is not None:
            break
        snapshot('waiting-file-dialog')
        time.sleep(2.0)
    log('file dialog=%r' % (fd.Name if fd else None,))
    if fd is not None:
        edits = [c for _d, kct, _n, c in kids(fd) if kct == 'EditControl']
        if edits:
            edits[0].Click(simulateMove=False)
            edits[0].SendKeys(SPEECH, waitTime=0.01)
            time.sleep(1.0)
        ok = find(fd, ('ButtonControl',), ('Open', 'فتح'))
        if ok is not None:
            ok.Click(simulateMove=False)
        else:
            auto.SendKeys('{ENTER}')
        time.sleep(4.0)
    go = None
    end = time.time() + 25
    while time.time() < end:
        go = find(win, ('ButtonControl',), ('بدء',))
        if go is not None:
            break
        time.sleep(1.0)
    log('start=%r' % (go.Name if go else None,))
    if go is not None:
        go.Click(simulateMove=False)
        poll(10, 'after-start')
        d1 = win_named('تنزيل')
        if d1 is not None:
            c1 = find(d1, ('ButtonControl',), ('إلغاء',))
            log('download asked at start; refusing to test block')
            if c1 is not None:
                c1.Click(simulateMove=False)
            time.sleep(4.0)
            log('status after refusal at start=%s' % (' | '.join(n for _d, ct, n, _c in kids(win) if ct == 'TextControl' and n)[:300],))
            log('data=%r' % (data_mb(),))

# الموافقة
pick(win, 'إزالة الضجيج')
poll(10, 'third-pick')
d2 = win_named('تنزيل')
if d2 is not None:
    b2 = find(d2, ('ButtonControl',), ('تنزيل',))
    log('approve: %r' % (b2.Name if b2 else None,))
    if b2 is not None:
        b2.Click(simulateMove=False)
        for i in range(10):
            time.sleep(6.0)
            log('poll %d data=%r status=%s' % (i, data_mb(), ' | '.join(n for _d, ct, n, _c in kids(win) if ct == 'TextControl' and n)[:140]))
else:
    log('no download dialog at third pick')
log('final data=%r' % (data_mb(),))
