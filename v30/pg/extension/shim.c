#include "postgres.h"
#include "access/detoast.h"
#include "fmgr.h"
#include "varatt.h"
#include "native.h"

PG_MODULE_MAGIC;
PG_FUNCTION_INFO_V1(pgagent_check_offer);

static void
refuse(void)
{
    ereport(ERROR, (errcode(ERRCODE_INVALID_PARAMETER_VALUE),
                    errmsg("pgagent_blood input refused")));
}

Datum
pgagent_check_offer(PG_FUNCTION_ARGS)
{
    int64 id;
    int32 tag, trap, attached;
    Size frame_len, binding_len;
    bytea *frame, *binding;
    uint32 result;

    if (PG_ARGISNULL(0) || PG_ARGISNULL(1) || PG_ARGISNULL(2) || PG_ARGISNULL(3))
        refuse();
    id = PG_GETARG_INT64(2);
    tag = PG_GETARG_INT32(3);
    if (id == -1 && tag == -1)
    {
        id = 0;
        tag = 6;
    }
    else if (id < 0 || id > UINT32_MAX || tag < 0 || tag > 5)
        refuse();

    /* Original logical datum sizes, before either decompression or allocation. */
    frame_len = toast_raw_datum_size(PG_GETARG_DATUM(0));
    binding_len = toast_raw_datum_size(PG_GETARG_DATUM(1));
    if (frame_len <= VARHDRSZ || frame_len > VARHDRSZ + 1048576 || binding_len != VARHDRSZ + 32)
        refuse();
    frame = PG_GETARG_BYTEA_PP(0);
    binding = PG_GETARG_BYTEA_PP(1);
    if (VARSIZE_ANY_EXHDR(frame) != frame_len - VARHDRSZ || VARSIZE_ANY_EXHDR(binding) != 32)
        refuse();

    attached = blood_thread_enter();
    if (attached != 0)
        ereport(ERROR, (errcode(ERRCODE_INTERNAL_ERROR), errmsg("pgagent_blood attach failed")));
    result = k06_check_offer((const uint8_t *) VARDATA_ANY(frame), frame_len - VARHDRSZ,
                            (const uint8_t *) VARDATA_ANY(binding), 32, (uint32) id, (uint32) tag);
    trap = blood_last_trap_code();
    blood_thread_leave();
    PG_FREE_IF_COPY(binding, 1);
    PG_FREE_IF_COPY(frame, 0);

    if (trap != 0)
        ereport(ERROR, (errcode(ERRCODE_DATA_EXCEPTION), errmsg("pgagent_blood native trap %d", trap)));
    if (result == 3)
        refuse();
    if (result != 1 && result != 2)
        ereport(ERROR, (errcode(ERRCODE_INTERNAL_ERROR), errmsg("pgagent_blood invalid native verdict")));
    PG_RETURN_INT32((int32) result - 1);
}
