#ifndef PGAGENT_K12_H
#define PGAGENT_K12_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <sys/types.h>

#define K12_VERSION 1u
#define K12_START 1u
#define K12_STATUS 2u
#define K12_INPUT_MAX 1048576u
#define K12_WIRE_MAX (K12_INPUT_MAX + 104u)
#define K12_REQUEST 54u
#define K12_BUNDLE 253u
#define K12_ENVELOPE 331u
#define K12_INTERNAL 124u
#define K12_REPLY 51u
#define K12_ADMISSION 225u /* session[16], profile[16], ceiling[1], six digests */
#define K12_INVALID 1u
#define K12_UNAVAILABLE 2u
#define K12_CONFLICT 3u
#define K12_POLICY_DENIED 4u
#define K12_ARTIFACT_BLOCKED 5u
#define K12_ACTIVE_RUN 6u
#define K12_IN_DOUBT 7u
#define K12_ABORTED 8u

struct k12_admission {
    uint8_t session[16];
    uint8_t profile[16];
    uint8_t ceiling;
    uint8_t leaves[192];
};
struct k12_request {
    uint8_t op;
    uint8_t session[16];
    char key[65];
    uint8_t profile[16];
    uint8_t mask;
    const uint8_t *input;
    size_t input_len;
};

void k12_sha(const void *, size_t, uint8_t out[32]);
void k12_hex(const uint8_t *, size_t, char *);
void k12_uuid_print(const uint8_t in[16], char out[37]);
bool k12_uuid_parse(const char *, uint8_t out[16]);
bool k12_key_valid(const uint8_t *, size_t);
bool k12_parse(const uint8_t *, size_t, struct k12_request *);
void k12_profile_id(const uint8_t leaves[192], uint8_t out[16]);
void k12_request_bytes(const struct k12_request *, const uint8_t input_sha[32], uint8_t out[K12_REQUEST]);
void k12_bundle_bytes(const uint8_t wire[K12_REQUEST], const uint8_t leaves[192], uint8_t out[K12_BUNDLE]);
void k12_envelope_bytes(const uint8_t wire[K12_REQUEST], const uint8_t publication[16],
                        const uint8_t leaves[192], const uint8_t graph[32], uint8_t out[K12_ENVELOPE]);
uint32_t k12_get_u32(const uint8_t[4]);
void k12_put_u32(uint8_t[4], uint32_t);

#endif
