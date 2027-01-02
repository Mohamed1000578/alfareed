# -*- coding: utf-8 -*-
"""قياس: بناء payload.bin مرة واحدة، ثم ضغطه بمستوى معيّن إلى data.dat."""
import hashlib
import os
import struct
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mkdata import build_payload, MAGIC, SECRET, CHUNK  # noqa: E402
from Crypto.Cipher import AES  # noqa: E402


def pack(pay, out, zstd, level):
    zst = out + '.zst'
    args = [zstd] + level.split() + ['-T0', '-q', '-f', pay, '-o', zst]
    subprocess.run(args, check=True)
    salt = os.urandom(16)
    key = hashlib.sha256(SECRET + salt).digest()
    data = open(zst, 'rb').read()
    chunks = [data[i:i + CHUNK] for i in range(0, len(data), CHUNK)]
    table, body = [], []
    off = 0
    for ch in chunks:
        nonce = os.urandom(12)
        c = AES.new(key, AES.MODE_GCM, nonce=nonce, mac_len=16)
        ct, tag = c.encrypt_and_digest(ch)
        blob = ct + tag
        table.append((off, len(blob), nonce))
        body.append(blob)
        off += len(blob)
    head = MAGIC + struct.pack('<IIQ', 1, CHUNK, len(chunks)) + salt
    head += b'\0' * (64 - len(head))
    with open(out, 'wb') as f:
        f.write(head)
        for o, ln, nonce in table:
            f.write(struct.pack('<QQ', o, ln) + nonce)
        for b in body:
            f.write(b)
    os.remove(zst)
    print('level %s | zstd %d -> data.dat %d bytes' % (level, len(data), os.path.getsize(out)))


def main():
    mode = sys.argv[1]
    if mode == 'payload':
        src, work = sys.argv[2], sys.argv[3]
        os.makedirs(work, exist_ok=True)
        pay = os.path.join(work, 'payload.bin')
        if not os.path.exists(pay):
            n = build_payload(src, pay)
            print('payload.bin %d bytes | files %d' % (os.path.getsize(pay), n))
        else:
            print('payload.bin already there: %d bytes' % os.path.getsize(pay))
    else:
        pay, out, zstd, level = sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5]
        pack(pay, out, zstd, level)


if __name__ == '__main__':
    main()
