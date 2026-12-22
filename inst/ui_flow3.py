import os, sys, time
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
import uiautomation as auto

ROOT, SPEECH = sys.argv[1], sys.argv[2]


def log(*a):
    print(' '.join(str(x) for x in a), flush=True)


def app_window():
    for w in auto.GetRootControl().GetChildren():
        try:
            if w.ControlTypeName == 'WindowControl' and 'الفريد' in (w.Name or ''):
                return w
        except Exception:
            pass
    return None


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


def all_windows():
    out = []
    for w in auto.GetRootControl().GetChildren():
        try:
            out.append((w.ControlTypeName, w.Name or '', getattr(w, 'ClassName', ''), w.ProcessId, w))
        except Exception:
            pass
    return out


def dump_windows(tag):
    log('--- windows %s ---' % tag)
    for ct, name, cls, pid, w in all_windows():
        if name in ('Taskbar', 'Program Manager', 'System Properties'):
            continue
        log('%s | %s | cls=%s | pid=%s' % (ct, name, cls, pid))
        if ct == 'WindowControl' and name and 'الفريد' not in name and 'python.exe' not in name and 'HostedCompute' not in name:
            for d, kct, kname, _c in walk(w, 0, 5):
                if kname:
                    log('    %s%s | %s' % ('  ' * d, kct, kname))


def dialog_texts():
    """نصوص أي نافذة غير نافذة البرنامج — نص السؤال."""
    out = []
    for ct, name, cls, pid, w in all_windows():
        if ct != 'WindowControl':
            continue
        if not name or name in ('Taskbar', 'Program Manager', 'System Properties'):
            continue
        if 'الفريد' in name or 'python.exe' in name or 'HostedCompute' in name:
            continue
        texts = [name]
        for _d, kct, kname, _c in walk(w, 0, 6):
            if kct in ('TextControl', 'ButtonControl') and kname:
                texts.append(kname)
        out.append((name, texts, w))
    return out


def click_dialog_button(name_words):
    for nm, _t, w in dialog_texts():
        b = find(w, ('ButtonControl',), name_words)
        if b:
            log('clicking %r in dialog %r' % (b.Name, nm))
            b.Click(simulateMove=False)
            return True
    log('no dialog button %r' % (name_words,))
    return False


def data_state():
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


def status(win):
    return [x for x in (n for _d, ct, n, _c in walk(win) if ct == 'TextControl' and n)]


win = app_window()
log('window=%r' % (win.Name if win else None,))
log('data before: %r MB' % (data_state(),))
dump_windows('initial')

combo = find(win, ('ComboBoxControl',), ('نوع العملية',))
combo.Click(simulateMove=False)
time.sleep(1.0)
item = None
for ct, name, cls, pid, w in all_windows():
    for _d, kct, kname, c in walk(w, 0, 4):
        if kct in ('ListItemControl', 'MenuItemControl') and 'إزالة الضجيج' in kname:
            item = c
            break
    if item:
        break
if item is None:
    log('tool item not found')
else:
    item.Click(simulateMove=False)
    time.sleep(1.5)
    log('picked tool')

btn = find(win, ('ButtonControl',), ('اختر ملفًا', 'اختر ملفا'))
log('file button=%r' % (btn.Name if btn else None,))
btn.Click(simulateMove=False)
dlg = None
for i in range(20):
    time.sleep(1.0)
    for ct, name, cls, pid, w in all_windows():
        if ct == 'WindowControl' and cls == '#32770':
            dlg = w
            break
    if dlg is not None:
        log('file dialog found after %ds: %r' % (i + 1, dlg.Name))
        break
if dlg is None:
    log('file dialog never appeared')
else:
    edits = [c for _d, kct, _n, c in walk(dlg, 0, 6) if kct == 'EditControl']
    log('edits: %d' % len(edits))
    if edits:
        edits[0].Click(simulateMove=False)
        edits[0].SendKeys(SPEECH, waitTime=0.01)
        time.sleep(0.8)
        log('typed path')
    ok = find(dlg, ('ButtonControl',), ('Open', 'فتح'))
    if ok is not None:
        log('clicking Open %r' % (ok.Name,))
        ok.Click(simulateMove=False)
    else:
        auto.SendKeys('{ENTER}')
    time.sleep(4.0)
dump_windows('after choosing file')
go = None
for _i in range(15):
    go = find(win, ('ButtonControl',), ('بدء',))
    if go is not None:
        break
    time.sleep(1.0)
log('start button=%r' % (go.Name if go else None,))
if go is None:
    log('tree now:')
    for d, ct, n, _c in walk(win):
        if n:
            log('  %s%s | %s' % ('  ' * d, ct, n))
else:
    go.Click(simulateMove=False)
    time.sleep(3.0)
    dump_windows('after pressing بدء')
    for nm, texts, _w in dialog_texts():
        log('DIALOG %r -> %s' % (nm, ' / '.join(texts)))
    # رفض: أول زر إلغاء/لا
    click_dialog_button(('إلغاء', 'لا'))
    time.sleep(3.0)
    dump_windows('after refuse')
    log('status after refuse: %s' % (' | '.join(status(win)[-4:]),))
    log('data after refuse: %r MB' % (data_state(),))
    # موافقة على سؤال التأكيد
    go = None
for _i in range(15):
    go = find(win, ('ButtonControl',), ('بدء',))
    if go is not None:
        break
    time.sleep(1.0)
    if go is not None:
        go.Click(simulateMove=False)
        time.sleep(3.0)
        dump_windows('second press بدء')
        click_dialog_button(('موافق', 'نعم'))
        time.sleep(4.0)
        dump_windows('after approve 1')
        for nm, texts, _w in dialog_texts():
            log('DIALOG2 %r -> %s' % (nm, ' / '.join(texts)))
        click_dialog_button(('موافق', 'نعم'))
        for i in range(6):
            time.sleep(5.0)
            log('poll %d status: %s | data=%r MB' % (i, ' | '.join(status(win)[-3:]), data_state()))
log('data final: %r MB' % (data_state(),))
