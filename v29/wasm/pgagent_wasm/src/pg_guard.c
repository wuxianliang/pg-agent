/* V29 G7-2 PostgreSQL guard boundary for the synchronous host-import path.
 *
 * Every PostgreSQL operation that can ereport and that runs while a guest
 * frame may be live is executed here, in C:
 *
 *   - one SPI statement, or
 *   - the begin/release/rollback of one internal subtransaction.
 *
 * The C guard NEVER calls back into Rust. A PG error therefore longjmps to a
 * setjmp frame that sits entirely in C, below the Rust and Wasmtime frames of
 * the caller. The current memory context, resource owner and SPI stack are
 * restored before the guard returns, and the outcome travels back by value as
 * `{status, sqlstate, text}`.
 *
 * Status values:
 *   0  ok            the statement/subtransaction succeeded, text is the value
 *   1  pg_error      a recoverable PostgreSQL error, sqlstate and message set
 *   2  interrupt     QUERY_CANCELED / admin shutdown; the caller must not treat
 *                    this as a typed child error and must re-raise it only
 *                    after every Store/Instance is gone
 *   3  driver_error  the guard itself was used incorrectly; no PG state changed
 *
 * FATAL is not caught into a value: PostgreSQL terminates the backend as it
 * always does, and nothing here promises a surviving session.
 */

#include "postgres.h"

#include "access/xact.h"
#include "catalog/pg_type.h"
#include "executor/spi.h"
#include "miscadmin.h"
#include "portability/instr_time.h"
#include "utils/builtins.h"
#include "utils/elog.h"
#include "utils/guc.h"
#include "utils/memutils.h"
#include "utils/portal.h"
#include "utils/resowner.h"
#include "utils/timeout.h"
#include "utils/timestamp.h"
#include "datatype/timestamp.h"

#define PGAW_MAX_PARAMS 8
#define PGAW_MAX_DEPTH 8
#define PGAW_MESSAGE_MAX 512
#define PGAW_QUERY_MAX_ARGS 8
#define PGAW_QUERY_MAX_ROWS 4096
#define PGAW_QUERY_BATCH 256
#define PGAW_Q_TIME			6	/* query or its log exceeded the local deadline */

typedef struct pgaw_guard_result
{
	int32		status;
	char		sqlstate[8];
	int32		text_len;
	char	   *text;
} pgaw_guard_result;

/* G7-4 bounded read-only query request. Every field is fixed width and is
 * produced by the native binding, never by the guest.
 */
typedef struct pgaw_query_request
{
	const char *sql;			/* exact approved template text */
	int32		nargs;
	int32		args[PGAW_QUERY_MAX_ARGS];	/* int4 parameters */
	Oid			role_oid;		/* preapproved execution role */
	int32		max_rows;		/* effective row ceiling */
	int64		max_bytes;		/* effective serialized byte ceiling */
	int64		timeout_micros;	/* remaining budget, without millisecond rounding */
	int32		expect_columns;	/* approved result width */
} pgaw_query_request;

/* G7-4 query outcome. Only fixed width fields and a caller-owned row buffer
 * cross the boundary; no SPI pointer and no private diagnostic is exposed.
 */
typedef struct pgaw_query_result
{
	int32		status;			/* 0 ok, 1 pg_error, 2 interrupt, 3 driver,
								 * 4 rows exceeded, 5 bytes exceeded,
								 * 6 time exceeded */
	char		sqlstate[8];
	int32		row_count;
	int64		byte_count;
	int64		elapsed_micros;
	TimestampTz local_deadline;	/* same absolute deadline for the log INSERT */
	int32		out_len;		/* bytes actually written into rows */
	/* Security-context restore evidence. The caller may compare the restored
	 * identity with the identity it observed before the call.
	 */
	int32		identity_restored;
	uint32		restored_userid;
	int32		restored_sec_context;
	int32		row_security_on;
	int32		search_path_fixed;
	/* Which deadline actually bounded this call: 0 none, 1 local only,
	 * 2 outer only, 3 the earlier of the two.
	 */
	int32		deadline_source;
} pgaw_query_result;

/* One saved (context, owner) pair per internal subtransaction this guard owns.
 * The backend is single threaded per connection, so plain statics are enough.
 */
static struct
{
	MemoryContext context;
	ResourceOwner owner;
}			pgaw_saved[PGAW_MAX_DEPTH];

static int32 pgaw_depth = 0;

