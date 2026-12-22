import os, sys, time
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
import uiautomation as auto

ROOT, SPEECH = sys.argv[1], sys.argv[2]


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
    try:
        return list(auto.GetRootControl().GetChildren())
    except Exception:
        return []


def app():
    for w in tops():
        try:
            if w.ControlTypeName == 'WindowControl' and 'الفريد' in (w.Name or ''):
                return w
        except Exception:
            pass
    return None


def named(part):
    for w in tops():
        try:
            if w.ControlTypeName == 'WindowControl' and part in (w.Name or ''):
                return w
        except Exception:
            pass
    return None


def focus_state():
    try:
        fg = auto.GetForegroundControl()
        top = fg.GetTopLevelControl()
        return '%r / top=%r' % (fg.Name, top.Name if top else None)
    except Exception as e:
        return 'focus error %s' % e


def bring(w):
    try:
        w.SetActive()
        time.sleep(0.6)
    except Exception as e:
        log('SetActive failed: %s' % e)
    try:
        w.SetFocus()
        time.sleep(0.3)
    except Exception:
        pass
    log('focus now: %s' % focus_state())


def texts(win):
    return [n for _d, ct, n, _c in kids(win) if ct in ('TextControl',) and n]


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


def find(ctrl, kinds, words):
    for _d, ct, name, c in kids(ctrl):
        if ct in kinds and any(x in name for x in words):
            return c
    return None


def pick(win, label):
    combo = find(win, ('ComboBoxControl',), ('نوع العملية',))
    if combo is None:
        log('no combo')
        return False
    bring(win)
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


def wait_dialog(part, secs):
    end = time.time() + secs
    while time.time() < end:
        w = named(part)
        if w is not None:
            return w
        time.sleep(1.0)
    return None


win = app()
log('window=%r data=%r focus=%s' % (win.Name if win else None, data_mb(), focus_state()))

# ---------- المحاولة الأولى: إلغاء ----------
pick(win, 'إزالة الضجيج')
d = wait_dialog('تنزيل', 25)
log('cancel-try dialog=%r' % (d.Name if d else None,))
if d is not None:
    log('dialog texts: %s' % (' / '.join(texts(d)),))
    bring(d)
    auto.SendKeys('{ESC}', waitTime=0.05)
    time.sleep(3.0)
    log('after ESC: data=%r' % (data_mb(),))
    log('status: %s' % (' | '.join(texts(win)[:6]),))
    log('dialog still there: %r' % (named('تنزيل') is not None,))

# ---------- المحاولة الثانية: تنزيل ----------
pick(win, 'فصل الصوت')
time.sleep(2.0)
pick(win, 'إزالة الضجيج')
d2 = wait_dialog('تنزيل', 25)
log('download-try dialog=%r' % (d2.Name if d2 else None,))
if d2 is not None:
    log('dialog texts: %s' % (' / '.join(texts(d2)),))
    bring(d2)
    b = find(d2, ('ButtonControl',), ('تنزيل',))
    log('approve button=%r' % (b.Name if b else None,))
    if b is not None:
        b.Click(simulateMove=False)
    else:
        auto.SendKeys('{ENTER}', waitTime=0.05)
    for i in range(12):
        time.sleep(6.0)
        log('poll %d data=%r status=%s' % (i, data_mb(), ' | '.join(texts(win)[:3])))
log('final data=%r' % (data_mb(),))
