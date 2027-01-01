# -*- coding: utf-8 -*-
"""يقارن الشجرة بعد التحديث بالحمولة الجديدة: ناقص / غلط / زيادات."""
import hashlib, os, sys

def manifest(root):
    m = {}
    for dp, dn, fn in os.walk(root):
        for f in fn:
            p = os.path.join(dp, f)
            rel = os.path.relpath(p, root).replace(os.sep, '/')
            h = hashlib.sha256()
            with open(p, 'rb') as fh:
                while True:
                    b = fh.read(1 << 20)
                    if not b: break
                    h.update(b)
            m[rel] = (os.path.getsize(p), h.hexdigest())
    return m

installed, payload = sys.argv[1], sys.argv[2]
a = manifest(installed); b = manifest(payload)
missing = [k for k, v in b.items() if k not in a]
wrong = [k for k, v in b.items() if k in a and a[k] != v]
extra = [k for k in a if k not in b]
print('expected %d files | missing %d | wrong %d | leftovers %d' % (len(b), len(missing), len(wrong), len(extra)))
if missing or wrong:
    print('first missing', missing[:5]); print('first wrong', wrong[:5])
    raise SystemExit(3)
