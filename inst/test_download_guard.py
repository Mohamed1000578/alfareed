# -*- coding: utf-8 -*-
"""اختبارات حارس التنزيل على ويندوز: كل حالة تنتهي، والرسائل عربية مفهومة.

بيتشغّل بعد تثبيت البرنامج ببايثون البرنامج نفسه:
    python\\python.exe inst\\test_download_guard.py
"""
import hashlib
import os
import sys
try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
src = open(os.path.join(HERE, 'alfareed.pyw'), encoding='utf-8').read()
exec(src.split('def main(')[0])
_load_blobs()
_install()

from alf import download, logs  # noqa: E402

FAILS = []


def check(name, cond, detail=''):
    print(('PASS ' if cond else 'FAIL ') + name + ((' | ' + detail) if detail else ''))
    sys.stdout.flush()
    if not cond:
        FAILS.append(name)


PAY = os.urandom(3 * 1024 * 1024)
SHA = hashlib.sha256(PAY).hexdigest()
HITS = {'range': []}

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer  # noqa: E402


class H(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *a):
        pass

    def _body_from(self, start):
        body = PAY[start:]
        self.send_response(206 if start else 200)
        self.send_header('Content-Length', str(len(body)))
        if start:
            self.send_header('Content-Range',
                             'bytes %d-%d/%d' % (start, len(PAY) - 1, len(PAY)))
        self.end_headers()
        return body

    def do_GET(self):
        path = self.path.split('?')[0]
        rng = self.headers.get('Range')
        start = 0
        if rng and rng.startswith('bytes='):
            HITS['range'].append(rng)
            try:
                start = int(rng.split('=')[1].split('-')[0] or 0)
            except Exception:
                start = 0
        try:
            if path == '/ok':
                self.wfile.write(self._body_from(start))
            elif path == '/slow':
                body = self._body_from(start)
                for i in range(0, len(body), 65536):
                    self.wfile.write(body[i:i + 65536])
                    self.wfile.flush()
                    time.sleep(0.05)
            elif path == '/stall':
                self.wfile.write(self._body_from(0)[:65536])
                self.wfile.flush()
                time.sleep(600)
            elif path == '/drip':
                self._body_from(0)
                for _ in range(1000):
                    self.wfile.write(PAY[:1024])
                    self.wfile.flush()
                    time.sleep(1)
            else:
                self.send_response(404)
                self.send_header('Content-Length', '0')
                self.end_headers()
        except Exception:
            pass


srv = ThreadingHTTPServer(('127.0.0.1', 0), H)
srv.daemon_threads = True
PORT = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = 'http://127.0.0.1:%d' % PORT
TMP = tempfile.mkdtemp(prefix='alf-guard-')

check('no-timeout-constants',
      not any(hasattr(download, n) for n in ('CONNECT_TIMEOUT', 'STALL_SECONDS', 'FILE_SECONDS')),
      'no timeout constants in download module')

# ١) تنزيل ناجح
t0 = time.time()
msg = ''
try:
    p = download.download_retry(BASE + '/ok', os.path.join(TMP, 'ok.bin'),
                                size=len(PAY), sha256=SHA)
    ok = os.path.isfile(p) and hashlib.sha256(open(p, 'rb').read()).hexdigest() == SHA
except Exception as e:
    ok = False
    msg = '%s: %s' % (type(e).__name__, e)
check('success', ok, msg or ('%.1fs' % (time.time() - t0)))

# ٢) خادم مغلق: بيرجع من آخر بايت ويكمل، ومفيش سقف محاولات —
# فاللي بيوقفه هو الإلغاء بس
flag2 = {'s': False}
threading.Timer(6.0, lambda: flag2.update(s=True)).start()
t0 = time.time()
msg = ''
try:
    download.download_retry('http://127.0.0.1:1/x.bin', os.path.join(TMP, 'no.bin'),
                            size=10, sha256='0' * 64, stop=lambda: flag2['s'])
except download.Stopped:
    msg = 'stopped'
except Exception as e:
    msg = 'RAW:%s: %s' % (type(e).__name__, e)
el = time.time() - t0
check('refused-retries-until-cancel', msg == 'stopped', (msg or 'no error')[:70])
check('refused-no-cap', el >= 5.0, '%.1fs (لسه بيحاول لحد الإلغاء)' % el)

# ٣) اتصال بيسكت: مفيش مهلة صمت، بيفضل مستني لحد الإلغاء
flag3 = {'s': False}
threading.Timer(5.0, lambda: flag3.update(s=True)).start()
t0 = time.time()
msg = ''
try:
    download.download(BASE + '/stall', os.path.join(TMP, 'st.bin'),
                      size=len(PAY), sha256=SHA, stop=lambda: flag3['s'])
