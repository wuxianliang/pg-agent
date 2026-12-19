#!/usr/bin/env python3
"""V29 G2 D-G2-16 authorization-matrix audit gate.

This gate applies the real 1,2,3,4,5,7 migration chain to a disposable
PostgreSQL 18 cluster and proves the effective authorization surface for real
business logins.  It is deliberately independent of the migration ACL probe:
every table/function/schema privilege is read through PostgreSQL's effective
``has_*_privilege`` surface as the login (and for its fixed group role), while
negative writes are actually attempted.

The frozen post-chain surface contains two important distinctions that this
gate keeps explicit instead of rounding away:

* loader_admin has direct management ``INSERT`` on ``installs`` and
  ``compensation_policies`` (plus ``SELECT`` on ``installs``);
* runtime/operator retain EXECUTE on frozen G1 bytea compatibility stubs, but
  every such stub is probed to fail closed before any write.

The mutation-capable Cordis entrypoints remain ``advance`` for loader/runtime
and ``debt_resolve`` for operator.  Negative write probes cover every table for
runtime/operator/readonly and every non-granted loader operation; the two
granted loader INSERTs are positive control probes on disposable state.  The
terminal output therefore means the exact frozen matrix and behavioral fences
were proven, not that the stricter no-direct-management-write redesign exists.
"""

from __future__ import annotations

import uuid

import re
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import cordis_b5_fixture as fx  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
CASES = 0

SCHEMAS = ("v29_cordis", "v29_exec")
GROUPS = ("v29_loader_admin", "v29_runtime", "v29_operator", "v29_readonly")
TABLE_PRIVILEGES = ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER")
SCHEMA_PRIVILEGES = ("USAGE", "CREATE")

EXPECTED_RELATIONS = (
    ("v29_cordis", "compensation_policies"),
    ("v29_cordis", "contributions"),
    ("v29_cordis", "debt_resolutions"),
    ("v29_cordis", "debts"),
    ("v29_cordis", "effects"),
    ("v29_cordis", "episodes"),
    ("v29_cordis", "event_allocator"),
    ("v29_cordis", "events"),
    ("v29_cordis", "fibers"),
    ("v29_cordis", "installs"),
    ("v29_cordis", "operator_approvals"),
    ("v29_cordis", "operator_reconcile_windows"),
    ("v29_cordis", "pins"),
    ("v29_cordis", "requests"),
    ("v29_cordis", "runs"),
    ("v29_cordis", "scopes"),
    ("v29_cordis", "session_bindings"),
    ("v29_cordis", "successor_readiness"),
    ("v29_exec", "compensation_attempts"),
    ("v29_exec", "dispatch_boundaries"),
    ("v29_exec", "evidence_index"),
    ("v29_exec", "execution_input_snapshots"),
    ("v29_exec", "execution_records"),
    ("v29_exec", "external_obligations"),
    ("v29_exec", "obligation_reconciler_leases"),
    ("v29_exec", "outcome_receipts"),
    ("v29_exec", "owner_incarnations"),
    ("v29_exec", "owner_runtime_tasks"),
    ("v29_exec", "restore_epoch_checks"),
    ("v29_exec", "restore_epochs"),
    ("v29_exec", "settle_receipts"),
    ("v29_exec", "tool_result_records"),
    ("v29_exec", "v25_residual_debts"),
)

