#ifndef PGAGENT_K17_PUBLISHED_READER_H
#define PGAGENT_K17_PUBLISHED_READER_H

#include <libpq-fe.h>
#include "store.h"

/* Trusted host only: db is the authenticated readonly viewer's idle
 * connection, root is the configured private store (never a caller path).
 * Returns a nonzero body size only for the exact authorized sealed stream;
 * failure leaves out untouched. Does not drive the run or write to PG. */
size_t k17_published_read(PGconn *db, int root, const uint8_t run[16],
                          uint8_t *out, size_t capacity);

/* Trusted owner only, separate from the readonly viewer. Verify full private
 * readback outside SQL, then record only this exact point's readiness. Does
 * not accept the decision, readout text, or issue an effect/permit. */
bool k17_check_publish_artifact(PGconn *owner, int root, const uint8_t run[16], unsigned point);

#endif
