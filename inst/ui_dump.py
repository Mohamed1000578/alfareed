import sys, time
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
import uiautomation as auto

def dump(ctrl, depth=0, maxdepth=6):
    if depth > maxdepth:
        return
    try:
        kids = ctrl.GetChildren()
    except Exception:
        kids = []
    for k in kids:
        try:
            name = k.Name or ''
            ct = k.ControlTypeName
            auto_id = ''
            try:
                auto_id = k.AutomationId or ''
            except Exception:
                pass
            print('%s%s | %s | %s' % ('  ' * depth, ct, name, auto_id), flush=True)
        except Exception:
            continue
        dump(k, depth + 1, maxdepth)

print('--- top windows ---', flush=True)
root = auto.GetRootControl()
for w in root.GetChildren():
    try:
        print('%s | %s | pid=%s' % (w.ControlTypeName, w.Name, w.ProcessId), flush=True)
    except Exception:
        pass

target = None
for w in root.GetChildren():
    try:
        if w.ControlTypeName == 'WindowControl' and ('الفريد' in (w.Name or '') or 'alfareed' in (w.Name or '').lower()):
            target = w
            break
    except Exception:
        pass
if target is None:
    print('app window not found', flush=True)
    sys.exit(0)
print('--- app window: %r ---' % (target.Name,), flush=True)
dump(target)
