# Z3 pure-C spike candidate build. PG_CONFIG must point at the scratch-copied
# PostgreSQL 18.4 pg_config; the harness enforces that invariant.
MODULE_big = z3_c
OBJS = z3_c.o component_bytes.o
PG_CONFIG ?= pg_config
WASMTIME_PREFIX ?= /opt/homebrew/opt/wasmtime
WASMTIME_LINK_MODE ?= dynamic

PG_CPPFLAGS += -I$(WASMTIME_PREFIX)/include
ifeq ($(WASMTIME_LINK_MODE),static)
SHLIB_LINK += $(WASMTIME_PREFIX)/lib/libwasmtime.a -liconv -framework Security -framework CoreFoundation
else
SHLIB_LINK += -L$(WASMTIME_PREFIX)/lib -lwasmtime
endif

PGXS := $(shell $(PG_CONFIG) --pgxs)
include $(PGXS)
