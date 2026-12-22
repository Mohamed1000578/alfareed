import os, sys, time, json
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
import uiautomation as auto

ROOT = sys.argv[1]
SPEECH = sys.argv[2]
LOG = os.path.join(os.environ.get('RUNNER_TEMP', '.'), 'ui-flow.txt')


def log(*a):
    line = ' '.join(str(x) for x in a)
    print(line, flush=True)
    try:
        with open(LOG, 'a', encoding='utf-8') as fh:
            fh.write(line + '\n')
    except Exception:
        pass


def app_window():
    r = auto.GetRootControl()
    for w in r.GetChildren():
        try:
            if w.ControlTypeName == 'WindowControl' and 'الفريد' in (w.Name or ''):
                return w
        except Exception:
            pass
    return None


def walk(ctrl, depth=0, maxdepth=8, out=None):
    out = out if out is not None else []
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


def dump(win, tag):
    log('--- tree %s ---' % tag)
    for depth, ct, name, _c in walk(win):
        if name or ct in ('ButtonControl', 'ComboBoxControl', 'TabItemControl'):
            log('%s%s | %s' % ('  ' * depth, ct, name))


def find(win, kinds, words, exact=False):
    for _d, ct, name, c in walk(win):
        if ct not in kinds:
            continue
        for w in words:
            if (name == w) if exact else (w in name):
                return c
    return None


def status_texts(win):
    out = []
    for _d, ct, name, _c in walk(win):
        if ct in ('TextControl', 'StatusBarControl') and name:
            out.append(name)
    return out


def pick_tool(win, label):
    combo = find(win, ('ComboBoxControl',), ('نوع العملية',))
    if not combo:
        log('combo not found')
        return False
    combo.Click(simulateMove=False)
    time.sleep(0.8)
    r = auto.GetRootControl()
    item = None
    for w in r.GetChildren():
        try:
            for _d, ct, name, c in walk(w, 0, 4):
                if ct in ('ListItemControl', 'MenuItemControl') and name and label in name:
                    item = c
                    break
        except Exception:
            continue
        if item:
            break
    if item is None:
        item = find(win, ('ListItemControl', 'MenuItemControl'), (label,))
    if item is None:
        log('item %r not found after opening combo' % label)
        auto.SendKeys('{ESC}')
        return False
    item.Click(simulateMove=False)
    time.sleep(1.0)
    log('picked tool %r' % label)
    return True


def choose_file(win, path):
    btn = find(win, ('ButtonControl',), ('اختر ملفًا', 'اختر ملفا'))
    if not btn:
        log('file button not found')
        return False
    btn.Click(simulateMove=False)
    time.sleep(2.5)
    r = auto.GetRootControl()
    dlg = None
    for w in r.GetChildren():
        try:
            if w.ControlTypeName == 'WindowControl' and ('فتح' in (w.Name or '') or 'Open' in (w.Name or '')):
                dlg = w
                break
        except Exception:
            pass
    if dlg is None:
        log('open dialog not found; typing blindly')
        auto.SendKeys(path + '{ENTER}', waitTime=0.05)
        time.sleep(2.0)
        return True
    log('dialog: %r' % (dlg.Name,))
    edit = find(dlg, ('EditControl',), ('',), exact=True)
    if edit is None:
        edits = [c for _d, ct, _n, c in walk(dlg) if ct == 'EditControl']
        edit = edits[0] if edits else None
    if edit is None:
        log('no edit in dialog')
        return False
    edit.Click(simulateMove=False)
    edit.SendKeys(path, waitTime=0.01)
    time.sleep(0.5)
    auto.SendKeys('{ENTER}')
    time.sleep(2.0)
    return True


def start_button(win):
    return find(win, ('ButtonControl',), ('ابدأ', 'تشغيل', 'ابدأ العملية'))


def watch(win, seconds, tag):
    end = time.time() + seconds
    seen = []
    while time.time() < end:
        cur = status_texts(win)
        key = ' | '.join(cur[-2:])
        if not seen or seen[-1] != key:
            seen.append(key)
            log('%s status: %s' % (tag, key))
        time.sleep(1.0)
    return seen


def data_files():
    d = os.path.join(os.environ.get('LOCALAPPDATA', ''), 'الفريد')
    n = 0
    total = 0
    for base, _dirs, files in os.walk(d):
        for f in files:
            n += 1
            try:
                total += os.path.getsize(os.path.join(base, f))
            except Exception:
                pass
    return n, total


win = app_window()
if not win:
    log('app window missing')
    sys.exit(1)
log('window=%r' % (win.Name,))
dump(win, 'initial')
log('data before: %r' % (data_files(),))

# 1) أداة ملفاتها ناقصة: إزالة الضجيج
pick_tool(win, 'إزالة الضجيج')
dump(win, 'after tool pick (denoise)')
choose_file(win, SPEECH)
dump(win, 'after file pick (denoise)')
sb = start_button(win)
log('start button: %r' % (sb.Name if sb else None,))
if sb:
    sb.Click(simulateMove=False)
    time.sleep(3.0)
    r = auto.GetRootControl()
    for w in r.GetChildren():
        try:
            if w.ControlTypeName == 'WindowControl' and 'الفريد' in (w.Name or '') and w is not win:
                dump(w, 'popup after start')
            elif w.ControlTypeName == 'WindowControl' and w is not win:
                nm = w.Name or ''
                if nm and 'HostedCompute' not in nm and 'python.exe' not in nm and nm not in ('Taskbar', 'Program Manager', 'System Properties'):
                    dump(w, 'other popup: %s' % nm)
        except Exception:
            pass
    dump(win, 'after start click')
    watch(win, 15, 'denoise')
log('data after: %r' % (data_files(),))
