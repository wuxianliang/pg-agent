/* Test-only translation unit. Not linked to pgagent_blood or installed by its SQL. */
#include "postgres.h"
#include "access/detoast.h"
#include "fmgr.h"
#include "varatt.h"
#include "fixture.h"

PG_MODULE_MAGIC;
PG_FUNCTION_INFO_V1(k06_abi_sql);

Datum
k06_abi_sql(PG_FUNCTION_ARGS)
{
    int32 index = PG_GETARG_INT32(1);
    Size size = toast_raw_datum_size(PG_GETARG_DATUM(0));
    bytea *input;
    uint32 result;
    int32 trap;

    if (index < 0 || size < VARHDRSZ || size > VARHDRSZ + 128)
        ereport(ERROR, (errcode(ERRCODE_INVALID_PARAMETER_VALUE), errmsg("fixture input refused")));
    input = PG_GETARG_BYTEA_PP(0);
    if (fixture_thread_enter() != 0)
        elog(ERROR, "fixture attach failed");
    result = k06_fixture((const uint8_t *) VARDATA_ANY(input), VARSIZE_ANY_EXHDR(input), (uint32) index);
    trap = fixture_last_trap_code();
    fixture_thread_leave();
    PG_FREE_IF_COPY(input, 0);
    if (trap != 0)
        ereport(ERROR, (errcode(ERRCODE_DATA_EXCEPTION), errmsg("fixture native trap %d", trap)));
    if (result != 0 && result != 41 && result != 73)
        ereport(ERROR, (errcode(ERRCODE_INVALID_PARAMETER_VALUE), errmsg("fixture input refused")));
    PG_RETURN_INT32((int32) result);
}
