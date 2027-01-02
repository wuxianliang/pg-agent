#ifndef PGAGENT_K17_ANSWER_STORE_PORT_H
#define PGAGENT_K17_ANSWER_STORE_PORT_H

#include "answer_evidence.h"
#include <libpq-fe.h>

/* Internal transport for the original Blood sender; this is not a sender or
 * transaction owner. The caller obtains the real permit before invoking the
 * owner and supplies its internally encoded evidence only after local IO.
 * NEW/REPLAY mean a verified SQL row, NOT a confirmed COMMIT. The caller
 * preserves the original keys; no response, including a conflict, authorizes
 * rekeying, owner retry, or settlement of unknown evidence.
 * Scope: point 3 or 4, attempt 1, fence 1. Only known eligible results can
 * settle; successor is 0 or exactly the next point, never for denial. */
enum k17_answer_db_status {
    K17_ANSWER_DB_REFUSED=0, K17_ANSWER_DB_NEW=1, K17_ANSWER_DB_REPLAY=2,
    K17_ANSWER_DB_CONFLICT=3, K17_ANSWER_DB_UNVERIFIED=4
};
struct k17_answer_db_scope {
    uint8_t run[16];
    uint8_t effect[16];
};
struct k17_answer_db_reply {
    uint8_t bytes[K17_ANSWER_SETTLE_SIZE];
    size_t size;
};

/* Exactly one existing writer call in a caller-owned READ WRITE transaction.
 * No local object IO or owner dispatch. Output is untouched on failure. */
enum k17_answer_db_status k17_answer_db_record(PGconn *db, const uint8_t *wire, size_t size,
    const struct k17_answer_db_scope *scope, const char *original_key, struct k17_answer_db_reply *out);
enum k17_answer_db_status k17_answer_db_settle(PGconn *db, const uint8_t *wire, size_t size,
    const struct k17_answer_db_scope *scope, const char *original_key, struct k17_answer_db_reply *out);

/* Original key only, in a separately obtained READ ONLY transaction. This
 * accepts exactly the legacy ABI's readback result and cannot write. */
enum k17_answer_db_status k17_answer_db_settle_readback(PGconn *db, const uint8_t *wire, size_t size,
    const struct k17_answer_db_scope *scope, const char *original_key, struct k17_answer_db_reply *out);

#endif
