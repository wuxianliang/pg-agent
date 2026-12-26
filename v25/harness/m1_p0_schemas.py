"""Closed four-class PGNUM schema for P0 artifacts; no product decoder."""
from copy import deepcopy
from v25.harness.m1_ipc_schema import obj,HEX,SHA,TEXT


def nil(schema): return dict(anyOf=[deepcopy(schema),dict(type='null')])
def array(schema): return dict(type='array',items=schema)
def enum(*values): return dict(enum=list(values))
SIZE=dict(type='integer',minimum=0,maximum=9007199254740991)


def applicability_schema():
    change=obj(dict(pointer=TEXT,old_value_hex=HEX,target_value_hex=HEX,authority=enum(
        'M1-ADJ-PGNUM-20261109','M1-ADJ-01/V1','M1-ADJ-04/V2'),domain=TEXT))
    case=obj(dict(source_pointer=TEXT,original_case_id=nil(TEXT),source_case_sha256=SHA,domain=TEXT,
        applicability=enum('as_frozen','named_revision_fields_only'),replacements=array(change)))
    payload=obj(dict(entry_id=TEXT,entry_kind=dict(const='payload'),listed_in_index=dict(const=True),
        path=TEXT,size=SIZE,sha256=SHA,cases=array(case),applicability=obj(dict(
        disposition=enum('as_is','pg_target_replacement','other_named_revision')))))
    index=obj(dict(entry_id=dict(const='v5:index.json'),entry_kind=dict(const='index'),
        listed_in_index=dict(const=False),path=dict(const='index.json'),size=dict(const=3718),
        sha256=dict(const='ec8c1588797a7e998ee3ff3eaf0bf9eb27cd772764262b6fd71b32bcacd8942f'),
        integrity_id=dict(const='V5-INDEX-INTEGRITY'),applicability=obj(dict(
        disposition=dict(const='not_applicable_integrity_source')))))
    identity=array(obj(dict(path=TEXT,size=SIZE,sha256=SHA)))
    return obj(dict(format=dict(const='v25-m1-p0-v5-applicability'),kind=dict(const='v5_applicability'),v=dict(const=1),
        entries=array(dict(oneOf=[payload,index])),derived_counts=obj(dict(payload=dict(const=30),index=dict(const=1),physical=dict(const=31))),
        count_authority=dict(const='M1-ADJ-V5-COUNT-20261109'),target_ipc_operations=array(TEXT),
        source_identity=identity,milestone_acceptance=dict(const=False)))


def schemas():
    source=obj(dict(domain=enum('direct_json_bytes','python_canonical'),hex=HEX,sha256=SHA,
        seed=nil(enum(0,1,25)),binary64_bits=nil(dict(type='string',pattern='^[0-9a-f]{16}$')),
        shape=enum('direct','scalar','descriptor')))
    view=dict(oneOf=[
        obj(dict(status=dict(const='accepted'),category=enum('dict','list','str','int','float','bool','NoneType'),
            canonical_hex=HEX,failure_phase=dict(const=None),error=dict(const=None))),
        obj(dict(status=dict(const='rejected'),category=dict(const=None),canonical_hex=dict(const=None),
            failure_phase=enum('python_decode','python_canonical_encode'),error=enum('ValueError','RecursionError','UnicodeEncodeError','UnicodeDecodeError'))),
        obj(dict(status=dict(const='not_returned'),category=dict(const=None),canonical_hex=dict(const=None),
            failure_phase=dict(const=None),error=dict(const=None)))])
    pg_common=dict(descriptor_hex=dict(const=None),server_version_num=dict(const=180004))
    accepted_pg=obj(dict(**pg_common,status=dict(const='accepted'),wire_hex=HEX,text_hex=HEX,sha256=SHA,
        sqlstate=dict(const=None),wrapped_wire_hex=HEX,descriptor_span=dict(type='array',items=SIZE,minItems=2,maxItems=2)))
    rejected_pg=obj(dict(**pg_common,status=dict(const='rejected'),wire_hex=dict(const=None),text_hex=dict(const=None),
        sha256=dict(const=None),sqlstate=enum('22003','22P02','22P05','22021'),wrapped_wire_hex=dict(const=None),descriptor_span=dict(const=None)))
    def numeric(kind,pg):
        return obj(dict(id=TEXT,kind=dict(const=kind),family=enum('NUMERIC-DOMAIN','NONNUMERIC-LIMITS'),codec=dict(const='pg_exact'),
            entry=dict(const='fixture_jsonb_binary_and_independent_text'),source=source,pg=pg,
            python_view=deepcopy(view['oneOf'][2]) if kind=='invalid_source' else dict(oneOf=deepcopy(view['oneOf'][:2])),
            reference_hex=HEX if kind=='numeric_pair' else dict(const=None),
            approval_applicability=dict(const='separate_registry_matrix_not_inferred_from_numeric_pair')))
    identity=obj(dict(identity=TEXT,version=TEXT,manifest_digest=SHA,artifact_digest=SHA,adapter_digest=SHA))
    outcome=dict(oneOf=[obj(dict(status=dict(const='accepted'),stage=enum('match_pin','match_tool'),reason=dict(const=None))),
        obj(dict(status=dict(const='rejected'),stage=dict(const='ApprovedAdapter'),reason=dict(const='constructor_descriptor_digest_mismatch'))),
        obj(dict(status=dict(const='rejected'),stage=enum('match_pin','match_tool'),reason=enum('descriptor_mismatch',
            'descriptor_digest_mismatch','adapter_not_approved','pin_key_mismatch','tool_not_approved','protocol_mismatch')))])
    tool=dict(oneOf=[obj(dict(status=dict(const=status),stage=dict(const='ApprovedTool'),reason=dict(const=reason),
        match_applicability=dict(const='not_applicable_v1_tool_is_not_registry_entry')))
        for status,reason in [('accepted',None),('rejected','constructor_descriptor_digest_mismatch')]])
    props={name:TEXT for name in ('id','token','source_capture_id','target_capture_id','revision')}
    props.update({name:HEX for name in ('A_hex','reference_wire_hex','reference_descriptor_hex','H_hex','N_hex','P_hex',
        'target_wire_hex','target_semantic_hex')})
    props.update({name:SHA for name in ('D','source_digest','pin_digest')})
    props.update(kind=dict(const='approval_matrix'),family=dict(const='APPROVAL-MATRIX'),
        codec=dict(const='python_legacy_and_pg_exact'),
        entry=dict(const='ApprovedAdapter/match_pin/match_tool;ApprovedTool/v1_constructor'),
        origin=enum('O','R'),digest_kind=enum('H','P'),I=identity,I_reader=identity,
        reference_fixture_closed_before_target=dict(const=True),target_descriptor_span=dict(type='array',items=SIZE,minItems=2,maxItems=2),
        methods=obj({name:obj(dict(old=outcome,reference=outcome)) for name in ('match_pin','match_tool')}),tool_constructor=tool)
    return dict(**{'$schema':'https://json-schema.org/draft/2020-12/schema'},
        title='P0 PGNUM four case classes',
        **{'x-document-context':'Numeric/approval rows are validated only inside their complete source/build/oracle-bound documents; schema alone grants no approval.'},
        oneOf=[numeric('numeric_pair',accepted_pg),numeric('invalid_source',rejected_pg),obj(props),applicability_schema()])