static void
pgaw_reset(pgaw_guard_result *out)
{
	out->status = 3;
	memset(out->sqlstate, 0, sizeof(out->sqlstate));
	out->text_len = 0;
	out->text = NULL;
}

static void
pgaw_store_sqlstate(pgaw_guard_result *out, const char *state)
{
	size_t		length;

	memset(out->sqlstate, 0, sizeof(out->sqlstate));
	if (state == NULL)
		return;
	length = strlen(state);
	if (length > sizeof(out->sqlstate) - 1)
		length = sizeof(out->sqlstate) - 1;
	memcpy(out->sqlstate, state, length);
	out->sqlstate[length] = '\0';
}

/* Copy a bounded payload into the caller's memory context. The caller's
 * context was captured before the subtransaction began, so the copy survives
 * the subtransaction end and does not depend on SPI's context.
 */
static void
pgaw_store_text(pgaw_guard_result *out, MemoryContext target, const char *text, int32 length)
{
	MemoryContext old;
	char	   *copy;

	if (length < 0)
		length = 0;
	old = MemoryContextSwitchTo(target);
	copy = (char *) palloc((Size) length + 1);
	if (length > 0 && text != NULL)
		memcpy(copy, text, (size_t) length);
	copy[length] = '\0';
	MemoryContextSwitchTo(old);
	out->text = copy;
	out->text_len = length;
}

static bool
pgaw_is_interrupt(const char *state)
{
	if (state == NULL)
		return false;
	return strcmp(state, "57014") == 0	/* query_canceled */
		|| strcmp(state, "57P01") == 0	/* admin_shutdown */
		|| strcmp(state, "57P02") == 0	/* crash_shutdown */
		|| strcmp(state, "57P03") == 0; /* cannot_connect_now */
}

/* PG18 consumes the indicator before ereport. A user cancel also has
 * SQLSTATE 57014; only the expired one-shot slot AND the untranslated PG
 * message ID identify the local timer, in both the read and log guards. */
static bool
pgaw_local_timeout(const ErrorData *edata, TimestampTz armed_deadline)
{
	return armed_deadline != 0 && edata->sqlerrcode == ERRCODE_QUERY_CANCELED
		&& !get_timeout_active(STATEMENT_TIMEOUT)
		&& get_timeout_finish_time(STATEMENT_TIMEOUT) == armed_deadline
		&& edata->message_id != NULL
		&& strcmp(edata->message_id, "canceling statement due to statement timeout") == 0;
}

/* Move a caught error into the value result. Must run in the caller's context
 * with the subtransaction already rolled back.
 */
static void
pgaw_capture(pgaw_guard_result *out, MemoryContext target, volatile int32 *status,
			 TimestampTz armed_deadline)
{
	ErrorData  *edata;
	const char *state;
	const char *message;
	int32		length;

	MemoryContextSwitchTo(target);
	edata = CopyErrorData();
	state = unpack_sql_state(edata->sqlerrcode);
	message = edata->message == NULL ? "" : edata->message;
	length = (int32) strlen(message);
	if (length > PGAW_MESSAGE_MAX)
		length = PGAW_MESSAGE_MAX;
	pgaw_store_sqlstate(out, state);
	pgaw_store_text(out, target, message, length);
	*status = pgaw_local_timeout(edata, armed_deadline) ? PGAW_Q_TIME :
		(pgaw_is_interrupt(state) ? 2 : 1);
	FlushErrorState();
	FreeErrorData(edata);
}

/* Run exactly one SPI statement inside its own internal subtransaction and
 * answer with the first column of the first row as text, or "" when the
 * statement produced no row. Parameters are all text.
 */
