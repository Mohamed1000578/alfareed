# -*- coding: utf-8 -*-
"""يفك حمولة مثبت الفريد (data.dat الملزوقة في آخر الملف) إلى مجلد."""
import hashlib, os, struct, sys
import zstandard as zstd
from Crypto.Cipher import AES
SECRET = b'alfareed-data-v1|7f3a|q9|inner|w2z|r8|moh|ayed|klf|31|nd|cb|ult'

exe, dest = sys.argv[1], sys.argv[2]
raw = open(exe, 'rb'); raw.seek(-24, 2); foot = raw.read(24)
assert foot[:7] == b'ALFPAY1', foot[:8]
off = struct.unpack('<Q', foot[8:16])[0]; raw.seek(off); head = raw.read(64)
assert head[:8] == b'ALFDATA1'
ver, chunk, nchunks = struct.unpack('<IIQ', head[8:24]); salt = head[24:40]
key = hashlib.sha256(SECRET + salt).digest()
table = []
for _ in range(nchunks):
    o, l = struct.unpack('<QQ', raw.read(16)); n = raw.read(12); table.append((o, l, n))
base = off + 64 + 28 * nchunks
dctx = zstd.ZstdDecompressor(); dobj = dctx.decompressobj()
buf = bytearray()
for o, l, n in table:
    raw.seek(base + o); blob = raw.read(l)
    c = AES.new(key, AES.MODE_GCM, nonce=n, mac_len=16)
    buf += dobj.decompress(c.decrypt_and_verify(blob[:-16], blob[-16:]))
f = open(os.path.join(os.environ.get('RUNNER_TEMP', '/tmp'), 'payload.bin'), 'wb'); f.write(buf); f.close()
f = open(os.path.join(os.environ.get('RUNNER_TEMP', '/tmp'), 'payload.bin'), 'rb')
n = struct.unpack('<I', f.read(4))[0]
for _ in range(n):
    nl = struct.unpack('<H', f.read(2))[0]
    name = f.read(nl).decode('utf-8')
    size = struct.unpack('<Q', f.read(8))[0]
    p = os.path.join(dest, name.replace('/', os.sep))
    d = os.path.dirname(p)
    if d: os.makedirs(d, exist_ok=True)
    with open(p, 'wb') as o:
        left = size
        while left:
            b = f.read(min(1 << 20, left))
            if not b: raise SystemExit('short file: ' + name)
            o.write(b); left -= len(b)
print('payload files', n)
