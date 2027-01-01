/* data.dat extractor: AES-256-GCM chunks + zstd stream + simple index.
   Usage: stub.exe <data.dat> <dest-dir>
   zstd.dll must sit next to the exe. */
#define _CRT_SECURE_NO_WARNINGS
#include <windows.h>
#include <bcrypt.h>
#include <errno.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "zstd.h"

#pragma comment(lib, "bcrypt.lib")

#define MAGIC "ALFDATA1"
static const unsigned char SECRET[] =
    "alfareed-data-v1|7f3a|q9|inner|w2z|r8|moh|ayed|klf|31|nd|cb|ult";

static char g_dest[MAX_PATH * 2];
static HANDLE g_out = INVALID_HANDLE_VALUE;
static unsigned long long g_left;
static unsigned long long g_count;
static int g_state; /* 0 count, 1 namelen, 2 name, 3 size, 4 data */
static unsigned char g_acc[1080];
static unsigned g_need, g_got;
static char g_name[1024];
static unsigned g_namelen;
static unsigned long long g_total_files, g_total_bytes;

static FILE *g_log;
static void logf_(const char *fmt, ...) {
    va_list ap;
    if (!g_log) g_log = fopen("stub.log", "w");
    if (!g_log) return;
    va_start(ap, fmt);
    vfprintf(g_log, fmt, ap);
    va_end(ap);
    fprintf(g_log, "\n");
    fflush(g_log);
}

static void die(const char *m) {
    logf_("FATAL %s (winerr %lu)", m, GetLastError());
    fprintf(stderr, "stub: %s (err %lu)\n", m, GetLastError());
    ExitProcess(2);
}

static void mkdirs(const char *rel) {
    char buf[MAX_PATH * 2];
    snprintf(buf, sizeof(buf), "%s\\%s", g_dest, rel);
    for (char *p = buf + strlen(g_dest) + 1; *p; ++p) {
        if (*p == '/' || *p == '\\') {
            char save = *p;
            *p = 0;
            CreateDirectoryA(buf, NULL);
            *p = save;
        }
    }
    CreateDirectoryA(buf, NULL);
}