int32
pgaw_guard_exec(const char *sql, const char **params, int32 nparams,
				TimestampTz local_deadline, pgaw_guard_result *out)
{
	MemoryContext caller;
	ResourceOwner oldowner;
	volatile int32 status = 3;
	volatile bool timer_armed = false;
	volatile bool opened = false;
	/* Zero means an ordinary, non-query SPI operation. Never restart the
	 * original interval: the read and its log share one absolute cutoff. */
	const TimestampTz outer = local_deadline && get_timeout_active(STATEMENT_TIMEOUT)
		? get_timeout_finish_time(STATEMENT_TIMEOUT) : DT_NOEND;
	const TimestampTz deadline = Min(outer, local_deadline);

	if (out == NULL)
		return 3;
	pgaw_reset(out);
	if (sql == NULL || nparams < 0 || nparams > PGAW_MAX_PARAMS)
	{
		out->status = 3;
		return 3;
	}
	if (pgaw_depth >= PGAW_MAX_DEPTH)
	{
		out->status = 3;
		return 3;
	}

	caller = CurrentMemoryContext;
	oldowner = CurrentResourceOwner;

	PG_TRY();
	{
		Oid			argtypes[PGAW_MAX_PARAMS];
		Datum		values[PGAW_MAX_PARAMS];
		char		nulls[PGAW_MAX_PARAMS];
		int32		index;
		int			executed;

		if (local_deadline)
		{
			CHECK_FOR_INTERRUPTS();
			if (get_timeout_indicator(STATEMENT_TIMEOUT, false) || QueryCancelPending)
				ereport(ERROR, (errcode(ERRCODE_QUERY_CANCELED), errmsg("pending cancel")));
			if (GetCurrentTimestamp() >= deadline)
				elog(ERROR, "pgagent_wasm query log: deadline before insert");
			if (local_deadline < outer)
			{
				enable_timeout_at(STATEMENT_TIMEOUT, local_deadline);
				timer_armed = true;
			}
		}
		BeginInternalSubTransaction(NULL);
		opened = true;
		for (index = 0; index < nparams; index++)
		{
			argtypes[index] = TEXTOID;
			values[index] = CStringGetTextDatum(params[index]);
			nulls[index] = ' ';
		}
		if (SPI_connect() != SPI_OK_CONNECT)
			elog(ERROR, "pgagent_wasm guard: SPI_connect failed");
		executed = SPI_execute_with_args(sql, nparams, argtypes, values, nulls,
										false, 1);
		if (executed < 0)
			elog(ERROR, "pgagent_wasm guard: SPI_execute_with_args failed");
		if (SPI_processed > 0 && SPI_tuptable != NULL
			&& SPI_tuptable->tupdesc != NULL
			&& SPI_tuptable->tupdesc->natts >= 1)
		{
			char	   *text = SPI_getvalue(SPI_tuptable->vals[0],
										  SPI_tuptable->tupdesc, 1);

			if (text == NULL)
				pgaw_store_text(out, caller, "", 0);
			else
				pgaw_store_text(out, caller, text, (int32) strlen(text));
		}
		else
			pgaw_store_text(out, caller, "", 0);
		SPI_finish();
		if (local_deadline)
		{
			CHECK_FOR_INTERRUPTS();
			if (GetCurrentTimestamp() >= deadline)
				elog(ERROR, "pgagent_wasm query log: deadline after insert");
		}
		ReleaseCurrentSubTransaction();
		opened = false;
		MemoryContextSwitchTo(caller);
		CurrentResourceOwner = oldowner;
		status = 0;
	}
	PG_CATCH();
	{
		MemoryContextSwitchTo(caller);
		if (opened)
			RollbackAndReleaseCurrentSubTransaction();
		MemoryContextSwitchTo(caller);
		CurrentResourceOwner = oldowner;
		pgaw_capture(out, caller, &status, timer_armed ? local_deadline : 0);
	}
	PG_END_TRY();

	if (timer_armed)
	{
		disable_timeout(STATEMENT_TIMEOUT, false);
		if (outer != DT_NOEND)
			enable_timeout_at(STATEMENT_TIMEOUT, outer);
	}
	/* Include subtransaction release and restoration. An expired outer
	 * deadline remains terminal even when the local timer was armed first. */
	if (local_deadline && status != 2)
	{
		TimestampTz now = GetCurrentTimestamp();

		if (now >= outer)
		{
			pgaw_store_sqlstate(out, "57014");
			status = 2;
		}
		else if (now >= local_deadline)
			status = PGAW_Q_TIME;
	}
	out->status = status;
	return status;
}

/* Begin one internal subtransaction owned by the caller. The saved context and
 * resource owner are restored by the matching release or rollback call.
 */
int32
pgaw_guard_begin(void)
{
	MemoryContext caller;
	ResourceOwner oldowner;
	volatile int32 status = 3;

	if (pgaw_depth >= PGAW_MAX_DEPTH)
		return 3;
	caller = CurrentMemoryContext;
	oldowner = CurrentResourceOwner;
	PG_TRY();
	{
		BeginInternalSubTransaction(NULL);
		pgaw_saved[pgaw_depth].context = caller;
		pgaw_saved[pgaw_depth].owner = oldowner;
		pgaw_depth += 1;
		status = 0;
	}
	PG_CATCH();
	{
		MemoryContextSwitchTo(caller);
		CurrentResourceOwner = oldowner;
		FlushErrorState();
		status = 1;
	}
	PG_END_TRY();
	return status;
}

