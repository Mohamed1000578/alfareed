# -*- coding: utf-8 -*-
"""قارئ مرجعي لـdata.dat — يفك ويستخرج كل الملفات ويقيس الزمن."""
import hashlib
import os
import struct
import subprocess
import sys
import tempfile
import time

from Crypto.Cipher import AES

MAGIC = b'ALFDATA1'
SECRET = b'alfareed-data-v1|7f3a|q9|inner|w2z|r8|moh|ayed|klf|31|nd|cb|ult'


def main():
    path, dest, zstd = sys.argv[1], sys.argv[2], sys.argv[3]
    t0 = time.time()
    with open(path, 'rb') as f:
        head = f.read(64)
        if head[:8] != MAGIC:
            raise SystemExit('bad magic')
        ver, chunk, count = struct.unpack('<IIQ', head[8:24])
        salt = head[24:40]
        key = hashlib.sha256(SECRET + salt).digest()
        table = []
        for _ in range(count):
            o, ln = struct.unpack('<QQ', f.read(16))
            nonce = f.read(12)
            table.append((o, ln, nonce))
        base = f.tell()
        tmp = tempfile.mktemp(suffix='.zst')
        with open(tmp, 'wb') as o:
            for off, ln, nonce in table:
                f.seek(base + off)
                blob = f.read(ln)
                c = AES.new(key, AES.MODE_GCM, nonce=nonce, mac_len=16)
                o.write(c.decrypt_and_verify(blob[:-16], blob[-16:]))
    t1 = time.time()
    plain = tmp + '.bin'
    subprocess.run([zstd, '-d', '-q', '-f', tmp, '-o', plain], check=True)
    t2 = time.time()
    os.makedirs(dest, exist_ok=True)
    with open(plain, 'rb') as f:
        n = struct.unpack('<I', f.read(4))[0]
        entries = []
        for _ in range(n):
            ln = struct.unpack('<H', f.read(2))[0]
            rel = f.read(ln).decode('utf-8')
            size = struct.unpack('<Q', f.read(8))[0]
            entries.append((rel, size))
        for rel, size in entries:
            p = os.path.join(dest, rel.replace('/', os.sep))
            os.makedirs(os.path.dirname(p), exist_ok=True)
            left = size
            with open(p, 'wb') as o:
                while left > 0:
                    b = f.read(min(1 << 20, left))
                    if not b:
                        break
                    o.write(b)
                    left -= len(b)
    t3 = time.time()
    print('decrypt %.2f s | decompress %.2f s | write %.2f s | total %.2f s | files %d' % (
        t1 - t0, t2 - t1, t3 - t2, t3 - t0, n))
    os.remove(tmp)
    os.remove(plain)


if __name__ == '__main__':
    main()
