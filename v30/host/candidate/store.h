#ifndef PGAGENT_K17_CANDIDATE_STORE_H
#define PGAGENT_K17_CANDIDATE_STORE_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define K17_CANDIDATE_MAX 65536u
#define K17_DESCRIPTOR_MAX 88u

struct k17_candidate {
    uint8_t run[16];
    uint64_t epoch;
    uint8_t source_effect[16];
    uint32_t length;
    uint8_t digest[32];
};

/* Filesystem/codec boundary only. The caller must already own the private root
 * and prove authority for this scope. Putting bytes does not register a candidate.
 * get() is internal, not a public digest-capability API. On failure no bytes are
 * delivered and put() leaves the caller's descriptor unchanged. */
bool k17_candidate_put(int root, const uint8_t run[16], uint64_t epoch,
                       const uint8_t effect[16], const uint8_t *bytes,
                       size_t size, struct k17_candidate *out);
bool k17_candidate_get(int root, const struct k17_candidate *id,
                       uint8_t *out, size_t capacity);

/* Exact K17C v1 canonical encoding; decoder rejects trailing, nonminimal and
 * out-of-contract material. Neither syntax nor a digest grants read authority. */
size_t k17_candidate_encode(const struct k17_candidate *, uint8_t out[K17_DESCRIPTOR_MAX]);
bool k17_candidate_decode(const uint8_t *, size_t, struct k17_candidate *);

#endif
