// Dummy PostgreSQL extension used only to smoke-test the Z3 scratch
// installation layout.  It is not a Z3 implementation-language candidate.
#include "postgres.h"
#include "fmgr.h"

PG_MODULE_MAGIC;

PG_FUNCTION_INFO_V1(z3_layout_probe_answer);

Datum
z3_layout_probe_answer(PG_FUNCTION_ARGS)
{
    PG_RETURN_INT32(42);
}