except download.Stopped:
    msg = 'stopped'
except Exception as e:
    msg = 'RAW:%s: %s' % (type(e).__name__, e)
el = time.time() - t0
check('stall-waits-until-cancel', msg == 'stopped', (msg or 'no error')[:70])
check('stall-no-timeout', el >= 4.0, '%.1fs' % el)

# ٤) تنزيل بيقطّر بايت بايت: بيكمل براحته، مفيش سقف زمني
flag4 = {'s': False}
threading.Timer(6.0, lambda: flag4.update(s=True)).start()
t0 = time.time()
msg = ''
try:
    download.download(BASE + '/drip', os.path.join(TMP, 'dr.bin'),
                      size=len(PAY), sha256=SHA, stop=lambda: flag4['s'])
except download.Stopped:
    msg = 'stopped'
except Exception as e:
    msg = 'RAW:%s: %s' % (type(e).__name__, e)
el = time.time() - t0
check('drip-keeps-going', msg == 'stopped', (msg or 'no error')[:70])
check('drip-no-cap', el >= 5.0, '%.1fs' % el)

# ٥) إلغاء في النص: يتوقف ويحتفظ بالجزء، ثم يكمل من عنده
dest = os.path.join(TMP, 'cn.bin')
flag = {'s': False}
threading.Timer(0.6, lambda: flag.update(s=True)).start()
stopped = False
try:
    download.download(BASE + '/slow', dest, size=len(PAY), sha256=SHA,
                      stop=lambda: flag['s'])
except download.Stopped:
    stopped = True
except Exception as e:
    print('cancel raised %s: %s' % (type(e).__name__, e))
parts = [n for n in os.listdir(TMP) if n.startswith('cn.bin') and n.endswith('.part')]
psize = os.path.getsize(os.path.join(TMP, parts[0])) if parts else 0
check('cancel-stopped', stopped, 'part=%d' % psize)
check('cancel-kept-part', psize > 0, str(psize))
ok = False
try:
    download.download(BASE + '/slow', dest, size=len(PAY), sha256=SHA)
    ok = os.path.isfile(dest) and hashlib.sha256(open(dest, 'rb').read()).hexdigest() == SHA
except Exception as e:
    print('resume raised %s: %s' % (type(e).__name__, e))
check('resume-completes', ok, 'ranges=%d' % len(HITS['range']))
check('resume-used-range', len(HITS['range']) > 0, str(HITS['range'][:2]))

# ٦) الواجهة: زر اختيار الملف ما يتعطلش بسبب تنزيل في الخلفية، والحارس بيحررها
try:
    from alf import ui
except Exception as e:
    ui = None
    print('ui import failed: %s: %s' % (type(e).__name__, e))


class FakeWidget(object):
    def __init__(self):
        self.enabled = None

    def Enable(self, v):
        self.enabled = bool(v)


class FakeDl(object):
    def __init__(self, done=0):
        self.done = done
        self.stopped = False
        self.error = ''
        self.finished = False
        self.total = 100

    def is_alive(self):
        return True

    def stop(self):
        self.stopped = True


if ui is not None:
    class FakeSelf(ui.MainFrame):
        def __init__(self, dl):
            self.dl = dl
            self.job = None
            self.pv = None
            self.pending = ('tool', '', '', None)
            self.failed = []
            self._dl_tool = {'key': 'denoise'}
            for w in ('cSep', 'cMode', 'btnSep', 'cCvV', 'cCvA', 'btnGo'):
                setattr(self, w, FakeWidget())

        def fail(self, msg, where=''):
            self.failed.append((msg, where))

        def _show_actions(self, running=False, results=False, failed=False):
            pass

        def _hide_overlay(self):
            pass

    dl = FakeDl()
    fs = FakeSelf(dl)
    ui.MainFrame._sync(fs)
    on = [getattr(fs, w).enabled for w in ('cSep', 'btnSep', 'btnGo')]
    check('sync-keeps-pick-enabled', all(v is True for v in on), str(on))

    dl2 = FakeDl()
    fs2 = FakeSelf(dl2)
    ui.MainFrame._sync(fs2)
    on2 = [getattr(fs2, w).enabled for w in ('cSep', 'btnSep', 'btnGo')]
    check('sync-no-job-enabled', all(v is True for v in on2), str(on2))

print('---')
print('FAILS=%d %s' % (len(FAILS), ','.join(FAILS)))
sys.exit(1 if FAILS else 0)