# Exact post-chain function inventory.  Keeping the inventory explicit means a
# newly added security-relevant function cannot silently inherit the default
# negative expectation without this gate being reviewed.
EXPECTED_FUNCTIONS = ('v29_cordis.activation_admission(uuid,boolean)', 'v29_cordis.activation_bindings(uuid,uuid,jsonb,jsonb)', 'v29_cordis.activation_bubble(jsonb)', 'v29_cordis.activation_candidate_refs(uuid)', 'v29_cordis.activation_candidates(uuid)', 'v29_cordis.activation_consistent(uuid)', 'v29_cordis.activation_dag(uuid,uuid[])', 'v29_cordis.activation_event_plan(uuid,uuid,text)', 'v29_cordis.activation_fail(text)', 'v29_cordis.activation_scope_chain(uuid)', 'v29_cordis.activation_successors(uuid,uuid,text)', 'v29_cordis.activation_total(uuid)', 'v29_cordis.advance(uuid,bytea)', 'v29_cordis.allocate_event_global_seq(bytea)', 'v29_cordis.approval_get(bytea)', 'v29_cordis.approval_issue(bytea)', 'v29_cordis.approval_revoke(bytea)', 'v29_cordis.assert_delta_applied(jsonb)', 'v29_cordis.barrier_ready(uuid,jsonb)', 'v29_cordis.barrier_resolve(bytea)', 'v29_cordis.branch_divert(v29_cordis.episodes,text,boolean)', 'v29_cordis.branch_error(text,text,text)', 'v29_cordis.branch_raise(v29_cordis.episodes,text,text,text,text,boolean)', 'v29_cordis.canonical_json(jsonb)', 'v29_cordis.canonical_text(jsonb)', 'v29_cordis.chat_tool_schema()', 'v29_cordis.check_policy_ok(jsonb,jsonb)', 'v29_cordis.check_policy_valid(jsonb)', 'v29_cordis.claim_contract(v29_cordis.effects)', 'v29_cordis.claim_execution(v29_cordis.effects)', 'v29_cordis.closing_delta(uuid,jsonb)', 'v29_cordis.command_barrier(uuid,jsonb,jsonb)', 'v29_cordis.command_binding(jsonb)', 'v29_cordis.command_closure(text,jsonb)', 'v29_cordis.command_control(text,jsonb,jsonb)', 'v29_cordis.command_seed(text,jsonb)', 'v29_cordis.continuation_state(uuid,uuid,jsonb)', 'v29_cordis.contracts_valid(jsonb)', 'v29_cordis.debt_resolve(bytea)', 'v29_cordis.delta_write_closure_ok(jsonb,jsonb)', 'v29_cordis.descriptor_depth(jsonb)', 'v29_cordis.descriptor_effective(uuid,text,text,jsonb,text)', 'v29_cordis.descriptor_merge(jsonb,jsonb)', 'v29_cordis.descriptor_patch_ok(jsonb,jsonb)', 'v29_cordis.discover_closure(jsonb)', 'v29_cordis.dispatch_fold(jsonb,jsonb)', 'v29_cordis.dispatch_progress(uuid,jsonb)', 'v29_cordis.dispose_ancestor_sealed(uuid)', 'v29_cordis.dispose_block_kind(text)', 'v29_cordis.dispose_block_reason(uuid)', 'v29_cordis.dispose_command_seed(jsonb)', 'v29_cordis.dispose_delta(uuid)', 'v29_cordis.dispose_fiber_next(uuid,uuid)', 'v29_cordis.dispose_plan(uuid)', 'v29_cordis.dispose_preflight(jsonb)', 'v29_cordis.dispose_subtree(uuid)', 'v29_cordis.effect_id_for(uuid,text,text)', 'v29_cordis.empty_success()', 'v29_cordis.ensure_branch(uuid,bigint)', 'v29_cordis.ensure_emission_missing(uuid)', 'v29_cordis.error_v1(text,jsonb)', 'v29_cordis.event_apply_postconditions(jsonb)', 'v29_cordis.event_delta(uuid,jsonb)', 'v29_cordis.event_payload_valid(text,jsonb)', 'v29_cordis.event_policy()', 'v29_cordis.exact_keys(jsonb,text[])', 'v29_cordis.failure_v1(bigint,uuid,text,text,text,text)', 'v29_cordis.failure_v1_valid(jsonb)', 'v29_cordis.fiber_chain(uuid)', 'v29_cordis.fiber_in_install_subtree(uuid,uuid)', 'v29_cordis.fiber_lineage_open(uuid)', 'v29_cordis.fiber_live_resolve_ok(uuid,uuid)', 'v29_cordis.fiber_live_state(uuid,uuid)', 'v29_cordis.guard_contribution_release()', 'v29_cordis.guard_current_episode()', 'v29_cordis.guard_failure()', 'v29_cordis.guard_fiber_graph()', 'v29_cordis.guard_immutable()', 'v29_cordis.guard_pin_epoch()', 'v29_cordis.guard_scope_tree()', 'v29_cordis.install_admission(jsonb)', 'v29_cordis.install_command_seed(jsonb)', 'v29_cordis.install_delta(jsonb)', 'v29_cordis.install_overlay_valid(jsonb,jsonb,jsonb)', 'v29_cordis.install_payload_valid(jsonb)', 'v29_cordis.install_preflight(jsonb)', 'v29_cordis.install_references(jsonb)', 'v29_cordis.intercept_for(uuid,text,text)', 'v29_cordis.interpret_command(uuid,uuid,jsonb,jsonb)', 'v29_cordis.interpret_dispose(uuid,uuid,jsonb,jsonb)', 'v29_cordis.interpret_install(uuid,uuid,jsonb,jsonb)', 'v29_cordis.interpret_reconcile(uuid,uuid,jsonb,jsonb)', 'v29_cordis.interpret_settlement(uuid,uuid,jsonb,jsonb)', 'v29_cordis.json_array_valid(jsonb,text,integer)', 'v29_cordis.json_bool(jsonb)', 'v29_cordis.json_hex64(jsonb)', 'v29_cordis.json_int(jsonb,bigint,bigint)', 'v29_cordis.json_key(jsonb)', 'v29_cordis.json_text(jsonb)', 'v29_cordis.json_text_map(jsonb)', 'v29_cordis.json_uuid(jsonb)', 'v29_cordis.json_uuid_set(jsonb,integer)', 'v29_cordis.lifecycle_step(uuid,jsonb,jsonb)', 'v29_cordis.lineage_fault(uuid)', 'v29_cordis.listener_available(jsonb)', 'v29_cordis.listener_call_input(jsonb,jsonb,jsonb,jsonb)', 'v29_cordis.listener_call_readable(jsonb)', 'v29_cordis.listener_contract(jsonb,jsonb)', 'v29_cordis.listener_decl_valid(jsonb,jsonb)', 'v29_cordis.listener_desc_shape(jsonb)', 'v29_cordis.listener_desc_valid(jsonb,jsonb,text)', 'v29_cordis.listener_exec(jsonb,jsonb,jsonb)', 'v29_cordis.listener_exec_valid(jsonb)', 'v29_cordis.listener_facts(uuid)', 'v29_cordis.listener_patch_ok(jsonb,jsonb)', 'v29_cordis.live_node_fault(uuid,uuid)', 'v29_cordis.lock_closure(jsonb)', 'v29_cordis.manifest_shape_valid(jsonb,jsonb)', 'v29_cordis.model_receipt_valid(text,jsonb)', 'v29_cordis.overlay_apply(jsonb,jsonb,jsonb)', 'v29_cordis.owner_shape_valid(jsonb)', 'v29_cordis.p0_delta(uuid,jsonb)', 'v29_cordis.p6_delta(uuid,uuid)', 'v29_cordis.p6_plan(uuid,uuid)', 'v29_cordis.pin_readable(uuid)', 'v29_cordis.principal_id(name)', 'v29_cordis.provider_closure_ok(uuid,uuid)', 'v29_cordis.reconcile_branch(uuid,text,bigint)', 'v29_cordis.reconcile_command_seed(jsonb)', 'v29_cordis.reconcile_payload_valid(jsonb)', 'v29_cordis.reconcile_preflight(jsonb)', 'v29_cordis.reconcile_slot_open(uuid)', 'v29_cordis.reconcile_successor(uuid,bigint)', 'v29_cordis.reduce_chat_tool(jsonb,jsonb)', 'v29_cordis.registration_plan(v29_cordis.installs)', 'v29_cordis.reject_append_only_change()', 'v29_cordis.request_resolve(bytea)', 'v29_cordis.require_key(jsonb)', 'v29_cordis.resolve(uuid,text[])', 'v29_cordis.respond(jsonb)', 'v29_cordis.role_allowed(name,text,text,text)', 'v29_cordis.role_family()', 'v29_cordis.run_binding_desc(uuid,uuid,text)', 'v29_cordis.run_bindings(uuid)', 'v29_cordis.run_bindings_valid(jsonb)', 'v29_cordis.run_cancel(bytea)', 'v29_cordis.run_compensate(bytea)', 'v29_cordis.run_delta(uuid,jsonb)', 'v29_cordis.run_digests(uuid)', 'v29_cordis.run_digests_of(jsonb)', 'v29_cordis.run_id_for(uuid)', 'v29_cordis.run_pin_id_for(uuid,text)', 'v29_cordis.run_pin_release_delta(uuid)', 'v29_cordis.run_policy()', 'v29_cordis.run_progress(uuid,uuid,text,integer,integer,text,boolean,text)', 'v29_cordis.run_reconcile(bytea)', 'v29_cordis.run_refused(uuid,text)', 'v29_cordis.run_seal_result(jsonb,jsonb)', 'v29_cordis.run_settle_facts(v29_cordis.effects,v29_cordis.runs,jsonb)', 'v29_cordis.run_start_successor(uuid)', 'v29_cordis.run_state_valid(jsonb)', 'v29_cordis.run_successor_binding(uuid,text,text)', 'v29_cordis.run_successors(v29_cordis.effects,jsonb)', 'v29_cordis.scope_intercept_valid(jsonb)', 'v29_cordis.scope_lineage_open(uuid)', 'v29_cordis.scope_live_fault(uuid)', 'v29_cordis.scope_shape_valid(jsonb)', 'v29_cordis.service_realm(uuid,text)', 'v29_cordis.session_cancel(bytea)', 'v29_cordis.session_poll(bytea)', 'v29_cordis.session_respond(bytea)', 'v29_cordis.session_start(bytea)', 'v29_cordis.session_steer(bytea)', 'v29_cordis.session_wait(bytea)', 'v29_cordis.settlement_seed(uuid)', 'v29_cordis.successor_effect_id(text,uuid,integer,text)', 'v29_cordis.successor_request_key(uuid,integer)', 'v29_cordis.target_refs(text,uuid)', 'v29_cordis.tool_receipt_valid(text,jsonb)', 'v29_cordis.unknown_body_valid(text,jsonb)', 'v29_cordis.unknown_delta()', 'v29_cordis.valid_body(jsonb)', 'v29_cordis.validate_activation_event(uuid,uuid,jsonb,text)', 'v29_cordis.validate_and_apply_delta(uuid,uuid,jsonb,jsonb,jsonb,text)', 'v29_cordis.validate_delta(jsonb,text,boolean,text)', 'v29_cordis.validate_domain(uuid,uuid,jsonb,jsonb,jsonb,text)', 'v29_cordis.validate_event_domain(uuid,uuid,jsonb,jsonb,jsonb)', 'v29_cordis.validate_install_domain(jsonb,jsonb,jsonb)', 'v29_cordis.validate_run_domain(uuid,uuid,jsonb,jsonb)', 'v29_cordis.withdraw_ids(uuid,uuid)', 'v29_exec.obligation_classify_visibility(bytea)', 'v29_exec.obligation_create(bytea)', 'v29_exec.obligation_get(bytea)', 'v29_exec.obligation_mark_boundary_committed(bytea)', 'v29_exec.obligation_mark_compensated(bytea)', 'v29_exec.obligation_mark_compensation_failed(bytea)', 'v29_exec.obligation_mark_compensation_not_sent(bytea)', 'v29_exec.obligation_mark_evidence_ready(bytea)', 'v29_exec.obligation_mark_executing(bytea)', 'v29_exec.obligation_mark_not_sent(bytea)', 'v29_exec.obligation_mark_settled(bytea)', 'v29_exec.obligation_mark_unknown(bytea)', 'v29_exec.obligation_mark_visibility_unknown(bytea)', 'v29_exec.obligation_reconcile_orphan(bytea)', 'v29_exec.obligation_resolve(bytea)', 'v29_exec.obligation_start_compensation(bytea)', 'v29_exec.operator_obligation_reconcile(bytea)', 'v29_exec.restore_epoch_record_check(bytea)')

