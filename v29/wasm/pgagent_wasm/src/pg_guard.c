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
#include "utils/builtins.h"
#include "utils/elog.h"
#include "utils/memutils.h"
#include "utils/resowner.h"

#define PGAW_MAX_PARAMS 8
#define PGAW_MAX_DEPTH 8
#define PGAW_MESSAGE_MAX 512

typedef struct pgaw_guard_result
{
	int32		status;
	char		sqlstate[8];
	int32		text_len;
	char	   *text;
} pgaw_guard_result;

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

/* Move a caught error into the value result. Must run in the caller's context
 * with the subtransaction already rolled back.
 */
static void
pgaw_capture(pgaw_guard_result *out, MemoryContext target, volatile int32 *status)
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
	*status = pgaw_is_interrupt(state) ? 2 : 1;
	FlushErrorState();
	FreeErrorData(edata);
}

/* Run exactly one SPI statement inside its own internal subtransaction and
 * answer with the first column of the first row as text, or "" when the
 * statement produced no row. Parameters are all text.
 */
int32
pgaw_guard_exec(const char *sql, const char **params, int32 nparams, pgaw_guard_result *out)
{
	MemoryContext caller;
	ResourceOwner oldowner;
	volatile int32 status = 3;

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

	BeginInternalSubTransaction(NULL);
	PG_TRY();
	{
		Oid			argtypes[PGAW_MAX_PARAMS];
		Datum		values[PGAW_MAX_PARAMS];
		char		nulls[PGAW_MAX_PARAMS];
		int32		index;
		int			executed;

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
		ReleaseCurrentSubTransaction();
		MemoryContextSwitchTo(caller);
		CurrentResourceOwner = oldowner;
		status = 0;
	}
	PG_CATCH();
	{
		MemoryContextSwitchTo(caller);
		RollbackAndReleaseCurrentSubTransaction();
		MemoryContextSwitchTo(caller);
		CurrentResourceOwner = oldowner;
		pgaw_capture(out, caller, &status);
	}
	PG_END_TRY();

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