static void
pgaw_restore(void)
{
	if (pgaw_depth > 0)
	{
		pgaw_depth -= 1;
		MemoryContextSwitchTo(pgaw_saved[pgaw_depth].context);
		CurrentResourceOwner = pgaw_saved[pgaw_depth].owner;
	}
}

int32
pgaw_guard_release(void)
{
	volatile int32 status = 3;

	if (pgaw_depth <= 0)
		return 3;
	PG_TRY();
	{
		ReleaseCurrentSubTransaction();
		status = 0;
	}
	PG_CATCH();
	{
		FlushErrorState();
		status = 1;
	}
	PG_END_TRY();
	pgaw_restore();
	return status;
}

int32
pgaw_guard_depth(void)
{
	return pgaw_depth;
}

int32
pgaw_guard_rollback(void)
{
	volatile int32 status = 3;

	if (pgaw_depth <= 0)
		return 3;
	PG_TRY();
	{
		RollbackAndReleaseCurrentSubTransaction();
		status = 0;
	}
	PG_CATCH();
	{
		FlushErrorState();
		status = 1;
	}
	PG_END_TRY();
	pgaw_restore();
	return status;
}

/* ------------------------------------------------------------------------
 * G7-4 bounded read-only query.
 *
 * The statement text arrives already matched against the native template
 * allowlist; this function never parses or rewrites it. It runs the statement
 * read-only, under the preapproved role and a nested GUC scope
 * (search_path=pg_catalog, row_security=on), inside a query-local internal
 * subtransaction that is always rolled back before returning, so no
 * statement-local setting and no accidental write can reach the frame.
 *
 * Row and byte ceilings are detected, never truncated: the cursor is read one
 * row past the row ceiling and one serialized byte past the byte ceiling, and
 * either observation fails the whole call. The result buffer belongs to the
 * caller and is filled before the subtransaction is undone.
 *
 * No SQL text, message, detail, hint or relation name leaves this function.
 * A recoverable error is reduced to its SQLSTATE.
 *
 * Longjmp discipline: every variable this function reads after a longjmp is
 * `volatile`, so the compiler cannot keep a stale register copy across the
 * PG_TRY/PG_CATCH boundary. The catch block first copies the ErrorData it
 * needs out of the error state, then restores identity, GUC scope, the
 * subtransaction and the resource owner, and it rolls back only a boundary
 * this call actually opened.
 * ------------------------------------------------------------------------ */

#define PGAW_Q_OK			0
#define PGAW_Q_PG_ERROR		1
#define PGAW_Q_INTERRUPT	2
#define PGAW_Q_DRIVER		3
#define PGAW_Q_ROWS			4
#define PGAW_Q_BYTES		5

/* The serialized result header: one version byte plus a big-endian u32 row
 * count. A zero-row success is exactly this header, so "no rows" and "no
 * result" stay distinguishable, and a byte ceiling below it can never publish.
 */
#define PGAW_QUERY_HEADER_BYTES 5

#define PGAW_DEADLINE_NONE	0
#define PGAW_DEADLINE_LOCAL	1
#define PGAW_DEADLINE_OUTER	2
#define PGAW_DEADLINE_EARLIER 3

/* Check the declared output even if the portal never produces a tuple. */
static bool
pgaw_query_descriptor_ok(TupleDesc desc)
{
	int i;

	if (desc == NULL || desc->natts != 2)
		return false;
	for (i = 0; i < 2; ++i)
	{
		Form_pg_attribute attr = TupleDescAttr(desc, i);

		if (attr->attisdropped || attr->atttypid != INT4OID || attr->attlen != 4)
			return false;
	}
	return true;
}

static void
pgaw_query_reset(pgaw_query_result *out)
{
	memset(out, 0, sizeof(*out));
	out->status = PGAW_Q_DRIVER;
}

/* True when the serialized row would fit in the caller's buffer. `used` counts
 * the bytes already written, including the five byte header once it exists.
 */
static bool
pgaw_row_fits(int64 used, int64 capacity)
{
	int64		next = (used == 0)
		? (int64) PGAW_QUERY_HEADER_BYTES + 8
		: used + 8;

	return next <= capacity;
}

