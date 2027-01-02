#include "start_contract.h"

#include <CommonCrypto/CommonDigest.h>
#include <string.h>

void k12_sha(const void *p, size_t n, uint8_t out[32]) {
    /* All call sites have fixed or K12_INPUT_MAX-bounded lengths. */
    CC_SHA256(p, (CC_LONG)n, out);
}

void k12_hex(const uint8_t *p, size_t n, char *s) {
    const char *digits = "0123456789abcdef";
    for (size_t i = 0; i < n; ++i) {
        s[2*i] = digits[p[i] >> 4];
        s[2*i+1] = digits[p[i] & 15];
    }
    s[2*n] = '\0';
}

static int unhex(char c) {
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    return -1;
}

bool k12_uuid_parse(const char *s, uint8_t out[16]) {
    if (strlen(s) != 36) return false;
    size_t j = 0;
    for (size_t i = 0; i < 16; ++i) {
        if (i == 4 || i == 6 || i == 8 || i == 10) {
            if (s[j++] != '-') return false;
        }
        int hi = unhex(s[j++]);
        int lo = unhex(s[j++]);
        if (hi < 0 || lo < 0) return false;
        out[i] = (uint8_t)(hi * 16 + lo);
    }
    return true;
}

void k12_uuid_print(const uint8_t in[16], char out[37]) {
    char hex[33];
    k12_hex(in, 16, hex);
    size_t p = 0;
    for (size_t i = 0; i < 32; ++i) {
        if (i == 8 || i == 12 || i == 16 || i == 20) out[p++] = '-';
        out[p++] = hex[i];
    }
    out[p] = '\0';
}

bool k12_key_valid(const uint8_t *key, size_t size) {
    if (!size || size > 64) return false;
    for (size_t i = 0; i < size; ++i) {
        uint8_t x = key[i];
        if (!((x >= 'a' && x <= 'z') || (x >= 'A' && x <= 'Z') || (x >= '0' && x <= '9') ||
              x == '.' || x == '_' || x == '-')) return false;
    }
    return true;
}

uint32_t k12_get_u32(const uint8_t p[4]) {
    return (uint32_t)p[0] << 24 | (uint32_t)p[1] << 16 | (uint32_t)p[2] << 8 | p[3];
}

void k12_put_u32(uint8_t p[4], uint32_t n) {
    for (size_t i = 0; i < 4; ++i) p[i] = (uint8_t)(n >> (24 - 8*i));
}

bool k12_parse(const uint8_t *p, size_t size, struct k12_request *out) {
    if (size < 20 || size > K12_WIRE_MAX || p[0] != K12_VERSION ||
        (p[1] != K12_START && p[1] != K12_STATUS)) return false;
    size_t nk = p[18];
    if (nk > size - 19 || !k12_key_valid(p + 19, nk)) return false;
    struct k12_request tmp = {0};
    tmp.op = p[1];
    memcpy(tmp.session, p + 2, 16);
    memcpy(tmp.key, p + 19, nk);
    size_t off = 19 + nk;
    if (tmp.op == K12_START) {
        if (size - off < 21) return false;
        memcpy(tmp.profile, p + off, 16);
        tmp.mask = p[off + 16];
        tmp.input_len = k12_get_u32(p + off + 17);
        off += 21;
        if (tmp.mask > 3 || tmp.input_len > K12_INPUT_MAX || tmp.input_len != size - off) return false;
        tmp.input = p + off;
    } else if (size != off) {
        return false;
    }
    *out = tmp;
    return true;
}

static void slots(uint8_t *out, const uint8_t *digests, size_t count) {
    for (size_t i = 0; i < count; ++i) {
        out[i * 33] = (uint8_t)(i + 1);
        memcpy(out + i * 33 + 1, digests + i * 32, 32);
    }
}

void k12_profile_id(const uint8_t leaves[192], uint8_t out[16]) {
    uint8_t mat[203], sha[32];
    memcpy(mat, "K12P\001", 5);
    slots(mat + 5, leaves, 6);
    k12_sha(mat, sizeof mat, sha);
    memcpy(out, sha, 16);
}

void k12_request_bytes(const struct k12_request *r, const uint8_t input_sha[32], uint8_t out[K12_REQUEST]) {
    memcpy(out, "\204\001\120", 3);
    memcpy(out + 3, r->profile, 16);
    memcpy(out + 19, "\130\040", 2);
    memcpy(out + 21, input_sha, 32);
    out[53] = r->mask;
}

void k12_bundle_bytes(const uint8_t wire[K12_REQUEST], const uint8_t leaves[192], uint8_t out[K12_BUNDLE]) {
    memcpy(out, "K12G\001", 5);
    memcpy(out + 5, wire + 3, 16);
    out[21] = wire[53];
    slots(out + 22, leaves, 6);
    out[220] = 7;
    memcpy(out + 221, wire + 21, 32);
}

void k12_envelope_bytes(const uint8_t wire[K12_REQUEST], const uint8_t publication[16],
                        const uint8_t leaves[192], const uint8_t graph[32], uint8_t out[K12_ENVELOPE]) {
    memcpy(out, "K12A\001", 5);
    memcpy(out + 5, wire, 54);
    memcpy(out + 59, publication, 16);
    memcpy(out + 75, leaves, 192);
    memcpy(out + 267, wire + 21, 32);
    memcpy(out + 299, graph, 32);
}
