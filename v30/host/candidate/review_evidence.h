#ifndef PGAGENT_K17_REVIEW_EVIDENCE_H
#define PGAGENT_K17_REVIEW_EVIDENCE_H

#include "answer_evidence.h"

#define K17_REVIEW_OFFER_SIZE 128u
#define K17_REVIEW_KNOWN_SIZE 150u

/* Structural verification of the returned point-4 ReviewOnly claim. The
 * caller separately checks the static artifacts and the real PG boundary. */
bool k17_review_claim_read(const uint8_t *claim, size_t size, const uint8_t run[16],
    uint64_t now_ms, struct k17_candidate *out);

/* Same original one-use permit, actual committed authorization, separate
 * READ ONLY witness, and invocation clock as the answer path. Never call this
 * as a substitute for checking that boundary or running the actual owner.
 * Verdict 2 = affirmative, 4 = denial, 3 = outcome unknown. The latter has
 * size 118 and is not settlement evidence. No draft bytes enter the packet. */
size_t k17_review_evidence_encode(const uint8_t *claim, size_t claim_size,
    const uint8_t *authorization, size_t authorization_size,
    const uint8_t *witness, size_t witness_size, const uint8_t run[16],
    uint64_t entered_ms, uint8_t verdict, uint8_t out[K17_REVIEW_KNOWN_SIZE]);

#endif