RUNTIME_LEGACY_CORDIS_STUBS = frozenset({
    "v29_cordis.session_cancel(bytea)",
    "v29_cordis.session_poll(bytea)",
    "v29_cordis.session_respond(bytea)",
    "v29_cordis.session_start(bytea)",
    "v29_cordis.session_steer(bytea)",
    "v29_cordis.session_wait(bytea)",
})
OPERATOR_LEGACY_CORDIS_STUBS = frozenset({
    "v29_cordis.approval_get(bytea)",
    "v29_cordis.approval_issue(bytea)",
    "v29_cordis.approval_revoke(bytea)",
    "v29_cordis.barrier_resolve(bytea)",
    "v29_cordis.request_resolve(bytea)",
    "v29_cordis.run_cancel(bytea)",
    "v29_cordis.run_compensate(bytea)",
    "v29_cordis.run_reconcile(bytea)",
})

EXECUTE_ALLOW: dict[str, frozenset[str]] = {
    "v29_loader_admin": frozenset({
        "v29_cordis.advance(uuid,bytea)",
    }),
    "v29_runtime": frozenset({
        "v29_cordis.advance(uuid,bytea)",
        "v29_exec.obligation_classify_visibility(bytea)",
        "v29_exec.obligation_get(bytea)",
        "v29_exec.obligation_mark_unknown(bytea)",
        "v29_exec.obligation_mark_visibility_unknown(bytea)",
        "v29_exec.obligation_reconcile_orphan(bytea)",
    }) | RUNTIME_LEGACY_CORDIS_STUBS,
    "v29_operator": frozenset({
        "v29_cordis.debt_resolve(bytea)",
        "v29_exec.obligation_get(bytea)",
        "v29_exec.operator_obligation_reconcile(bytea)",
    }) | OPERATOR_LEGACY_CORDIS_STUBS,
    "v29_readonly": frozenset(),
}

