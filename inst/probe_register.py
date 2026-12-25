# -*- coding: utf-8 -*-
"""يفحص اتصال البرنامج نفسه بالعامل المنشور: نفس نداء التسجيل ونفس الجسم."""
import os
import sys
try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

for k in ('GITHUB_ACTIONS', 'CI', 'TF_BUILD', 'BUILD_BUILDID', 'ALFAREED_NO_BOT', 'ALF_OFFLINE'):
    os.environ.pop(k, None)

HERE = os.path.dirname(os.path.abspath(__file__))
src = open(os.path.join(HERE, 'alfareed.pyw'), encoding='utf-8').read()
exec(src.split('def main(')[0])
_load_blobs()
_install()

import json  # noqa: E402
from alf import bridge, net, version  # noqa: E402

OUT = os.path.join(os.environ.get('TEMP') or '.', 'probe-register.txt')


def say(s):
    with open(OUT, 'a', encoding='utf-8') as f:
        f.write('%s\n' % s)
    print(s)
    sys.stdout.flush()


try:
    os.remove(OUT)
except OSError:
    pass

say('version=%s' % version.APP_VERSION)
say('net_blocked=%s' % bridge.net_blocked())
ctx = net.context()
say('net.context=%r why=%s' % (type(ctx).__name__ if ctx else None, net.why()))
try:
    import certifi
    say('certifi=%s exists=%s' % (certifi.where(), os.path.isfile(certifi.where())))
except Exception as e:
    say('certifi import failed: %r' % e)

iid = 'c0ffee1234567890abcdef1234567890'
body = bridge.register_body(iid, '1.1')
say('body bytes=%d keys=%s' % (len(json.dumps(body)), sorted(body.keys())))
say('device keys=%s' % sorted((body.get('device') or {}).keys()))

status, text = bridge._post('/register', body=body, idem=iid)
say('WITH-CONTEXT status=%s text=%s' % (status, (text or '')[:300]))

# نفس الطلب بلا سياق مخصص، للمقارنة
import urllib.request  # noqa: E402
try:
    data = json.dumps(body, ensure_ascii=False).encode('utf-8')
    req = urllib.request.Request(bridge.BASE + '/register', data=data, method='POST')
    req.add_header('Content-Type', 'application/json; charset=utf-8')
    req.add_header('User-Agent', 'AlFareed/' + version.APP_VERSION)
    req.add_header('Idempotency-Key', iid)
    with urllib.request.urlopen(req, timeout=25) as r:
        say('DEFAULT-CONTEXT status=%s text=%s' % (r.status, r.read(200).decode('utf-8', 'replace')))
except Exception as e:
    say('DEFAULT-CONTEXT FAILED %s: %s' % (type(e).__name__, e))
say('DONE')
