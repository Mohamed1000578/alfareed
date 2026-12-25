# -*- coding: utf-8 -*-
"""تشخيص شبكة جسر البوت: DNS، ثم TCP لكل عنوان، ثم HTTPS بالاسم."""
import os
import socket
import sys
import time
import urllib.request

try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

HOST = os.environ.get('NP_HOST') or 'alfareed-bot.alklafmhmdaymn.workers.dev'
PORT = int(os.environ.get('NP_PORT') or 443)


def say(s):
    print(s)
    sys.stdout.flush()


t0 = time.time()
try:
    infos = socket.getaddrinfo(HOST, PORT, 0, socket.SOCK_STREAM)
    say('DNS ok %.0fms | %d عنوان' % ((time.time() - t0) * 1000, len(infos)))
    for fam, typ, proto, canon, sa in infos:
        say('  %s %s' % ('IPv4' if fam == socket.AF_INET else ('IPv6' if fam == socket.AF_INET6 else fam), sa[0]))
except Exception as e:
    say('DNS FAIL %s: %s' % (type(e).__name__, e))
    infos = []

for fam, typ, proto, canon, sa in infos:
    name = 'IPv4' if fam == socket.AF_INET else ('IPv6' if fam == socket.AF_INET6 else str(fam))
    sk = None
    t1 = time.time()
    try:
        sk = socket.socket(fam, typ, proto)
        sk.settimeout(8.0)
        sk.connect(sa)
        say('TCP %s %s OK %.0fms' % (name, sa[0], (time.time() - t1) * 1000))
    except Exception as e:
        say('TCP %s %s FAIL %.0fms %s: %s' % (name, sa[0], (time.time() - t1) * 1000, type(e).__name__, e))
    finally:
        try:
            if sk is not None:
                sk.close()
        except Exception:
            pass

for label, url in (('by-name', 'https://%s/' % HOST),):
    t2 = time.time()
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'AlFareed/netprobe'})
        try:
            from alf import net
            ctx = net.context()
        except Exception:
            ctx = None
        with urllib.request.urlopen(req, timeout=25, context=ctx) as r:
            body = r.read(200).decode('utf-8', 'replace')
        say('HTTPS %s OK %.0fms status=%s body=%s' % (label, (time.time() - t2) * 1000, getattr(r, 'status', '?'), body[:120]))
    except Exception as e:
        say('HTTPS %s FAIL %.0fms %s: %s' % (label, (time.time() - t2) * 1000, type(e).__name__, e))

say('DONE')