/* Write the five byte header and then two big-endian int4 columns. The row
 * count in the header is patched once the total is final.
 */
static void
pgaw_encode_row(char *buffer, int64 *used, int32 first, int32 second)
{
	int64		offset = *used;
	int32		values[2];
	int			index;

	if (offset == 0)
	{
		buffer[0] = (char) 1;	/* result codec version */
		memset(buffer + 1, 0, 4);
		offset = PGAW_QUERY_HEADER_BYTES;
	}
	values[0] = first;
	values[1] = second;
	for (index = 0; index < 2; index++)
	{
		uint32		value = (uint32) values[index];

		buffer[offset + 0] = (char) ((value >> 24) & 0xff);
		buffer[offset + 1] = (char) ((value >> 16) & 0xff);
		buffer[offset + 2] = (char) ((value >> 8) & 0xff);
		buffer[offset + 3] = (char) (value & 0xff);
		offset += 4;
	}
	*used = offset;
}

int32
pgaw_guard_query(const pgaw_query_request *request,
				 char *rows_buffer, int64 rows_capacity,
				 pgaw_query_result *out)
{
	/* Everything read after a longjmp is volatile. A non-volatile local may
	 * still hold a register copy from before the PG_TRY, which is exactly the
	 * class of bug a PG_CATCH must not have.
	 */
	volatile MemoryContext caller;
	volatile ResourceOwner oldowner;
	volatile Oid saved_userid = InvalidOid;
	volatile int saved_sec_context = 0;
	volatile bool identity_switched = false;
	volatile bool boundary_opened = false;
	volatile bool spi_connected = false;
	volatile bool timer_armed = false;
	volatile int guc_nest = 0;
	volatile int64 used = 0;
	volatile int32 observed = 0;
	volatile int32 status = PGAW_Q_DRIVER;
	/* A descriptor or nullability surprise is a closed schema fault, kept apart
	 * from an ordinary recoverable SQL error.
	 */
	volatile int32 fault = PGAW_Q_OK;
	/* The effective deadline is the earlier of this call's own budget and any
	 * outer statement deadline. It is an absolute TimestampTz so an interrupt
	 * is classified by comparing real deadlines, never by guessing from a
	 * truncated elapsed-millisecond value.
	 */
	volatile TimestampTz local_deadline = DT_NOEND;
	volatile TimestampTz outer_deadline = DT_NOEND;
	volatile bool outer_active = false;
	volatile TimestampTz effective_deadline = DT_NOEND;
	volatile int32 deadline_source = PGAW_DEADLINE_NONE;
	volatile bool deadline_exceeded = false;
	instr_time	start_time;
	instr_time	now_time;

	if (out == NULL || rows_buffer == NULL)
		return PGAW_Q_DRIVER;
	pgaw_query_reset(out);
	if (request == NULL || request->sql == NULL
		|| request->nargs < 0 || request->nargs > PGAW_QUERY_MAX_ARGS
		|| request->role_oid == InvalidOid
		|| request->max_rows <= 0 || request->max_rows > PGAW_QUERY_MAX_ROWS
		|| request->max_bytes < PGAW_QUERY_HEADER_BYTES
		|| rows_capacity < request->max_bytes
		|| request->timeout_micros <= 0 || request->timeout_micros > INT64CONST(60000000)
		|| request->expect_columns != 2)
	{
		return PGAW_Q_DRIVER;
	}
	if (pgaw_depth >= PGAW_MAX_DEPTH)
		return PGAW_Q_DRIVER;

	caller = CurrentMemoryContext;
	oldowner = CurrentResourceOwner;
	INSTR_TIME_SET_CURRENT(start_time);

	/* Resolve both deadlines before anything can raise, so the catch block can
	 * classify an interrupt against real absolute times.
	 */
	local_deadline = GetCurrentTimestamp() + request->timeout_micros;
	out->local_deadline = local_deadline;
	outer_active = get_timeout_active(STATEMENT_TIMEOUT);
	if (outer_active)
		outer_deadline = get_timeout_finish_time(STATEMENT_TIMEOUT);

	if (!outer_active || outer_deadline == DT_NOEND)
	{
		/* No usable outer deadline: the local one is the only bound. */
		effective_deadline = local_deadline;
		deadline_source = PGAW_DEADLINE_LOCAL;
	}
	else if (outer_deadline <= local_deadline)
	{
		/* The outer deadline is already the earlier bound and keeps its own
		 * timer; this call must not shorten or extend it.
		 */
		effective_deadline = outer_deadline;
		deadline_source = PGAW_DEADLINE_OUTER;
	}
	else
	{
		/* The local budget is strictly earlier. The outer deadline is saved so
		 * it can be restored afterwards, and the timer is genuinely re-armed at
		 * the earlier local deadline for the duration of this call.
		 */
		effective_deadline = local_deadline;
		deadline_source = PGAW_DEADLINE_EARLIER;
	}
	out->deadline_source = deadline_source;

	PG_TRY();
	{
		Oid			argtypes[PGAW_QUERY_MAX_ARGS];
		Datum		values[PGAW_QUERY_MAX_ARGS];
		char		nulls[PGAW_QUERY_MAX_ARGS];
		Portal		portal = NULL;
		int32		index;
		bool		exhausted = false;
		const bool	read_only = true;

		/* PG18 reorders an active timeout. Never replace an already-fired
		 * outer timer or clear an unprocessed cancellation. */
		CHECK_FOR_INTERRUPTS();
		if (deadline_source == PGAW_DEADLINE_LOCAL || deadline_source == PGAW_DEADLINE_EARLIER)
		{
			if (get_timeout_indicator(STATEMENT_TIMEOUT, false) || QueryCancelPending)
				ereport(ERROR, (errcode(ERRCODE_QUERY_CANCELED), errmsg("pending cancel")));
			enable_timeout_at(STATEMENT_TIMEOUT, effective_deadline);
			timer_armed = true;
		}

		BeginInternalSubTransaction(NULL);
		boundary_opened = true;

		/* Nested GUC scope: fixed search_path and enforced RLS. */
		guc_nest = NewGUCNestLevel();
		set_config_option("search_path", "pg_catalog",
						  PGC_USERSET, PGC_S_SESSION, GUC_ACTION_SAVE,
						  true, ERROR, false);
		set_config_option("row_security", "on",
						  PGC_USERSET, PGC_S_SESSION, GUC_ACTION_SAVE,
						  true, ERROR, false);

		/* Execution identity. The role comes from the verified binding only.
		 * The API takes non-volatile out-params, so read into plain locals and
		 * copy into the volatile storage that must survive a longjmp. Casting
		 * away volatile would be undefined behaviour.
		 */
		{
			Oid			uid = InvalidOid;
			int			sec = 0;

			GetUserIdAndSecContext(&uid, &sec);
			saved_userid = uid;
			saved_sec_context = sec;
		}
		SetUserIdAndSecContext(request->role_oid, saved_sec_context);
		identity_switched = true;
		out->row_security_on = strcmp(GetConfigOption("row_security", false, false), "on") == 0;
		out->search_path_fixed = strcmp(GetConfigOption("search_path", false, false), "pg_catalog") == 0;
		if (GetUserId() != request->role_oid || !out->row_security_on || !out->search_path_fixed)
		{
			fault = PGAW_Q_DRIVER;
			elog(ERROR, "pgagent_wasm query guard: execution context mismatch");
		}

		if (SPI_connect() != SPI_OK_CONNECT)
			elog(ERROR, "pgagent_wasm query guard: SPI_connect failed");
		spi_connected = true;

		for (index = 0; index < request->nargs; index++)
		{
			argtypes[index] = INT4OID;
			values[index] = Int32GetDatum(request->args[index]);
			nulls[index] = ' ';
		}

		/* The deadline is checked before the cursor exists, so a call that is
		 * already past its budget never opens one.
		 */
		if (GetCurrentTimestamp() >= effective_deadline)
		{
			CHECK_FOR_INTERRUPTS();
			deadline_exceeded = true;
			elog(ERROR, "pgagent_wasm query guard: deadline before cursor open");
		}

		/* The cursor is opened read_only: the approved templates are reads and
		 * this flag is what refuses any write the statement might attempt.
		 */
		portal = SPI_cursor_open_with_args(NULL, request->sql,
										   request->nargs, argtypes,
										   values, nulls,
										   read_only, 0);
		if (portal == NULL || !pgaw_query_descriptor_ok(portal->tupDesc))
		{
			fault = PGAW_Q_DRIVER;
			elog(ERROR, "pgagent_wasm query guard: portal descriptor mismatch");
		}

		while (!exhausted)
		{
			int32		batch;
			int32		row;

			SPI_cursor_fetch(portal, true, PGAW_QUERY_BATCH);
			if (SPI_processed == 0)
			{
				/* The final fetch reached the end. The deadline is checked here
				 * too, so an exhausted cursor does not bypass it.
				 */
				if (GetCurrentTimestamp() >= effective_deadline)
				{
					CHECK_FOR_INTERRUPTS();
					deadline_exceeded = true;
					elog(ERROR, "pgagent_wasm query guard: deadline at final fetch");
				}
				exhausted = true;
				break;
			}
			if (SPI_tuptable == NULL || !pgaw_query_descriptor_ok(SPI_tuptable->tupdesc))
			{
				fault = PGAW_Q_DRIVER;
				elog(ERROR, "pgagent_wasm query guard: batch descriptor mismatch");
			}
			batch = (int32) SPI_processed;
			for (row = 0; row < batch; row++)
			{
				bool		first_null = false;
				bool		second_null = false;
				int32		first;
				int32		second;

				first = DatumGetInt32(SPI_getbinval(SPI_tuptable->vals[row],
													SPI_tuptable->tupdesc, 1,
													&first_null));
				second = DatumGetInt32(SPI_getbinval(SPI_tuptable->vals[row],
													 SPI_tuptable->tupdesc, 2,
													 &second_null));
				if (first_null || second_null)
				{
					fault = PGAW_Q_DRIVER;
					elog(ERROR, "pgagent_wasm query guard: unexpected null");
				}

				observed += 1;
				/* One row past the ceiling is a refusal, never a truncation. */
				if (observed > request->max_rows)
				{
					status = PGAW_Q_ROWS;
					elog(ERROR, "pgagent_wasm query guard: row ceiling");
				}
				/* One byte past the ceiling is a refusal, never a truncation. */
				if (!pgaw_row_fits(used, request->max_bytes))
				{
					status = PGAW_Q_BYTES;
					elog(ERROR, "pgagent_wasm query guard: byte ceiling");
				}
				{
					int64		next_used = used;

					pgaw_encode_row(rows_buffer, &next_used, first, second);
					used = next_used;
				}
			}
			SPI_freetuptable(SPI_tuptable);
			SPI_tuptable = NULL;

			/* Cooperative deadline between batches. A PostgreSQL interrupt still
			 * wins and is classified by the catch block against real deadlines.
			 */
			if (GetCurrentTimestamp() >= effective_deadline)
			{
				CHECK_FOR_INTERRUPTS();
				deadline_exceeded = true;
				elog(ERROR, "pgagent_wasm query guard: deadline");
			}
		}

		SPI_cursor_close(portal);
		portal = NULL;

		/* Patch the committed row count into the header now that it is final. */
		if (used == 0)
		{
			/* A zero-row success still publishes the five byte header, so "no
			 * rows" and "no result" stay distinguishable.
			 */
			rows_buffer[0] = (char) 1;
			memset(rows_buffer + 1, 0, 4);
			used = PGAW_QUERY_HEADER_BYTES;
		}
		{
			uint32		count = (uint32) observed;

			rows_buffer[1] = (char) ((count >> 24) & 0xff);
			rows_buffer[2] = (char) ((count >> 16) & 0xff);
			rows_buffer[3] = (char) ((count >> 8) & 0xff);
			rows_buffer[4] = (char) (count & 0xff);
		}

		/* The deadline is checked once more before anything is published, so a
		 * result that completes past its budget is never handed back as ok.
		 */
		if (GetCurrentTimestamp() >= effective_deadline)
		{
			CHECK_FOR_INTERRUPTS();
			deadline_exceeded = true;
			elog(ERROR, "pgagent_wasm query guard: deadline before publication");
		}

		/* Restore SPI, identity and GUC scope before the subtransaction ends. */
		SPI_finish();
		spi_connected = false;

		SetUserIdAndSecContext(saved_userid, saved_sec_context);
		identity_switched = false;
		AtEOXact_GUC(false, guc_nest);
		guc_nest = 0;

		RollbackAndReleaseCurrentSubTransaction();
		boundary_opened = false;
		MemoryContextSwitchTo(caller);
		CurrentResourceOwner = oldowner;
		status = PGAW_Q_OK;
	}
	PG_CATCH();
	{
		ErrorData  *edata;
		char		state[8];
		int32		classified = status;
		bool		interrupted;
		bool		local_timeout;
		Oid			observed_userid = InvalidOid;
		int			observed_sec_context = 0;

		MemoryContextSwitchTo(caller);

		/* 1. Copy what the classification needs out of the error state FIRST,
		 *    while it is still intact. Nothing that can raise may run before
		 *    this, and the copies are plain locals in the caller's context.
		 */
		edata = CopyErrorData();
		local_timeout = pgaw_local_timeout(edata, timer_armed ? local_deadline : 0);
		memset(state, 0, sizeof(state));
		if (edata->sqlerrcode != 0)
			strlcpy(state, unpack_sql_state(edata->sqlerrcode), sizeof(state));
		FlushErrorState();
		FreeErrorData(edata);
		edata = NULL;

		/* 2. Restore SPI, identity and GUC scope. Each is undone only if this
		 *    call actually established it.
		 */
		if (spi_connected)
		{
			SPI_finish();
			spi_connected = false;
		}
		if (identity_switched)
		{
			SetUserIdAndSecContext(saved_userid, saved_sec_context);
			identity_switched = false;
		}
		if (guc_nest > 0)
		{
			AtEOXact_GUC(false, guc_nest);
			guc_nest = 0;
		}

		/* 3. Roll back only a boundary this call opened.
		 */
		if (boundary_opened)
		{
			RollbackAndReleaseCurrentSubTransaction();
			boundary_opened = false;
		}
		MemoryContextSwitchTo(caller);
		CurrentResourceOwner = oldowner;

		/* 4. Restore evidence, read after everything has been undone.
		 */
		GetUserIdAndSecContext(&observed_userid, &observed_sec_context);
		out->restored_userid = observed_userid;
		out->restored_sec_context = observed_sec_context;
		out->identity_restored =
			(observed_userid == saved_userid && observed_sec_context == saved_sec_context) ? 1 : 0;

		memset(out->sqlstate, 0, sizeof(out->sqlstate));
		strlcpy(out->sqlstate, state, sizeof(out->sqlstate));

		interrupted = pgaw_is_interrupt(out->sqlstate);

		if (interrupted)
			status = local_timeout ? PGAW_Q_TIME : PGAW_Q_INTERRUPT;
		else if (deadline_exceeded && deadline_source == PGAW_DEADLINE_OUTER)
		{
			strlcpy(out->sqlstate, "57014", sizeof(out->sqlstate));
			status = PGAW_Q_INTERRUPT;
		}
		else if (deadline_exceeded)
			status = PGAW_Q_TIME;
		else if (fault != PGAW_Q_OK)
			status = PGAW_Q_DRIVER;
		else if (classified != PGAW_Q_ROWS && classified != PGAW_Q_BYTES
				 && classified != PGAW_Q_TIME)
			status = PGAW_Q_PG_ERROR;
		else
			status = classified;
	}
	PG_END_TRY();

	if (timer_armed)
	{
		disable_timeout(STATEMENT_TIMEOUT, false);
		/* A re-armed earlier deadline must not shorten the caller's own budget:
		 * restore the outer absolute deadline exactly as it was.
		 */
		if (deadline_source == PGAW_DEADLINE_EARLIER && outer_active)
			enable_timeout_at(STATEMENT_TIMEOUT, outer_deadline);
	}

	/* Restore evidence is also captured on the success path.
	 */
	if (status == PGAW_Q_OK)
	{
		Oid			observed_userid = InvalidOid;
		int			observed_sec_context = 0;

		GetUserIdAndSecContext(&observed_userid, &observed_sec_context);
		out->restored_userid = observed_userid;
		out->restored_sec_context = observed_sec_context;
		out->identity_restored =
			(observed_userid == saved_userid && observed_sec_context == saved_sec_context) ? 1 : 0;
	}
	if (!out->identity_restored && status != PGAW_Q_INTERRUPT)
		status = PGAW_Q_DRIVER;

	/* Charge monotonic microseconds, without rounding each call to milliseconds. */
	INSTR_TIME_SET_CURRENT(now_time);
	INSTR_TIME_SUBTRACT(now_time, start_time);
	out->elapsed_micros = (int64) INSTR_TIME_GET_MICROSEC(now_time);
	if (out->elapsed_micros < 0)
		out->elapsed_micros = 0;
	/* Consumption is reported even on a refusal: a failed or rolled back query
	 * is charged what it actually observed, never zero.
	 */
	out->row_count = observed;
	out->byte_count = used;
	out->out_len = status == PGAW_Q_OK ? (int32) used : 0;
	out->status = status;
	return status;
}