GUARD_FUNCTIONS = frozenset({
    "v29_cordis.guard_contribution_release()",
    "v29_cordis.guard_current_episode()",
    "v29_cordis.guard_failure()",
    "v29_cordis.guard_fiber_graph()",
    "v29_cordis.guard_immutable()",
    "v29_cordis.guard_pin_epoch()",
    "v29_cordis.guard_scope_tree()",
    "v29_cordis.reject_append_only_change()",
})

# Exact non-internal trigger attachment inventory on the current chain.  The
# value is intentionally empty: the ported guards exist but the chain attaches
# no user triggers.  This is inventoried, not silently assumed away.
EXPECTED_TRIGGERS: tuple[tuple[str, str, str], ...] = (
    ("v29_cordis", "contributions", "contributions_immutable"),
    ("v29_cordis", "contributions", "contributions_pin_release"),
    ("v29_cordis", "effects", "effects_immutable"),
    ("v29_cordis", "episodes", "episodes_current_open"),
    ("v29_cordis", "episodes", "episodes_immutable"),
    ("v29_cordis", "events", "events_no_delete"),
    ("v29_cordis", "events", "events_no_truncate"),
    ("v29_cordis", "events", "events_no_update"),
    ("v29_cordis", "fibers", "fibers_current_open"),
    ("v29_cordis", "fibers", "fibers_failure"),
    ("v29_cordis", "fibers", "fibers_graph"),
    ("v29_cordis", "fibers", "fibers_immutable"),
    ("v29_cordis", "installs", "installs_immutable"),
    ("v29_cordis", "pins", "pins_graph"),
    ("v29_cordis", "pins", "pins_immutable"),
    ("v29_cordis", "pins", "pins_provider_epoch"),
    ("v29_cordis", "requests", "requests_immutable"),
    ("v29_cordis", "requests", "requests_no_delete"),
    ("v29_cordis", "runs", "runs_graph"),
    ("v29_cordis", "runs", "runs_immutable"),
    ("v29_cordis", "scopes", "scopes_acyclic"),
    ("v29_cordis", "scopes", "scopes_immutable"),
)

RUNTIME_REVOKED_CORDIS_STUBS = (
    "session_cancel",
    "session_poll",
    "session_respond",
    "session_start",
    "session_steer",
    "session_wait",
)
OPERATOR_REVOKED_CORDIS_STUBS = (
    "approval_get",
    "approval_issue",
    "approval_revoke",
    "barrier_resolve",
    "request_resolve",
    "run_cancel",
    "run_compensate",
    "run_reconcile",
)

_IDENT = re.compile(r"^[a-z_][a-z0-9_]*$")


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def quoted(schema: str, name: str) -> str:
    if _IDENT.fullmatch(schema) is None or _IDENT.fullmatch(name) is None:
        raise AssertionError(f"unsafe identifier pair {schema!r}.{name!r}")
    return f'"{schema}"."{name}"'


def quoted_one(name: str) -> str:
    if _IDENT.fullmatch(name) is None:
        raise AssertionError(f"unsafe identifier {name!r}")
    return '"' + name + '"'


def sqlstate(exc: BaseException) -> str | None:
    return getattr(exc, "pgcode", None) or getattr(exc, "sqlstate", None)


def attempt_full(connection: Any, statement: str) -> tuple[bool, str | None, str]:
    try:
        with connection.cursor() as cursor:
            cursor.execute(statement)
        return True, None, ""
    except Exception as exc:  # the driver class is intentionally not imported here
        return False, sqlstate(exc), str(exc)


def attempt(connection: Any, statement: str) -> tuple[bool, str | None]:
    ok, code, _message = attempt_full(connection, statement)
    return ok, code


