# Dummy scratch-layout probe build.  The smoke script copies this file into a
# throwaway build directory and passes the copied PostgreSQL tree's pg_config.
MODULES = z3_layout_probe
PG_CONFIG ?= pg_config
PGXS := $(shell $(PG_CONFIG) --pgxs)
include $(PGXS)