static void probe_writes(void) {
    const char *names[1] = { "__probe.tmp" };
    for (int i = 0; i < 1; ++i) {
        char p[MAX_PATH * 2];
        snprintf(p, sizeof(p), "%s\\%s", g_dest, names[i]);
        HANDLE h = CreateFileA(p, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
        DWORD e1 = (h == INVALID_HANDLE_VALUE) ? GetLastError() : 0;
        if (h != INVALID_HANDLE_VALUE) { CloseHandle(h); DeleteFileA(p); }
        wchar_t w[MAX_PATH * 2];
        MultiByteToWideChar(CP_UTF8, 0, p, -1, w, MAX_PATH * 2);
        HANDLE h2 = CreateFileW(w, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
        DWORD e2 = (h2 == INVALID_HANDLE_VALUE) ? GetLastError() : 0;
        if (h2 != INVALID_HANDLE_VALUE) { CloseHandle(h2); DeleteFileW(w); }
        logf_("probe %s : A err=%lu | W err=%lu", names[i], e1, e2);
    }
}

static void open_file(const char *rel) {
    char path[MAX_PATH * 2];
    char dir[MAX_PATH * 2];
    snprintf(path, sizeof(path), "%s\\%s", g_dest, rel);
    strncpy(dir, path, sizeof(dir) - 1);
    dir[sizeof(dir) - 1] = 0;
    char *slash = strrchr(dir, '\\');
    if (slash) {
        *slash = 0;
        mkdirs(dir + strlen(g_dest) + 1);
    }
    wchar_t wpath[MAX_PATH * 2];
    if (!MultiByteToWideChar(CP_UTF8, 0, path, -1, wpath, MAX_PATH * 2)) die("utf8 path");
    g_out = CreateFileW(wpath, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    if (g_out == INVALID_HANDLE_VALUE) {
        DWORD e1 = GetLastError();
        DWORD attr = GetFileAttributesW(wpath);
        logf_("CreateFileW failed winerr=%lu len=%d wlen=%d attr=%ld aerr=%lu path=[%s]",
              e1, (int)strlen(path), (int)wcslen(wpath), (long)attr,
              attr == INVALID_FILE_ATTRIBUTES ? GetLastError() : 0UL, path);
        HANDLE h2 = CreateFileA(path, GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
        if (h2 != INVALID_HANDLE_VALUE) {
            logf_("retry CreateFileA ok, using it");
            g_out = h2;
        } else {
            DWORD e2 = GetLastError();
            HANDLE h3 = CreateFileA(path, GENERIC_WRITE, 0, NULL, OPEN_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
            DWORD e3 = (h3 == INVALID_HANDLE_VALUE) ? GetLastError() : 0;
            if (h3 != INVALID_HANDLE_VALUE) CloseHandle(h3);
            logf_("retry CreateFileA err=%lu | OPEN_ALWAYS share0 err=%lu", e2, e3);
            fprintf(stderr, "stub: cannot create %s (winerr %lu)\n", path, e1);
            ExitProcess(3);
        }
    }
    if (g_total_files < 3) logf_("entry %llu name=[%s] size=%llu", g_total_files, rel, g_left);
}

static void feed(const unsigned char *p, size_t n) {
    while (n) {
        if (g_state == 4) {
            size_t take = (size_t)(n < g_left ? n : g_left);
            if (take) {
                DWORD wrote = 0;
                if (!WriteFile(g_out, p, (DWORD)take, &wrote, NULL) || wrote != (DWORD)take) die("write");
            }
            g_left -= take;
            p += take;
            n -= take;
            g_total_bytes += take;
            if (g_left == 0) {
                CloseHandle(g_out);
                g_out = INVALID_HANDLE_VALUE;
                g_state = 1;
                g_need = 2;
                g_got = 0;
            }
            continue;
        }
        size_t take = g_need - g_got;
        if (take > n) take = n;
        memcpy(g_acc + g_got, p, take);
        g_got += (unsigned)take;
        p += take;
        n -= take;
        if (g_got < g_need) continue;
        if (g_state == 0) {
            g_count = g_acc[0] | (g_acc[1] << 8) | ((unsigned long long)g_acc[2] << 16) |
                      ((unsigned long long)g_acc[3] << 24);
            g_state = 1;
            g_need = 2;
        } else if (g_state == 1) {
            g_namelen = g_acc[0] | (g_acc[1] << 8);
            if (g_namelen == 0 || g_namelen >= sizeof(g_name)) die("bad name length");
            g_state = 2;
            g_need = g_namelen;
        } else if (g_state == 2) {
            memcpy(g_name, g_acc, g_namelen);
            g_name[g_namelen] = 0;
            g_state = 3;
            g_need = 8;
        } else if (g_state == 3) {
            g_left = 0;
            for (int i = 7; i >= 0; --i) g_left = (g_left << 8) | g_acc[i];
            open_file(g_name);
            g_total_files++;
            g_state = 4;
            if (g_left == 0) {
                CloseHandle(g_out);
                g_out = INVALID_HANDLE_VALUE;
                g_state = 1;
            }
            g_need = 2;
        }
        g_got = 0;
    }
}

static void sha256(const unsigned char *a, size_t alen, const unsigned char *b, size_t blen,
                   unsigned char out[32]) {
    BCRYPT_ALG_HANDLE h = NULL;
    BCRYPT_HASH_HANDLE hh = NULL;
    DWORD cb = 0, got = 0;
    unsigned char *obj = (unsigned char *)malloc(cb ? cb : 1024);
    if (BCryptOpenAlgorithmProvider(&h, BCRYPT_SHA256_ALGORITHM, NULL, 0) < 0) die("sha open");
    if (BCryptGetProperty(h, BCRYPT_OBJECT_LENGTH, (PUCHAR)&cb, sizeof(cb), &got, 0) < 0) die("sha prop");
    obj = (unsigned char *)realloc(obj, cb);
    if (!obj) die("sha oom");
    if (BCryptCreateHash(h, &hh, obj, cb, NULL, 0, 0) < 0) die("sha create");
    BCryptHashData(hh, (PUCHAR)a, (ULONG)alen, 0);
    BCryptHashData(hh, (PUCHAR)b, (ULONG)blen, 0);
    BCryptFinishHash(hh, out, 32, 0);
    BCryptDestroyHash(hh);
    BCryptCloseAlgorithmProvider(h, 0);
    free(obj);
}

int main(int argc, char **argv) {
    if (argc < 3) {
        fprintf(stderr, "usage: stub <data.dat> <dest>\n");
        return 1;
    }
    logf_("start: dat=%s dest=%s", argv[1], argv[2]);
    if (!CreateDirectoryA(argv[2], NULL)) {
        logf_("dest mkdir failed winerr=%lu (183 = already exists)", GetLastError());
    } else {
        logf_("dest created");
    }
    DWORD attrs = GetFileAttributesA(argv[2]);
    logf_("dest attrs=0x%lx (0xFFFFFFFF = missing, 0x10 = dir)", attrs);
    snprintf(g_dest, sizeof(g_dest), "%s", argv[2]);
    strncpy(g_dest, argv[2], sizeof(g_dest) - 1);

    FILE *f = fopen(argv[1], "rb");
    if (!f) die("cannot open data.dat");
    fseek(f, 0, SEEK_END);
    logf_("data.dat size %ld", ftell(f));
    fseek(f, 0, SEEK_SET);
    unsigned char head[64];
    if (fread(head, 1, 64, f) != 64) die("short header");
    if (memcmp(head, MAGIC, 8) != 0) die("bad magic");
    logf_("header ok");
    unsigned chunk = *(unsigned *)(head + 12);
    unsigned long long nchunks = *(unsigned long long *)(head + 16);
    unsigned char salt[16];
    memcpy(salt, head + 24, 16);

    unsigned char key[32];
    sha256(SECRET, sizeof(SECRET) - 1, salt, 16, key);
    logf_("chunks=%llu chunk=%u", nchunks, chunk);

    struct { unsigned long long off, len; unsigned char nonce[12]; } *tab;
    tab = (void *)malloc((size_t)nchunks * sizeof(*tab));
    if (!tab) die("oom");
    for (unsigned long long i = 0; i < nchunks; ++i) {
        unsigned char rec[28];
        if (fread(rec, 1, 28, f) != 28) die("short table");
        tab[i].off = *(unsigned long long *)(rec);
        tab[i].len = *(unsigned long long *)(rec + 8);
        memcpy(tab[i].nonce, rec + 16, 12);
    }
    long base = ftell(f);

    BCRYPT_ALG_HANDLE alg = NULL;
    BCRYPT_KEY_HANDLE kh = NULL;
    DWORD cb = 0, got = 0;
    unsigned char *objbuf = NULL;
    if (BCryptOpenAlgorithmProvider(&alg, BCRYPT_AES_ALGORITHM, NULL, 0) < 0) die("aes open");
    if (BCryptSetProperty(alg, BCRYPT_CHAINING_MODE, (PUCHAR)BCRYPT_CHAIN_MODE_GCM,
                          sizeof(BCRYPT_CHAIN_MODE_GCM), 0) < 0) die("aes gcm");
    if (BCryptGetProperty(alg, BCRYPT_OBJECT_LENGTH, (PUCHAR)&cb, sizeof(cb), &got, 0) < 0) die("aes prop");
    objbuf = (unsigned char *)malloc(cb);
    if (!objbuf) die("aes oom");
    if (BCryptGenerateSymmetricKey(alg, &kh, objbuf, cb, key, 32, 0) < 0) die("aes key");

    probe_writes();
    ZSTD_DStream *z = ZSTD_createDStream();
    unsigned char *inbuf = (unsigned char *)malloc(chunk + 64);
    unsigned char *outbuf = (unsigned char *)malloc(1 << 20);
    if (!inbuf || !outbuf) die("oom");
    g_state = 0;
    g_need = 4;
    g_got = 0;

    for (unsigned long long i = 0; i < nchunks; ++i) {
        if (i == 0 || i + 1 == nchunks) logf_("chunk %llu", i);
        fseek(f, base + (long)tab[i].off, SEEK_SET);
        size_t clen = (size_t)tab[i].len;
        if (fread(inbuf, 1, clen, f) != clen) die("short chunk");
        unsigned char tag[16];
        memcpy(tag, inbuf + clen - 16, 16);
        BCRYPT_AUTHENTICATED_CIPHER_MODE_INFO ai;
        BCRYPT_INIT_AUTH_MODE_INFO(ai);
        ai.pbNonce = tab[i].nonce;
        ai.cbNonce = 12;
        ai.pbTag = tag;
        ai.cbTag = 16;
        ULONG done = 0;
        NTSTATUS st = BCryptDecrypt(kh, inbuf, (ULONG)(clen - 16), &ai, NULL, 0, inbuf, (ULONG)(clen - 16), &done, 0);
        if (st < 0) die("aes decrypt");
        ZSTD_inBuffer inst;
        inst.src = inbuf;
        inst.size = done;
        inst.pos = 0;
        while (inst.pos < inst.size) {
            ZSTD_outBuffer outst;
            outst.dst = outbuf;
            outst.size = 1 << 20;
            outst.pos = 0;
            size_t r = ZSTD_decompressStream(z, &outst, &inst);
            if (ZSTD_isError(r)) die("zstd");
            if (outst.pos) feed(outbuf, outst.pos);
            if (inst.pos == 0 && outst.pos == 0) break;
        }
    }
    fclose(f);
    logf_("done files=%llu bytes=%llu", g_total_files, g_total_bytes);
    printf("extracted %llu files, %llu bytes\n", g_total_files, g_total_bytes);
    return 0;
}