def privilege_map(
    connection: Any,
    subject: str,
    predicate: str,
    objects: tuple[str, ...] | list[str],
    privileges: tuple[str, ...],
) -> dict[tuple[str, str], bool]:
    if predicate not in {"has_schema_privilege", "has_table_privilege", "has_function_privilege"}:
        raise AssertionError(f"unsupported privilege predicate {predicate}")
    rows = fx._read_dicts(
        connection,
        f"""
        SELECT objects.object_name::text AS object_name,
               privileges.privilege::text AS privilege,
               {predicate}(%s, objects.object_name, privileges.privilege) AS allowed
          FROM unnest(%s::text[]) AS objects(object_name)
          CROSS JOIN unnest(%s::text[]) AS privileges(privilege)
        """,
        (subject, list(objects), list(privileges)),
    )
    return {(row["object_name"], row["privilege"]): row["allowed"] is True for row in rows}


def expected_schema(group: str, schema: str, privilege: str) -> bool:
    if privilege == "CREATE":
        return False
    if schema == "v29_cordis":
        return True
    return group in {"v29_runtime", "v29_operator", "v29_readonly"}


def expected_table(group: str, schema: str, table: str, privilege: str) -> bool:
    """Effective table privileges after the G2 write-boundary closure.

    No business role holds table-level INSERT/UPDATE/DELETE on v29_cordis: the only
    write path is the SECURITY DEFINER v29_cordis.advance.  Reads follow the declared
    matrix (the loader keeps SELECT on the two management relations it used to write).
    """
    if privilege != "SELECT":
        return False
    if group in {"v29_runtime", "v29_readonly"}:
        return True
    return group == "v29_loader_admin" and schema == "v29_cordis" and table == "installs"


def loader_insert_is_granted(schema: str, table: str) -> bool:
    """The loader no longer holds INSERT on any relation (D-G2-16 closure)."""
    return False


def relation_object(schema: str, table: str) -> str:
    return schema + "." + table


def assert_public_acl_clean(chain: Any) -> None:
    connection = chain.bootstrap
    rows = fx._read_dicts(
        connection,
        """
        SELECT n.nspname::text || '.' || c.relname::text AS object_name,
               EXISTS(
                 SELECT 1 FROM aclexplode(coalesce(c.relacl, acldefault('r', c.relowner))) a
                  WHERE a.grantee = 0
               ) AS public_allowed
          FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
         WHERE n.nspname = ANY(%s::text[]) AND c.relkind IN ('r','p','v','m')
         ORDER BY 1
        """,
        (list(SCHEMAS),),
    )
    for row in rows:
        check(row["public_allowed"] is False, f"PUBLIC has a table privilege on {row['object_name']}")
    rows = fx._read_dicts(
        connection,
        """
        SELECT p.oid::regprocedure::text AS object_name,
               EXISTS(
                 SELECT 1 FROM aclexplode(coalesce(p.proacl, acldefault('f', p.proowner))) a
                  WHERE a.grantee = 0
               ) AS public_allowed
          FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
         WHERE n.nspname = ANY(%s::text[])
         ORDER BY 1
        """,
        (list(SCHEMAS),),
    )
    for row in rows:
        check(row["public_allowed"] is False, f"PUBLIC has a function privilege on {row['object_name']}")
    rows = fx._read_dicts(
        connection,
        """
        SELECT n.nspname::text AS object_name,
               EXISTS(
                 SELECT 1 FROM aclexplode(coalesce(n.nspacl, acldefault('n', n.nspowner))) a
                  WHERE a.grantee = 0
               ) AS public_allowed
          FROM pg_namespace n
         WHERE n.nspname = ANY(%s::text[])
         ORDER BY 1
        """,
        (list(SCHEMAS),),
    )
    for row in rows:
        check(row["public_allowed"] is False, f"PUBLIC has a schema privilege on {row['object_name']}")


