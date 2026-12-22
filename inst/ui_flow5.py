import os, sys, threading, time
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
import uiautomation as auto

ROOT, SPEECH = sys.argv[1], sys.argv[2]
SEEN = set()
LOCK = threading.Lock()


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
    for w in auto.GetRootControl().GetChildren():
        try:
            out.append(w)
        except Exception:
            pass
    return out


def skip(name):
    if not name:
        return True
    bad = ('الفريد', 'python.exe', 'HostedCompute', 'Taskbar', 'Program Manager', 'System Properties')
    return any(b in name for b in bad)


def snapshot(tag=''):
    """يطبع أي نافذة جديدة مرة واحدة، بنصوصها وأزرارها."""
    for w in tops():
        try:
            ct = w.ControlTypeName
            name = w.Name or ''
            cls = getattr(w, 'ClassName', '')
        except Exception:
            continue
        if ct != 'WindowControl' or skip(name):
            continue
        key = (name, cls)
        with LOCK:
            if key in SEEN:
                continue
            SEEN.add(key)
        texts = [n for _d, kct, n, _c in kids(w) if kct in ('TextControl', 'ButtonControl') and n]
        log('NEW WINDOW%s: %r cls=%s -> %s' % ((' ' + tag) if tag else '', name, cls, ' / '.join(texts)))
    return None


def watcher(stop):
    while not stop.is_set():
        try:
            snapshot()
        except Exception:
            pass
        time.sleep(0.7)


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


def dialog_with(words):
    for w in tops():
        try:
            if w.ControlTypeName != 'WindowControl' or skip(w.Name or ''):
                continue
            b = find(w, ('ButtonControl',), words)
            if b is not None:
                return w, b
        except Exception:
            continue
    return None, None


def wait_dialog(words, secs):
    end = time.time() + secs
    while time.time() < end:
        w, b = dialog_with(words)
        if b is not None:
            return w, b
        time.sleep(0.8)
    return None, None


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
    for w in tops():
        for _d, kct, kname, c in kids(w, 0, 4):
            if kct in ('ListItemControl', 'MenuItemControl') and label in kname:
                item = c
                break
        if item:
            break
    if item is None:
        for _d, kct, kname, c in kids(win):
            if kct in ('ListItemControl', 'MenuItemControl') and label in kname:
                item = c
                break
    if item is None:
        log('item %r not found' % label)
        auto.SendKeys('{ESC}')
        return False
    item.Click(simulateMove=False)
    log('picked %r' % label)
    time.sleep(2.0)
    return True


stop = threading.Event()
th = threading.Thread(target=watcher, args=(stop,), daemon=True)
th.start()

win = app()
log('window=%r data=%r' % (win.Name if win else None, data_mb()))

# ١) اختيار أداة ناقصة، ثم رفض التنزيل
pick(win, 'إزالة الضجيج')
w, b = wait_dialog(('تنزيل',), 40)
if b is not None:
    cancel = find(w, ('ButtonControl',), ('إلغاء',))
    log('refuse: %r' % (cancel.Name if cancel else None,))
    if cancel is not None:
        cancel.Click(simulateMove=False)
    time.sleep(4.0)
    log('after refuse data=%r' % (data_mb(),))

# ٢) ملف ثم بدء
btn = find(win, ('ButtonControl',), ('اختر ملفًا', 'اختر ملفا'))
if btn is not None:
    btn.Click(simulateMove=False)
    time.sleep(3.0)
    dlg = None
    end = time.time() + 40
    while time.time() < end:
        for w2 in tops():
            try:
                if w2.ControlTypeName == 'WindowControl' and getattr(w2, 'ClassName', '') == '#32770':
                    dlg = w2
                    break
            except Exception:
                pass
        if dlg is not None:
            break
        wd, bd = dialog_with(('تنزيل',))
        if bd is not None:
            log('download dialog blocked the file dialog')
            c = find(wd, ('ButtonControl',), ('إلغاء',))
            if c is not None:
                c.Click(simulateMove=False)
            time.sleep(2.0)
            btn.Click(simulateMove=False)
            time.sleep(3.0)
        time.sleep(1.0)
    log('file dialog=%r' % (dlg.Name if dlg else None,))
    if dlg is not None:
        edits = [c for _d, kct, _n, c in kids(dlg) if kct == 'EditControl']
        if edits:
            edits[0].Click(simulateMove=False)
            edits[0].SendKeys(SPEECH, waitTime=0.01)
            time.sleep(1.0)
        ok = find(dlg, ('ButtonControl',), ('Open', 'فتح'))
        if ok is not None:
            ok.Click(simulateMove=False)
        else:
            auto.SendKeys('{ENTER}')
        time.sleep(4.0)
    go = None
    end = time.time() + 30
    while time.time() < end:
        go = find(win, ('ButtonControl',), ('بدء',))
        if go is not None:
            break
        time.sleep(1.0)
    log('start=%r' % (go.Name if go else None,))
    if go is not None:
        go.Click(simulateMove=False)
        time.sleep(4.0)
        w2, b2 = wait_dialog(('موافق', 'نعم', 'تنزيل'), 25)
        if b2 is not None:
            log('confirm dialog button=%r' % (b2.Name,))
            b2.Click(simulateMove=False)
            time.sleep(4.0)
        w3, b3 = wait_dialog(('تنزيل',), 20)
        if b3 is not None:
            log('download asked again after start')
            c3 = find(w3, ('ButtonControl',), ('إلغاء',))
            if c3 is not None:
                c3.Click(simulateMove=False)
            time.sleep(3.0)
        log('status=%s' % (' | '.join(n for _d, ct, n, _c in kids(win) if ct == 'TextControl' and n)[:400],))
        log('data=%r' % (data_mb(),))

# ٣) الموافقة
pick(win, 'إزالة الضجيج')
w4, b4 = wait_dialog(('تنزيل',), 40)
if b4 is not None:
    log('approve: %r' % (b4.Name,))
    b4.Click(simulateMove=False)
    for i in range(10):
        time.sleep(6.0)
        log('poll %d data=%r status=%s' % (i, data_mb(), ' | '.join(n for _d, ct, n, _c in kids(win) if ct == 'TextControl' and n)[:140]))
else:
    log('no download dialog on third try')
stop.set()
log('final data=%r' % (data_mb(),))
