"""DuckDB analyzed-ready workspace DDL and views (§10.3-10.4)."""
from __future__ import annotations

import hashlib
import json
from typing import Any, Iterable

from ..domain.canonical import content_hash
from ..domain.errors import CogcodeError, ErrorCode

__all__ = [
    "DDL",
    "VIEWS",
    "create_schema",
    "workspace_content_hash",
]

DDL = """
create table snapshot_meta (
    snapshot_id varchar not null,
    snapshot_hash varchar not null,
    project_id varchar not null,
    cognition_revision_id varchar,
    analysis_run_ids varchar[] not null,
    verification_run_ids varchar[] not null,
    workspace_key varchar not null
);
create table source_files (
    snapshot_id varchar not null,
    path varchar not null,
    blob_sha256 varchar not null,
    content varchar not null,
    primary key (snapshot_id, path)
);
create table cognition_nodes (
    revision_id varchar not null,
    concept_key varchar not null,
    kind varchar not null,
    title varchar not null,
    responsibility varchar not null,
    public_contract_json json,
    constraints_json json,
    provenance varchar not null,
    node_hash varchar not null,
    primary key (revision_id, concept_key)
);
create table cognition_edges (
    revision_id varchar not null,
    from_key varchar not null,
    to_key varchar not null,
    kind varchar not null,
    strength varchar not null,
    evidence_json json not null,
    primary key (revision_id, from_key, to_key, kind)
);
create table cognition_bindings (
    revision_id varchar not null,
    concept_key varchar not null,
    target varchar not null,
    binding_kind varchar not null,
    evidence_json json not null
);
create table snapshot_designs (
    snapshot_id varchar not null, design_revision_id varchar not null
);
create table design_sections (
    design_revision_id varchar not null,
    section_key varchar not null,
    module varchar,
    content_json json not null
);
create table snapshot_skeletons (
    snapshot_id varchar not null, skeleton_revision_id varchar not null
);
create table skeleton_symbols (
    skeleton_revision_id varchar not null,
    symbol_key varchar not null,
    semantic_key varchar not null,
    module varchar not null,
    path varchar not null,
    kind varchar not null,
    signature_json json not null,
    allowed_calls_json json,
    write_scope_json json not null
);
create table skeleton_trace (
    skeleton_revision_id varchar not null,
    design_revision_id varchar not null,
    concept_key varchar not null,
    design_section_key varchar not null,
    symbol_key varchar not null
);
create table contract_bindings (
    skeleton_revision_id varchar not null,
    contract_key varchar not null,
    symbol_key varchar not null,
    check_mode varchar not null,
    required_evidence_json json not null
);
create table code_entities (
    analysis_run_id varchar not null,
    snapshot_id varchar not null,
    path varchar not null,
    blob_sha256 varchar not null,
    semantic_key varchar not null,
    occurrence_index integer not null,
    match_ambiguous boolean not null,
    kind varchar not null,
    signature_hash varchar,
    body_hash varchar,
    extractor_status varchar not null,
    start_byte bigint,
    end_byte bigint
);
create table code_edges (
    analysis_run_id varchar not null,
    snapshot_id varchar not null,
    source_semantic_key varchar,
    callsite_node_key varchar not null,
    target_semantic_key varchar,
    candidate_keys_json json,
    confidence varchar not null,
    reason varchar,
    evidence_json json not null
);
create table evidence_nodes (
    analysis_run_id varchar not null,
    snapshot_id varchar not null,
    path varchar not null,
    semantic_key varchar,
    node_key varchar not null,
    raw_type varchar not null,
    start_byte bigint not null,
    end_byte bigint not null,
    evidence_json json not null
);
create table analysis_runs (
    analysis_run_id varchar not null,
    snapshot_id varchar not null,
    snapshot_hash varchar not null,
    run_key varchar not null,
    config_hash varchar not null,
    status varchar not null,
    bundle_sha256 varchar not null
);
create table verification_runs (
    verification_run_id varchar not null,
    snapshot_id varchar not null,
    snapshot_hash varchar not null,
    run_key varchar not null,
    config_hash varchar not null,
    test_manifest_sha256 varchar not null,
    status varchar not null,
    exit_code integer,
    bundle_sha256 varchar not null
);
create table verification_case_contracts (
    verification_run_id varchar not null,
    testcase_id varchar not null,
    contract_key varchar not null,
    status varchar not null,
    duration_ms double,
    evidence_json json not null
);
create table contract_results (
    snapshot_id varchar not null,
    analysis_run_id varchar,
    verification_run_id varchar,
    result_kind varchar not null,
    subject_key varchar not null,
    status varchar not null,
    reason varchar,
    evidence_json json not null
);
create table raw_ast_nodes (
    analysis_run_id varchar not null,
    path varchar not null,
    blob_sha256 varchar not null,
    node_id varchar,
    parent_id varchar,
    type varchar,
    semantic_type integer,
    name varchar,
    qualified_name varchar,
    scope varchar,
    start_line integer,
    end_line integer,
    start_column integer,
    end_column integer,
    start_byte bigint,
    end_byte bigint,
    depth integer,
    sibling_index integer
);
"""

