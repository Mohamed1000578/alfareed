"""اختبار حل العنوان على ويندوز: DoH ثم DNS النظام ثم عنوان احتياطي.

يشغّله البناء بعد تركيب حزمة الكود الجديدة. يطبع نتيجة كل حالة، ثم أسطر السجل
التي كُتبت فعلًا في alfareed.log.
"""
import os
import socket
import sys

try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

os.environ['ALFAREED_TEST_DEVICE'] = '1'
os.environ['ALF_ALLOW_NET'] = '1'
os.environ.pop('ALFAREED_NO_BOT', None)
os.environ.pop('ALF_OFFLINE', None)

HERE = os.path.dirname(os.path.abspath(__file__))
_src = open(os.path.join(HERE, 'alfareed.pyw'), encoding='utf-8').read()
exec(_src.split('def main(')[0])
_load_blobs()
_install()

from alf import bridge, logs, net, paths, version

IDS = {
    'doh': 'beef0001beef0001beef0001beef0001',
    'nodoh': 'beef0002beef0002beef0002beef0002',
    'fallback': 'beef0003beef0003beef0003beef0003',
}
FAILS = []


def reset():
    bridge._RESOLVE['cands'] = None
    bridge._PROBE['done'] = None
    bridge._PROBE['ok_ip'] = ''
    bridge._OK_LOGGED['done'] = False


def run(name, iid):
    host, port = bridge.base_host()
    cands, notes = net.resolve(host, port)
    print('--- %s: resolved' % name)
    for n in notes:
        print('    ' + n)
    print('    candidates=%s' % (cands,))
    status, text = bridge._post('/register', body=bridge.register_body(iid), idem=iid, timeout=25)
    print('    POST /register -> %s %s' % (status, (text or '')[:120]))
    if status not in (200, 201):
        FAILS.append('%s: POST %s' % (name, status))
    return cands, status


def main():
    print('APP_VERSION=%s' % version.APP_VERSION)
    print('base_url=%s' % bridge.base_url())

    print('===== 1) DoH شغال')
    reset()
    cands, st = run('doh', IDS['doh'])
    if not any('DoH' in (src or '') for _ip, src in cands):
        FAILS.append('doh: لم يُستخدم DoH')

    print('===== 2) DoH متعطّل: يرجع لـDNS النظام')
    reset()
    real_doh = net.doh_lookup
    net.doh_lookup = lambda *a, **k: ([], 'متعطّل في الاختبار')
    try:
        cands, st = run('nodoh', IDS['nodoh'])
        if not any((src or '') == 'DNS النظام' for _ip, src in cands):
            FAILS.append('nodoh: لم يُستخدم DNS النظام')
    finally:
        net.doh_lookup = real_doh

    print('===== 3) DNS مسموم + العناوين المسمومة غير قابلة للوصول')
    reset()
    real_gai = socket.getaddrinfo
    real_opener = net.opener_for

    def fake_gai(host, port, *a, **k):
        if isinstance(host, str) and 'workers.dev' in host:
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('188.114.96.6', port)),
                    (socket.AF_INET, socket.SOCK_STREAM, 6, '', ('188.114.97.6', port))]
        return real_gai(host, port, *a, **k)

    def fake_opener(ip):
        if str(ip).startswith('188.114.'):
            raise socket.timeout('محاكاة: عنوان DNS النظام غير قابل للوصول')
        return real_opener(ip)

    net.doh_lookup = lambda *a, **k: ([], 'متعطّل في الاختبار')
    socket.getaddrinfo = fake_gai
    net.opener_for = fake_opener
    try:
        cands, st = run('fallback', IDS['fallback'])
        if not any('احتياطي' in (src or '') for _ip, src in cands):
            FAILS.append('fallback: لا عنوان احتياطي في القائمة')
    finally:
        socket.getaddrinfo = real_gai
        net.opener_for = real_opener
        net.doh_lookup = real_doh

    print('===== أسطر السجل')
    log = os.path.join(paths.data_dir(), 'alfareed.log')
    want = ('حل العنوان', 'فحص اتصال الخادم', 'الاتصال ناجح', 'تعذّر الوصول', 'تسجيل التثبيت:')
    try:
        for line in open(log, encoding='utf-8', errors='replace').read().splitlines():
            if any(w in line for w in want):
                print(line)
    except Exception as e:
        print('log read failed: %s' % e)

    print('===== FAILS=%d' % len(FAILS))
    for f in FAILS:
        print('FAIL ' + f)
    return 1 if FAILS else 0


sys.exit(main())
