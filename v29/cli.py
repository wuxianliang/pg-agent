"""V29 G1 command-line surface.

The ``doctor`` command is a non-connecting environment and freeze-baseline
check. It never opens a database connection and never applies SQL.
"""
from __future__ import annotations

import argparse
import importlib
import os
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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m v29.cli")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("doctor", help="run non-connecting G1 environment and freeze checks")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "doctor":
        return doctor()
    raise AssertionError("unreachable command dispatch")


if __name__ == "__main__":
    raise SystemExit(main())
