#ifndef PGAGENT_K17_ANSWER_EVIDENCE_H
#define PGAGENT_K17_ANSWER_EVIDENCE_H

#include "store.h"
#include "tools_context.h"

#define K17_ANSWER_BODY_SIZE (5u + K17_ANSWER_OFFER_SIZE + K17_TOOLS_CONTEXT_SIZE)
#define K17_ANSWER_REQUEST_SIZE (78u + K17_ANSWER_BODY_SIZE)
#define K17_ANSWER_BOUNDARY_SIZE (439u + K17_ANSWER_REQUEST_SIZE)
#define K17_CANDIDATE_EVIDENCE_MAX (122u + K17_DESCRIPTOR_MAX)
#define K17_ANSWER_UNKNOWN_SIZE 118u
#define K17_ANSWER_RECORD_SIZE 150u
#define K17_ANSWER_SETTLE_SIZE 165u

/* Pure K17Q structural validation before Authorize. No permit or DB read. */
bool k17_answer_claim_read(const uint8_t *claim, size_t claim_size,
    const uint8_t expected_run[16], uint64_t now_ms, struct k17_answer_inputs *out);

/* Validate the confirmed send tuple and read the two original typed tool
 * results. Caller must first verify the static artifacts, commit and live
 * witness, then consume the real one-use permit with every PGconn IDLE. The
 * frame and this function never stand in for those production checks. */
bool k17_answer_boundary_read(const uint8_t *claim, size_t claim_size,
    const uint8_t *authorization, size_t authorization_size,
    const uint8_t *witness, size_t witness_size, const uint8_t expected_run[16],
    uint64_t entered_ms, struct k17_answer_inputs *out);

/* Adapter for actual authorized owner bytes (never rendered by this host
 * shim). The caller keeps the confirmed per-attempt tuple from invocation.
 * Commit bytes to the private store before filling a descriptor-only K17E.
 * object_epoch is fixed to 1 here; it is not the owner epoch. No database,
 * public projection, or recovery action. On failure return 0, leaving out
 * unchanged and possibly retaining a private unreferenced file. */
size_t k17_candidate_evidence_put(int root, const uint8_t *claim, size_t claim_size,
    const uint8_t *authorization, size_t authorization_size,
    const uint8_t *witness, size_t witness_size, const uint8_t expected_run[16],
    uint64_t entered_ms, const uint8_t *actual, size_t actual_size,
    uint8_t out[K17_CANDIDATE_EVIDENCE_MAX]);

/* Encode an observed unknown for this exact authorized invocation. Never
 * turn a failed SQL commit/readback or a failed artifact write into a retry. */
bool k17_answer_unknown_evidence(const uint8_t *claim, size_t claim_size,
    const uint8_t *authorization, size_t authorization_size,
    const uint8_t *witness, size_t witness_size, const uint8_t expected_run[16],
    uint64_t entered_ms, uint8_t out[K17_ANSWER_UNKNOWN_SIZE]);

/* Structural fit of internally encoded evidence: 1 known candidate, 2
 * affirmative review, 3 unknown, 4 denied review, 0 invalid. This classifier
 * does not authenticate the underlying invocation. */
uint8_t k17_answer_evidence_class(const uint8_t *wire, size_t wire_size);

/* Byte checks for the existing record_outcome_v1 and settle_v1 replies. They
 * do not check SQL status or prove COMMIT. A settle reply is valid only for
 * a committed known result; a late or denied receipt has no successor. */
bool k17_answer_record_matches(const uint8_t *wire, size_t wire_size,
    const uint8_t *reply, size_t reply_size);
bool k17_answer_settle_matches(const uint8_t *wire, size_t wire_size,
    const uint8_t *reply, size_t reply_size);

#endif