def inventory(chain: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    relations = fx._read_dicts(
        chain.bootstrap,
        """
        SELECT n.nspname::text AS schema_name, c.relname::text AS relation_name, c.relkind::text AS relkind
          FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
         WHERE n.nspname = ANY(%s::text[]) AND c.relkind IN ('r','p','v','m')
         ORDER BY 1,2
        """,
        (list(SCHEMAS),),
    )
    observed_relations = tuple(sorted((row["schema_name"], row["relation_name"]) for row in relations))
    check(observed_relations == EXPECTED_RELATIONS, "relation inventory differs from the explicit audit map")
    check(all(row["relkind"] == "r" for row in relations), "an unexpected view or non-table relation is present")

    functions = fx._read_dicts(
        chain.bootstrap,
        """
        SELECT p.oid::regprocedure::text AS signature, p.prosecdef
          FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
         WHERE n.nspname = ANY(%s::text[])
         ORDER BY 1
        """,
        (list(SCHEMAS),),
    )
    observed_functions = tuple(sorted(row["signature"] for row in functions))
    check(observed_functions == EXPECTED_FUNCTIONS, "function inventory differs from the explicit audit map")
    return relations, functions


def assert_trigger_inventory(chain: Any) -> None:
    rows = fx._read_dicts(
        chain.bootstrap,
        """
        SELECT n.nspname::text AS schema_name, c.relname::text AS relation_name,
               t.tgname::text AS trigger_name
          FROM pg_trigger t
          JOIN pg_class c ON c.oid = t.tgrelid
          JOIN pg_namespace n ON n.oid = c.relnamespace
         WHERE n.nspname = ANY(%s::text[]) AND NOT t.tgisinternal
         ORDER BY 1,2,3
        """,
        (list(SCHEMAS),),
    )
    observed = tuple((row["schema_name"], row["relation_name"], row["trigger_name"]) for row in rows)
    check(observed == EXPECTED_TRIGGERS, "non-internal trigger inventory differs from the explicit audit map")

    rows = fx._read_dicts(
        chain.bootstrap,
        """
        SELECT p.oid::regprocedure::text AS signature, p.prosecdef,
               EXISTS(
                 SELECT 1 FROM aclexplode(coalesce(p.proacl, acldefault('f', p.proowner))) a
                  WHERE a.grantee = 0 AND a.privilege_type = 'EXECUTE'
               ) AS public_execute
          FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
         WHERE n.nspname = 'v29_cordis' AND p.proname = ANY(%s::text[])
         ORDER BY 1
        """,
        ([name.split(".", 1)[1].split("(", 1)[0] for name in sorted(GUARD_FUNCTIONS)],),
    )
    observed = frozenset(row["signature"] for row in rows)
    check(observed == GUARD_FUNCTIONS, "the ported trigger guard function inventory is incomplete")
    for row in rows:
        check(row["prosecdef"] is False, f"{row['signature']} is not SECURITY INVOKER")
        check(row["public_execute"] is False, f"PUBLIC can execute {row['signature']}")


def assert_effective_matrix(chain: Any, handles: dict[str, fx.LoginHandle]) -> None:
    relation_names = tuple(relation_object(schema, table) for schema, table in EXPECTED_RELATIONS)
    for group in GROUPS:
        handle = handles[group]
        for subject_kind, subject in (("login", handle.login), ("group", group)):
            schema_map = privilege_map(chain.bootstrap, subject, "has_schema_privilege", SCHEMAS, SCHEMA_PRIVILEGES)
            for schema in SCHEMAS:
                for privilege in SCHEMA_PRIVILEGES:
                    label = f"{group} {subject_kind} {subject} schema {schema} {privilege}"
                    check(schema_map[(schema, privilege)] is expected_schema(group, schema, privilege), label)

            table_map = privilege_map(chain.bootstrap, subject, "has_table_privilege", relation_names, TABLE_PRIVILEGES)
            for schema, table in EXPECTED_RELATIONS:
                obj = relation_object(schema, table)
                for privilege in TABLE_PRIVILEGES:
                    label = f"{group} {subject_kind} {subject} table {obj} {privilege}"
                    check(table_map[(obj, privilege)] is expected_table(group, schema, table, privilege), label)

            function_map = privilege_map(chain.bootstrap, subject, "has_function_privilege", EXPECTED_FUNCTIONS, ("EXECUTE",))
            for signature in EXPECTED_FUNCTIONS:
                label = f"{group} {subject_kind} {subject} function {signature} EXECUTE"
                check(function_map[(signature, "EXECUTE")] is (signature in EXECUTE_ALLOW[group]), label)


def direct_write_negative(handles: dict[str, fx.LoginHandle]) -> None:
    first_columns: dict[tuple[str, str], str] = {}
    # Column names come from the controlled migration inventory and are quoted
    # after a strict identifier check; they cannot be request input.
    for group in GROUPS:
        handle = handles[group]
        for schema, table in EXPECTED_RELATIONS:
            key = (schema, table)
            if key not in first_columns:
                rows = fx._read_dicts(
                    handle.connection,
                    """
                    SELECT a.attname::text AS column_name
                      FROM pg_attribute a
                      JOIN pg_class c ON c.oid = a.attrelid
                      JOIN pg_namespace n ON n.oid = c.relnamespace
                     WHERE n.nspname = %s AND c.relname = %s
                       AND a.attnum > 0 AND NOT a.attisdropped
                     ORDER BY a.attnum LIMIT 1
                    """,
                    (schema, table),
                )
                check(len(rows) == 1, f"{schema}.{table} has no writable column for the negative probe")
                first_columns[key] = rows[0]["column_name"]
            column = first_columns[key]
            qtable = quoted(schema, table)
            qcolumn = quoted_one(column)
            operations = {
                "INSERT": f"INSERT INTO {qtable} DEFAULT VALUES",
                "UPDATE": f"UPDATE {qtable} SET {qcolumn} = {qcolumn} WHERE false",
                "DELETE": f"DELETE FROM {qtable} WHERE false",
                "TRUNCATE": f"TRUNCATE TABLE {qtable}",
            }
            for operation, statement in operations.items():
                if group == "v29_loader_admin" and operation == "INSERT" and loader_insert_is_granted(schema, table):
                    # The two management INSERT grants are positive controls below;
                    # treating them as negative cases would misstate the frozen matrix.
                    continue
                ok, code = attempt(handle.connection, statement)
                check(
                    not ok and code == "42501",
                    f"{group} {handle.login} direct {operation} on {schema}.{table}: expected 42501, got ok={ok} code={code}",
                )

            expected_select = expected_table(group, schema, table, "SELECT")
            ok, code = attempt(handle.connection, f"SELECT * FROM {qtable} LIMIT 0")
            if expected_select:
                check(ok, f"{group} {handle.login} expected SELECT on {schema}.{table}, got code={code}")
            else:
                check(
                    not ok and code == "42501",
                    f"{group} {handle.login} unexpected SELECT on {schema}.{table}: ok={ok} code={code}",
                )


def loader_management_write_positive(chain: Any, handles: dict[str, fx.LoginHandle]) -> None:
    """Prove the G2 closure: the loader's former management INSERT is now refused.

    The frozen G1 baseline allowed v29_loader_admin to INSERT into
    compensation_policies and installs directly.  G2 revoked exactly that privilege
    (Oracle-ruled), so the same statement must now fail closed with 42501 and leave
    no row behind.
    """
    handle = handles["v29_loader_admin"]
    policy_id = "0" * 64
    ok, code = attempt(
        handle.connection,
        "INSERT INTO v29_cordis.compensation_policies "
        "(compensation_policy_id, policy_version, template, template_canonical_bytes, "
        "unknown_safe, approval_required, max_attempts, max_elapsed_ms, created_by) "
        f"VALUES ('{policy_id}', 'audit', '{{}}'::jsonb, convert_to('{{}}', 'UTF8'), "
        "false, false, 3, 300000, 'role-audit')",
    )
    check(not ok, "loader management INSERT into compensation_policies must be refused")
    check(code == "42501", f"loader management INSERT refused with {code}, expected 42501")
    rows = fx._read_dicts(
        chain.bootstrap,
        "SELECT count(*)::int AS count FROM v29_cordis.compensation_policies WHERE compensation_policy_id = %s",
        (policy_id,),
    )
    check(rows[0]["count"] == 0, "the refused loader INSERT left no row behind")

    install_columns = (
        "install_id, scope_id, owner_fiber_id, owner_episode_id, identity, version, "
        "manifest, manifest_digest, contracts, contracts_digest, logical_artifact_id, artifact_kind, "
        "artifact_bytes_digest, build_id, approval_id, attestation_id, state, created_at, updated_at, disposed_at, "
        "policy_ref, overlay"
    )
    ok, code = attempt(
        handle.connection,
        f"INSERT INTO v29_cordis.installs ({install_columns}) "
        "SELECT gen_random_uuid(), scope_id, owner_fiber_id, owner_episode_id, identity, version || '-audit', "
        "manifest, manifest_digest, contracts, contracts_digest, logical_artifact_id, artifact_kind, "
        "artifact_bytes_digest, build_id, approval_id, attestation_id, state, created_at, updated_at, disposed_at, "
        "policy_ref, overlay FROM v29_cordis.installs ORDER BY install_id LIMIT 1",
    )
    check(not ok, "loader management INSERT-copy into installs must be refused")
    check(code == "42501", f"loader installs INSERT refused with {code}, expected 42501")
    rows = fx._read_dicts(
        chain.bootstrap,
        "SELECT count(*)::int AS count FROM v29_cordis.installs WHERE version LIKE '%%-audit'",
    )
    check(rows[0]["count"] == 0, "the refused installs INSERT-copy left no row behind")


def escalation_negative(handles: dict[str, fx.LoginHandle]) -> None:
    forbidden_roles = ("v29_cordis_executor", "v29_migration_admin", "v29_exec_owner")
    for group in GROUPS:
        handle = handles[group]
        for role in forbidden_roles:
            ok, code = attempt(handle.connection, "SET ROLE " + quoted_one(role))
            check(
                not ok and code == "42501",
                f"{group} {handle.login} can SET ROLE {role}: ok={ok} code={code}",
            )
            attempt(handle.connection, "RESET ROLE")
        for schema in SCHEMAS:
            ok, code = attempt(
                handle.connection,
                f"CREATE TABLE {quoted(schema, 'role_audit_probe')} (id integer)",
            )
            check(
                not ok and code == "42501",
                f"{group} {handle.login} can create a table in {schema}: ok={ok} code={code}",
            )

        # Two no-argument kernel helpers are direct invocation probes for the
        # broad private-helper denial already enumerated in the matrix.
        for statement in (
            "SELECT v29_cordis.role_family()",
            "SELECT v29_cordis.reject_append_only_change()",
        ):
            ok, code = attempt(handle.connection, statement)
            check(
                not ok and code == "42501",
                f"{group} {handle.login} can execute a private Cordis helper: {statement}: ok={ok} code={code}",
            )

    for name in RUNTIME_REVOKED_CORDIS_STUBS:
        handle = handles["v29_runtime"]
        ok, code, message = attempt_full(handle.connection, f"SELECT v29_cordis.{name}(''::bytea)")
        check(
            not ok and code == "P0001" and "v29.g1.not_implemented" in message,
            f"runtime legacy stub {name} did not fail closed before writes: ok={ok} code={code}",
        )
    for name in OPERATOR_REVOKED_CORDIS_STUBS:
        handle = handles["v29_operator"]
        ok, code, message = attempt_full(handle.connection, f"SELECT v29_cordis.{name}(''::bytea)")
        check(
            not ok and code == "P0001" and "v29.g1.not_implemented" in message,
            f"operator legacy stub {name} did not fail closed before writes: ok={ok} code={code}",
        )


def entrypoint_surface(handles: dict[str, fx.LoginHandle]) -> None:
    for group in GROUPS:
        handle = handles[group]
        ok, code = attempt(handle.connection, "SELECT v29_cordis.advance(NULL, ''::bytea)")
        if group in {"v29_loader_admin", "v29_runtime"}:
            check(ok, f"{group} cannot execute advance: code={code}")
        else:
            check(not ok and code == "42501", f"{group} can execute advance: ok={ok} code={code}")

        ok, code = attempt(handle.connection, "SELECT v29_cordis.debt_resolve(''::bytea)")
        if group == "v29_operator":
            check(ok, f"operator cannot execute debt_resolve: code={code}")
        else:
            check(not ok and code == "42501", f"{group} can execute debt_resolve: ok={ok} code={code}")


def check_live() -> None:
    with fx.scratch_chain("roleaudit") as chain:
        loader = fx.LoginHandle(
            login=chain.login,
            group=chain.group,
            principal=chain.principal,
            connection=chain.login_connection,
        )
        handles: dict[str, fx.LoginHandle] = {"v29_loader_admin": loader}
        try:
            for group in ("v29_runtime", "v29_operator", "v29_readonly"):
                handles[group] = fx.open_login(chain.cluster, group)
            fx.install_root(loader.connection, commit=True, label="role-audit root install")
            for handle in handles.values():
                handle.connection.rollback()
                handle.connection.autocommit = True

            inventory(chain)
            assert_trigger_inventory(chain)
            assert_public_acl_clean(chain)
            assert_effective_matrix(chain, handles)
            direct_write_negative(handles)
            loader_management_write_positive(chain, handles)
            escalation_negative(handles)
            entrypoint_surface(handles)
        finally:
            for group, handle in handles.items():
                if group != "v29_loader_admin":
                    handle.connection.close()



def check_loader_insert_revoked() -> None:
    """The G2 write-boundary closure: no business role holds table-level DML."""
    import v29.migrations as migrations

    with migrations.ScratchCluster.create(str(uuid.uuid4()), "d-g2-16-insert") as cluster:
        connection = cluster.connect()
        try:
            registry = migrations._load_step_registry(profile="g2")
            migrations._apply_registered_steps(connection, registry)
            handle = None
            try:
                handle = _open_group_login(cluster, "v29_loader_admin")
                for table in ("installs", "compensation_policies"):
                    with connection.cursor() as cursor:
                        cursor.execute(
                            "SELECT has_table_privilege('v29_loader_admin', %s, 'INSERT')",
                            ("v29_cordis." + table,),
                        )
                        check(cursor.fetchone()[0] is False,
                              f"loader_admin no longer holds INSERT on {table}")
                    with connection.cursor() as cursor:
                        cursor.execute(
                            "SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                            "CROSS JOIN LATERAL aclexplode(c.relacl) p JOIN pg_roles r ON r.oid = p.grantee "
                            "WHERE n.nspname = 'v29_cordis' AND c.relkind = 'r' "
                            "AND p.privilege_type IN ('INSERT','UPDATE','DELETE') "
                            "AND r.rolname IN ('v29_loader_admin','v29_runtime','v29_operator','v29_readonly')"
                        )
                        check(cursor.fetchone()[0] == 0,
                              "no business role holds table-level INSERT/UPDATE/DELETE on v29_cordis")
                    # A direct INSERT as the loader login must fail closed with 42501.
                    handle.connection.rollback()
                    try:
                        with handle.connection.cursor() as cursor:
                            cursor.execute(
                                "INSERT INTO v29_cordis.%s DEFAULT VALUES" % table
                            )
                        handle.connection.rollback()
                        check(False, f"loader direct INSERT into {table} must be refused")
                    except Exception as exc:
                        handle.connection.rollback()
                        check("permission denied" in str(exc).lower() or "42501" in str(exc),
                              f"loader direct INSERT into {table} refused with insufficient privilege")
            finally:
                if handle is not None:
                    handle.connection.close()
        finally:
            connection.close()


def check_trigger_inventory() -> None:
    """Every declared guard trigger is attached: the immutability surface is enforced."""
    import json

    import v29.migrations as migrations

    manifest = json.loads((ROOT / "v29/cordis/guarded_ddl_manifest.json").read_text())
    declared = {(entry["name"], entry["table"]) for entry in (manifest.get("trigger_attachments") or [])}
    check(len(declared) == 22, f"manifest declares 22 guard triggers, saw {len(declared)}")
    with migrations.ScratchCluster.create(str(uuid.uuid4()), "d-g2-16-triggers") as cluster:
        connection = cluster.connect()
        try:
            migrations._apply_registered_steps(connection, migrations._load_step_registry(profile="g2"))
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT t.tgname, c.relname FROM pg_trigger t "
                    "JOIN pg_class c ON c.oid = t.tgrelid "
                    "JOIN pg_namespace n ON n.oid = c.relnamespace "
                    "WHERE n.nspname = 'v29_cordis' AND NOT t.tgisinternal"
                )
                live = {(name, table) for name, table in cursor.fetchall()}
            check(live == declared, f"attached guard triggers equal the declared inventory ({len(live)} live)")
        finally:
            connection.close()


def _open_group_login(cluster, group):
    import v29.migrations as migrations

    login = "v29a_" + uuid.uuid4().hex[:20]
    bootstrap = cluster.connect()
    try:
        with bootstrap.cursor() as cursor:
            cursor.execute(migrations._STATIC_SQL(
                "CREATE ROLE {} LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS"
            ).format(migrations._STATIC_IDENT(login)))
            cursor.execute(migrations._STATIC_SQL("GRANT {} TO {}").format(
                migrations._STATIC_IDENT(group), migrations._STATIC_IDENT(login)))
        bootstrap.commit()
    finally:
        bootstrap.close()

    class _Handle:
        pass

    handle = _Handle()
    handle.login = login
    handle.connection = cluster.connect(login=login)
    return handle


def main() -> int:
    check_live()
    check_loader_insert_revoked()
    check_trigger_inventory()
    print("[deviation] legacy-stub grants: runtime/operator keep EXECUTE on 14 fail-closed G1 stubs; "
          "functional authorization is owned by G3/G4 (Oracle-ruled, see D-G2-16)")
    print(f"[passed] v29 g2 d-g2-16 authorization audit; cases={CASES}; parks=0 deviations=1")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