VIEWS = """
create or replace view v_whole_index as
select revision_id, concept_key, kind, title, responsibility,
       provenance, node_hash
from cognition_nodes;

create or replace view v_traceability as
select
    sm.snapshot_id, sm.snapshot_hash, sm.workspace_key,
    cn.revision_id as cognition_revision_id, cn.concept_key, cn.node_hash,
    st.design_section_key, ds.design_revision_id,
    ss.skeleton_revision_id, ss.symbol_key, ss.semantic_key,
    ce.analysis_run_id, ce.path, ce.blob_sha256, ce.signature_hash,
    ce.body_hash, ce.extractor_status,
    en.node_key as ast_node_key, en.start_byte, en.end_byte,
    cb.contract_key, vr.verification_run_id, vcc.testcase_id,
    vcc.status as behavior_case_status,
    case
      when ss.symbol_key is null then 'missing_skeleton'
      when ce.semantic_key is null then 'missing_entity'
      when ce.extractor_status <> 'agreed' then 'extractor_disagreement'
      when vcc.testcase_id is null and cb.check_mode like '%test%' then 'missing_test'
      else 'trace_present'
    end as trace_status
from snapshot_meta sm
join cognition_nodes cn on cn.revision_id = sm.cognition_revision_id
left join snapshot_skeletons sk on sk.snapshot_id = sm.snapshot_id
left join skeleton_trace st
  on st.skeleton_revision_id = sk.skeleton_revision_id
 and st.concept_key = cn.concept_key
left join design_sections ds
  on ds.design_revision_id = st.design_revision_id
 and ds.section_key = st.design_section_key
 and exists (select 1 from snapshot_designs sd
             where sd.snapshot_id = sm.snapshot_id
               and sd.design_revision_id = st.design_revision_id)
left join skeleton_symbols ss
  on ss.skeleton_revision_id = st.skeleton_revision_id
 and ss.symbol_key = st.symbol_key
left join code_entities ce
  on ce.snapshot_id = sm.snapshot_id
 and ce.semantic_key = ss.semantic_key
 and list_contains(sm.analysis_run_ids, ce.analysis_run_id)
left join evidence_nodes en
  on en.snapshot_id = sm.snapshot_id
 and en.analysis_run_id = ce.analysis_run_id
 and en.semantic_key = ce.semantic_key
left join contract_bindings cb
  on cb.skeleton_revision_id = ss.skeleton_revision_id
 and cb.symbol_key = ss.symbol_key
left join verification_case_contracts vcc
  on vcc.contract_key = cb.contract_key
 and list_contains(sm.verification_run_ids, vcc.verification_run_id)
left join verification_runs vr
  on vr.verification_run_id = vcc.verification_run_id;

create or replace macro cognition_overview(rev) as table
select concept_key, kind, title, responsibility, provenance
from cognition_nodes
where revision_id = rev
order by concept_key;

create or replace macro trace_concept(rev, key_text) as table
select * from v_traceability
where cognition_revision_id = rev and concept_key = key_text;
"""


def create_schema(connection) -> None:
    connection.execute(DDL)
    connection.execute(VIEWS)


def workspace_content_hash(connection,
                           tables: Iterable[str] | None = None) -> str:
    """Deterministic hash of workspace rows (not the DuckDB file bytes)."""
    names = list(tables or (
        "snapshot_meta", "source_files", "cognition_nodes",
        "cognition_edges", "cognition_bindings", "snapshot_designs",
        "design_sections", "snapshot_skeletons", "skeleton_symbols",
        "skeleton_trace", "contract_bindings", "code_entities", "code_edges",
        "evidence_nodes", "analysis_runs", "verification_runs",
        "verification_case_contracts", "contract_results",
    ))
    digest = hashlib.sha256()
    for name in names:
        columns = [row[0] for row in connection.execute(
            f"select column_name from information_schema.columns "
            f"where table_name = '{name}' order by ordinal_position").fetchall()]
        if not columns:
            continue
        order = ", ".join(columns)
        rows = connection.execute(
            f"select * from {name} order by {order}").fetchall()
        digest.update(name.encode("utf-8") + b"\n")
        for row in rows:
            normalized = []
            for value in row:
                if isinstance(value, (bytes, bytearray)):
                    normalized.append(["bytes", hashlib.sha256(
                        bytes(value)).hexdigest()])
                else:
                    normalized.append(json.loads(json.dumps(
                        value, ensure_ascii=False, default=str)))
            digest.update(json.dumps(normalized, ensure_ascii=False,
                                     sort_keys=True,
                                     separators=(",", ":")).encode("utf-8"))
            digest.update(b"\n")
    return digest.hexdigest()
