"""V29 G1 command-line surface.

The ``doctor`` command is a non-connecting environment and freeze-baseline
check. It never opens a database connection and never applies SQL.
"""
from __future__ import annotations

import argparse
import importlib
import json
import os
import uuid
from collections.abc import Iterator, Mapping
from contextlib import contextmanager

IMPORT_MODULES = ("v29", "v29.cli", "v29.migrations")

POSTGRES_EXACT_NAMES = frozenset({
    "DATABASE_URL",
    "POSTGRES_DSN",
    "POSTGRES_URL",
    "POSTGRESQL_DSN",
    "POSTGRESQL_URL",
})
POSTGRES_NAME_SUFFIXES = (
    "_POSTGRES_DSN",
    "_POSTGRES_URL",
    "_POSTGRESQL_DSN",
    "_POSTGRESQL_URL",
    "_DATABASE_URL",
)
POSTGRES_URI_PREFIXES = (
    "postgres://",
    "postgresql://",
    "postgresql+psycopg2://",
)

LIBPQ_TARGET_ENV = frozenset({
    "PGHOST",
    "PGHOSTADDR",
    "PGPORT",
    "PGDATABASE",
    "PGUSER",
    "PGSERVICE",
    "PGSERVICEFILE",
})


class SlotsFailure(Exception):
    """A bounded public-safe failure code for the slots CLI."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


PROVIDER_EXACT_NAMES = frozenset({
    "API_KEY",
    "AUTHORIZATION",
    "BEARER_TOKEN",
    "STEPFUN_CODING_PLAN_API",
    "TOKEN",
})
PROVIDER_NAME_SUFFIXES = (
    "_API_KEY",
    "_API_SECRET",
    "_AUTH_TOKEN",
    "_ACCESS_TOKEN",
    "_REFRESH_TOKEN",
    "_ID_TOKEN",
    "_TOKEN",
    "_CLIENT_SECRET",
    "_SECRET",
    "_SECRET_KEY",
    "_PASSWORD",
    "_PRIVATE_KEY",
    "_CREDENTIAL",
    "_CREDENTIALS",
    "_AUTHORIZATION",
)


def _is_postgres_name(name: str) -> bool:
    upper = name.upper()
    return (
        upper.startswith("PG")
        or upper in POSTGRES_EXACT_NAMES
        or upper.endswith(POSTGRES_NAME_SUFFIXES)
    )


def _is_postgres_value(value: str) -> bool:
    normalized = value.strip().lower()
    return normalized.startswith(POSTGRES_URI_PREFIXES)


def _is_provider_credential_name(name: str) -> bool:
    upper = name.upper()
    return upper in PROVIDER_EXACT_NAMES or upper.endswith(PROVIDER_NAME_SUFFIXES)


def _environment_findings(env: Mapping[str, str]) -> tuple[list[str], list[str]]:
    postgres: list[str] = []
    provider: list[str] = []
    for name, value in env.items():
        if _is_postgres_name(name) or _is_postgres_value(value):
            postgres.append(name)
        if _is_provider_credential_name(name):
            provider.append(name)
    return sorted(postgres), sorted(provider)


def _check_imports() -> list[str]:
    failures: list[str] = []
    for module_name in IMPORT_MODULES:
        try:
            importlib.import_module(module_name)
        except Exception as exc:
            failures.append(f"{module_name}:{type(exc).__name__}")
    return failures


@contextmanager
def _without_sensitive_environment() -> Iterator[None]:
    """Keep provider/PostgreSQL variables out of validator child processes."""
    original = os.environ.copy()
    try:
        for name, value in list(os.environ.items()):
            if (
                _is_postgres_name(name)
                or _is_postgres_value(value)
                or _is_provider_credential_name(name)
            ):
                os.environ.pop(name, None)
        yield
    finally:
        os.environ.clear()
        os.environ.update(original)


def _check_freeze_baseline() -> tuple[bool, str, dict[str, int]]:
    from v29 import migrations

    stats: dict[str, int] = {}
    try:
        with _without_sensitive_environment():
            migrations._run_freeze_validation(stats)
    except migrations.StaticCheckFailure as exc:
        return False, str(exc), stats
    except Exception as exc:
        return False, type(exc).__name__, stats
    return True, "pass", stats


def _format_names(names: list[str]) -> str:
    return ",".join(names) if names else "none"


def doctor() -> int:
    """Run the non-connecting G1 doctor and return its process exit code."""
    import_failures = _check_imports()
    postgres_names, provider_names = _environment_findings(os.environ)

    if import_failures:
        freeze_ok = False
        freeze_detail = "not_run_imports_failed"
        freeze_stats: dict[str, int] = {}
    else:
        freeze_ok, freeze_detail, freeze_stats = _check_freeze_baseline()

    ok = not import_failures and freeze_ok and not postgres_names and not provider_names

    print("doctor=pass" if ok else "doctor=fail")
    if import_failures:
        print("imports=fail failures=" + ",".join(import_failures))
    else:
        print("imports=pass modules=" + ",".join(IMPORT_MODULES))

    if freeze_ok:
        print(
            "freeze=pass artifacts={artifacts} companions={companions} validator_runs={validator_runs}".format(
                artifacts=freeze_stats.get("freeze_artifacts", 0),
                companions=freeze_stats.get("companion_digests", 0),
                validator_runs=freeze_stats.get("validator_runs", 0),
            )
        )
    else:
        print("freeze=fail detail=" + freeze_detail)

    if postgres_names or provider_names:
        print(
            "environment=fail postgres_variables={postgres} provider_credentials={provider}".format(
                postgres=_format_names(postgres_names),
                provider=_format_names(provider_names),
            )
        )
    else:
        print("environment=pass postgres_variables=none provider_credentials=none")

    return 0 if ok else 1


def _slots_static(profile: str) -> dict:
    from v29 import migrations
    from v29.cordis import slots

    required = list(migrations.REGISTRY_PROFILE_REQUIRED_VERSIONS[profile])
    return {
        "schema_version": "v29_g3s_slots_static_v0",
        "profile": profile,
        "live": False,
        "phases": list(slots.PHASES),
        "live_capabilities": dict(slots.LIVE_SLOT_CAPABILITIES),
        "reserved_phases": list(slots.RESERVED_PHASES),
        "slot_key": "slot:<phase>:<stack>",
        "stack_pattern": "^[a-z][a-z0-9_-]{0,63}$",
        "reserved_prefix": slots.SLOT_PREFIX,
        "required_versions": required,
        "reserved_hole_versions": [version for version in (6,) if version not in required],
        "migration_boundary": "zero_ddl; no new migration; 0007_cordis_kernel byte-frozen",
    }


def _specified_pg_dsn() -> str | None:
    for name in ("DATABASE_URL", "POSTGRES_DSN", "POSTGRES_URL", "POSTGRESQL_DSN", "POSTGRESQL_URL"):
        value = os.environ.get(name)
        if value:
            return value
    return None


def _verify_slots_profile(connection, profile: str, migrations) -> None:
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT version FROM v29_migrations.schema_migrations ORDER BY version")
            versions = tuple(int(row[0]) for row in cursor.fetchall())
    except Exception as exc:
        raise SlotsFailure("profile_mismatch") from exc
    expected = tuple(migrations.REGISTRY_PROFILE_REQUIRED_VERSIONS[profile])
    if versions != expected:
        raise SlotsFailure("profile_mismatch")


def _slots_live(profile: str) -> dict:
    from v29 import migrations
    from v29.cordis import slots

    def read_connection(connection) -> dict:
        connection.set_session(readonly=True)
        _verify_slots_profile(connection, profile, migrations)
        projection = slots.project_slots(connection)
        projection["profile"] = profile
        projection["live"] = True
        return projection

    dsn = _specified_pg_dsn()
    uses_libpq_env = any(name in LIBPQ_TARGET_ENV for name in os.environ)
    if dsn is not None or uses_libpq_env:
        connector = getattr(migrations, "psycopg2")
        connection = connector.connect(dsn) if dsn is not None else connector.connect()
        try:
            return read_connection(connection)
        finally:
            connection.close()

    with migrations.ScratchCluster.create(f"g3s-slots-{uuid.uuid4().hex[:8]}", "cli") as cluster:
        connection = cluster.connect()
        try:
            registry = migrations._load_step_registry(profile=profile)
            applied = migrations._apply_registered_steps(connection, registry)
            connection.rollback()
            expected = tuple(migrations.REGISTRY_PROFILE_REQUIRED_VERSIONS[profile])
            if tuple(applied) != expected:
                raise SlotsFailure("profile_mismatch")
            return read_connection(connection)
        finally:
            connection.close()


def slots_command(profile: str, live: bool) -> int:
    try:
        from v29 import migrations
        from v29.cordis import slots
    except Exception as exc:
        print(f"slots=fail reason={type(exc).__name__}")
        return 1
    try:
        document = _slots_live(profile) if live else _slots_static(profile)
    except migrations.PostgreSQLUnavailable:
        print("slots=not_run reason=postgresql_unavailable")
        return 2
    except SlotsFailure as exc:
        print(f"slots=fail reason={exc.code}")
        return 1
    except slots.SlotValidationError as exc:
        print(f"slots=fail reason={exc.code}")
        return 1
    except Exception as exc:
        print(f"slots=fail reason={type(exc).__name__}")
        return 1
    print(json.dumps(document, ensure_ascii=False, sort_keys=True, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m v29.cli")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("doctor", help="run non-connecting G1 environment and freeze checks")
    slots_parser = subparsers.add_parser(
        "slots",
        help="print the G3s slot vocabulary or a read-only live projection",
    )
    slots_parser.add_argument("--profile", choices=("g1", "g2", "g3"), default="g3")
    slots_parser.add_argument(
        "--live",
        action="store_true",
        help="read contributions/pins from the scratch/specified PostgreSQL (read-only)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "doctor":
        return doctor()
    if args.command == "slots":
        return slots_command(args.profile, args.live)
    raise AssertionError("unreachable command dispatch")


if __name__ == "__main__":
    raise SystemExit(main())
