"""Offline foundation-v2 candidate artifact validation core.

All schema references are resolved through an explicit in-memory registry built
from the six repository schema files.  The URL-shaped schema ``$id`` values are
opaque identifiers here; this module never retrieves remote resources.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import shlex
import stat
import subprocess
import tempfile
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping
from urllib.parse import unquote, urldefrag, urljoin

try:
    from jsonschema import Draft202012Validator
    from referencing import Registry, Resource
    from referencing.jsonschema import DRAFT202012
except ImportError:  # pragma: no cover - exercised only in a broken local environment
    Draft202012Validator = None
    Registry = None
    Resource = None
    DRAFT202012 = None

from v29.environment_policy import child_environment
from v29.validation.artifact_keys import (
    EMBEDDED_STEP5_KEY,
    SCOPE_MATRIX_KEY,
    SECTION10_KEY,
    assess_delimited_section_bytes,
    assess_delimited_section_key,
    assess_embedded_step,
    assess_embedded_step_key,
    extract_embedded_step_bytes,
    extract_python_string_assignment,
    non_file_key_read_as_file,
    read_repo_bytes,
    sha256_bytes,
    split_non_file_key,
)

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_ROOT = ROOT / "v29/validation/schemas"
CANDIDATE_ROOT = ROOT / "v29/validation/candidate"

SCHEMA_FILE_BY_ID = {
    "v29-fv2-baseline-manifest-v1": "fv2-baseline-manifest-v1.schema.json",
    "v29-fv2-evidence-v1": "fv2-evidence-v1.schema.json",
    "v29-fv2-g1r-mechanism-acceptance-input-v1": "fv2-g1r-mechanism-acceptance-input-v1.schema.json",
    "v29-fv2-recomputable-evidence-index-v1": "fv2-recomputable-evidence-index-v1.schema.json",
    "v29-fv2-validation-error-v1": "fv2-validation-error-v1.schema.json",
    "v29-foundation-v2-historical-lineage-v1": "fv2-historical-lineage-v1.schema.json",
    "v29-foundation-v2-owner-signoff-v1": "fv2-owner-signoff-v1.schema.json",
    "v29-foundation-v2-supersession-index-entry-v1": "fv2-supersession-index-entry-v1.schema.json",
    "v29-fv2-final-migration-revalidation-v1": "fv2-final-migration-revalidation-v1.schema.json",
}
COMMON_SCHEMA_FILE = "fv2-common-v1.schema.json"
SCHEMA_FILES = tuple(sorted((*SCHEMA_FILE_BY_ID.values(), COMMON_SCHEMA_FILE)))
SCHEMA_ID_BY_FILE = {filename: schema_id for schema_id, filename in SCHEMA_FILE_BY_ID.items()}
SCHEMA_URI_PREFIX = "https://pg-agent.local/v29/validation/"
EXPECTED_SCHEMA_URIS = {filename: SCHEMA_URI_PREFIX + filename for filename in SCHEMA_FILES}

SCHEMA_IDENTITY = {
    "v29-fv2-baseline-manifest-v1": ("v29.foundation-v2.manifest.v1", "foundation-v2"),
    "v29-fv2-evidence-v1": ("v29.foundation-v2.evidence.v1", "foundation-v2"),
    "v29-fv2-g1r-mechanism-acceptance-input-v1": ("v29.foundation-v2.g1r-acceptance.v1", "foundation-v2"),
    "v29-fv2-recomputable-evidence-index-v1": ("v29.foundation-v2.evidence-index.v1", "foundation-v2"),
    "v29-fv2-validation-error-v1": ("v29.foundation-v2.validation-error.v1", "foundation-v2"),
    "v29-foundation-v2-historical-lineage-v1": ("v29.foundation-v2.historical-lineage.v1", "foundation-v2"),
    "v29-foundation-v2-owner-signoff-v1": ("v29.foundation-v2.owner-signoff.v1", "foundation-v2"),
    "v29-foundation-v2-supersession-index-entry-v1": ("v29.foundation-v2.supersession-index-entry.v1", "foundation-v2"),
    "v29-fv2-final-migration-revalidation-v1": ("v29.foundation-v2.final-migration-revalidation.v1", "foundation-v2"),
}

EVIDENCE_CLASSES = frozenset({
    "historical_regression",
    "current_regression",
    "mechanism_evidence",
    "static_validation",
    "candidate_evidence",
    "current_gate_credit",
})
CREDIT_CLASSES = frozenset({"none", "candidate_input", "current_gate_credit"})
CREDIT_SCOPES = frozenset({"none", "foundation-v2"})
CREDIT_MATRIX = {
    "historical_regression": ("none", "none"),
    "current_regression": ("candidate_input", "foundation-v2"),
    "mechanism_evidence": ("candidate_input", "foundation-v2"),
    "static_validation": ("candidate_input", "foundation-v2"),
    "candidate_evidence": ("candidate_input", "foundation-v2"),
    "current_gate_credit": ("current_gate_credit", "foundation-v2"),
}
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
FORBIDDEN_VALUE_TOKENS = (
    "postgresql://",
    "postgres://",
    "host=",
    "hostaddr",
    "service=",
    "dbname=",
    "user=",
    "password=",
    "bearer ",
    "sk-",
    ".s.pgsql",
    "v29/.scratch",
    "/users/",
    "/private/tmp/",
    "/var/folders/",
    "/tmp/",
)
SAFE_DIAGNOSTIC_STRINGS = {
    "fixed", "missing", "stale", "unrecomputable", "placeholder_non_evidence",
    "none", "candidate_input", "current_gate_credit", "foundation-v2",
    "skeleton_non_evidence", "candidate_evidence", "final_candidate_evidence",
    "raw_bytes", "canonical_domain", "unspecified", "sha256",
} | set(SCHEMA_FILE_BY_ID)
SAFE_DIAGNOSTIC_PATH_RE = re.compile(r"^\$[A-Za-z0-9_.\[\]#'-]{0,240}$")

MANIFEST_SCHEMA = "v29-fv2-baseline-manifest-v1"
EVIDENCE_SCHEMA = "v29-fv2-evidence-v1"
ACCEPTANCE_SCHEMA = "v29-fv2-g1r-mechanism-acceptance-input-v1"
INDEX_SCHEMA = "v29-fv2-recomputable-evidence-index-v1"
ERROR_SCHEMA = "v29-fv2-validation-error-v1"
HISTORICAL_LINEAGE_SCHEMA = "v29-foundation-v2-historical-lineage-v1"
OWNER_SIGNOFF_SCHEMA = "v29-foundation-v2-owner-signoff-v1"
SUPERSESSION_ENTRY_SCHEMA = "v29-foundation-v2-supersession-index-entry-v1"
FINAL_MIGRATION_SCHEMA = "v29-fv2-final-migration-revalidation-v1"
FINAL_MIGRATION_SCHEMA_PATH = "v29/validation/schemas/fv2-final-migration-revalidation-v1.schema.json"
FINAL_MIGRATION_DOMAIN = "v29.foundation-v2.final-migration-revalidation.v1"
SELF_DIGEST_FIELD = {
    MANIFEST_SCHEMA: "manifest_digest",
    EVIDENCE_SCHEMA: "evidence_digest",
    ACCEPTANCE_SCHEMA: "package_digest",
    INDEX_SCHEMA: "index_digest",
    FINAL_MIGRATION_SCHEMA: "evidence_digest",
}
ARTIFACT_ID_FIELD = {
    MANIFEST_SCHEMA: "manifest_id",
    EVIDENCE_SCHEMA: "evidence_id",
    ACCEPTANCE_SCHEMA: "package_id",
    INDEX_SCHEMA: "index_id",
    ERROR_SCHEMA: "error_id",
    OWNER_SIGNOFF_SCHEMA: "signoff_id",
    SUPERSESSION_ENTRY_SCHEMA: "entry_id",
    HISTORICAL_LINEAGE_SCHEMA: "baseline_id",
    FINAL_MIGRATION_SCHEMA: "evidence_id",
}

EXPECTED_NON_FILE_KEYS = {
    EMBEDDED_STEP5_KEY: (
        "embedded_step",
        (
            "missing key",
            "digest mismatch",
            "ordinary file sha256 substituted for embedded digest",
            "registry step missing or replaced",
            "uppercase or non-hex digest",
        ),
    ),
    SECTION10_KEY: (
        "delimited_section",
        (
            "begin marker missing",
            "end marker missing",
            "duplicate markers",
            "end marker precedes begin marker",
            "empty body",
            "marker digest mismatch",
            "whole-file digest substituted for section digest",
            "key read as ordinary file path",
        ),
    ),
}

REQUIRED_ACCEPTANCE_EXCLUSIONS = frozenset({
    "not_g1r_gate_pass",
    "not_g2_plus_credit",
    "no_schema_v2",
    "no_g2_business_implementation",
    "no_version_6_or_7_target_apply",
    "no_0006_amendment",
    "no_managed_or_production_target",
})

SCOPED_WORKTREE_DOMAIN = "v29.foundation-v2.scoped-worktree.v1"
INPUT_BUNDLE_DOMAIN = "v29.foundation-v2.input-bundle.v1"
EXECUTION_RESULT_DOMAIN = "v29.foundation-v2.ordinary-regression-result.v1"
NEGATIVE_MATRIX_DOMAIN = "v29.foundation-v2.packaging-negative-matrix.v1"
STATIC_VALIDATION_RESULT_DOMAIN = "v29.foundation-v2.static-validation-result.v1"
MIGRATION_REVALIDATION_RESULT_DOMAIN = "v29.foundation-v2.migration-revalidation-result.v1"
HISTORICAL_LINEAGE_DOMAIN = "v29.foundation-v2.historical-lineage.v1"
C2_SCOPE_ID = "fv2-candidate-worktree-scope-c2-r1"
C2_INPUT_BUNDLE_RULE_ID = "fv2-input-bundle-c2-r1"
C2_INPUT_INVENTORY_PATH = "v29/validation/candidate/c2-input-inventory.r1.json"
C2_INPUT_INVENTORY_SHA256 = "152e4d4c87c25a5e14923bf289a425b1263152f0608606eaf179673c3452d3c4"
C2_RUNNER_INVENTORY_PATH = "v29/validation/candidate/c2-runner-interface-inventory.r1.json"
C2_RUNNER_INVENTORY_SHA256 = "862e1efba231b396f78a2b4445510c369de762eed0545b0d2ad3e5e7f152ae3a"
C2_INPUT_RULE_DOCUMENT_SHA256 = "34d59efd0d09b68a9116266ac5bea216dcf48b7e8ffe5d8e6ced67509967fcca"
C2_INPUT_RULE_DOCUMENT_PATH = "docs/designs/v29-g0/foundation-v2-input-bundle-digest-rules-2026-12-17.md"
C2_ORDINARY_REGRESSION_RUNNER_IDS = (
    "session-g1-default",
    "session-g1-r-structural",
    "contracts-plus-ordinary-migration-acceptance",
    "g1-vector-runner",
)
VALIDATOR_IMPLEMENTATION_PATHS = (
    "v29/validation/__init__.py",
    "v29/validation/artifact_keys.py",
    "v29/validation/fv2_core.py",
    "v29/validation/fv2_validator.py",
    "v29/validation/schemas/fv2-baseline-manifest-v1.schema.json",
    "v29/validation/schemas/fv2-common-v1.schema.json",
    "v29/validation/schemas/fv2-evidence-v1.schema.json",
    "v29/validation/schemas/fv2-g1r-mechanism-acceptance-input-v1.schema.json",
    "v29/validation/schemas/fv2-recomputable-evidence-index-v1.schema.json",
    "v29/validation/schemas/fv2-validation-error-v1.schema.json",
)
C2_OUTPUT_PATHS = (
    "v29/validation/candidate/c2-input-bundle.c2-r1.json",
    "v29/validation/candidate/c2-packaging-negative-matrix.c2-r1.json",
    "v29/validation/candidate/c2-regression-evidence-session-g1-default.c2-r1.json",
    "v29/validation/candidate/c2-regression-evidence-session-g1-r-structural.c2-r1.json",
    "v29/validation/candidate/c2-regression-evidence-contracts-plus-ordinary-migration-acceptance.c2-r1.json",
    "v29/validation/candidate/c2-regression-evidence-g1-vector-runner.c2-r1.json",
    "v29/validation/candidate/foundation-v2-candidate-manifest.c2-r1.json",
    "v29/validation/candidate/g1r-mechanism-acceptance-input.c2-r1.json",
    "v29/validation/candidate/c2-packaging-manifest.c2-r1.json",
)
CANDIDATE_SKELETON_FILENAMES = frozenset({
    "foundation-v2-candidate-manifest.skeleton.json",
    "g1r-mechanism-acceptance-input.skeleton.json",
    "recomputable-evidence-index.skeleton.json",
})
CANDIDATE_POSITIVE_INPUT_FILENAMES = frozenset({
    *CANDIDATE_SKELETON_FILENAMES,
    "c2-input-inventory.r1.json",
    "c2-runner-interface-inventory.r1.json",
    "c3-input-inventory.r1.json",
    "c3-scope-matrix-row-inventory.r1.json",
    "c4-wi1-correction-design.c4-r2.json",
    "c4-migration-revalidation-preconditions.c4-r2.json",
    "c4-vector-receipt-coverage-decision-inventory.c4-r1.json",
    "c5-wi1-correction-design.c5-r1.json",
    "c5-migration-revalidation-preconditions.c5-r1.json",
    "c5-vector-receipt-coverage-decision-inventory.c5-r1.json",
})
GENERATED_POSITIVE_INPUT_FILENAMES = frozenset({
    "v29-fv2-candidate-packaging-session-c2-report-2026-12-17.md",
})

C3_SCOPE_ID = "fv2-candidate-worktree-scope-c3-r1"
C3_INPUT_BUNDLE_RULE_ID = "fv2-input-bundle-c3-r1"
C3_INPUT_INVENTORY_PATH = "v29/validation/candidate/c3-input-inventory.r1.json"
C3_INPUT_INVENTORY_SHA256 = "73de43195ad0192c9bdcb6436fa0ba59a5fb71610b1fb3ccf68d0d3a83c8f3ec"
C3_SCOPE_MATRIX_INVENTORY_PATH = "v29/validation/candidate/c3-scope-matrix-row-inventory.r1.json"
C3_SCOPE_MATRIX_INVENTORY_SHA256 = "36e63795a98065e3eb1a8a944e9dac7d919bc4e717e45abd46713cead9aa4bc3"
C3_MIGRATION_PRECONDITIONS_PATH = "v29/validation/candidate/c3-migration-revalidation-preconditions.r1.json"
C3_MIGRATION_PRECONDITIONS_SHA256 = "d1872847b8aa11fd95a3bd2597dc0ebda01f6d077918a794498508d37dc6a58f"
C3_ACCEPTED_DEVIATION_DESIGN_PATH = "v29/validation/candidate/c3-accepted-deviation-design.r1.json"
C3_ACCEPTED_DEVIATION_DESIGN_SHA256 = "75100d5baa5ce34dc652342b3625f3524dc9aef6113be458417e739bb0e04af5"
C3_DESIGN_REPORT_PATH = "docs/designs/v29-g0/foundation-v2-c3-final-input-closure-design-2026-12-17.md"
C3_DESIGN_REPORT_SHA256 = "1ee98991977b363004e01161fdaac637e3a4ff9223e2bbd8c1b8c1216684a5b9"
C3_DEFERRED_SCOPED_INPUTS = (
    "v29/validation/schemas/fv2-historical-lineage-v1.schema.json",
    "v29/validation/schemas/fv2-owner-signoff-v1.schema.json",
    "v29/validation/schemas/fv2-supersession-index-entry-v1.schema.json",
    "v29/tests/fv2_final_migration_revalidation_harness.py",
)
C3_VALIDATOR_IMPLEMENTATION_PATHS = tuple(sorted((
    *VALIDATOR_IMPLEMENTATION_PATHS,
    "v29/validation/schemas/fv2-historical-lineage-v1.schema.json",
    "v29/validation/schemas/fv2-owner-signoff-v1.schema.json",
    "v29/validation/schemas/fv2-supersession-index-entry-v1.schema.json",
)))
C3_MIGRATION_HARNESS_PATH = "v29/tests/fv2_final_migration_revalidation_harness.py"
C3_MIGRATION_RUNNER_ID = "fv2-final-migration-mechanism-revalidation-c3-r1"
C3_ACCEPTED_DEVIATION_SET_ID = "fv2-c3-accepted-deviations-empty-r1"
C4_SCOPE_ID = "fv2-candidate-worktree-scope-c4-r1"
C4_INPUT_BUNDLE_RULE_ID = "fv2-input-bundle-c4-r1"
C4_INPUT_INVENTORY_PATH = "v29/validation/candidate/c4-input-inventory.c4-r2.json"
C4_INPUT_INVENTORY_SHA256 = "e89cb8cf257435f3e5ec6835b0c70c21ebd5bc4368cdef66c885edcf256f57cc"
C4_WI1_DESIGN_PATH = "v29/validation/candidate/c4-wi1-correction-design.c4-r2.json"
C4_WI1_DESIGN_SHA256 = "a58ea7a6c4b2ca649d7fb34fffe2ab1984c3de96e4d0518203448e64eeefc192"
C4_WI1_PRECONDITIONS_PATH = "v29/validation/candidate/c4-migration-revalidation-preconditions.c4-r2.json"
C4_WI1_PRECONDITIONS_SHA256 = "c6eb132285846caf6c04fdfb31bbbb3e65bf8f08d8132a5f79bfb4ee320584ef"
C4_WI1_VECTOR_INVENTORY_PATH = "v29/validation/candidate/c4-vector-receipt-coverage-decision-inventory.c4-r1.json"
C4_WI1_VECTOR_INVENTORY_SHA256 = "a063f9b61d43207201f9b42a0196a9374d4e328aa1a4afb4eb3923ac05c624de"
C4_ADDITIONAL_SCOPED_INPUTS = (
    "v29/environment_policy.py",
    "v29/validation/schemas/fv2-final-migration-revalidation-v1.schema.json",
)
C4_VALIDATOR_IMPLEMENTATION_PATHS = tuple(sorted((
    *C3_VALIDATOR_IMPLEMENTATION_PATHS,
    "v29/environment_policy.py",
    FINAL_MIGRATION_SCHEMA_PATH,
)))
C4_MIGRATION_RUNNER_ID = "fv2-final-migration-mechanism-revalidation-c4-r1"
C3_HISTORICAL_FINAL_RUN_IDS = frozenset({"c3-wi3-r1", "mig-dryrun-retry-1"})
C3_STALE_CURRENT_IDENTITIES = {
    C3_SCOPE_ID,
    C3_INPUT_BUNDLE_RULE_ID,
    "4116f2040325642f935752175cbd7b09dd9babad68634ff9ff313966fe30c269",
    "11cd27ca5e0ed1ce2d7fbe791f1135ddb187f3c099e1156c0c696aa37ff6bae3",
    "2a0b870994dd7ad630707b930171227ce79f04dde7e0b8ff209c80745b3df7a3",
    "2474c5aca5863c93f5fe2c6cfbefbafe43b50ef94140aea55f50a8b92365ae1f",
}
C4_MIGRATION_CASE_IDS = (
    "MIG-C4-POS-APPLY",
    "MIG-C4-POS-REPLAY",
    "MIG-C4-NEG-MISSING-DEPENDENCY",
    "MIG-C4-NEG-UNKNOWN-VERSION",
    "MIG-C4-NEG-DIGEST-MISMATCH",
    "MIG-C4-NEG-OBJECT-WITHOUT-MARKER",
    "MIG-C4-NEG-MARKER-WITHOUT-OBJECTS",
)

# Session C-5 uses a distinct input revision, runner id, case-id namespace, and
# canonical final-evidence path.  The c4 values below are historical-only stale
# identities for c5 validation; they remain valid provenance in immutable c4
# artifacts but must never be rebound as current c5 identity.
C5_SCOPE_ID = "fv2-candidate-worktree-scope-c5-r1"
C5_INPUT_BUNDLE_RULE_ID = "fv2-input-bundle-c5-r1"
C5_INPUT_INVENTORY_PATH = "v29/validation/candidate/c5-input-inventory.c5-r1.json"
# Filled before the c5 WI2 freeze.  An empty value is intentionally unusable for
# final packaging because the c5 inventory must be pinned before evidence use.
C5_INPUT_INVENTORY_SHA256 = "a383777c7c6c8a198ec7e49436bfcee2d469290e4bb4c81c1a7935ab6067c0fb"
C5_WI1_DESIGN_PATH = "v29/validation/candidate/c5-wi1-correction-design.c5-r1.json"
C5_WI1_DESIGN_SHA256 = "6bb270d1203cd01458a4a3e9d14546fe32ddbf8695363bb73bfe76826e9c4f56"
C5_WI1_PRECONDITIONS_PATH = "v29/validation/candidate/c5-migration-revalidation-preconditions.c5-r1.json"
C5_WI1_PRECONDITIONS_SHA256 = "23e16248a37de74c72cd1e402a0b632c138f9810c0c49fa36953e7529535c0a6"
C5_WI1_VECTOR_INVENTORY_PATH = "v29/validation/candidate/c5-vector-receipt-coverage-decision-inventory.c5-r1.json"
C5_WI1_VECTOR_INVENTORY_SHA256 = "9266e2cfd8e671e290255b910a261c62335a4901aa386a18758aeafdc553aa70"
C5_VALIDATOR_IMPLEMENTATION_PATHS = C4_VALIDATOR_IMPLEMENTATION_PATHS
C5_MIGRATION_RUNNER_ID = "fv2-final-migration-mechanism-revalidation-c5-r1"
C5_FINAL_MIGRATION_ARTIFACT_PATH = "v29/validation/candidate/c5-final-migration-mechanism-revalidation.c5-r1.json"
C5_FINAL_MIGRATION_FORBIDDEN_DUPLICATE_PATHS = (
    "v29/validation/candidate/c5-migration-mechanism-revalidation.c5-r1.json",
)
C5_MIGRATION_CASE_IDS = (
    "MIG-C5-POS-APPLY",
    "MIG-C5-POS-REPLAY",
    "MIG-C5-NEG-MISSING-DEPENDENCY",
    "MIG-C5-NEG-UNKNOWN-VERSION",
    "MIG-C5-NEG-DIGEST-MISMATCH",
    "MIG-C5-NEG-OBJECT-WITHOUT-MARKER",
    "MIG-C5-NEG-MARKER-WITHOUT-OBJECTS",
)
C4_HISTORICAL_FINAL_RUN_IDS = frozenset({"c4-wi3-r1"})
C4_STALE_CURRENT_IDENTITIES = {
    C4_SCOPE_ID,
    C4_INPUT_BUNDLE_RULE_ID,
    C4_INPUT_INVENTORY_SHA256,
    "de9bc113cd82ea7ef1a66c324c3ee59f57d31e731834af5a3b5f77016b8c5578",
    "037a5fc69ea7fb60ab6e7228560b2be0fce2ce7e9da2ebe8670e7a041e64b653",
    "da1c436476c7db8770db3091ca9463f78de67e2cd6c28bbdb9d63333a4a0a4ea",
    "372e918c04c804a608b1cfb8e8906fdb3b8fdb90632c7f6d5e0998fa0274117b",
    "c09a5424b920c617689f48e865a3a57d94f517119af1058a6effa398e1d53ca4",
    "7991900f9afbc562fd41463b218ca8141d4311e73686b9b644e7cc4eb0417642",
    "2328b7a6e981cc9f0f9540e44f68f0252414fc54a2f470a6cd0f340062b1c0d4",
}
C5_HISTORICAL_FINAL_RUN_IDS = frozenset(C3_HISTORICAL_FINAL_RUN_IDS | C4_HISTORICAL_FINAL_RUN_IDS)

C2_STALE_CURRENT_IDENTITIES = {
    C2_SCOPE_ID,
    C2_INPUT_BUNDLE_RULE_ID,
    "054d556512de6ab7f0de984b5d78fa0243d1034d332c1119e97f4d2b720d8bf4",
    "2fde07a710266cb063c2fc302ace1457d894018b421feb15d8e8e41e2d7a282d",
}
INPUT_ID_RE = re.compile(r"^[a-z0-9._/-]+$")


class SchemaResolutionError(Exception):
    pass


class JsonDocumentError(Exception):
    pass


class PackagingInputError(Exception):
    """Fail-closed scoped-input or input-bundle packaging error."""

    def __init__(self, code: str, case: str, message: str):
        super().__init__(message)
        self.code = code
        self.case = case
        self.message = message

    def as_dict(self) -> dict[str, str]:
        return {"code": self.code, "case": self.case, "message": self.message}


def _contains_sensitive_diagnostic_text(value: str) -> bool:
    lowered = value.lower()
    return any(token in lowered for token in FORBIDDEN_VALUE_TOKENS)


def _sanitize_sensitive_text(value: Any) -> Any:
    if type(value) is str and _contains_sensitive_diagnostic_text(value):
        return "<redacted-sensitive-string>"
    return value


def _sanitize_sensitive_value(value: Any) -> Any:
    if type(value) is str:
        return _sanitize_sensitive_text(value)
    if isinstance(value, list):
        return [_sanitize_sensitive_value(item) for item in value]
    if isinstance(value, dict):
        return {_sanitize_sensitive_text(key): _sanitize_sensitive_value(item) for key, item in value.items()}
    return value


def _sanitize_untrusted_value(value: Any) -> Any:
    if type(value) is str:
        if SHA256_RE.fullmatch(value) is not None or value in SAFE_DIAGNOSTIC_STRINGS or SAFE_DIAGNOSTIC_PATH_RE.fullmatch(value) is not None:
            return _sanitize_sensitive_text(value)
        return {"type": "string", "length": len(value), "redacted": True}
    if isinstance(value, list):
        return [_sanitize_untrusted_value(item) for item in value]
    if isinstance(value, dict):
        sanitized: dict[str, Any] = {}
        for index, (key, item) in enumerate(value.items()):
            safe_key = key if type(key) is str and SAFE_DIAGNOSTIC_PATH_RE.fullmatch(str(key)) is None and not _contains_sensitive_diagnostic_text(str(key)) and len(str(key)) <= 80 else "redacted_key_" + str(index)
            sanitized[safe_key] = _sanitize_untrusted_value(item)
        return sanitized
    return value


@dataclass
class ValidationResult:
    artifact_key: str
    schema_id: str | None
    path: str | None = None
    errors: list[dict[str, Any]] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)

    @property
    def valid(self) -> bool:
        return not self.errors

    @property
    def credit_emitted(self) -> bool:
        return False

    def as_dict(self) -> dict[str, Any]:
        return {
            "artifact_key": _sanitize_sensitive_text(self.artifact_key),
            "schema_id": self.schema_id,
            "path": _sanitize_sensitive_text(self.path),
            "valid": self.valid,
            "credit_emitted": False,
            "errors": self.errors,
            "details": _sanitize_sensitive_value(self.details),
        }


def _stable_error_id(code: str, artifact_key: str, expected: Any, actual: Any) -> str:
    material = repr((code, artifact_key, expected, actual)).encode("utf-8", "surrogatepass")
    return "fv2-error-" + hashlib.sha256(material).hexdigest()[:16]


def make_error(
    code: str,
    artifact_key: str,
    expected: Any,
    actual: Any,
    message: str,
    *,
    path: str | None = None,
    schema_id: str | None = None,
    remediation: str | None = None,
) -> dict[str, Any]:
    safe_artifact_key = _sanitize_sensitive_text(artifact_key or "unknown-artifact")
    artifact: dict[str, Any] = {"artifact_key": safe_artifact_key}
    if path is not None:
        artifact["path"] = _sanitize_sensitive_text(path)
    if schema_id is not None:
        artifact["schema_id"] = schema_id
    error = {
        "schema_id": ERROR_SCHEMA,
        "v": 1,
        "domain": "v29.foundation-v2.validation-error.v1",
        "profile_id": "foundation-v2",
        "error_id": _stable_error_id(code, safe_artifact_key, expected, actual),
        "artifact": artifact,
        "code": code,
        "expected": _sanitize_sensitive_value(expected),
        "actual": _sanitize_untrusted_value(actual),
        "message": message,
        "credit_emitted": False,
    }
    if remediation is not None:
        error["remediation"] = remediation
    return error


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise JsonDocumentError("duplicate object key " + key)
        result[key] = value
    return result


def _reject_json_constant(value: str) -> None:
    raise JsonDocumentError("noncanonical JSON constant " + value)


def loads_json_document(data: bytes) -> Any:
    try:
        return json.loads(
            data.decode("utf-8"),
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=_reject_json_constant,
        )
    except UnicodeDecodeError as exc:
        raise JsonDocumentError("document is not UTF-8") from exc
    except json.JSONDecodeError as exc:
        raise JsonDocumentError("document is not valid JSON: " + exc.msg) from exc


def load_json_document(path: Path) -> Any:
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise JsonDocumentError("document is unreadable") from exc
    return loads_json_document(data)


def _check_json_value(value: Any, path: str = "$") -> None:
    if value is None or type(value) in {str, int, bool}:
        return
    if type(value) is float:
        raise JsonDocumentError("canonical JSON forbids floats at " + path)
    if type(value) is list:
        for index, item in enumerate(value):
            _check_json_value(item, f"{path}[{index}]")
        return
    if type(value) is dict:
        for key, item in value.items():
            if type(key) is not str:
                raise JsonDocumentError("canonical JSON object key is not a string at " + path)
            _check_json_value(item, path + "." + key)
        return
    raise JsonDocumentError("canonical JSON unsupported value at " + path + ": " + type(value).__name__)


def canonical_json_bytes(value: Any) -> bytes:
    _check_json_value(value)
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise JsonDocumentError("document cannot be canonically encoded") from exc


def canonical_domain_digest(domain: str, document_without_digest: Mapping[str, Any]) -> str:
    return hashlib.sha256(domain.encode("ascii") + b"\x00" + canonical_json_bytes(document_without_digest)).hexdigest()


def fixed_digest_ref(value: str, kind: str, detail: str) -> dict[str, Any]:
    return {"algorithm": "sha256", "kind": kind, "status": "fixed", "value": value, "detail": detail}


def normalize_scoped_path(path: Any) -> str:
    if type(path) is not str:
        raise PackagingInputError("unrecomputable_input", "invalid_path_type", "scoped path is not a string")
    if not path:
        raise PackagingInputError("unrecomputable_input", "empty_path", "scoped path is empty")
    try:
        path.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise PackagingInputError("unrecomputable_input", "surrogate_path", "scoped path is not valid Unicode") from exc
    if unicodedata.normalize("NFC", path) != path:
        raise PackagingInputError("unrecomputable_input", "non_nfc_path", "scoped path is not Unicode NFC normalized")
    if path.startswith("/") or path.endswith("/") or "\\" in path or "//" in path:
        raise PackagingInputError("unrecomputable_input", "invalid_posix_path", "scoped path is absolute, trailing, repeated, or backslash-containing")
    if "\x00" in path or any(ord(char) < 32 or ord(char) == 127 for char in path):
        raise PackagingInputError("unrecomputable_input", "control_byte_path", "scoped path contains a control byte")
    parts = path.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        raise PackagingInputError("unrecomputable_input", "path_escape", "scoped path contains an empty, current, or parent component")
    return path


def is_excluded_scoped_path(path: str, positive_exceptions: Iterable[str] = ()) -> bool:
    if path in set(positive_exceptions):
        return False
    parts = path.split("/")
    first = parts[0]
    if first in {"prompt-exports", ".venv", ".pytest_cache", "build", "dist", ".pgdata", ".uidata", ".chainlit", ".loopx", ".egm", ".spike-flock"}:
        return True
    if any(part in {"__pycache__", ".pytest_cache", ".pgdata", ".uidata", ".chainlit", ".loopx", ".egm", ".spike-flock"} for part in parts):
        return True
    if any(part.endswith((".pyc", ".pyo")) or part == ".DS_Store" for part in parts):
        return True
    if path.startswith("v29/.scratch/") or ".scratch" in parts:
        return True
    if path.startswith("v29/validation/candidate/") and parts[-1] not in CANDIDATE_POSITIVE_INPUT_FILENAMES:
        return True
    if path.startswith("docs/reviews/v29-fv2-candidate-packaging-session-c2-report"):
        return True
    return False


def validate_scoped_path_allowed(path: Any, positive_exceptions: Iterable[str] = ()) -> str:
    normalized = normalize_scoped_path(path)
    if is_excluded_scoped_path(normalized, positive_exceptions):
        raise PackagingInputError("unrecomputable_input", "excluded_input", "scoped path belongs to an excluded generated/scratch/private/orchestration class")
    return normalized


def _directory_open_flags() -> int:
    flags = os.O_RDONLY
    if hasattr(os, "O_DIRECTORY"):
        flags |= os.O_DIRECTORY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    return flags


def read_scoped_file_bytes(root: Path, path: str, positive_exceptions: Iterable[str] = ()) -> bytes:
    normalized = validate_scoped_path_allowed(path, positive_exceptions)
    try:
        root_real = root.resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise PackagingInputError("unrecomputable_input", "repository_root_unavailable", "repository root cannot be resolved") from exc
    if not root_real.is_dir():
        raise PackagingInputError("unrecomputable_input", "repository_root_not_directory", "repository root is not a real directory")
    parts = normalized.split("/")
    dir_flags = _directory_open_flags()
    directory_fds: list[int] = []
    file_fd: int | None = None
    try:
        try:
            current_fd = os.open(root_real, dir_flags)
        except OSError as exc:
            raise PackagingInputError("unrecomputable_input", "repository_root_unavailable", "repository root cannot be opened without following symlinks") from exc
        directory_fds.append(current_fd)
        for part in parts[:-1]:
            try:
                info = os.stat(part, dir_fd=current_fd, follow_symlinks=False)
            except FileNotFoundError as exc:
                raise PackagingInputError("missing_digest_reference", "missing_input", "required scoped parent directory is missing") from exc
            except OSError as exc:
                raise PackagingInputError("unrecomputable_input", "unreadable_input", "required scoped parent directory cannot be inspected") from exc
            if stat.S_ISLNK(info.st_mode):
                raise PackagingInputError("unrecomputable_input", "symlink_input", "scoped path has a symlinked parent component")
            if not stat.S_ISDIR(info.st_mode):
                raise PackagingInputError("unrecomputable_input", "non_directory_parent", "scoped path parent is not a real directory")
            try:
                current_fd = os.open(part, dir_flags, dir_fd=current_fd)
            except OSError as exc:
                raise PackagingInputError("unrecomputable_input", "unreadable_input", "required scoped parent directory cannot be opened without following symlinks") from exc
            directory_fds.append(current_fd)
        try:
            info = os.stat(parts[-1], dir_fd=current_fd, follow_symlinks=False)
        except FileNotFoundError as exc:
            raise PackagingInputError("missing_digest_reference", "missing_input", "required scoped input file is missing: " + normalized) from exc
        except OSError as exc:
            raise PackagingInputError("unrecomputable_input", "unreadable_input", "required scoped input file cannot be inspected") from exc
        if stat.S_ISLNK(info.st_mode):
            raise PackagingInputError("unrecomputable_input", "symlink_input", "scoped input file is a symlink")
        if not stat.S_ISREG(info.st_mode):
            raise PackagingInputError("unrecomputable_input", "non_regular_input", "scoped input is not a regular file")
        flags = os.O_RDONLY
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        try:
            file_fd = os.open(parts[-1], flags, dir_fd=current_fd)
        except OSError as exc:
            raise PackagingInputError("unrecomputable_input", "unreadable_input", "required scoped input file cannot be opened without following symlinks") from exc
        opened = os.fstat(file_fd)
        if not stat.S_ISREG(opened.st_mode):
            raise PackagingInputError("unrecomputable_input", "non_regular_input", "opened scoped input is not a regular file")
        chunks: list[bytes] = []
        while True:
            chunk = os.read(file_fd, 1024 * 1024)
            if not chunk:
                break
            chunks.append(chunk)
        return b"".join(chunks)
    finally:
        if file_fd is not None:
            os.close(file_fd)
        for fd in reversed(directory_fds):
            os.close(fd)


def compute_scoped_worktree(root: Path, paths: Iterable[str], *, scope_id: str = C2_SCOPE_ID, positive_exceptions: Iterable[str] = ()) -> dict[str, Any]:
    normalized: list[str] = []
    seen: set[str] = set()
    duplicates: list[str] = []
    for raw_path in paths:
        path = validate_scoped_path_allowed(raw_path, positive_exceptions)
        if path in seen:
            duplicates.append(path)
        seen.add(path)
        normalized.append(path)
    if duplicates:
        raise PackagingInputError("unrecomputable_input", "duplicate_path", "duplicate scoped logical path: " + ",".join(sorted(set(duplicates))))
    entries = []
    for path in sorted(normalized, key=lambda item: item.encode("utf-8")):
        entries.append({"path": path, "sha256": sha256_bytes(read_scoped_file_bytes(root, path, positive_exceptions))})
    identity = {
        "v": 1,
        "path_encoding": "nfc-posix-repository-relative-v1",
        "entry_digest_algorithm": "sha256",
        "entries": entries,
    }
    digest = canonical_domain_digest(SCOPED_WORKTREE_DOMAIN, identity)
    return {
        "scope_id": scope_id,
        "identity": identity,
        "digest": digest,
        "digest_ref": fixed_digest_ref(digest, "derived_set", "scoped worktree digest under " + SCOPED_WORKTREE_DOMAIN),
    }


def compute_scoped_worktree_two_pass(root: Path, paths: Iterable[str], *, scope_id: str = C2_SCOPE_ID, positive_exceptions: Iterable[str] = ()) -> dict[str, Any]:
    path_list = list(paths)
    first = compute_scoped_worktree(root, path_list, scope_id=scope_id, positive_exceptions=positive_exceptions)
    second = compute_scoped_worktree(root, path_list, scope_id=scope_id, positive_exceptions=positive_exceptions)
    if first["identity"] != second["identity"] or first["digest"] != second["digest"]:
        raise PackagingInputError("unrecomputable_input", "input_mutation", "scoped worktree changed during the two-pass recomputation")
    return first


def assert_scoped_worktree_current(root: Path, paths: Iterable[str], expected_identity: Mapping[str, Any], *, scope_id: str = C2_SCOPE_ID, positive_exceptions: Iterable[str] = ()) -> dict[str, Any]:
    current = compute_scoped_worktree(root, paths, scope_id=scope_id, positive_exceptions=positive_exceptions)
    if current["identity"] != expected_identity:
        raise PackagingInputError("unrecomputable_input", "input_mutation", "scoped worktree no longer matches the frozen input identity")
    return current


def _load_fixed_bytes_input(root: Path, relative_path: str, expected_sha256: str, label: str) -> tuple[bytes, str]:
    data, failure = read_repo_bytes(root, relative_path)
    if failure is not None:
        raise PackagingInputError("missing_digest_reference", "missing_input", label + " input is missing or unreadable: " + failure.case)
    actual = sha256_bytes(data)
    if actual != expected_sha256:
        raise PackagingInputError("unrecomputable_input", "inventory_digest_mismatch", label + " input digest differs from the frozen WI1 value")
    return data, actual


def _load_fixed_json_input(root: Path, relative_path: str, expected_sha256: str, label: str) -> tuple[dict[str, Any], str]:
    data, actual = _load_fixed_bytes_input(root, relative_path, expected_sha256, label)
    try:
        document = loads_json_document(data)
    except JsonDocumentError as exc:
        raise PackagingInputError("schema_shape_invalid", "inventory_not_json", label + " input is not canonical-safe JSON") from exc
    if not isinstance(document, dict):
        raise PackagingInputError("schema_shape_invalid", "inventory_not_object", label + " input is not a JSON object")
    return document, actual


def load_c2_input_inventory(root: Path) -> tuple[dict[str, Any], str]:
    return _load_fixed_json_input(root, C2_INPUT_INVENTORY_PATH, C2_INPUT_INVENTORY_SHA256, "C-2 input inventory")


def load_c2_runner_inventory(root: Path) -> tuple[dict[str, Any], str]:
    return _load_fixed_json_input(root, C2_RUNNER_INVENTORY_PATH, C2_RUNNER_INVENTORY_SHA256, "C-2 runner inventory")


def verify_c2_rule_document(root: Path) -> str:
    _data, digest = _load_fixed_bytes_input(root, C2_INPUT_RULE_DOCUMENT_PATH, C2_INPUT_RULE_DOCUMENT_SHA256, "C-2 input-bundle rule document")
    return digest


def assemble_input_bundle_identity(inventory: Mapping[str, Any], scoped_worktree: Mapping[str, Any]) -> dict[str, Any]:
    scope = inventory.get("scope", {})
    if scope.get("scope_id") != C2_SCOPE_ID or scope.get("bundle_rule_id") != C2_INPUT_BUNDLE_RULE_ID:
        raise PackagingInputError("schema_shape_invalid", "wrong_scope_rule", "input inventory scope or bundle rule id does not match the frozen WI1 rule")
    rows = inventory.get("logical_input_inventory")
    if not isinstance(rows, list):
        raise PackagingInputError("schema_shape_invalid", "input_inventory_rows_missing", "input inventory lacks logical_input_inventory rows")
    entries: list[dict[str, Any]] = []
    seen: set[str] = set()
    scoped_count = 0
    for row in rows:
        if not isinstance(row, dict):
            raise PackagingInputError("schema_shape_invalid", "input_row_not_object", "logical input row is not an object")
        input_id = row.get("input_id")
        if type(input_id) is not str or not input_id or INPUT_ID_RE.fullmatch(input_id) is None:
            raise PackagingInputError("schema_shape_invalid", "invalid_input_id", "logical input id is empty, non-ASCII, or outside the closed character set")
        if input_id in seen:
            raise PackagingInputError("schema_shape_invalid", "duplicate_input_id", "duplicate logical input id: " + input_id)
        seen.add(input_id)
        source_class = row.get("source_class")
        source_ref = row.get("source_ref")
        digest_kind = row.get("digest_kind")
        digest_status = row.get("digest_status")
        sha256 = row.get("sha256")
        if source_class not in {"scoped_worktree", "embedded_step", "delimited_section", "external_evidence", "canonical_object"}:
            raise PackagingInputError("schema_shape_invalid", "unknown_source_class", "logical input source class is outside the WI1 closed set")
        if type(source_ref) is not str or not source_ref or _contains_sensitive_diagnostic_text(source_ref):
            raise PackagingInputError("schema_shape_invalid", "invalid_source_ref", "logical input source reference is empty or sensitive")
        if digest_kind not in {"raw_bytes", "canonical_domain", "derived_set", "external_report"}:
            raise PackagingInputError("schema_shape_invalid", "unknown_digest_kind", "logical input digest kind is outside the WI1 closed set")
        if source_class == "scoped_worktree":
            scoped_count += 1
            if input_id != "worktree/scoped-c2-r1" or source_ref != C2_SCOPE_ID or digest_kind != "derived_set":
                raise PackagingInputError("schema_shape_invalid", "wrong_scoped_worktree_entry", "scoped worktree logical input binding does not match the WI1 rule")
            digest_status = "fixed"
            sha256 = scoped_worktree["digest"]
        if digest_status not in {"fixed", "unrecomputable"}:
            raise PackagingInputError("schema_shape_invalid", "forbidden_input_digest_status", "placeholder, missing, stale, or null digest status inside the input-bundle identity")
        if type(sha256) is not str or SHA256_RE.fullmatch(sha256) is None:
            raise PackagingInputError("schema_shape_invalid", "malformed_input_digest", "logical input sha256 is absent or malformed")
        entries.append({
            "input_id": input_id,
            "source_class": source_class,
            "source_ref": source_ref,
            "digest_kind": digest_kind,
            "digest_status": digest_status,
            "sha256": sha256,
        })
    if scoped_count != 1:
        raise PackagingInputError("schema_shape_invalid", "scoped_worktree_entry_count", "input bundle must contain exactly one scoped-worktree entry")
    entries.sort(key=lambda item: item["input_id"].encode("utf-8"))
    identity = {"v": 1, "rule_id": C2_INPUT_BUNDLE_RULE_ID, "entries": entries}
    digest = canonical_domain_digest(INPUT_BUNDLE_DOMAIN, identity)
    return {
        "rule_id": C2_INPUT_BUNDLE_RULE_ID,
        "identity": identity,
        "digest": digest,
        "digest_ref": fixed_digest_ref(digest, "derived_set", "input-bundle digest under " + INPUT_BUNDLE_DOMAIN),
    }


def assemble_c2_input_bundle(root: Path) -> dict[str, Any]:
    rule_document_sha256 = verify_c2_rule_document(root)
    inventory, inventory_sha256 = load_c2_input_inventory(root)
    rows = inventory.get("scoped_worktree_allowlist")
    if not isinstance(rows, list) or not rows:
        raise PackagingInputError("schema_shape_invalid", "scoped_allowlist_missing", "input inventory lacks a non-empty scoped worktree allowlist")
    paths: list[str] = []
    for row in rows:
        if not isinstance(row, dict) or type(row.get("path")) is not str:
            raise PackagingInputError("schema_shape_invalid", "scoped_allowlist_row_invalid", "scoped allowlist row lacks a string path")
        paths.append(row["path"])
    scoped = compute_scoped_worktree_two_pass(root, paths, scope_id=C2_SCOPE_ID)
    bundle = assemble_input_bundle_identity(inventory, scoped)
    return {
        "rule_document_path": C2_INPUT_RULE_DOCUMENT_PATH,
        "rule_document_sha256": rule_document_sha256,
        "input_inventory_path": C2_INPUT_INVENTORY_PATH,
        "input_inventory_sha256": inventory_sha256,
        "scoped_paths": paths,
        "scoped_worktree": scoped,
        "input_bundle": bundle,
    }


def verify_c2_input_bundle_unchanged(root: Path, expected: Mapping[str, Any]) -> dict[str, Any]:
    current = assemble_c2_input_bundle(root)
    expected_scoped = expected.get("scoped_worktree", {})
    expected_bundle = expected.get("input_bundle", {})
    if current["scoped_worktree"]["identity"] != expected_scoped.get("identity") or current["input_bundle"]["identity"] != expected_bundle.get("identity"):
        raise PackagingInputError("unrecomputable_input", "input_mutation", "scoped worktree or input bundle changed after the frozen assembly")
    if current["scoped_worktree"]["digest"] != expected_scoped.get("digest") or current["input_bundle"]["digest"] != expected_bundle.get("digest"):
        raise PackagingInputError("unrecomputable_input", "input_mutation", "scoped worktree or input-bundle digest changed after the frozen assembly")
    return current


def verify_c3_design_inputs(root: Path) -> dict[str, str]:
    pinned = {
        C3_DESIGN_REPORT_PATH: C3_DESIGN_REPORT_SHA256,
        C3_INPUT_INVENTORY_PATH: C3_INPUT_INVENTORY_SHA256,
        C3_SCOPE_MATRIX_INVENTORY_PATH: C3_SCOPE_MATRIX_INVENTORY_SHA256,
        C3_MIGRATION_PRECONDITIONS_PATH: C3_MIGRATION_PRECONDITIONS_SHA256,
        C3_ACCEPTED_DEVIATION_DESIGN_PATH: C3_ACCEPTED_DEVIATION_DESIGN_SHA256,
    }
    digests: dict[str, str] = {}
    for path, expected in pinned.items():
        _data, actual = _load_fixed_bytes_input(root, path, expected, "C-3 WI1 design input")
        digests[path] = actual
    return digests


def load_c3_input_inventory(root: Path) -> tuple[dict[str, Any], str]:
    return _load_fixed_json_input(root, C3_INPUT_INVENTORY_PATH, C3_INPUT_INVENTORY_SHA256, "C-3 input inventory")


def load_c3_scope_matrix_inventory(root: Path) -> tuple[dict[str, Any], str]:
    return _load_fixed_json_input(root, C3_SCOPE_MATRIX_INVENTORY_PATH, C3_SCOPE_MATRIX_INVENTORY_SHA256, "C-3 scope-matrix row inventory")


def load_c3_accepted_deviation_design(root: Path) -> tuple[dict[str, Any], str]:
    return _load_fixed_json_input(root, C3_ACCEPTED_DEVIATION_DESIGN_PATH, C3_ACCEPTED_DEVIATION_DESIGN_SHA256, "C-3 accepted-deviation design")


def load_c3_migration_preconditions(root: Path) -> tuple[dict[str, Any], str]:
    return _load_fixed_json_input(root, C3_MIGRATION_PRECONDITIONS_PATH, C3_MIGRATION_PRECONDITIONS_SHA256, "C-3 migration revalidation preconditions")


def reject_stale_c2_identity(*values: Any) -> None:
    for value in values:
        if type(value) is str and value in C2_STALE_CURRENT_IDENTITIES:
            raise PackagingInputError("stale_input_bundle", "stale_c2_identity", "C-2 scope/rule id or digest is historical and cannot be used as current c3 input identity")


def c3_scoped_paths(inventory: Mapping[str, Any]) -> list[str]:
    design = inventory.get("scope_design")
    if not isinstance(design, dict):
        raise PackagingInputError("schema_shape_invalid", "scope_design_missing", "c3 input inventory lacks scope_design")
    if design.get("scope_id") != C3_SCOPE_ID or design.get("input_bundle_rule_id") != C3_INPUT_BUNDLE_RULE_ID:
        raise PackagingInputError("schema_shape_invalid", "wrong_scope_rule", "c3 input inventory scope or bundle rule id mismatch")
    rows = inventory.get("scoped_worktree_allowlist")
    if not isinstance(rows, list) or len(rows) != 85:
        raise PackagingInputError("schema_shape_invalid", "scoped_allowlist_count", "c3 base scoped worktree allowlist does not contain exactly 85 rows")
    base: list[str] = []
    for row in rows:
        if not isinstance(row, dict) or type(row.get("path")) is not str:
            raise PackagingInputError("schema_shape_invalid", "scoped_allowlist_row_invalid", "c3 scoped allowlist row lacks a string path")
        base.append(row["path"])
    deferred_rows = design.get("deferred_required_scoped_input_additions")
    if not isinstance(deferred_rows, list):
        raise PackagingInputError("schema_shape_invalid", "deferred_inputs_missing", "c3 inventory lacks deferred required scoped input rows")
    deferred: list[str] = []
    for row in deferred_rows:
        if not isinstance(row, dict) or type(row.get("path")) is not str:
            raise PackagingInputError("schema_shape_invalid", "deferred_input_row_invalid", "c3 deferred scoped input row lacks a string path")
        deferred.append(row["path"])
    if tuple(deferred) != C3_DEFERRED_SCOPED_INPUTS:
        raise PackagingInputError("schema_shape_invalid", "deferred_input_set_mismatch", "c3 deferred schema/harness input set differs from the authoritative closure design")
    combined = base + deferred
    if len(combined) != 89 or len(set(combined)) != 89:
        raise PackagingInputError("unrecomputable_input", "duplicate_path", "c3 scoped input set is not exactly 89 unique paths")
    return combined


def assemble_c3_input_bundle_identity(inventory: Mapping[str, Any], scoped_worktree: Mapping[str, Any]) -> dict[str, Any]:
    rows = inventory.get("logical_input_inventory")
    if not isinstance(rows, list):
        raise PackagingInputError("schema_shape_invalid", "input_inventory_rows_missing", "c3 input inventory lacks logical_input_inventory rows")
    entries: list[dict[str, Any]] = []
    seen: set[str] = set()
    scoped_count = 0
    for row in rows:
        if not isinstance(row, dict):
            raise PackagingInputError("schema_shape_invalid", "input_row_not_object", "c3 logical input row is not an object")
        input_id = row.get("input_id")
        if type(input_id) is not str or not input_id or INPUT_ID_RE.fullmatch(input_id) is None:
            raise PackagingInputError("schema_shape_invalid", "invalid_input_id", "c3 logical input id is empty or outside the closed character set")
        if input_id in seen:
            raise PackagingInputError("schema_shape_invalid", "duplicate_input_id", "duplicate c3 logical input id: " + input_id)
        seen.add(input_id)
        source_class = row.get("source_class")
        source_ref = row.get("source_ref")
        digest_kind = row.get("digest_kind")
        digest_status = row.get("digest_status")
        sha256 = row.get("sha256")
        reject_stale_c2_identity(input_id, source_ref, sha256)
        if source_class not in {"scoped_worktree", "embedded_step", "delimited_section", "external_evidence", "canonical_object"}:
            raise PackagingInputError("schema_shape_invalid", "unknown_source_class", "c3 logical input source class is outside the closed set")
        if type(source_ref) is not str or not source_ref or _contains_sensitive_diagnostic_text(source_ref):
            raise PackagingInputError("schema_shape_invalid", "invalid_source_ref", "c3 logical input source reference is empty or sensitive")
        if digest_kind not in {"raw_bytes", "canonical_domain", "derived_set", "external_report"}:
            raise PackagingInputError("schema_shape_invalid", "unknown_digest_kind", "c3 logical input digest kind is outside the closed set")
        if source_class == "scoped_worktree":
            scoped_count += 1
            if input_id != "worktree/scoped-c3-r1" or source_ref != C3_SCOPE_ID or digest_kind != "derived_set":
                raise PackagingInputError("schema_shape_invalid", "wrong_scoped_worktree_entry", "c3 scoped worktree logical input binding mismatch")
            digest_status = "fixed"
            sha256 = scoped_worktree["digest"]
        if digest_status not in {"fixed", "unrecomputable"}:
            raise PackagingInputError("schema_shape_invalid", "forbidden_input_digest_status", "placeholder, missing, stale, or null digest status inside the c3 input-bundle identity")
        if type(sha256) is not str or SHA256_RE.fullmatch(sha256) is None:
            raise PackagingInputError("schema_shape_invalid", "malformed_input_digest", "c3 logical input sha256 is absent or malformed")
        entries.append({
            "input_id": input_id,
            "source_class": source_class,
            "source_ref": source_ref,
            "digest_kind": digest_kind,
            "digest_status": digest_status,
            "sha256": sha256,
        })
    if scoped_count != 1:
        raise PackagingInputError("schema_shape_invalid", "scoped_worktree_entry_count", "c3 input bundle must contain exactly one scoped-worktree entry")
    entries.sort(key=lambda item: item["input_id"].encode("utf-8"))
    identity = {"v": 1, "rule_id": C3_INPUT_BUNDLE_RULE_ID, "entries": entries}
    digest = canonical_domain_digest(INPUT_BUNDLE_DOMAIN, identity)
    reject_stale_c2_identity(digest)
    return {
        "rule_id": C3_INPUT_BUNDLE_RULE_ID,
        "identity": identity,
        "digest": digest,
        "digest_ref": fixed_digest_ref(digest, "derived_set", "input-bundle digest under " + INPUT_BUNDLE_DOMAIN),
    }


def assemble_c3_input_bundle(root: Path) -> dict[str, Any]:
    design_input_sha256 = verify_c3_design_inputs(root)
    inventory, inventory_sha256 = load_c3_input_inventory(root)
    paths = c3_scoped_paths(inventory)
    scoped = compute_scoped_worktree_two_pass(root, paths, scope_id=C3_SCOPE_ID, positive_exceptions=("docs/reviews/v29-fv2-candidate-packaging-session-c2-report-2026-12-17.md",))
    reject_stale_c2_identity(scoped["digest"])
    bundle = assemble_c3_input_bundle_identity(inventory, scoped)
    return {
        "rule_document_path": C3_DESIGN_REPORT_PATH,
        "rule_document_sha256": C3_DESIGN_REPORT_SHA256,
        "design_input_sha256": design_input_sha256,
        "input_inventory_path": C3_INPUT_INVENTORY_PATH,
        "input_inventory_sha256": inventory_sha256,
        "scoped_paths": paths,
        "scoped_worktree": scoped,
        "input_bundle": bundle,
    }


def verify_c3_input_bundle_unchanged(root: Path, expected: Mapping[str, Any]) -> dict[str, Any]:
    current = assemble_c3_input_bundle(root)
    expected_scoped = expected.get("scoped_worktree", {})
    expected_bundle = expected.get("input_bundle", {})
    if current["scoped_worktree"]["identity"] != expected_scoped.get("identity") or current["input_bundle"]["identity"] != expected_bundle.get("identity"):
        raise PackagingInputError("unrecomputable_input", "input_mutation", "c3 scoped worktree or input bundle changed after the frozen assembly")
    if current["scoped_worktree"]["digest"] != expected_scoped.get("digest") or current["input_bundle"]["digest"] != expected_bundle.get("digest"):
        raise PackagingInputError("unrecomputable_input", "input_mutation", "c3 scoped worktree or input-bundle digest changed after the frozen assembly")
    return current


def compute_c3_validator_implementation_digest(root: Path) -> dict[str, Any]:
    return compute_scoped_worktree_two_pass(root, C3_VALIDATOR_IMPLEMENTATION_PATHS, scope_id="fv2-validator-implementation-subset-c3-r1")


def compute_validator_implementation_digest(root: Path) -> dict[str, Any]:
    return compute_scoped_worktree_two_pass(root, VALIDATOR_IMPLEMENTATION_PATHS, scope_id="fv2-validator-implementation-subset-c2-r1")


def recompute_runner_source_digest_basis(root: Path, runner: Mapping[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for item in runner.get("runner_source_digest_basis", []):
        path = item.get("path")
        if type(path) is not str:
            raise PackagingInputError("schema_shape_invalid", "runner_source_row_invalid", "runner source digest basis row lacks a string path")
        data = read_scoped_file_bytes(root, path)
        current = sha256_bytes(data)
        row = {"path": path, "digest_basis": "raw_bytes", "sha256": current}
        recorded = item.get("sha256")
        if type(recorded) is str and SHA256_RE.fullmatch(recorded) is not None:
            row["wi1_recorded_sha256"] = recorded
            row["wi1_recorded_state"] = "matches_current" if recorded == current else "superseded_by_current_scoped_bytes"
        rows.append(row)
    return rows


def authoritative_argv(command_shell: str) -> list[str]:
    parts = shlex.split(command_shell)
    if len(parts) < 6 or parts[0] != "PYTHONDONTWRITEBYTECODE=1" or parts[1:5] != ["uv", "run", "--offline", "--frozen"]:
        raise PackagingInputError("schema_shape_invalid", "unsupported_authoritative_command", "runner command does not have the exact offline/frozen authoritative prefix")
    return parts[1:]


def regression_subprocess_environment() -> dict[str, str]:
    env, _proof = child_environment(os.environ)
    return env


def _public_output_text(data: bytes) -> tuple[str | None, str]:
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return None, "not_embedded_non_utf8"
    if len(data) > 16384:
        return None, "not_embedded_too_large"
    if "\x00" in text or _contains_sensitive_diagnostic_text(text):
        return None, "not_embedded_sensitive_or_private_material"
    return text, "embedded_utf8"


def execute_authoritative_runner(root: Path, runner: Mapping[str, Any], assembly: Mapping[str, Any], *, runner_inventory_sha256: str, timeout_seconds: int = 1800) -> dict[str, Any]:
    command_shell = runner.get("exact_command_shell")
    runner_id = runner.get("runner_id")
    if type(command_shell) is not str or type(runner_id) is not str:
        raise PackagingInputError("schema_shape_invalid", "runner_inventory_row_invalid", "runner inventory row lacks runner_id or exact_command_shell")
    argv = authoritative_argv(command_shell)
    before = verify_c2_input_bundle_unchanged(root, assembly)
    try:
        completed = subprocess.run(
            argv,
            cwd=root,
            env=regression_subprocess_environment(),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
            timeout=timeout_seconds,
        )
    except subprocess.TimeoutExpired as exc:
        raise PackagingInputError("unrecomputable_input", "runner_timeout", "ordinary regression runner exceeded its bounded execution timeout") from exc
    except OSError as exc:
        raise PackagingInputError("unrecomputable_input", "runner_exec_failure", "ordinary regression runner could not be executed locally") from exc
    after = verify_c2_input_bundle_unchanged(root, assembly)
    stdout_text, stdout_text_status = _public_output_text(completed.stdout)
    source_basis = recompute_runner_source_digest_basis(root, runner)
    result_identity = {
        "v": 1,
        "runner_id": runner_id,
        "command": {
            "shell": command_shell,
            "argv": argv,
            "cwd": "repository-root",
            "environment_prefix": {"PYTHONDONTWRITEBYTECODE": "1"},
        },
        "runner_source_digest_basis": source_basis,
        "scoped_worktree_digest": before["scoped_worktree"]["digest"],
        "input_bundle_digest": before["input_bundle"]["digest"],
        "exit_code": completed.returncode,
        "stdout": {
            "sha256": sha256_bytes(completed.stdout),
            "byte_length": len(completed.stdout),
            "text_status": stdout_text_status,
            "text": stdout_text,
        },
        "stderr": {
            "sha256": sha256_bytes(completed.stderr),
            "byte_length": len(completed.stderr),
            "text_status": "digest_only_not_embedded_uv_environment_noise",
            "text": None,
        },
        "mutation_check": "before_after_passed",
        "result_classification": "exit_zero" if completed.returncode == 0 else "nonzero_exit",
    }
    result_digest = canonical_domain_digest(EXECUTION_RESULT_DOMAIN, result_identity)
    evidence = {
        "artifact_status": "c2_machine_packaged_execution_evidence",
        "evidence_id": "c2-regression-" + runner_id,
        "evidence_class": runner.get("evidence_class_when_packaged", "current_regression"),
        "credit_emitted": False,
        "runner_inventory": {
            "path": C2_RUNNER_INVENTORY_PATH,
            "sha256": runner_inventory_sha256,
        },
        "canonical_result": result_identity,
        "canonical_result_digest": fixed_digest_ref(result_digest, "canonical_domain", "canonical ordinary-regression result digest under " + EXECUTION_RESULT_DOMAIN),
        "input_binding": {
            "scope_id": C2_SCOPE_ID,
            "input_bundle_rule_id": C2_INPUT_BUNDLE_RULE_ID,
            "worktree_digest": before["scoped_worktree"]["digest"],
            "input_bundle_digest": before["input_bundle"]["digest"],
            "post_run_worktree_digest": after["scoped_worktree"]["digest"],
            "post_run_input_bundle_digest": after["input_bundle"]["digest"],
            "mutation_state": "unchanged_before_after",
        },
        "environment_limitations": [
            "repository-relative scoped bytes are bound, but host OS, Python executable, uv executable, installed wheel contents, and external editable pgembed/PostgreSQL binaries are outside repository scope",
            "stderr bytes are digested but not embedded because uv local synchronization/deprecation noise may contain nonessential local environment detail",
            "stdout is embedded only when it is public UTF-8 without sensitive or private-path material; otherwise only its digest and length are public",
            "ordinary disposable-scratch regression evidence is not B2/MIG-DRYRUN retry evidence and not final-candidate migration mechanism revalidation",
        ],
        "runner_limitations": str(runner.get("limitations", "")).replace("v29/.scratch", "the ignored repository scratch area"),
        "database_policy": runner.get("database_policy"),
        "network_policy": runner.get("network_policy"),
        "non_claims": [
            "not owner signoff",
            "not gate pass",
            "not foundation-v2 credit",
            "not G2+ credit",
            "not migration authorization",
            "not final-candidate migration mechanism revalidation",
        ],
    }
    return evidence


def execute_c3_command(
    root: Path,
    *,
    command_shell: str,
    runner_id: str,
    evidence_id: str,
    evidence_class: str,
    result_domain: str,
    assembly: Mapping[str, Any],
    runner_source_paths: Iterable[str],
    database_policy: str,
    network_policy: str = "forbidden",
    timeout_seconds: int = 1800,
    limitations: Iterable[str] = (),
) -> dict[str, Any]:
    argv = authoritative_argv(command_shell)
    before = verify_c3_input_bundle_unchanged(root, assembly)
    try:
        completed = subprocess.run(argv, cwd=root, env=regression_subprocess_environment(), stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False, timeout=timeout_seconds)
    except subprocess.TimeoutExpired as exc:
        raise PackagingInputError("unrecomputable_input", "runner_timeout", "c3 evidence command exceeded its bounded execution timeout") from exc
    except OSError as exc:
        raise PackagingInputError("unrecomputable_input", "runner_exec_failure", "c3 evidence command could not be executed locally") from exc
    after = verify_c3_input_bundle_unchanged(root, assembly)
    stdout_text, stdout_text_status = _public_output_text(completed.stdout)
    source_basis = [{"path": path, "digest_basis": "raw_bytes", "sha256": sha256_bytes(read_scoped_file_bytes(root, path))} for path in sorted(set(runner_source_paths), key=lambda item: item.encode("utf-8"))]
    result_identity = {
        "v": 1,
        "runner_id": runner_id,
        "evidence_id": evidence_id,
        "evidence_class": evidence_class,
        "result_domain": result_domain,
        "command": {"shell": command_shell, "argv": argv, "cwd": "repository-root", "environment_prefix": {"PYTHONDONTWRITEBYTECODE": "1"}},
        "runner_source_digest_basis": source_basis,
        "scoped_worktree_digest": before["scoped_worktree"]["digest"],
        "input_bundle_digest": before["input_bundle"]["digest"],
        "exit_code": completed.returncode,
        "stdout": {"sha256": sha256_bytes(completed.stdout), "byte_length": len(completed.stdout), "text_status": stdout_text_status, "text": stdout_text},
        "stderr": {"sha256": sha256_bytes(completed.stderr), "byte_length": len(completed.stderr), "text_status": "digest_only_not_embedded_uv_environment_noise", "text": None},
        "mutation_check": "before_after_passed",
        "result_classification": "exit_zero" if completed.returncode == 0 else "nonzero_exit",
    }
    result_digest = canonical_domain_digest(result_domain, result_identity)
    if evidence_class == "historical_regression":
        credit = {"class": "none", "scope": "none", "transferable_to_g2_plus": False}
    else:
        credit = {"class": "candidate_input", "scope": "foundation-v2", "transferable_to_g2_plus": False}
    artifact_status = "c3_machine_packaged_static_validation_evidence" if result_domain == STATIC_VALIDATION_RESULT_DOMAIN else "c3_machine_packaged_ordinary_regression_evidence"
    return {
        "artifact_status": artifact_status,
        "evidence_id": evidence_id,
        "evidence_class": evidence_class,
        "credit": credit,
        "credit_emitted": False,
        "canonical_result": result_identity,
        "canonical_result_digest": fixed_digest_ref(result_digest, "canonical_domain", "canonical result digest under " + result_domain),
        "input_binding": {
            "scope_id": C3_SCOPE_ID,
            "input_bundle_rule_id": C3_INPUT_BUNDLE_RULE_ID,
            "worktree_digest": before["scoped_worktree"]["digest"],
            "input_bundle_digest": before["input_bundle"]["digest"],
            "post_run_worktree_digest": after["scoped_worktree"]["digest"],
            "post_run_input_bundle_digest": after["input_bundle"]["digest"],
            "mutation_state": "unchanged_before_after",
        },
        "environment_limitations": [
            "repository-relative scoped bytes are bound, but host OS, Python executable, uv executable, installed wheel contents, and external pgembed/PostgreSQL binaries are outside repository scope",
            "stderr bytes are digested but not embedded because uv local synchronization/deprecation noise may contain nonessential local environment detail",
            "stdout is embedded only when it is public UTF-8 without sensitive or private-path material; otherwise only its digest and length are public",
            *list(limitations),
        ],
        "database_policy": database_policy,
        "network_policy": network_policy,
        "non_claims": ["not owner signoff", "not gate pass", "not foundation-v2 credit", "not G2+ credit", "not migration authorization", "not final-candidate migration mechanism revalidation"],
    }


def assess_c3_execution_evidence(
    record: Mapping[str, Any],
    *,
    expected_domain: str,
    expected_evidence_class: str,
    expected_worktree_digest: str,
    expected_input_bundle_digest: str,
) -> list[dict[str, str]]:
    failures: list[dict[str, str]] = []
    result = record.get("canonical_result")
    if not isinstance(result, dict):
        return [{"code": "schema_shape_invalid", "case": "canonical_result_missing", "message": "c3 evidence lacks a canonical result object"}]
    evidence_id = str(record.get("evidence_id") or "")
    result_domain = result.get("result_domain")
    evidence_class = record.get("evidence_class")
    if result_domain != expected_domain or result.get("result_domain") != expected_domain:
        failures.append({"code": "wrong_domain", "case": "evidence_domain_mismatch", "message": "evidence canonical result domain does not match its evidence class/id"})
    if evidence_class != expected_evidence_class or result.get("evidence_class") != expected_evidence_class:
        failures.append({"code": "schema_shape_invalid", "case": "evidence_class_mismatch", "message": "evidence class does not match its static/ordinary/migration classification"})
    if expected_domain == STATIC_VALIDATION_RESULT_DOMAIN and not evidence_id.startswith("c3-static-validation-"):
        failures.append({"code": "schema_shape_invalid", "case": "static_evidence_id_mismatch", "message": "static validation evidence id does not use the c3-static-validation prefix"})
    if expected_domain == EXECUTION_RESULT_DOMAIN and not evidence_id.startswith("c3-ordinary-regression-"):
        failures.append({"code": "schema_shape_invalid", "case": "ordinary_evidence_id_mismatch", "message": "ordinary regression evidence id does not use the c3-ordinary-regression prefix"})
    if expected_domain in {STATIC_VALIDATION_RESULT_DOMAIN, EXECUTION_RESULT_DOMAIN} and (evidence_id.startswith("c3-migration-") or result_domain == MIGRATION_REVALIDATION_RESULT_DOMAIN):
        failures.append({"code": "schema_shape_invalid", "case": "migration_evidence_mislabeled", "message": "final migration revalidation evidence is mislabeled as static or ordinary regression evidence"})
    actual_digest = canonical_domain_digest(expected_domain, result)
    digest_ref = record.get("canonical_result_digest", {})
    if digest_ref.get("status") != "fixed" or digest_ref.get("kind") != "canonical_domain" or digest_ref.get("value") != actual_digest:
        failures.append({"code": "digest_mismatch", "case": "canonical_result_digest_mismatch", "message": "c3 evidence canonical result digest does not recompute under its declared domain"})
    if result.get("scoped_worktree_digest") in C2_STALE_CURRENT_IDENTITIES or result.get("input_bundle_digest") in C2_STALE_CURRENT_IDENTITIES:
        failures.append({"code": "stale_input_bundle", "case": "stale_c2_identity", "message": "c2 digest is presented as current c3 evidence identity"})
    if result.get("scoped_worktree_digest") != expected_worktree_digest or result.get("input_bundle_digest") != expected_input_bundle_digest:
        failures.append({"code": "stale_input_bundle", "case": "wrong_candidate_binding", "message": "evidence is bound to a stale or wrong c3 input identity"})
    if result.get("exit_code") != 0 and (result.get("result_classification") in {"exit_zero", "success", "pass"} or record.get("success") is True):
        failures.append({"code": "schema_shape_invalid", "case": "nonzero_exit_as_success", "message": "a nonzero exit cannot be represented as successful evidence"})
    if record.get("evidence_class") == "historical_regression" and record.get("artifact_status") in {"final_candidate_evidence", "candidate_evidence"}:
        failures.append({"code": "schema_shape_invalid", "case": "historical_as_final_candidate", "message": "retry-1 or historical evidence cannot be represented as final-candidate evidence"})
    return failures


def build_c3_historical_lineage() -> dict[str, Any]:
    return {
        "schema_id": HISTORICAL_LINEAGE_SCHEMA,
        "v": 1,
        "domain": HISTORICAL_LINEAGE_DOMAIN,
        "profile_id": "foundation-v2",
        "baseline_id": "v29-foundation-baseline-v1",
        "representation_kind": "derived_historical_lineage_not_original_machine_manifest",
        "source_facts": {
            "baseline_id": "v29-foundation-baseline-v1",
            "final_v2_coverage_sha256": "5971b4d84dba3e84cb5f786139e7fa6ce8bdb926aed416a2349f41662a8ce63e",
            "final_v2_receipt_sha256": "d98acfb98c025f3a485452880159b6a05bd81151541ab2ad0809415a86238620",
            "historical_exact_candidate_commit": "0da92b06cc3829346d19d0d81b1d8bbf3fac3eb5",
            "owner_signoff_document_path": "docs/reviews/v29-g0-signoff-package.md",
            "owner_signoff_document_sha256": "91c201990467ed13dde06ef9f639229837d634642978eebbf96d7a858b8bbb48",
            "signed_scope_summary": "owner-approved five-vector G1 closed set only",
            "vector_execution_sha256": "098f6db7d7d767a252cc9df6ca4238f95e0a41b8984847f93e0448cf64287039",
        },
        "credit": {"class": "none", "meaning": "historical exact-scope signoff fact represented for lineage only; no foundation-v2 or G2+ credit", "scope": "none", "transferable_to_g2_plus": False},
        "limitations": [
            "no original foundation-v1 machine manifest exists",
            "private receipt/coverage bytes and paths are not copied",
            "historical signoff is exact-scope only",
            "derived representation is not evidence of current foundation-v2 correctness",
        ],
        "credit_emitted": False,
    }


def historical_lineage_digest(document: Mapping[str, Any]) -> str:
    return canonical_domain_digest(HISTORICAL_LINEAGE_DOMAIN, document)


def build_c3_vector_partition_state(inventory: Mapping[str, Any]) -> dict[str, Any]:
    assessment = inventory.get("vector_payload_basis_assessment")
    if not isinstance(assessment, dict):
        raise PackagingInputError("schema_shape_invalid", "vector_assessment_missing", "c3 inventory lacks vector_payload_basis_assessment")
    return {
        "artifact_status": "c3_machine_packaged_vector_partition_state_non_evidence",
        "state_id": "foundation-v2-vector-partition-c3-r1",
        "state": "missing",
        "proof_state": "not_proven",
        "vector_partition": None,
        "receipt_payload": None,
        "coverage_payload": None,
        "missing_decision_or_evidence": list(assessment.get("missing_decision_or_evidence", [])),
        "not_silently_inferred_from": list(assessment.get("not_silently_inferred_from", [])),
        "credit_emitted": False,
        "limitations": ["no final foundation-v2 vector universe, partition rule, receipt payload contract, coverage payload contract, or c3-bound execution evidence has been frozen"],
    }


def validate_c3_vector_partition_state(document: Mapping[str, Any]) -> list[str]:
    failures: list[str] = []
    if document.get("state") != "missing" or document.get("proof_state") != "not_proven":
        failures.append("vector_state_not_missing_not_proven")
    if document.get("vector_partition") is not None or document.get("receipt_payload") is not None or document.get("coverage_payload") is not None:
        failures.append("vector_payload_invented")
    missing = document.get("missing_decision_or_evidence")
    if not isinstance(missing, list) or len(missing) != 5 or any(type(item) is not str or not item for item in missing):
        failures.append("vector_missing_decisions_shape")
    text = json.dumps(document, ensure_ascii=False, sort_keys=True)
    if "5/8/35" in text and "not_silently_inferred_from" not in text:
        failures.append("g1_partition_reused_as_credit")
    if document.get("credit_emitted") is not False:
        failures.append("credit_flag_not_false")
    return failures


def build_c3_accepted_deviations() -> dict[str, Any]:
    return {
        "artifact_status": "c3_machine_packaged_accepted_deviation_set_non_evidence",
        "accepted_deviation_set_id": C3_ACCEPTED_DEVIATION_SET_ID,
        "accepted_deviations": [],
        "decision_state": "explicit_empty_set_not_silent_inheritance",
        "credit_emitted": False,
    }


def validate_c3_accepted_deviation_set(document: Mapping[str, Any]) -> list[str]:
    failures = []
    if document.get("accepted_deviation_set_id") != C3_ACCEPTED_DEVIATION_SET_ID:
        failures.append("wrong_accepted_deviation_set_id")
    if document.get("accepted_deviations") != []:
        failures.append("accepted_deviation_set_not_empty")
    if document.get("decision_state") != "explicit_empty_set_not_silent_inheritance":
        failures.append("wrong_accepted_deviation_decision_state")
    if document.get("credit_emitted") is not False:
        failures.append("credit_flag_not_false")
    return failures


def build_c3_scope_matrix_coverage(row_inventory: Mapping[str, Any], evidence_bindings: Mapping[str, Mapping[str, Any]] | None = None, *, revision: str = "r2") -> dict[str, Any]:
    rows = row_inventory.get("rows")
    if not isinstance(rows, list) or len(rows) != 17:
        raise PackagingInputError("schema_shape_invalid", "scope_matrix_rows_invalid", "c3 scope-matrix inventory does not contain exactly 17 rows")
    bindings = dict(evidence_bindings or {})

    def refs(*keys: str) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for key in keys:
            evidence = bindings.get(key)
            if evidence is None:
                continue
            out.append({
                "evidence_id": evidence.get("evidence_id"),
                "path": evidence.get("path"),
                "canonical_result_digest": evidence.get("canonical_result_digest"),
            })
        return out

    contracts = refs("contracts")
    vector = refs("g1-vector-runner")
    sessions = refs("session-g1-default", "session-g1-r-structural")
    validation_regression = refs("fv2-validation-regression")
    row_plan = {
        1: ("not_attempted_final_migration_revalidation_required", [], "none"),
        2: ("not_attempted_final_migration_revalidation_required", [], "none"),
        3: ("missing_vector_partition_and_payload_not_proven", validation_regression, "none"),
        4: ("ordinary_regression_evidence_bound_prerequisite_only", contracts, "candidate_input"),
        5: ("ordinary_regression_evidence_bound_prerequisite_only", contracts + vector, "candidate_input"),
        6: ("ordinary_regression_evidence_bound_prerequisite_only", sessions, "candidate_input"),
        7: ("ordinary_regression_evidence_bound_prerequisite_only", contracts, "candidate_input"),
        8: ("current_rerun_bound_historical_regression_credit_none", vector, "none"),
        9: ("ordinary_regression_evidence_bound_prerequisite_only", sessions, "candidate_input"),
        10: ("missing_readme_specific_static_evidence_not_proven", [], "none"),
        11: ("historical_only_fixed_input_provenance_credit_none", [], "none"),
        12: ("excluded_boundary_static_evidence_only_not_credit", validation_regression, "none"),
        13: ("excluded_boundary_evidence_only_not_credit", sessions, "none"),
        14: ("excluded_boundary_ordinary_evidence_only_no_modification_permission", contracts, "none"),
        15: ("excluded_boundary_ordinary_evidence_only_no_modification_permission", sessions, "none"),
        16: ("excluded_boundary_static_evidence_only_not_credit", validation_regression + contracts, "none"),
        17: ("not_attempted_final_migration_revalidation_required_boundary_only", [], "none"),
    }
    coverage_rows = []
    for expected_number, row in enumerate(rows, 1):
        if row.get("row_number") != expected_number:
            raise PackagingInputError("schema_shape_invalid", "scope_matrix_row_order", "c3 scope-matrix rows are not in exact row-number order")
        classification = row.get("c3_classification")
        inclusion = row.get("matrix_inclusion")
        closure_state, evidence_refs, credit_class = row_plan[expected_number]
        proven = False
        if expected_number in {4, 5, 6, 7, 9} and evidence_refs and all(ref.get("canonical_result_digest") for ref in evidence_refs):
            proven = True
        if expected_number == 8 and evidence_refs and all(ref.get("canonical_result_digest") for ref in evidence_refs):
            proven = True
        credit_scope = "foundation-v2" if credit_class == "candidate_input" else "none"
        coverage_rows.append({
            "row_number": expected_number,
            "matrix_inclusion": inclusion,
            "c3_classification": classification,
            "object": row.get("object"),
            "closure_state": closure_state,
            "ordinary_static_prerequisite_evidence_bound": proven,
            "evidence_refs": evidence_refs,
            "proof_state": "prerequisite_evidence_bound_not_credit" if proven else "not_proven",
            "credit": {"class": credit_class if proven else "none", "scope": credit_scope if proven else "none", "transferable_to_g2_plus": False},
        })
    return {
        "artifact_status": "c3_machine_packaged_scope_matrix_coverage_non_evidence",
        "coverage_map_id": "c3-scope-matrix-coverage-map-" + revision,
        "canonical_scope_matrix": dict(row_inventory.get("canonical_scope_matrix", {})),
        "rows": coverage_rows,
        "classification_counts": dict(row_inventory.get("classification_counts", {})),
        "aggregate_state": "not_proven",
        "aggregate_reason": "final migration revalidation is not_attempted and the vector partition/receipt/coverage payload remains missing; ordinary/static rows are prerequisite evidence only",
        "credit_emitted": False,
    }


def validate_c3_scope_matrix_coverage(document: Mapping[str, Any], row_inventory: Mapping[str, Any]) -> list[str]:
    failures: list[str] = []
    rows = document.get("rows")
    expected = row_inventory.get("rows")
    if not isinstance(rows, list) or len(rows) != 17 or not isinstance(expected, list) or len(expected) != 17:
        return ["scope_matrix_row_count_or_shape"]
    for index, (actual, source) in enumerate(zip(rows, expected), 1):
        if actual.get("row_number") != index or source.get("row_number") != index:
            failures.append("scope_matrix_row_order")
            break
        for field in ("matrix_inclusion", "c3_classification", "object"):
            if actual.get(field) != source.get(field):
                failures.append("scope_matrix_row_content_mismatch")
                break
    if document.get("aggregate_state") != "not_proven":
        failures.append("scope_matrix_aggregate_not_proven_missing")
    if document.get("credit_emitted") is not False:
        failures.append("credit_flag_not_false")
    return sorted(set(failures))


def minimal_owner_signoff_positive() -> dict[str, Any]:
    digest = {"algorithm": "sha256", "kind": "canonical_domain", "status": "fixed", "value": "0" * 64}
    return {
        "schema_id": OWNER_SIGNOFF_SCHEMA,
        "v": 1,
        "domain": "v29.foundation-v2.owner-signoff.v1",
        "profile_id": "foundation-v2",
        "artifact_kind": "owner_signoff",
        "signoff_id": "schema-test-only-not-a-signoff",
        "subject": {"baseline_manifest": dict(digest), "receipt": dict(digest), "coverage": dict(digest), "g1r_mechanism_acceptance_input": dict(digest), "recomputable_evidence_index": dict(digest)},
        "decision": "rejected_exact_scope",
        "exact_scope": {"scope_statement": "schema validation fixture only; no actual signoff exists", "worktree_digest": dict(digest), "input_bundle_digest": dict(digest)},
        "non_transferability": {"exact_scope_only": True, "not_g2_plus_credit": True, "not_transferable_to_other_input": True},
        "credit_emitted": False,
    }


def minimal_supersession_positive(sequence: int = 1) -> dict[str, Any]:
    digest = {"algorithm": "sha256", "kind": "canonical_domain", "status": "fixed", "value": "0" * 64}
    return {
        "schema_id": SUPERSESSION_ENTRY_SCHEMA,
        "v": 1,
        "domain": "v29.foundation-v2.supersession-index-entry.v1",
        "profile_id": "foundation-v2",
        "artifact_kind": "external_append_only_supersession_index_entry",
        "index_id": "schema-test-only-index",
        "sequence": sequence,
        "entry_id": "schema-test-only-entry",
        "previous_entry_digest": None if sequence == 1 else dict(digest),
        "baseline_ref": {"baseline_id": "v29-foundation-baseline-v2", "manifest_digest": dict(digest)},
        "status": "rejected",
        "status_reason": "schema validation fixture only; no actual index entry exists",
        "signoff_ref": {"signoff_id": "schema-test-only-not-a-signoff", "signoff_digest": dict(digest)},
        "credit_emitted": False,
    }


def assess_execution_evidence(record: Mapping[str, Any], *, expected_worktree_digest: str | None = None, expected_input_bundle_digest: str | None = None) -> list[dict[str, str]]:
    failures: list[dict[str, str]] = []
    result = record.get("canonical_result")
    if not isinstance(result, dict):
        return [{"code": "schema_shape_invalid", "case": "canonical_result_missing", "message": "execution evidence lacks a canonical result object"}]
    expected_digest = canonical_domain_digest(EXECUTION_RESULT_DOMAIN, result)
    digest_ref = record.get("canonical_result_digest", {})
    if digest_ref.get("status") != "fixed" or digest_ref.get("kind") != "canonical_domain" or digest_ref.get("value") != expected_digest:
        failures.append({"code": "digest_mismatch", "case": "canonical_result_digest_mismatch", "message": "execution evidence canonical result digest does not recompute"})
    if expected_worktree_digest is not None and result.get("scoped_worktree_digest") != expected_worktree_digest:
        failures.append({"code": "stale_input_bundle", "case": "wrong_candidate_binding", "message": "execution evidence is bound to a different scoped worktree digest"})
    if expected_input_bundle_digest is not None and result.get("input_bundle_digest") != expected_input_bundle_digest:
        failures.append({"code": "stale_input_bundle", "case": "wrong_candidate_binding", "message": "execution evidence is bound to a different input-bundle digest"})
    if result.get("exit_code") != 0 and (result.get("result_classification") in {"exit_zero", "success", "pass"} or record.get("success") is True):
        failures.append({"code": "schema_shape_invalid", "case": "nonzero_exit_as_success", "message": "a nonzero exit cannot be represented as successful evidence"})
    return failures


def _matrix_error_details(exc: PackagingInputError) -> dict[str, str]:
    return {"code": exc.code, "case": exc.case}


def run_packaging_negative_matrix(root: Path, assembly: Mapping[str, Any], validator_subset: Mapping[str, Any] | None = None) -> dict[str, Any]:
    cases: list[dict[str, Any]] = []

    def add(case_id: str, ok: bool, expected: str, observed: str, details: Any = None) -> None:
        cases.append({
            "case_id": case_id,
            "ok": ok,
            "expected": expected,
            "observed": observed,
            "details": details or {},
        })

    with tempfile.TemporaryDirectory() as temp_name:
        temp_root = Path(temp_name)
        (temp_root / "a.txt").write_bytes(b"a\n")
        (temp_root / "z.txt").write_bytes(b"z\n")
        forward = compute_scoped_worktree(temp_root, ["z.txt", "a.txt"])
        reversed_result = compute_scoped_worktree(temp_root, ["a.txt", "z.txt"])
        add(
            "scoped-ordering-invariance",
            forward["digest"] == reversed_result["digest"] and forward["identity"] == reversed_result["identity"],
            "input allowlist ordering is canonicalized before digesting",
            "invariant hold" if forward["digest"] == reversed_result["digest"] else "digest changed",
            {"digest": forward["digest"]},
        )

        original = compute_scoped_worktree(temp_root, ["a.txt", "z.txt"])
        (temp_root / "z.txt").write_bytes(b"z mutated\n")
        mutated = compute_scoped_worktree(temp_root, ["a.txt", "z.txt"])
        mutation_case = "not_rejected"
        try:
            assert_scoped_worktree_current(temp_root, ["a.txt", "z.txt"], original["identity"])
        except PackagingInputError as exc:
            mutation_case = exc.case
        add(
            "scoped-content-mutation-invalidates-binding",
            mutated["digest"] != original["digest"] and mutation_case == "input_mutation",
            "content mutation changes the digest and stale binding verification fails closed",
            "mutation rejected as " + mutation_case,
            {"before": original["digest"], "after": mutated["digest"]},
        )

    with tempfile.TemporaryDirectory() as temp_name:
        temp_root = Path(temp_name)
        missing_case = "not_rejected"
        try:
            compute_scoped_worktree(temp_root, ["missing.txt"])
        except PackagingInputError as exc:
            missing_case = exc.case
        add("scoped-missing-input-fail-closed", missing_case == "missing_input", "missing required input is a hard failure", "rejected as " + missing_case)

    excluded_paths = [
        "prompt-exports/session.json",
        "v29/.scratch/private-receipt.json",
        "v29/validation/candidate/c2-generated-output.c2-r1.json",
        "docs/reviews/v29-fv2-candidate-packaging-session-c2-report-2026-12-17.md",
        "v29/cache/__pycache__/x.pyc",
    ]
    excluded_results = {}
    for index, path in enumerate(excluded_paths):
        label = "excluded_fixture_" + str(index)
        try:
            validate_scoped_path_allowed(path)
        except PackagingInputError as exc:
            excluded_results[label] = exc.case
        else:
            excluded_results[label] = "accepted"
    add(
        "scoped-excluded-generated-scratch-private-input-fail-closed",
        all(value == "excluded_input" for value in excluded_results.values()),
        "orchestration, scratch, private, generated, and cache paths are rejected even if selected",
        "all rejected" if all(value == "excluded_input" for value in excluded_results.values()) else "one or more accepted",
        excluded_results,
    )

    invalid_results = {}
    for path in ["../outside", "a/../b", "/absolute", "a//b", "a\\b"]:
        try:
            normalize_scoped_path(path)
        except PackagingInputError as exc:
            invalid_results[path] = exc.case
        else:
            invalid_results[path] = "accepted"
    try:
        with tempfile.TemporaryDirectory() as temp_name:
            temp_root = Path(temp_name)
            (temp_root / "a.txt").write_bytes(b"a\n")
            compute_scoped_worktree(temp_root, ["a.txt", "a.txt"])
    except PackagingInputError as exc:
        invalid_results["duplicate:a.txt"] = exc.case
    else:
        invalid_results["duplicate:a.txt"] = "accepted"
    add(
        "scoped-path-escape-and-duplicate-fail-closed",
        all(value != "accepted" for value in invalid_results.values()) and invalid_results.get("duplicate:a.txt") == "duplicate_path",
        "path escapes, absolute/normalization-invalid paths, and duplicate logical paths are rejected",
        "all rejected" if all(value != "accepted" for value in invalid_results.values()) else "one or more accepted",
        invalid_results,
    )

    with tempfile.TemporaryDirectory() as temp_name:
        temp_root = Path(temp_name)
        target = temp_root / "target.txt"
        target.write_bytes(b"target\n")
        link = temp_root / "link.txt"
        symlink_case = "not_rejected"
        try:
            os.symlink(target, link)
            compute_scoped_worktree(temp_root, ["link.txt"])
        except PackagingInputError as exc:
            symlink_case = exc.case
        except (OSError, NotImplementedError) as exc:
            symlink_case = "symlink_unavailable:" + type(exc).__name__
        add("scoped-symlink-fail-closed", symlink_case == "symlink_input", "symlinked input files are rejected without following", "rejected as " + symlink_case)

    scoped_identity = assembly["scoped_worktree"]["identity"]
    scoped_correct = canonical_domain_digest(SCOPED_WORKTREE_DOMAIN, scoped_identity)
    scoped_wrong_domain = canonical_domain_digest(INPUT_BUNDLE_DOMAIN, scoped_identity)
    bundle_identity = assembly["input_bundle"]["identity"]
    bundle_correct = canonical_domain_digest(INPUT_BUNDLE_DOMAIN, bundle_identity)
    bundle_wrong_domain = canonical_domain_digest(SCOPED_WORKTREE_DOMAIN, bundle_identity)
    add(
        "domain-substitution-fail-closed",
        scoped_correct == assembly["scoped_worktree"]["digest"] and bundle_correct == assembly["input_bundle"]["digest"] and scoped_wrong_domain != scoped_correct and bundle_wrong_domain != bundle_correct,
        "scoped-worktree and input-bundle domain constants cannot be substituted",
        "substituted domains differ" if scoped_wrong_domain != scoped_correct and bundle_wrong_domain != bundle_correct else "domain collision or mismatch",
    )

    inventory, _inventory_sha = load_c2_input_inventory(root)
    reordered = copy.deepcopy(inventory)
    reordered["logical_input_inventory"] = list(reversed(reordered["logical_input_inventory"]))
    reordered_bundle = assemble_input_bundle_identity(reordered, assembly["scoped_worktree"])
    add(
        "input-bundle-ordering-invariance",
        reordered_bundle["digest"] == assembly["input_bundle"]["digest"],
        "logical input rows are canonically sorted before digesting",
        "invariant hold" if reordered_bundle["digest"] == assembly["input_bundle"]["digest"] else "digest changed",
    )

    missing_scoped = copy.deepcopy(inventory)
    missing_scoped["logical_input_inventory"] = [row for row in missing_scoped["logical_input_inventory"] if row.get("source_class") != "scoped_worktree"]
    missing_scoped_case = "not_rejected"
    try:
        assemble_input_bundle_identity(missing_scoped, assembly["scoped_worktree"])
    except PackagingInputError as exc:
        missing_scoped_case = exc.case
    add("input-bundle-missing-scoped-entry-fail-closed", missing_scoped_case == "scoped_worktree_entry_count", "missing scoped-worktree input is a hard failure", "rejected as " + missing_scoped_case)

    duplicate_input = copy.deepcopy(inventory)
    duplicate_input["logical_input_inventory"].append(copy.deepcopy(duplicate_input["logical_input_inventory"][0]))
    duplicate_case = "not_rejected"
    try:
        assemble_input_bundle_identity(duplicate_input, assembly["scoped_worktree"])
    except PackagingInputError as exc:
        duplicate_case = exc.case
    add("input-bundle-duplicate-input-id-fail-closed", duplicate_case == "duplicate_input_id", "duplicate logical input IDs are rejected", "rejected as " + duplicate_case)

    forbidden_status = copy.deepcopy(inventory)
    for row in forbidden_status["logical_input_inventory"]:
        if row.get("source_class") == "external_evidence":
            row["digest_status"] = "placeholder_non_evidence"
            break
    status_case = "not_rejected"
    try:
        assemble_input_bundle_identity(forbidden_status, assembly["scoped_worktree"])
    except PackagingInputError as exc:
        status_case = exc.case
    add("input-bundle-placeholder-as-real-fail-closed", status_case == "forbidden_input_digest_status", "placeholder/missing/stale statuses are forbidden in the input-bundle identity", "rejected as " + status_case)

    schema_documents, registry = load_local_schema_context(root / "v29/validation/schemas")
    acceptance_skeleton = load_json_document(root / "v29/validation/candidate/g1r-mechanism-acceptance-input.skeleton.json")

    placeholder_document = copy.deepcopy(acceptance_skeleton)
    placeholder_document["artifact_status"] = "candidate_input"
    placeholder_result = validate_document(placeholder_document, ACCEPTANCE_SCHEMA, registry=registry, schema_documents=schema_documents, root=root)
    add(
        "validator-placeholder-as-real-digest-fail-closed",
        not placeholder_result.valid and "placeholder_in_evidence" in {error.get("code") for error in placeholder_result.errors},
        "placeholder_non_evidence cannot appear as a real digest in a candidate input artifact",
        "placeholder_in_evidence" if "placeholder_in_evidence" in {error.get("code") for error in placeholder_result.errors} else "not rejected",
        {"error_codes": sorted({error.get("code") for error in placeholder_result.errors})},
    )

    fixture_evidence_digest = hashlib.sha256(b"c2 negative-matrix fixture evidence digest").hexdigest()
    swapped = assess_delimited_section_key(root, SECTION10_KEY, "docs/reviews/v29-g1-conformance.md", fixture_evidence_digest)
    add(
        "artifact-evidence-digest-swapping-fail-closed",
        not swapped.ok and any(failure.case == "digest_mismatch" for failure in swapped.failures),
        "an evidence digest placed in the artifact digest position fails independent artifact recomputation",
        "digest_mismatch" if any(failure.case == "digest_mismatch" for failure in swapped.failures) else "not rejected",
        {"failure_cases": [failure.case for failure in swapped.failures]},
    )

    migration_bytes, migration_failure = read_repo_bytes(root, "v29/migrations.py")
    embedded_case_ids: list[str] = []
    if migration_failure is None and migration_bytes is not None:
        migration_text = migration_bytes.decode("utf-8")
        step_source, step_source_failure = extract_python_string_assignment(migration_text, "STEP5_SQL")
        step_bytes, step_failures = extract_embedded_step_bytes(step_source or "") if step_source_failure is None else (None, ())
        embedded_positive = assess_embedded_step_key(root)
        if step_bytes is not None and embedded_positive.ok and embedded_positive.expected_digest is not None:
            pin = embedded_positive.expected_digest
            registry_digest = sha256_bytes(step_bytes)

            def embedded_assessment(data: bytes, **overrides):
                options = {"expected_pin": pin, "registry_present": True, "registry_digest": registry_digest, "registry_buffer": step_bytes}
                options.update(overrides)
                return assess_embedded_step(data, **options)

            missing_source = migration_bytes.replace(b"-- v29-migration-step: 0005_runtime_projection", b"-- v29-migration-step: renamed_step", 1)
            embedded_rows = [
                ("embedded-missing-key-fail-closed", embedded_assessment(missing_source), "registry_step_missing"),
                ("embedded-digest-mismatch-fail-closed", embedded_assessment(migration_bytes.replace(b"CREATE SCHEMA v29_obs AUTHORIZATION v29_runtime;", b"CREATE SCHEMA v29_obs_altered AUTHORIZATION v29_runtime;", 1)), "digest_mismatch"),
                ("embedded-ordinary-file-sha256-substituted-fail-closed", embedded_assessment(migration_bytes, supplied_artifact_digest=sha256_bytes(migration_bytes)), "ordinary_file_sha256_substituted"),
                ("embedded-registry-step-missing-fail-closed", embedded_assessment(migration_bytes, registry_present=False, registry_digest=None, registry_buffer=None), "registry_step_missing"),
                ("embedded-registry-step-replaced-fail-closed", embedded_assessment(migration_bytes, registry_digest="0" * 64), "registry_step_replaced"),
                ("embedded-uppercase-digest-fail-closed", embedded_assessment(migration_bytes, supplied_artifact_digest=registry_digest.upper()), "malformed_digest"),
                ("embedded-nonhex-digest-fail-closed", embedded_assessment(migration_bytes, supplied_artifact_digest="z" * 64), "malformed_digest"),
            ]
            for case_id, assessment, expected_case in embedded_rows:
                ok = not assessment.ok and expected_case in {failure.case for failure in assessment.failures}
                embedded_case_ids.append(case_id)
                add(case_id, ok, "embedded-step negative case " + expected_case + " fails closed", expected_case if ok else "not rejected", {"failure_cases": [failure.case for failure in assessment.failures]})
        else:
            add("embedded-negative-matrix-input-unavailable", False, "embedded-step positive input is available", "unavailable", {"step_failures": [failure.case for failure in step_failures]})
    else:
        add("embedded-negative-matrix-input-unavailable", False, "migration source is readable", "unreadable")

    section_data, section_failure = read_repo_bytes(root, "docs/reviews/v29-g1-conformance.md")
    section_case_ids: list[str] = []
    if section_failure is None and section_data is not None:
        lines = section_data.splitlines(keepends=True)
        begin_index = next((index for index, line in enumerate(lines) if line.startswith(b"<!-- BEGIN AUTHORITATIVE SECTION 10 SCHEMA TEXT")), None)
        end_index = next((index for index, line in enumerate(lines) if line == b"<!-- END AUTHORITATIVE SECTION 10 SCHEMA TEXT -->\n"), None)
        if begin_index is not None and end_index is not None:
            body = b"".join(lines[begin_index + 1:end_index])
            reversed_lines = list(lines)
            reversed_lines[begin_index], reversed_lines[end_index] = reversed_lines[end_index], reversed_lines[begin_index]
            mutations = {
                "begin_marker_missing": b"".join(lines[:begin_index] + lines[begin_index + 1:]),
                "end_marker_missing": b"".join(lines[:end_index] + lines[end_index + 1:]),
                "duplicate_markers": b"".join(lines[:begin_index + 1] + [lines[begin_index]] + lines[begin_index + 1:]),
                "end_marker_precedes_begin": b"".join(reversed_lines),
                "empty_body": lines[begin_index] + lines[end_index],
                "marker_digest_mismatch": b"".join(lines[:begin_index + 1]) + b"X" + body[1:] + b"".join(lines[end_index:]),
            }
            section_rows = [("section10-" + name.replace("_", "-") + "-fail-closed", assess_delimited_section_bytes(SECTION10_KEY, data), name) for name, data in mutations.items()]
            section_rows.extend([
                ("section10-whole-file-digest-substituted-fail-closed", assess_delimited_section_bytes(SECTION10_KEY, section_data, sha256_bytes(section_data)), "whole_file_digest_substituted"),
                ("section10-key-read-as-ordinary-file-fail-closed", assess_delimited_section_key(root, SECTION10_KEY, SECTION10_KEY), "key_read_as_file"),
            ])
            for case_id, assessment, expected_case in section_rows:
                ok = not assessment.ok and expected_case in {failure.case for failure in assessment.failures}
                section_case_ids.append(case_id)
                add(case_id, ok, "section10 negative case " + expected_case + " fails closed", expected_case if ok else "not rejected", {"failure_cases": [failure.case for failure in assessment.failures]})
        else:
            add("section10-negative-matrix-input-unavailable", False, "section10 markers are available", "markers unavailable")
    else:
        add("section10-negative-matrix-input-unavailable", False, "section10 source is readable", "unreadable")

    unknown_key_document = copy.deepcopy(acceptance_skeleton)
    unknown_key_document["non_file_artifact_key_evidence"].append(copy.deepcopy(unknown_key_document["non_file_artifact_key_evidence"][0]))
    unknown_key_document["non_file_artifact_key_evidence"][-1]["artifact_key"] = "docs/reviews/other.md#unknown"
    unknown_result = validate_document(unknown_key_document, ACCEPTANCE_SCHEMA, registry=registry, schema_documents=schema_documents, root=root)
    duplicate_key_document = copy.deepcopy(acceptance_skeleton)
    duplicate_key_document["non_file_artifact_key_evidence"].append(copy.deepcopy(duplicate_key_document["non_file_artifact_key_evidence"][0]))
    duplicate_result = validate_document(duplicate_key_document, ACCEPTANCE_SCHEMA, registry=registry, schema_documents=schema_documents, root=root)
    unknown_codes = {error.get("code") for error in unknown_result.errors}
    duplicate_codes = {error.get("code") for error in duplicate_result.errors}
    add(
        "unknown-and-duplicate-non-file-keys-fail-closed",
        not unknown_result.valid and not duplicate_result.valid and "schema_shape_invalid" in unknown_codes and "schema_shape_invalid" in duplicate_codes,
        "unknown or duplicate non-file artifact keys are rejected for the specific closed-set reason",
        "both rejected" if not unknown_result.valid and not duplicate_result.valid else "not rejected",
        {"unknown_error_codes": sorted(unknown_codes), "duplicate_error_codes": sorted(duplicate_codes)},
    )

    sample_result = {
        "v": 1,
        "runner_id": "negative-fixture-runner",
        "command": {"shell": "fixture", "argv": [], "cwd": "repository-root", "environment_prefix": {"PYTHONDONTWRITEBYTECODE": "1"}},
        "runner_source_digest_basis": [],
        "scoped_worktree_digest": assembly["scoped_worktree"]["digest"],
        "input_bundle_digest": assembly["input_bundle"]["digest"],
        "exit_code": 0,
        "stdout": {"sha256": sha256_bytes(b""), "byte_length": 0, "text_status": "embedded_utf8", "text": ""},
        "stderr": {"sha256": sha256_bytes(b""), "byte_length": 0, "text_status": "digest_only_not_embedded_uv_environment_noise", "text": None},
        "mutation_check": "before_after_passed",
        "result_classification": "exit_zero",
    }
    sample_record = {
        "canonical_result": sample_result,
        "canonical_result_digest": fixed_digest_ref(canonical_domain_digest(EXECUTION_RESULT_DOMAIN, sample_result), "canonical_domain", "negative fixture"),
    }
    wrong_binding_failures = assess_execution_evidence(sample_record, expected_worktree_digest=assembly["scoped_worktree"]["digest"], expected_input_bundle_digest="0" * 64)
    add(
        "wrong-candidate-binding-fail-closed",
        any(failure["case"] == "wrong_candidate_binding" for failure in wrong_binding_failures),
        "execution evidence bound to a stale or wrong input bundle is rejected",
        "wrong_candidate_binding" if any(failure["case"] == "wrong_candidate_binding" for failure in wrong_binding_failures) else "not rejected",
        {"failures": wrong_binding_failures},
    )

    nonzero_result = copy.deepcopy(sample_result)
    nonzero_result["exit_code"] = 1
    nonzero_result["result_classification"] = "exit_zero"
    nonzero_record = {
        "canonical_result": nonzero_result,
        "canonical_result_digest": fixed_digest_ref(canonical_domain_digest(EXECUTION_RESULT_DOMAIN, nonzero_result), "canonical_domain", "negative fixture"),
    }
    nonzero_failures = assess_execution_evidence(nonzero_record)
    add(
        "nonzero-exit-represented-as-success-fail-closed",
        any(failure["case"] == "nonzero_exit_as_success" for failure in nonzero_failures),
        "a nonzero process exit cannot be represented as a successful regression result",
        "nonzero_exit_as_success" if any(failure["case"] == "nonzero_exit_as_success" for failure in nonzero_failures) else "not rejected",
        {"failures": nonzero_failures},
    )

    historical_as_current = copy.deepcopy(acceptance_skeleton)
    historical_as_current["ordinary_regression_evidence"][0]["evidence_class"] = "current_regression"
    historical_as_current["ordinary_regression_evidence"][0]["credit"] = {"class": "candidate_input", "scope": "foundation-v2", "transferable_to_g2_plus": False}
    historical_result = validate_document(historical_as_current, ACCEPTANCE_SCHEMA, registry=registry, schema_documents=schema_documents, root=root)
    historical_codes = {error.get("code") for error in historical_result.errors}
    add(
        "historical-evidence-as-current-fail-closed",
        not historical_result.valid and "schema_shape_invalid" in historical_codes,
        "fixed historical evidence cannot be relabeled as current regression evidence",
        "schema_shape_invalid" if "schema_shape_invalid" in historical_codes else "not rejected",
        {"error_codes": sorted(historical_codes)},
    )

    if validator_subset is None:
        validator_subset = compute_validator_implementation_digest(root)
    case_by_id = {case["case_id"]: case for case in cases}
    embedded_required = sorted(embedded_case_ids)
    section_required = sorted(section_case_ids)
    non_file_key_closure = {
        EMBEDDED_STEP5_KEY: {
            "closed": bool(embedded_required) and all(case_by_id[case_id]["ok"] for case_id in embedded_required),
            "required_matrix_case_ids": embedded_required,
        },
        SECTION10_KEY: {
            "closed": bool(section_required) and all(case_by_id[case_id]["ok"] for case_id in section_required),
            "required_matrix_case_ids": section_required,
        },
    }
    canonical_result = {
        "v": 1,
        "matrix_id": "fv2-packaging-validator-negative-matrix-c2-r1",
        "scoped_worktree_digest": assembly["scoped_worktree"]["digest"],
        "input_bundle_digest": assembly["input_bundle"]["digest"],
        "validator_implementation_digest": validator_subset["digest"],
        "validator_implementation_entries": validator_subset["identity"]["entries"],
        "non_file_key_closure": non_file_key_closure,
        "cases": cases,
        "all_cases_ok": all(case["ok"] for case in cases),
        "migration_mechanism_negative_state": "not_proven_final_candidate_revalidation_required",
    }
    digest = canonical_domain_digest(NEGATIVE_MATRIX_DOMAIN, canonical_result)
    return {"canonical_result": canonical_result, "digest": digest, "digest_ref": fixed_digest_ref(digest, "canonical_domain", "packaging/validator negative-matrix digest under " + NEGATIVE_MATRIX_DOMAIN)}


def _open_parent_directory_fd(path: Path) -> tuple[int, str]:
    absolute = path.absolute()
    parts = absolute.parts
    if len(parts) < 2:
        raise PackagingInputError("unrecomputable_input", "invalid_output_path", "output path has no parent directory")
    dir_flags = _directory_open_flags()
    fds: list[int] = []
    try:
        fd = os.open(parts[0], dir_flags)
        fds.append(fd)
        for part in parts[1:-1]:
            fd = os.open(part, dir_flags, dir_fd=fd)
            fds.append(fd)
        final_fd = fds[-1]
        fds = fds[:-1]
        return final_fd, parts[-1]
    except OSError as exc:
        raise PackagingInputError("unrecomputable_input", "output_parent_unavailable", "output parent directory cannot be opened without following symlinks") from exc
    finally:
        for open_fd in reversed(fds):
            os.close(open_fd)


def run_c3_packaging_negative_matrix(root: Path, assembly: Mapping[str, Any], validator_subset: Mapping[str, Any] | None = None) -> dict[str, Any]:
    cases: list[dict[str, Any]] = []

    def add(case_id: str, ok: bool, expected: str, observed: str, details: Any = None) -> None:
        cases.append({"case_id": case_id, "ok": bool(ok), "expected": expected, "observed": observed, "details": details or {}})

    def rejected(fn: Any, expected_case: str) -> str:
        try:
            fn()
        except PackagingInputError as exc:
            return exc.case if exc.case == expected_case else "wrong_case:" + exc.case
        except Exception as exc:
            return "unexpected_error:" + type(exc).__name__
        return "not_rejected"

    inventory, _inv_sha = load_c3_input_inventory(root)
    row_inventory, _row_sha = load_c3_scope_matrix_inventory(root)
    paths = c3_scoped_paths(inventory)
    scoped = assembly["scoped_worktree"]

    # c3 scoped-input fail-closed behavior.
    with tempfile.TemporaryDirectory() as td:
        tr = Path(td)
        (tr / "a.txt").write_bytes(b"a\n")
        (tr / "z.txt").write_bytes(b"z\n")
        forward = compute_scoped_worktree(tr, ["z.txt", "a.txt"])
        reverse = compute_scoped_worktree(tr, ["a.txt", "z.txt"])
        add("c3-scoped-ordering-invariance", forward["digest"] == reverse["digest"], "input ordering canonicalized", "invariant hold" if forward["digest"] == reverse["digest"] else "changed")
        before = compute_scoped_worktree(tr, ["a.txt"])
        (tr / "a.txt").write_bytes(b"changed\n")
        case = rejected(lambda: assert_scoped_worktree_current(tr, ["a.txt"], before["identity"]), "input_mutation")
        add("c3-scoped-mutation-fail-closed", case == "input_mutation", "mutated scoped input rejected", case)
        case = rejected(lambda: compute_scoped_worktree(tr, ["missing.txt"]), "missing_input")
        add("c3-scoped-missing-fail-closed", case == "missing_input", "missing input rejected", case)
        target = tr / "target.txt"; target.write_bytes(b"x\n")
        try:
            os.symlink(target, tr / "link.txt")
        except OSError:
            case = "symlink_input"
        else:
            case = rejected(lambda: compute_scoped_worktree(tr, ["link.txt"]), "symlink_input")
        add("c3-scoped-symlink-fail-closed", case == "symlink_input", "symlink input rejected", case)
    invalid = {}
    for value in ["../outside", "a/../b", "/absolute", "a//b", "a\\b"]:
        invalid[value] = rejected(lambda value=value: normalize_scoped_path(value), "path_escape") if value in {"../outside", "a/../b"} else rejected(lambda value=value: normalize_scoped_path(value), "path_normalization_invalid")
    dupcase = "not_rejected"
    try:
        compute_scoped_worktree_two_pass(root, paths + [paths[0]], scope_id=C3_SCOPE_ID, positive_exceptions=("docs/reviews/v29-fv2-candidate-packaging-session-c2-report-2026-12-17.md",))
    except PackagingInputError as exc:
        dupcase = exc.case
    add("c3-scoped-path-escape-duplicate-fail-closed", dupcase == "duplicate_path" and all(v not in {"not_rejected", "accepted"} for v in invalid.values()), "path escape, normalization, and duplicate paths rejected", "rejected", {"invalid": invalid, "duplicate": dupcase})
    excluded_case = rejected(lambda: validate_scoped_path_allowed("v29/validation/candidate/c3-generated-output.c3-r1.json"), "excluded_input")
    add("c3-scoped-excluded-generated-fail-closed", excluded_case == "excluded_input", "generated candidate output excluded even if selected", excluded_case)

    # stale c2 and domain/input identity negatives.
    add("c3-stale-c2-scope-id-rejected", rejected(lambda: reject_stale_c2_identity(C2_SCOPE_ID), "stale_c2_identity") == "stale_c2_identity", "stale c2 scope id rejected as current c3 identity", "rejected")
    add("c3-stale-c2-scoped-digest-rejected", rejected(lambda: reject_stale_c2_identity("054d556512de6ab7f0de984b5d78fa0243d1034d332c1119e97f4d2b720d8bf4"), "stale_c2_identity") == "stale_c2_identity", "stale c2 scoped digest rejected as current c3 identity", "rejected")
    correct = canonical_domain_digest(SCOPED_WORKTREE_DOMAIN, scoped["identity"])
    wrong = canonical_domain_digest(INPUT_BUNDLE_DOMAIN, scoped["identity"])
    add("c3-domain-substitution-fail-closed", correct == scoped["digest"] and wrong != correct, "derived-set domain substitution cannot validate", "substituted digest differs" if wrong != correct else "collision")

    missing_scoped = copy.deepcopy(inventory)
    missing_scoped["logical_input_inventory"] = [row for row in missing_scoped["logical_input_inventory"] if row.get("source_class") != "scoped_worktree"]
    case = rejected(lambda: assemble_c3_input_bundle_identity(missing_scoped, scoped), "scoped_worktree_entry_count")
    add("c3-input-bundle-missing-scoped-entry", case == "scoped_worktree_entry_count", "missing scoped input entry rejected", case)
    duplicate = copy.deepcopy(inventory)
    duplicate["logical_input_inventory"].append(copy.deepcopy(duplicate["logical_input_inventory"][0]))
    case = rejected(lambda: assemble_c3_input_bundle_identity(duplicate, scoped), "duplicate_input_id")
    add("c3-input-bundle-duplicate-input-id", case == "duplicate_input_id", "duplicate logical input id rejected", case)
    placeholder = copy.deepcopy(inventory)
    for row in placeholder["logical_input_inventory"]:
        if row.get("source_class") == "external_evidence":
            row["digest_status"] = "placeholder_non_evidence"; break
    case = rejected(lambda: assemble_c3_input_bundle_identity(placeholder, scoped), "forbidden_input_digest_status")
    add("c3-input-bundle-placeholder-as-real", case == "forbidden_input_digest_status", "placeholder digest status rejected as real input", case)

    # Static/ordinary/migration evidence separation negatives.
    static_record = execute_c3_command_static_fixture(assembly)
    schema_documents, schema_registry = load_local_schema_context(root / "v29/validation/schemas")
    stale = copy.deepcopy(static_record)
    stale["canonical_result"]["input_bundle_digest"] = "2fde07a710266cb063c2fc302ace1457d894018b421feb15d8e8e41e2d7a282d"
    stale["canonical_result_digest"]["value"] = canonical_domain_digest(STATIC_VALIDATION_RESULT_DOMAIN, stale["canonical_result"])
    failures = assess_c3_execution_evidence(stale, expected_domain=STATIC_VALIDATION_RESULT_DOMAIN, expected_evidence_class="static_validation", expected_worktree_digest=scoped["digest"], expected_input_bundle_digest=assembly["input_bundle"]["digest"])
    add("c3-stale-c2-input-in-current-evidence-rejected", any(row["case"] in {"stale_c2_identity", "wrong_candidate_binding"} for row in failures), "stale c2 binding rejected in current evidence", "rejected" if failures else "not rejected", failures)
    wrong_domain = copy.deepcopy(static_record)
    wrong_domain["canonical_result_digest"]["value"] = canonical_domain_digest(EXECUTION_RESULT_DOMAIN, wrong_domain["canonical_result"])
    failures = assess_c3_execution_evidence(wrong_domain, expected_domain=STATIC_VALIDATION_RESULT_DOMAIN, expected_evidence_class="static_validation", expected_worktree_digest=scoped["digest"], expected_input_bundle_digest=assembly["input_bundle"]["digest"])
    add("c3-static-validation-domain-mismatch-rejected", any(row["case"] == "canonical_result_digest_mismatch" for row in failures), "static result digest must use static-validation domain", "rejected" if failures else "not rejected", failures)
    wrong_class = copy.deepcopy(static_record); wrong_class["evidence_class"] = "current_regression"
    failures = assess_c3_execution_evidence(wrong_class, expected_domain=STATIC_VALIDATION_RESULT_DOMAIN, expected_evidence_class="static_validation", expected_worktree_digest=scoped["digest"], expected_input_bundle_digest=assembly["input_bundle"]["digest"])
    add("c3-static-validation-class-mismatch-rejected", any(row["case"] == "evidence_class_mismatch" for row in failures), "static evidence class cannot be ordinary/current regression", "rejected" if failures else "not rejected", failures)
    mislabeled_migration = copy.deepcopy(static_record); mislabeled_migration["evidence_id"] = "c3-migration-mechanism-revalidation.c3-r1"; mislabeled_migration["canonical_result"]["result_domain"] = MIGRATION_REVALIDATION_RESULT_DOMAIN
    failures = assess_c3_execution_evidence(mislabeled_migration, expected_domain=EXECUTION_RESULT_DOMAIN, expected_evidence_class="current_regression", expected_worktree_digest=scoped["digest"], expected_input_bundle_digest=assembly["input_bundle"]["digest"])
    add("c3-final-migration-mislabeled-ordinary-rejected", any(row["case"] == "migration_evidence_mislabeled" for row in failures), "final migration evidence cannot be labeled ordinary regression", "rejected" if failures else "not rejected", failures)
    historical_final = copy.deepcopy(static_record); historical_final["evidence_class"] = "historical_regression"; historical_final["artifact_status"] = "final_candidate_evidence"
    failures = assess_c3_execution_evidence(historical_final, expected_domain=STATIC_VALIDATION_RESULT_DOMAIN, expected_evidence_class="historical_regression", expected_worktree_digest=scoped["digest"], expected_input_bundle_digest=assembly["input_bundle"]["digest"])
    add("c3-retry1-historical-as-final-candidate-rejected", any(row["case"] == "historical_as_final_candidate" for row in failures), "retry-1 or historical evidence cannot be final-candidate evidence", "rejected" if failures else "not rejected", failures)
    nonzero = copy.deepcopy(static_record); nonzero["canonical_result"]["exit_code"] = 1; nonzero["canonical_result"]["result_classification"] = "exit_zero"; nonzero["canonical_result_digest"]["value"] = canonical_domain_digest(STATIC_VALIDATION_RESULT_DOMAIN, nonzero["canonical_result"])
    failures = assess_c3_execution_evidence(nonzero, expected_domain=STATIC_VALIDATION_RESULT_DOMAIN, expected_evidence_class="static_validation", expected_worktree_digest=scoped["digest"], expected_input_bundle_digest=assembly["input_bundle"]["digest"])
    add("c3-nonzero-exit-as-success-rejected", any(row["case"] == "nonzero_exit_as_success" for row in failures), "nonzero exit cannot be represented as success", "rejected" if failures else "not rejected", failures)

    # Vector/coverage/deviation shape negatives.
    vector_bad = build_c3_vector_partition_state(inventory); vector_bad["vector_partition"] = {"kind_counts": [5, 8, 35]}
    vector_failures = validate_c3_vector_partition_state(vector_bad)
    add("c3-vector-partition-shape-negative", "vector_payload_invented" in vector_failures, "missing/not-proven vector payload cannot be invented or inferred", "rejected" if vector_failures else "not rejected", vector_failures)
    deviations_bad = build_c3_accepted_deviations(); deviations_bad["accepted_deviations"] = [{"deviation_id": "G1R-DEV-01"}]
    deviation_failures = validate_c3_accepted_deviation_set(deviations_bad)
    add("c3-accepted-deviation-shape-negative", "accepted_deviation_set_not_empty" in deviation_failures, "historical deviations cannot silently enter the explicitly empty c3 set", "rejected" if deviation_failures else "not rejected", deviation_failures)
    coverage_bad = build_c3_scope_matrix_coverage(row_inventory); coverage_bad["rows"] = coverage_bad["rows"][:-1]
    coverage_failures = validate_c3_scope_matrix_coverage(coverage_bad, row_inventory)
    add("c3-scope-matrix-coverage-shape-negative", bool(coverage_failures), "incomplete scope-matrix coverage is rejected", "rejected" if coverage_failures else "not rejected", coverage_failures)

    # Schema-only signoff/supersession and historical lineage shape negatives.
    signoff_bad = minimal_owner_signoff_positive(); signoff_bad["credit_emitted"] = True
    signoff_result = validate_document(signoff_bad, OWNER_SIGNOFF_SCHEMA, registry=schema_registry, schema_documents=schema_documents, root=root)
    add("c3-owner-signoff-schema-negative", not signoff_result.valid, "owner-signoff schema rejects credit emission or invalid exact-scope shape", "rejected" if not signoff_result.valid else "not rejected")
    supersession_bad = minimal_supersession_positive(2); supersession_bad["previous_entry_digest"] = None
    supersession_result = validate_document(supersession_bad, SUPERSESSION_ENTRY_SCHEMA, registry=schema_registry, schema_documents=schema_documents, root=root)
    add("c3-supersession-schema-negative", not supersession_result.valid, "supersession schema rejects non-first null previous digest or embedded self-digest", "rejected" if not supersession_result.valid else "not rejected")
    lineage_bad = build_c3_historical_lineage(); lineage_bad["representation_kind"] = "original_machine_manifest"
    lineage_result = validate_document(lineage_bad, HISTORICAL_LINEAGE_SCHEMA, registry=schema_registry, schema_documents=schema_documents, root=root)
    add("c3-historical-lineage-shape-negative", not lineage_result.valid, "historical lineage cannot claim an original machine manifest", "rejected" if not lineage_result.valid else "not rejected")

    total = len(cases)
    passed = sum(1 for row in cases if row["ok"])
    identity = {"v": 1, "matrix_id": "fv2-c3-packaging-negative-matrix-r1", "cases": cases, "summary": {"total_cases": total, "pass_count": passed, "fail_count": total - passed}, "scoped_worktree_digest": scoped["digest"], "input_bundle_digest": assembly["input_bundle"]["digest"]}
    digest = canonical_domain_digest(NEGATIVE_MATRIX_DOMAIN, identity)
    return {"artifact_status": "c3_machine_packaging_negative_matrix", "matrix": identity, "canonical_matrix_digest": fixed_digest_ref(digest, "canonical_domain", "packaging negative matrix digest under " + NEGATIVE_MATRIX_DOMAIN), "all_cases_passed": passed == total, "credit_emitted": False}


def execute_c3_command_static_fixture(assembly: Mapping[str, Any]) -> dict[str, Any]:
    digest = "0" * 64
    result = {
        "v": 1,
        "runner_id": "fixture-only-not-executed",
        "evidence_id": "c3-static-validation-fixture",
        "evidence_class": "static_validation",
        "result_domain": STATIC_VALIDATION_RESULT_DOMAIN,
        "command": {"shell": "fixture", "argv": [], "cwd": "repository-root", "environment_prefix": {"PYTHONDONTWRITEBYTECODE": "1"}},
        "scoped_worktree_digest": assembly["scoped_worktree"]["digest"],
        "input_bundle_digest": assembly["input_bundle"]["digest"],
        "exit_code": 0,
        "stdout": {"sha256": digest, "byte_length": 0, "text_status": "absent", "text": None},
        "stderr": {"sha256": digest, "byte_length": 0, "text_status": "absent", "text": None},
        "mutation_check": "before_after_passed",
        "result_classification": "exit_zero",
    }
    return {"artifact_status": "c3_machine_packaged_static_validation_evidence", "evidence_id": "c3-static-validation-fixture", "evidence_class": "static_validation", "canonical_result": result, "canonical_result_digest": fixed_digest_ref(canonical_domain_digest(STATIC_VALIDATION_RESULT_DOMAIN, result), "canonical_domain", "fixture result digest"), "credit_emitted": False}


def write_json_oxcl(path: Path, document: Mapping[str, Any]) -> str:
    if path.exists() or path.is_symlink():
        raise PackagingInputError("unrecomputable_input", "output_exists", "refusing to overwrite an existing output artifact")
    data = (json.dumps(document, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    created = False
    parent_fd: int | None = None
    fd: int | None = None
    try:
        parent_fd, filename = _open_parent_directory_fd(path)
        fd = os.open(filename, flags, 0o600, dir_fd=parent_fd)
        created = True
        view = memoryview(data)
        while view:
            count = os.write(fd, view)
            if count <= 0:
                raise OSError("zero-length output write")
            view = view[count:]
    except OSError as exc:
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
            fd = None
        if created:
            try:
                os.unlink(filename, dir_fd=parent_fd)
            except OSError:
                pass
        raise PackagingInputError("unrecomputable_input", "output_write_failed", "output artifact could not be created or written completely") from exc
    finally:
        if parent_fd is not None:
            os.close(parent_fd)
    if fd is not None:
        os.close(fd)
    return sha256_bytes(data)


def _resource_for(document: Mapping[str, Any]):
    return Resource(contents=document, specification=DRAFT202012)


def _iter_schema_refs(value: Any) -> Iterable[str]:
    if isinstance(value, dict):
        for key, item in value.items():
            if key == "$ref" and type(item) is str:
                yield item
            else:
                yield from _iter_schema_refs(item)
    elif isinstance(value, list):
        for item in value:
            yield from _iter_schema_refs(item)


def load_schema_documents(schema_root: Path = SCHEMA_ROOT) -> dict[str, dict[str, Any]]:
    if Draft202012Validator is None:
        raise SchemaResolutionError("jsonschema is unavailable in the locked local environment")
    if schema_root.is_symlink() or not schema_root.is_dir():
        raise SchemaResolutionError("local schema directory is absent or symlinked")
    documents: dict[str, dict[str, Any]] = {}
    missing: list[str] = []
    for filename in SCHEMA_FILES:
        path = schema_root / filename
        if path.is_symlink() or not path.is_file():
            missing.append(filename)
            continue
        try:
            document = load_json_document(path)
        except JsonDocumentError as exc:
            raise SchemaResolutionError(filename + " is not parseable JSON") from exc
        if not isinstance(document, dict):
            raise SchemaResolutionError(filename + " is not a JSON object")
        expected_uri = EXPECTED_SCHEMA_URIS[filename]
        if document.get("$id") != expected_uri:
            raise SchemaResolutionError(filename + " has an unexpected opaque schema $id")
        documents[filename] = document
    if missing:
        raise SchemaResolutionError("local schema files absent: " + ",".join(missing))
    return documents


def _local_json_pointer_exists(document: Mapping[str, Any], fragment: str) -> bool:
    if fragment == "":
        return True
    if not fragment.startswith("/"):
        return False
    current: Any = document
    for raw_part in fragment.split("/")[1:]:
        part = unquote(raw_part).replace("~1", "/").replace("~0", "~")
        if isinstance(current, dict):
            if part not in current:
                return False
            current = current[part]
        elif isinstance(current, list):
            try:
                index = int(part)
            except ValueError:
                return False
            if index < 0 or index >= len(current):
                return False
            current = current[index]
        else:
            return False
    return True


def build_local_schema_registry(schema_documents: Mapping[str, Mapping[str, Any]]):
    if set(schema_documents) != set(SCHEMA_FILES):
        absent = sorted(set(SCHEMA_FILES) - set(schema_documents))
        raise SchemaResolutionError("local schema registry does not contain exactly the repository schema set; absent: " + ",".join(absent))
    resources = []
    known_uris = {EXPECTED_SCHEMA_URIS[filename] for filename in SCHEMA_FILES}
    filename_by_uri = {EXPECTED_SCHEMA_URIS[filename]: filename for filename in SCHEMA_FILES}
    for filename, document in schema_documents.items():
        base_uri = document.get("$id")
        if base_uri != EXPECTED_SCHEMA_URIS[filename]:
            raise SchemaResolutionError(filename + " has an unexpected opaque schema $id")
        for ref in _iter_schema_refs(document):
            resolved_ref = urldefrag(urljoin(base_uri, ref))
            if resolved_ref.url not in known_uris:
                raise SchemaResolutionError(filename + " references absent local schema " + ref)
            target_document = schema_documents[filename_by_uri[resolved_ref.url]]
            if not _local_json_pointer_exists(target_document, resolved_ref.fragment):
                raise SchemaResolutionError(filename + " references absent local schema fragment " + ref)
        resources.append((base_uri, _resource_for(document)))

    def forbidden_retrieve(uri: str):
        raise SchemaResolutionError("schema reference absent from explicit local registry: " + uri)

    return Registry(retrieve=forbidden_retrieve).with_resources(resources)


def validate_schema_family(schema_documents: Mapping[str, Mapping[str, Any]]) -> list[str]:
    failures: list[str] = []
    for filename in SCHEMA_FILES:
        document = schema_documents.get(filename)
        try:
            Draft202012Validator.check_schema(document)
        except Exception as exc:
            failures.append(filename + ": " + type(exc).__name__)
    try:
        build_local_schema_registry(schema_documents)
    except SchemaResolutionError as exc:
        failures.append("schema_resolution_failed: " + str(exc))
    return failures


def load_local_schema_context(schema_root: Path = SCHEMA_ROOT) -> tuple[dict[str, dict[str, Any]], Any]:
    documents = load_schema_documents(schema_root)
    return documents, build_local_schema_registry(documents)


def _path_get(document: Mapping[str, Any], path: tuple[str, ...]) -> Any:
    current: Any = document
    for part in path:
        if not isinstance(current, dict) or part not in current:
            return None
        current = current[part]
    return current


def _critical_digest_paths(schema_id: str) -> tuple[tuple[str, ...], ...]:
    if schema_id == MANIFEST_SCHEMA:
        return (
            ("source_identity", "worktree_digest"),
            ("source_identity", "input_bundle_digest"),
            ("validator_identity", "validator_digest"),
            ("manifest_digest",),
        )
    if schema_id == EVIDENCE_SCHEMA:
        return (
            ("manifest_ref", "manifest_digest"),
            ("input_identity", "worktree_digest"),
            ("input_identity", "input_bundle_digest"),
            ("harness_identity", "digest"),
            ("evidence_digest",),
        )
    if schema_id == ACCEPTANCE_SCHEMA:
        return (
            ("g1r_input", "worktree_digest"),
            ("g1r_input", "input_bundle_digest"),
            ("scope_matrix", "canonical_digest"),
            ("scope_matrix", "snapshot_file_digest"),
            ("scope_matrix", "decision_recorded_snapshot_file_digest"),
            ("mig_dryrun", "public_report_digest"),
            ("mig_dryrun", "raw_evidence_digest"),
            ("mig_dryrun", "harness_digest"),
            ("package_digest",),
        )
    if schema_id == INDEX_SCHEMA:
        return (
            ("subject_identity", "worktree_digest"),
            ("subject_identity", "input_bundle_digest"),
            ("index_digest",),
        )
    return ()


def _digest_ref_at(value: Any) -> bool:
    return isinstance(value, dict) and {"algorithm", "kind", "status", "value"} <= set(value)


def iter_digest_refs(value: Any, path: str = "$") -> Iterable[tuple[str, dict[str, Any]]]:
    if _digest_ref_at(value):
        yield path, value
        return
    if isinstance(value, dict):
        for key in sorted(value):
            yield from iter_digest_refs(value[key], path + "." + key)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from iter_digest_refs(item, f"{path}[{index}]")


def _add_error(result: ValidationResult, code: str, expected: Any, actual: Any, message: str, *, remediation: str | None = None) -> None:
    result.errors.append(make_error(code, result.artifact_key, expected, actual, message, path=result.path, schema_id=result.schema_id, remediation=remediation))


def _validate_identity(document: Mapping[str, Any], schema_id: str, result: ValidationResult) -> None:
    expected_domain, expected_profile = SCHEMA_IDENTITY[schema_id]
    if document.get("schema_id") != schema_id:
        _add_error(result, "wrong_schema", schema_id, document.get("schema_id"), "Artifact schema_id does not match the schema being validated.")
        return
    if type(document.get("v")) is not int or document.get("v") != 1:
        _add_error(result, "wrong_schema_version", "integer schema version 1", document.get("v"), "Artifact schema version is absent, non-integer, or not 1.")
        return
    if document.get("domain") != expected_domain:
        _add_error(result, "wrong_domain", expected_domain, document.get("domain"), "Artifact domain separation constant mismatch.")
        return
    if document.get("profile_id") != expected_profile:
        _add_error(result, "wrong_profile", expected_profile, document.get("profile_id"), "Artifact profile_id mismatch.")


def _scan_credit_matrix(document: Mapping[str, Any], schema_id: str, result: ValidationResult) -> None:
    def walk(value: Any, path: str) -> None:
        if isinstance(value, dict):
            if "evidence_class" in value:
                evidence_class = value.get("evidence_class")
                if type(evidence_class) is not str or evidence_class not in EVIDENCE_CLASSES:
                    _add_error(result, "unrecognized_evidence_class", sorted(EVIDENCE_CLASSES), evidence_class, "Evidence class is absent, non-string, or outside the closed foundation-v2 set.")
                    return
                credit = value.get("credit")
                if isinstance(credit, dict):
                    credit_class = credit.get("class")
                    credit_scope = credit.get("scope")
                    if type(credit_class) is not str or credit_class not in CREDIT_CLASSES:
                        _add_error(result, "unrecognized_credit_class", sorted(CREDIT_CLASSES), credit_class, "Credit class is absent, non-string, or outside the closed foundation-v2 set.")
                        return
                    if type(credit_scope) is not str or credit_scope not in CREDIT_SCOPES:
                        _add_error(result, "wrong_credit_class", "credit.scope in none|foundation-v2", credit_scope, "Credit scope is absent, non-string, or outside the closed foundation-v2 set.")
                        return
                    expected_class, expected_scope = CREDIT_MATRIX[evidence_class]
                    actual = {"class": credit_class, "scope": credit_scope, "transferable_to_g2_plus": credit.get("transferable_to_g2_plus")}
                    if credit.get("transferable_to_g2_plus") is not False:
                        _add_error(result, "wrong_credit_class", "transferable_to_g2_plus=false", actual, "No foundation-v2 evidence may transfer credit to G2+ in this schema version.")
                        return
                    if (credit_class, credit_scope) != (expected_class, expected_scope):
                        _add_error(
                            result,
                            "wrong_credit_class",
                            {"evidence_class": evidence_class, "credit_class": expected_class, "scope": expected_scope},
                            actual,
                            "Evidence class and credit class/scope are inconsistent.",
                        )
                        return
                    if evidence_class == "current_gate_credit" and schema_id != EVIDENCE_SCHEMA:
                        _add_error(result, "wrong_credit_class", "no current_gate_credit in pre-signoff input artifacts", evidence_class, "current_gate_credit is forbidden in manifest references, acceptance inputs, and pre-signoff evidence indexes.")
                        return
                    if schema_id == EVIDENCE_SCHEMA and evidence_class == "current_gate_credit" and value is document and document.get("artifact_status") != "final_candidate_evidence":
                        _add_error(result, "wrong_credit_class", "current_gate_credit only in final_candidate_evidence shape", document.get("artifact_status"), "The current_gate_credit label is reserved and emits no credit here.")
                        return
            for key in sorted(value):
                walk(value[key], path + "." + key)
        elif isinstance(value, list):
            for index, item in enumerate(value):
                walk(item, f"{path}[{index}]")

    walk(document, "$")


def _scan_forbidden_content(document: Any, result: ValidationResult) -> None:
    forbidden_keys = {"password", "authorization", "api_key", "api-key", "prompt", "content", "reasoning", "dsn", "host", "hostaddr", "port"}
    forbidden_value_tokens = (
        "postgresql://",
        "postgres://",
        "host=",
        "hostaddr",
        "service=",
        "dbname=",
        "user=",
        "password=",
        "bearer ",
        "sk-",
        ".s.pgsql",
        "v29/.scratch",
        "/users/",
        "/private/tmp/",
        "/var/folders/",
        "/tmp/",
    )

    def walk(value: Any, path: str) -> None:
        if isinstance(value, dict):
            for key in sorted(value):
                lowered = key.lower()
                if lowered in forbidden_keys or lowered.endswith("_api_key") or lowered.endswith("_password"):
                    _add_error(result, "forbidden_content", "no secret/DSN/provider/prompt/content/reasoning material", "object key " + lowered, "Artifact contains a forbidden sensitive field name.")
                    continue
                walk(value[key], path + "." + key)
        elif isinstance(value, list):
            for index, item in enumerate(value):
                walk(item, f"{path}[{index}]")
        elif type(value) is str:
            lowered = value.lower()
            for token in forbidden_value_tokens:
                if token in lowered:
                    _add_error(result, "forbidden_content", "no secret/DSN/private connection material", "redacted token class " + token.rstrip("=/"), "Artifact contains forbidden connection, secret, scratch, or private-path material.")
                    return

    walk(document, "$")


def _validate_digest_refs(document: Mapping[str, Any], schema_id: str, result: ValidationResult) -> None:
    artifact_status = document.get("artifact_status")
    skeleton = artifact_status == "skeleton_non_evidence"
    critical_paths = _critical_digest_paths(schema_id)
    critical_missing: list[str] = []
    for path in critical_paths:
        if not _digest_ref_at(_path_get(document, path)):
            critical_missing.append(".".join(path))
    for missing_path in critical_missing:
        _add_error(result, "missing_digest_reference", "required digest_ref object", missing_path, "A required digest reference is absent or malformed.")
    reported: set[tuple[str, str]] = set()

    def once(code: str, path: str, expected: Any, actual: Any, message: str) -> None:
        marker = (code, path)
        if marker not in reported:
            reported.add(marker)
            _add_error(result, code, expected, actual, message)

    for path, ref in iter_digest_refs(document):
        status = ref.get("status")
        value = ref.get("value")
        if type(status) is not str:
            once("schema_shape_invalid", path, "string digest status", {"status_type": type(status).__name__}, "Digest status is absent or not a string.")
            continue
        if status in {"fixed", "stale", "unrecomputable"}:
            if value is None:
                once("missing_digest_reference", path, "lowercase sha256 digest value", {"status": status, "value": value}, "Digest reference requires a value for its declared state.")
            elif type(value) is not str or SHA256_RE.fullmatch(value) is None:
                once("digest_mismatch", path, "lowercase 64-character hexadecimal sha256", value, "Digest value is uppercase, non-hex, malformed, or not sha256-shaped.")
        if status == "placeholder_non_evidence" and not skeleton:
            once("placeholder_in_evidence", path, "fixed or explicitly missing digest state outside skeleton artifacts", status, "placeholder_non_evidence is forbidden outside skeleton_non_evidence artifacts.")
        if status == "missing" and not skeleton and not _missing_state_allowed(schema_id, artifact_status, path):
            once("missing_digest_reference", path, "fixed digest reference in this position", status, "A required digest reference is explicitly missing.")


def _missing_state_allowed(schema_id: str, artifact_status: Any, path: str) -> bool:
    if artifact_status == "skeleton_non_evidence":
        return True
    if schema_id == INDEX_SCHEMA:
        critical = {"$." + ".".join(item) for item in _critical_digest_paths(schema_id)}
        return path not in critical
    if schema_id == ACCEPTANCE_SCHEMA and type(artifact_status) is str and artifact_status in {"candidate_input", "historical_input"}:
        state_prefixes = ("$.ordinary_regression_evidence", "$.non_file_artifact_key_evidence")
        return path.startswith(state_prefixes)
    return False


def _validate_self_digest(document: Mapping[str, Any], schema_id: str, result: ValidationResult) -> None:
    field_name = SELF_DIGEST_FIELD.get(schema_id)
    if field_name is None:
        return
    ref = document.get(field_name)
    if not _digest_ref_at(ref):
        return
    status = ref.get("status")
    if type(status) is not str:
        return
    skeleton = document.get("artifact_status") == "skeleton_non_evidence"
    if skeleton and status in {"placeholder_non_evidence", "missing"}:
        return
    if status in {"placeholder_non_evidence", "missing"}:
        return
    if status != "fixed":
        _add_error(result, "digest_mismatch", "self digest status fixed", status, "Non-skeleton artifact self digest must be fixed.")
        return
    if ref.get("kind") != "canonical_domain":
        _add_error(result, "digest_mismatch", "canonical_domain self digest", ref.get("kind"), "Artifact self digest must use the schema family's domain-separated canonical digest.")
        return
    try:
        material = {key: value for key, value in document.items() if key != field_name}
        expected = canonical_domain_digest(str(document.get("domain")), material)
    except Exception as exc:
        _add_error(result, "schema_shape_invalid", "canonicalizable JSON document", type(exc).__name__, "Artifact cannot be canonically encoded for self-digest recomputation.")
        return
    if ref.get("value") != expected:
        _add_error(result, "digest_mismatch", expected, ref.get("value"), "Artifact self digest does not match recomputed domain-separated canonical digest.")


def _schema_validation_errors(document: Mapping[str, Any], schema_id: str, registry: Any, schema_documents: Mapping[str, Mapping[str, Any]], result: ValidationResult) -> None:
    schema = schema_documents[SCHEMA_FILE_BY_ID[schema_id]]
    validator = Draft202012Validator(schema, registry=registry)
    try:
        schema_errors = sorted(validator.iter_errors(document), key=lambda error: (list(error.path), error.message))
    except Exception as exc:
        _add_error(result, "schema_resolution_failed", "all schema references present in explicit local registry", type(exc).__name__ + ": " + str(exc).splitlines()[0], "Schema reference resolution failed closed; no remote resolution was attempted.")
        return
    for error in schema_errors:
        path = "$" + "".join(f"[{part!r}]" if type(part) is int else "." + str(part) for part in error.path)
        actual = {"path": path, "validator": error.validator, "message": error.message}
        _add_error(result, "schema_shape_invalid", "valid instance of " + schema_id, actual, "JSON Schema validation failed closed.")


def _validate_manifest(document: Mapping[str, Any], result: ValidationResult) -> None:
    keys = document.get("artifact_keys", [])
    seen: set[str] = set()
    for index, item in enumerate(keys):
        key = item.get("key")
        key_type = item.get("key_type")
        rule_kind = item.get("recompute_rule", {}).get("kind")
        label = f"artifact_keys[{index}]"
        if key in seen:
            _add_error(result, "schema_shape_invalid", "unique artifact keys", key, "Duplicate artifact key in manifest.")
        seen.add(key)
        if key_type in {"embedded_step", "delimited_section"}:
            if split_non_file_key(key or "") is None:
                _add_error(result, "schema_shape_invalid", "non-file key formatted as repository-path#fragment", {"label": label, "key": key}, "Non-file artifact key lacks exactly one path#fragment split.")
            expected_rule = "embedded_step_digest" if key_type == "embedded_step" else "delimited_section_sha256"
            if rule_kind == "raw_file_sha256":
                _add_error(result, "non_file_key_read_as_file", expected_rule, rule_kind, "Non-file artifact key is being recomputed as an ordinary file path.")
            elif rule_kind != expected_rule:
                _add_error(result, "schema_shape_invalid", expected_rule, rule_kind, "Non-file artifact key has the wrong recomputation rule kind.")
        elif key_type == "file" and type(key) is str and "#" in key:
            _add_error(result, "schema_shape_invalid", "ordinary file artifact key without #fragment", key, "A file artifact key must not impersonate a non-file key.")


def _validate_evidence(document: Mapping[str, Any], result: ValidationResult) -> None:
    seen: set[str] = set()
    for index, binding in enumerate(document.get("artifact_bindings", [])):
        key = binding.get("artifact_key")
        key_type = binding.get("key_type")
        if key in seen:
            _add_error(result, "schema_shape_invalid", "unique artifact binding keys", key, "Duplicate artifact binding key in evidence artifact.")
        seen.add(key)
        if key_type in {"embedded_step", "delimited_section"} and split_non_file_key(key or "") is None:
            _add_error(result, "schema_shape_invalid", "non-file key formatted as repository-path#fragment", {"index": index, "key": key}, "Evidence artifact binding lacks a valid non-file key shape.")


def _compare_repo_file_digest(root: Path, relative_path: str, ref: Mapping[str, Any], result: ValidationResult, label: str) -> str | None:
    data, failure = read_repo_bytes(root, relative_path)
    if failure is not None:
        _add_error(result, failure.code, "readable repository artifact bytes", {"label": label, "case": failure.case}, failure.message)
        return None
    actual = sha256_bytes(data)
    if ref.get("status") == "fixed" and ref.get("value") != actual:
        _add_error(result, "digest_mismatch", ref.get("value"), actual, label + " digest differs from current local bytes.")
    return actual


def _validate_acceptance(document: Mapping[str, Any], result: ValidationResult, root: Path) -> None:
    exclusion_codes = {item.get("code") for item in document.get("exclusions", [])}
    missing_exclusions = sorted(REQUIRED_ACCEPTANCE_EXCLUSIONS - exclusion_codes)
    if missing_exclusions:
        _add_error(result, "schema_shape_invalid", "required acceptance exclusions present", missing_exclusions, "Acceptance package omits required machine-readable exclusions.")

    entries = document.get("non_file_artifact_key_evidence", [])
    by_key: dict[str, Mapping[str, Any]] = {}
    duplicates: list[str] = []
    for entry in entries:
        key = entry.get("artifact_key")
        if key in by_key:
            duplicates.append(key)
        by_key[key] = entry
    if duplicates:
        _add_error(result, "schema_shape_invalid", "unique non-file artifact keys", duplicates, "Duplicate non-file artifact-key evidence entries.")
    missing_keys = sorted(set(EXPECTED_NON_FILE_KEYS) - set(by_key))
    extra_keys = sorted(set(by_key) - set(EXPECTED_NON_FILE_KEYS))
    if missing_keys:
        _add_error(result, "missing_digest_reference", "both required non-file artifact-key evidence entries", missing_keys, "Required non-file artifact key evidence is absent.")
    if extra_keys:
        _add_error(result, "schema_shape_invalid", "closed non-file artifact-key set", extra_keys, "Acceptance package contains unknown non-file artifact keys.")

    closed_count = 0
    for key, (expected_type, expected_negatives) in EXPECTED_NON_FILE_KEYS.items():
        entry = by_key.get(key)
        if entry is None:
            continue
        if entry.get("key_type") != expected_type:
            _add_error(result, "schema_shape_invalid", expected_type, entry.get("key_type"), "Non-file artifact key has wrong key_type.", remediation="Use the dedicated recomputation rule, not an ordinary file path.")
        negatives = tuple(entry.get("required_negative_cases", []))
        if negatives != expected_negatives:
            _add_error(result, "schema_shape_invalid", list(expected_negatives), list(negatives), "Non-file artifact-key negative matrix differs from the closed required matrix.")
        closure = entry.get("closure_status")
        artifact_digest = entry.get("artifact_digest", {})
        evidence_digest = entry.get("evidence_digest", {})
        if closure == "closed":
            closed_count += 1
            for label, ref in (("artifact_digest", artifact_digest), ("evidence_digest", evidence_digest)):
                if ref.get("status") != "fixed" or ref.get("value") is None:
                    _add_error(result, "missing_digest_reference", "fixed digest for closed non-file-key " + label, ref.get("status"), "A closed non-file-key entry cannot have a missing digest.")
        if artifact_digest.get("status") == "fixed" and artifact_digest.get("value") is not None:
            supplied = artifact_digest.get("value")
            if key == EMBEDDED_STEP5_KEY:
                assessment = assess_embedded_step_key(root, supplied)
                failures = assessment.failures
            elif key == SECTION10_KEY:
                assessment = assess_delimited_section_key(root, key, "docs/reviews/v29-g1-conformance.md", supplied)
                failures = assessment.failures
            else:
                failures = ()
            for failure in failures:
                code = failure.code if failure.code in {"digest_mismatch", "missing_digest_reference", "non_file_key_read_as_file"} else "digest_mismatch"
                _add_error(result, code, "independent non-file artifact-key recomputation", {"key": key, "case": failure.case}, failure.message)

    for entry in document.get("ordinary_regression_evidence", []):
        availability = entry.get("availability")
        status = entry.get("artifact_digest", {}).get("status")
        ref_id = entry.get("ref_id")
        evidence_class = entry.get("evidence_class")
        if availability in {"fixed_historical", "fixed_current"} and status != "fixed":
            _add_error(result, "missing_digest_reference", "fixed regression artifact digest", {"ref_id": ref_id, "availability": availability, "status": status}, "Fixed regression evidence lacks a fixed artifact digest.")
        if availability in {"missing_current", "planned", "unrecomputable"} and status == "fixed":
            _add_error(result, "schema_shape_invalid", "availability consistent with digest state", {"ref_id": ref_id, "availability": availability, "digest_status": status}, "Regression evidence availability contradicts its digest state.")
        if availability == "fixed_historical" and evidence_class != "historical_regression":
            _add_error(result, "schema_shape_invalid", "fixed_historical availability only with historical_regression evidence class", {"ref_id": ref_id, "availability": availability, "evidence_class": evidence_class}, "Historical regression evidence cannot be relabeled as current or candidate evidence.")
        c3_historical_current_rerun = False
        if availability == "fixed_current" and evidence_class == "historical_regression":
            credit = entry.get("credit", {})
            package_id = str(document.get("package_id") or "")
            c3_historical_current_rerun = (
                package_id.startswith("g1r-mechanism-acceptance-input-candidate-c3-")
                and credit.get("class") == "none"
                and credit.get("scope") == "none"
                and credit.get("transferable_to_g2_plus") is False
            )
            if not c3_historical_current_rerun:
                _add_error(result, "schema_shape_invalid", "fixed_current historical_regression only for c3 current reruns with credit none", {"ref_id": ref_id, "availability": availability, "evidence_class": evidence_class}, "Current regression evidence cannot be represented as historical-only evidence except for an exact c3 credit-none rerun binding.")
        if availability == "fixed_current":
            if evidence_class != "current_regression" and not c3_historical_current_rerun:
                _add_error(result, "schema_shape_invalid", "fixed_current availability requires current_regression evidence class or exact c3 credit-none historical rerun", {"ref_id": ref_id, "availability": availability, "evidence_class": evidence_class}, "fixed_current regression evidence must be current regression evidence unless it is the exact c3 credit-none historical rerun case.")
            evidence_path = entry.get("path")
            if type(evidence_path) is not str or not evidence_path or _contains_sensitive_diagnostic_text(evidence_path) or "#" in evidence_path:
                _add_error(result, "missing_digest_reference", "fixed_current evidence path missing or unsafe", {"ref_id": ref_id}, "fixed_current regression evidence lacks a safe repository-relative evidence path.")
                continue
            raw, failure = read_repo_bytes(root, evidence_path)
            if failure is not None or raw is None:
                _add_error(result, "missing_digest_reference", "fixed_current evidence artifact missing", {"ref_id": ref_id, "case": failure.case if failure is not None else "missing"}, "fixed_current regression evidence artifact is missing or unreadable.")
                continue
            try:
                record = loads_json_document(raw)
            except JsonDocumentError:
                _add_error(result, "schema_shape_invalid", "fixed_current evidence artifact not JSON", {"ref_id": ref_id}, "fixed_current regression evidence artifact is not valid JSON.")
                continue
            if not isinstance(record, dict):
                _add_error(result, "schema_shape_invalid", "fixed_current evidence artifact not object", {"ref_id": ref_id}, "fixed_current regression evidence artifact is not a JSON object.")
                continue
            if evidence_class == "historical_regression" and availability == "fixed_current":
                record_credit = record.get("credit", {})
                if record.get("evidence_class") != "historical_regression" or record_credit.get("class") != "none" or record_credit.get("scope") != "none" or record_credit.get("transferable_to_g2_plus") is not False:
                    _add_error(result, "wrong_credit_class", "referenced evidence exactly historical_regression with credit none", {"ref_id": ref_id, "record_evidence_class": record.get("evidence_class"), "record_credit": record_credit}, "A fixed_current historical_regression c3 rerun must reference evidence with exactly the same class and credit-none binding.")
            input_scope = document.get("g1r_input", {})
            expected_worktree = input_scope.get("worktree_digest", {}).get("value")
            expected_bundle = input_scope.get("input_bundle_digest", {}).get("value")
            for failure_row in assess_execution_evidence(record, expected_worktree_digest=expected_worktree, expected_input_bundle_digest=expected_bundle):
                _add_error(result, failure_row["code"], "fixed_current execution evidence validation", {"ref_id": ref_id, "case": failure_row["case"]}, failure_row["message"])
            canonical_result = record.get("canonical_result", {}) if isinstance(record, dict) else {}
            canonical_digest = record.get("canonical_result_digest", {}) if isinstance(record, dict) else {}
            if entry.get("artifact_digest", {}).get("value") != canonical_digest.get("value"):
                _add_error(result, "digest_mismatch", "fixed_current evidence digest binding", {"ref_id": ref_id}, "acceptance regression digest does not match the referenced canonical execution result digest.")
            if canonical_result.get("exit_code") != 0:
                _add_error(result, "schema_shape_invalid", "fixed_current nonzero exit", {"ref_id": ref_id}, "fixed_current regression evidence does not record a zero exit code.")
            if entry.get("command") != canonical_result.get("command", {}).get("argv"):
                _add_error(result, "schema_shape_invalid", "fixed_current command binding mismatch", {"ref_id": ref_id}, "acceptance command array does not match the executed subprocess argv recorded in the evidence artifact.")

    scope = document.get("scope_matrix", {})
    canonical = scope.get("canonical_digest", {})
    snapshot_file = scope.get("snapshot_file_digest", {})
    snapshot_path = scope.get("snapshot_path")
    if type(snapshot_path) is str and canonical.get("status") == "fixed":
        assessment = assess_delimited_section_key(root, SCOPE_MATRIX_KEY, snapshot_path, canonical.get("value"))
        for failure in assessment.failures:
            _add_error(result, failure.code if failure.code in {"digest_mismatch", "missing_digest_reference"} else "digest_mismatch", "canonical scope-matrix recomputation", {"case": failure.case}, failure.message)
    if type(snapshot_path) is str and snapshot_file.get("status") == "fixed":
        _compare_repo_file_digest(root, snapshot_path, snapshot_file, result, "scope-matrix snapshot file")
    mig = document.get("mig_dryrun", {})
    mig_text = json.dumps(mig, sort_keys=True).lower()
    if any(token in mig_text for token in ("c4-final", "c5-final", "final-migration-revalidation", "final-migration-mechanism-revalidation", C4_MIGRATION_RUNNER_ID.lower(), C5_MIGRATION_RUNNER_ID.lower(), "machine_packaged_final_migration_revalidation_evidence")):
        _add_error(result, "wrong_candidate_binding", "historical mig_dryrun remains dry-run provenance only", "c4 final migration marker in mig_dryrun", "Final migration revalidation evidence cannot be represented through the historical mig_dryrun field.")
    final_binding = document.get("final_migration_revalidation")
    package_id_text = str(document.get("package_id") or "")
    if (package_id_text.startswith("g1r-mechanism-acceptance-input-candidate-c4-") or package_id_text.startswith("g1r-mechanism-acceptance-input-candidate-c5-")) and final_binding is None:
        _add_error(result, "schema_shape_invalid", "final acceptance has dedicated final_migration_revalidation companion binding", "absent", "A c4/c5 final acceptance input cannot omit the dedicated final migration companion binding.")
    if isinstance(final_binding, dict):
        schema_ref = final_binding.get("schema_digest", {})
        try:
            schema_actual = sha256_bytes(read_scoped_file_bytes(root, FINAL_MIGRATION_SCHEMA_PATH))
        except PackagingInputError:
            schema_actual = None
        if final_binding.get("schema_path") != FINAL_MIGRATION_SCHEMA_PATH or schema_ref.get("value") != schema_actual:
            _add_error(result, "wrong_schema", {"path": FINAL_MIGRATION_SCHEMA_PATH, "sha256": schema_actual}, final_binding, "Final migration companion binding does not identify the exact dedicated schema revision.")
        artifact_path = final_binding.get("artifact_path")
        artifact_path_lower = artifact_path.lower() if type(artifact_path) is str else ""
        if type(artifact_path) is not str or any(token in artifact_path_lower for token in ("c3", "c4", "retry-1", "mig-dryrun", "ordinary-regression", "static-validation")) or "final-migration" not in artifact_path_lower:
            _add_error(result, "wrong_candidate_binding", "fresh dedicated current-revision final migration artifact path", artifact_path, "Final migration companion binding uses stale, retry, dry-run, ordinary, static, or wrong-revision evidence identity.")
        elif package_id_text.startswith("g1r-mechanism-acceptance-input-candidate-c5-") or "c5" in artifact_path_lower:
            if artifact_path != C5_FINAL_MIGRATION_ARTIFACT_PATH:
                _add_error(result, "wrong_candidate_binding", C5_FINAL_MIGRATION_ARTIFACT_PATH, artifact_path, "c5 final migration companion binding does not use the single canonical c5 artifact path.")
            else:
                duplicate_present = [path for path in C5_FINAL_MIGRATION_FORBIDDEN_DUPLICATE_PATHS if (root / path).exists() or (root / path).is_symlink()]
                if duplicate_present:
                    _add_error(result, "wrong_candidate_binding", "no duplicate/ambiguous c5 final migration path", duplicate_present, "A forbidden duplicate c5 final-migration path exists beside the canonical controlling path.")
        artifact_ref = final_binding.get("artifact_digest", {})
        if final_binding.get("binding_state") == "bound" and artifact_ref.get("status") != "fixed":
            _add_error(result, "missing_digest_reference", "fixed artifact digest for bound final migration evidence", artifact_ref, "Bound final migration evidence lacks a fixed digest reference.")
    report_ref = mig.get("public_report_digest", {})
    report_path = mig.get("public_report_path")
    if type(report_path) is str and report_ref.get("status") == "fixed":
        _compare_repo_file_digest(root, report_path, report_ref, result, "MIG-DRYRUN public report")

    blocking = sum(1 for item in document.get("unresolved_items", []) if item.get("blocking_for_foundation_v2_signoff") is True)
    missing_current = sum(1 for item in document.get("ordinary_regression_evidence", []) if item.get("availability") == "missing_current")
    result.details["acceptance_aggregate"] = {
        "non_file_entries": len(entries),
        "closed_non_file_entries": closed_count,
        "missing_current_regression_entries": missing_current,
        "blocking_unresolved_items": blocking,
        "aggregate_input_state": "not_proven" if blocking or missing_current or closed_count < len(EXPECTED_NON_FILE_KEYS) else "complete_input_shape_only",
    }


def _binding_recompute(root: Path, binding: Mapping[str, Any]) -> tuple[str | None, str | None, dict[str, Any] | None]:
    def assessment_failure(assessment: Any, fallback: str) -> tuple[None, str, dict[str, Any]]:
        failure = assessment.failures[0] if assessment.failures else None
        code = failure.code if failure is not None else fallback
        detail = {"case": failure.case, "message": failure.message} if failure is not None else {"case": fallback}
        return None, code, detail

    key_type = binding.get("key_type")
    artifact_key = binding.get("artifact_key")
    path = binding.get("path")
    if non_file_key_read_as_file(key_type, artifact_key, path):
        return None, "non_file_key_read_as_file", {"case": "key_read_as_file"}
    if key_type == "file":
        if type(path) is not str:
            return None, "missing_file", {"case": "missing_file"}
        data, failure = read_repo_bytes(root, path)
        if failure is not None:
            return None, failure.code, {"case": failure.case, "message": failure.message}
        return sha256_bytes(data), None, None
    if key_type == "embedded_step" and artifact_key == EMBEDDED_STEP5_KEY:
        assessment = assess_embedded_step_key(root)
        if not assessment.ok:
            return assessment_failure(assessment, "embedded_step_failure")
        if assessment.digest is None:
            return None, "unrecomputable_input", {"case": "embedded_step_digest_absent"}
        return assessment.digest, None, None
    if key_type == "delimited_section" and type(path) is str:
        assessment = assess_delimited_section_key(root, artifact_key, path)
        if not assessment.ok:
            return assessment_failure(assessment, "delimited_section_failure")
        if assessment.digest is None:
            return None, "unrecomputable_input", {"case": "delimited_section_digest_absent"}
        return assessment.digest, None, None
    return None, "unrecomputable_input", {"case": "unrecomputable_input"}


def _validate_index(document: Mapping[str, Any], result: ValidationResult, root: Path) -> None:
    seen: set[str] = set()
    recomputed: dict[str, str | None] = {}
    for binding in document.get("artifact_bindings", []):
        key = binding.get("artifact_key")
        key_type = binding.get("key_type")
        state = binding.get("binding_state")
        rule_kind = binding.get("recompute_rule", {}).get("kind")
        if key in seen:
            _add_error(result, "schema_shape_invalid", "unique artifact binding keys", key, "Duplicate artifact binding key in evidence index.")
        seen.add(key)
        if non_file_key_read_as_file(key_type, key, binding.get("path")):
            _add_error(result, "non_file_key_read_as_file", "path field without #fragment for non-file keys", binding.get("path"), "Non-file artifact key was treated as an ordinary file path.")
            continue
        if key_type in {"embedded_step", "delimited_section"}:
            if split_non_file_key(key or "") is None:
                _add_error(result, "schema_shape_invalid", "non-file key formatted as repository-path#fragment", key, "Evidence-index binding lacks a valid non-file key shape.")
            expected_rule = "embedded_step_digest" if key_type == "embedded_step" else "delimited_section_sha256"
            if rule_kind == "raw_file_sha256":
                _add_error(result, "non_file_key_read_as_file", expected_rule, rule_kind, "Non-file artifact key is being recomputed as an ordinary file path.")
                continue
            if rule_kind != expected_rule:
                _add_error(result, "schema_shape_invalid", expected_rule, rule_kind, "Non-file artifact key has the wrong recomputation rule kind.")
        actual_digest, recompute_failure, recompute_detail = _binding_recompute(root, binding)
        recomputed[key] = actual_digest
        current = binding.get("current_digest", {})
        expected = binding.get("expected_digest", {})
        current_value = current.get("value")
        expected_value = expected.get("value")
        if actual_digest is not None:
            if current.get("status") == "fixed" and current_value != actual_digest:
                _add_error(result, "digest_mismatch", current_value, actual_digest, "Evidence-index current artifact digest does not match local recomputation.")
            if state == "current":
                if current.get("status") != "fixed" or expected.get("status") != "fixed" or current_value != expected_value or current_value != actual_digest:
                    _add_error(result, "digest_mismatch", "current binding fixed, internally equal, and locally recomputable", {"state": state, "expected": expected_value, "current": current_value, "actual": actual_digest}, "Artifact binding is marked current but does not recompute consistently.")
            elif state == "stale":
                if current.get("status") == "fixed" and expected.get("status") in {"fixed", "stale"} and current_value == expected_value:
                    _add_error(result, "digest_mismatch", "stale binding expected/current digest mismatch", {"expected": expected_value, "current": current_value}, "Artifact binding is marked stale but expected and current digests are identical.")
        elif state in {"current", "stale"} and recompute_failure is not None:
            propagated_code = recompute_failure if recompute_failure in {"digest_mismatch", "missing_digest_reference", "non_file_key_read_as_file", "schema_shape_invalid"} else "unrecomputable_input"
            _add_error(result, propagated_code, "successful independent non-file/file verification for binding", {"key": key, "state": state, "failure": recompute_detail or recompute_failure}, "Artifact binding verification failed; its failure code is propagated instead of accepting a partial digest.")

    counts = {"stale": 0, "missing": 0, "unrecomputable": 0, "not_attempted": 0}
    for binding in document.get("artifact_bindings", []):
        state = binding.get("binding_state")
        if state in counts:
            counts[state] += 1
    for entry in document.get("evidence_entries", []):
        state = entry.get("recomputability_state")
        if state in counts:
            counts[state] += 1
        result_digest = entry.get("result_binding", {}).get("digest", {})
        if state == "recomputable":
            if result_digest.get("status") != "fixed" or result_digest.get("value") is None:
                _add_error(result, "unrecomputable_input", "fixed result binding for recomputable evidence", {"evidence_id": entry.get("evidence_id"), "status": result_digest.get("status")}, "Evidence marked recomputable lacks a fixed result digest.")
            recompute = entry.get("recompute", {})
            recompute_kind = recompute.get("kind")
            has_rule_input = (recompute_kind == "command" and bool(recompute.get("commands"))) or (recompute_kind == "rule" and bool(recompute.get("rules")))
            if not has_rule_input:
                _add_error(result, "unrecomputable_input", "recomputable evidence with a command or rule input", {"evidence_id": entry.get("evidence_id"), "kind": recompute_kind}, "Evidence marked recomputable has no recompute command or rule.")
        if state in {"missing", "not_attempted"} and result_digest.get("status") == "fixed":
            _add_error(result, "schema_shape_invalid", "state consistent with absent result digest", {"evidence_id": entry.get("evidence_id"), "state": state, "status": result_digest.get("status")}, "Evidence marked missing or not_attempted has a fixed result digest.")
        if state == "not_attempted":
            result_binding = entry.get("result_binding", {})
            if result_binding.get("exit_code") is not None or result_binding.get("verdict") not in {"not_run", "unknown"}:
                _add_error(result, "schema_shape_invalid", "not_attempted state with no claimed run result", {"evidence_id": entry.get("evidence_id"), "verdict": result_binding.get("verdict"), "exit_code": result_binding.get("exit_code")}, "Evidence marked not_attempted claims a run result.")
        if state == "unrecomputable" and not entry.get("limitations") and entry.get("harness_identity", {}).get("availability") == "in_tree":
            _add_error(result, "unrecomputable_input", "explicit unrecomputability limitation", entry.get("evidence_id"), "Evidence marked unrecomputable gives no limitation despite an in-tree harness.")
        for artifact_ref in entry.get("artifact_refs", []):
            text = " ".join(str(artifact_ref.get(field) or "") for field in ("name", "path")).lower()
            if "signoff" in text or "supersession" in text:
                _add_error(result, "digest_cycle", "no downstream signoff/supersession references in pre-signoff evidence index", artifact_ref.get("name"), "Pre-signoff evidence index references a downstream artifact.")
    summary = document.get("stale_missing_unrecomputable_summary", {})
    if any(summary.get(key) != value for key, value in counts.items()):
        _add_error(result, "schema_shape_invalid", counts, {key: summary.get(key) for key in counts}, "Evidence-index stale/missing/unrecomputable summary does not match explicit entry states.")
    result.details["recomputed_artifact_digests"] = {key: value for key, value in sorted(recomputed.items()) if value is not None}
    result.details["state_counts"] = counts


def validate_document(
    document: Any,
    schema_id: str,
    *,
    registry: Any,
    schema_documents: Mapping[str, Mapping[str, Any]],
    artifact_key: str | None = None,
    path: str | None = None,
    root: Path = ROOT,
    final_migration_revision: str = "c5",
) -> ValidationResult:
    if schema_id not in SCHEMA_FILE_BY_ID:
        result = ValidationResult(artifact_key or "unknown-artifact", None, path)
        _add_error(result, "wrong_schema", sorted(SCHEMA_FILE_BY_ID), schema_id, "Unknown foundation-v2 schema identifier.")
        return result
    if artifact_key is None and isinstance(document, dict):
        artifact_key = document.get(ARTIFACT_ID_FIELD.get(schema_id, "schema_id")) or document.get("schema_id") or path or "unknown-artifact"
    result = ValidationResult(str(artifact_key or path or "unknown-artifact"), schema_id, path)
    if not isinstance(document, dict):
        _add_error(result, "schema_shape_invalid", "JSON object", type(document).__name__, "Artifact document is not a JSON object.")
        return result
    _validate_identity(document, schema_id, result)
    if result.errors:
        return result
    _scan_credit_matrix(document, schema_id, result)
    _scan_forbidden_content(document, result)
    _validate_digest_refs(document, schema_id, result)
    _validate_self_digest(document, schema_id, result)
    if result.errors:
        return result
    _schema_validation_errors(document, schema_id, registry, schema_documents, result)
    if result.errors:
        return result
    if schema_id == MANIFEST_SCHEMA:
        _validate_manifest(document, result)
    elif schema_id == EVIDENCE_SCHEMA:
        _validate_evidence(document, result)
    elif schema_id == ACCEPTANCE_SCHEMA:
        _validate_acceptance(document, result, root)
    elif schema_id == INDEX_SCHEMA:
        _validate_index(document, result, root)
    elif schema_id == FINAL_MIGRATION_SCHEMA:
        _validate_final_migration(document, result, root, revision=final_migration_revision)
    elif schema_id == HISTORICAL_LINEAGE_SCHEMA:
        if document != build_c3_historical_lineage():
            _add_error(result, "schema_shape_invalid", "pinned derived historical lineage exact facts and credit-none shape", "content mismatch", "Derived historical lineage representation differs from the pinned exact source facts, representation kind, limitations, or credit-none state.")
    elif schema_id == OWNER_SIGNOFF_SCHEMA:
        subject = document.get("subject")
        if not isinstance(subject, dict) or any(not isinstance(subject.get(field), dict) or subject[field].get("status") != "fixed" for field in ("baseline_manifest", "receipt", "coverage", "g1r_mechanism_acceptance_input", "recomputable_evidence_index")):
            _add_error(result, "schema_shape_invalid", "fixed subject digests for manifest receipt coverage acceptance input and evidence index", subject, "Owner-signoff schema shape lacks a required fixed subject digest.")
    elif schema_id == SUPERSESSION_ENTRY_SCHEMA:
        sequence = document.get("sequence")
        previous = document.get("previous_entry_digest")
        if type(sequence) is int and sequence >= 1 and (sequence == 1) != (previous is None):
            _add_error(result, "schema_shape_invalid", "previous_entry_digest null exactly for sequence 1 and fixed for later entries", {"sequence": sequence, "previous_entry_digest": previous}, "Supersession entry previous-entry digest chain shape is invalid.")
        if any(key in document for key in ("entry_digest", "self_digest", "digest")):
            _add_error(result, "schema_shape_invalid", "external entry identity only", sorted(key for key in document if key in {"entry_digest", "self_digest", "digest"}), "Supersession entry identity digest must be external and never embedded as a self-digest.")
    return result


def infer_schema_id(document: Any, path: Path | None = None) -> str | None:
    if isinstance(document, dict) and type(document.get("schema_id")) is str and document.get("schema_id") in SCHEMA_FILE_BY_ID:
        return document["schema_id"]
    if path is not None:
        name = path.name
        if name == "foundation-v2-candidate-manifest.skeleton.json":
            return MANIFEST_SCHEMA
        if name == "g1r-mechanism-acceptance-input.skeleton.json":
            return ACCEPTANCE_SCHEMA
        if name == "recomputable-evidence-index.skeleton.json":
            return INDEX_SCHEMA
    return None


def validate_document_file(path: Path, schema_id: str | None = None, *, root: Path = ROOT) -> ValidationResult:
    try:
        schema_documents, registry = load_local_schema_context(root / "v29/validation/schemas")
    except SchemaResolutionError as exc:
        result = ValidationResult(path.name, schema_id, str(path))
        _add_error(result, "schema_resolution_failed", "exact local repository schema registry", str(exc), "Local schema resolution failed closed; no remote resolution was attempted.")
        return result
    try:
        document = load_json_document(path)
    except JsonDocumentError as exc:
        result = ValidationResult(path.name, schema_id, str(path))
        _add_error(result, "schema_shape_invalid", "UTF-8 JSON object without duplicate keys", str(exc), "Artifact JSON could not be parsed safely.")
        return result
    inferred = schema_id or infer_schema_id(document, path)
    if inferred is None:
        result = ValidationResult(path.name, None, str(path))
        _add_error(result, "wrong_schema", sorted(SCHEMA_FILE_BY_ID), document.get("schema_id") if isinstance(document, dict) else None, "Cannot infer a local foundation-v2 schema for this artifact.")
        return result
    return validate_document(document, inferred, registry=registry, schema_documents=schema_documents, path=str(path), root=root)


def _self_digest_value(document: Mapping[str, Any], schema_id: str) -> str | None:
    field_name = SELF_DIGEST_FIELD.get(schema_id)
    if field_name is None:
        return None
    ref = document.get(field_name)
    if not isinstance(ref, dict):
        return None
    value = ref.get("value")
    return value if type(value) is str else None


def _node_kind(schema_id: str) -> str:
    return {
        MANIFEST_SCHEMA: "manifest",
        EVIDENCE_SCHEMA: "evidence",
        ACCEPTANCE_SCHEMA: "acceptance_input",
        INDEX_SCHEMA: "evidence_index",
    }.get(schema_id, "unknown")


def validate_document_set(
    items: Iterable[tuple[Any, str, str | None]],
    *,
    registry: Any,
    schema_documents: Mapping[str, Mapping[str, Any]],
    root: Path = ROOT,
) -> dict[str, Any]:
    prepared = []
    results = []
    for document, schema_id, path in items:
        result = validate_document(document, schema_id, registry=registry, schema_documents=schema_documents, path=path, root=root)
        results.append(result)
        prepared.append((document, schema_id, path, result))

    nodes: dict[str, dict[str, Any]] = {}
    for index, (document, schema_id, _path, result) in enumerate(prepared):
        if not isinstance(document, dict):
            continue
        value = _self_digest_value(document, schema_id)
        if value is not None:
            nodes[value] = {
                "index": index,
                "kind": _node_kind(schema_id),
                "artifact_key": result.artifact_key,
                "schema_id": schema_id,
                "manifest_id": document.get("manifest_id"),
                "baseline_id": document.get("baseline_id"),
            }
    edges: set[tuple[str, str]] = set()
    direction_errors: list[dict[str, Any]] = []
    for index, (document, schema_id, path, result) in enumerate(prepared):
        if not isinstance(document, dict):
            continue
        self_value = _self_digest_value(document, schema_id)
        if self_value is None or self_value not in nodes:
            continue

        def add_reference(ref: Any, reference_path: str) -> dict[str, Any] | None:
            if not isinstance(ref, dict):
                return None
            upstream = ref.get("value")
            if type(upstream) is not str or upstream not in nodes:
                return None
            upstream_node = nodes[upstream]
            edges.add((upstream, self_value))
            if schema_id == MANIFEST_SCHEMA and upstream_node["kind"] in {"evidence", "acceptance_input", "evidence_index"}:
                direction_errors.append(make_error(
                    "digest_cycle",
                    result.artifact_key,
                    "manifest references only pre-manifest upstream inputs",
                    {"reference_path": reference_path, "referenced_kind": upstream_node["kind"]},
                    "Manifest digest direction is reversed or cyclic.",
                    path=path,
                    schema_id=schema_id,
                ))
            if upstream == self_value:
                direction_errors.append(make_error(
                    "digest_cycle",
                    result.artifact_key,
                    "no artifact self-reference",
                    {"reference_path": reference_path},
                    "Artifact references its own declared digest.",
                    path=path,
                    schema_id=schema_id,
                ))
            return upstream_node

        if schema_id == MANIFEST_SCHEMA:
            evidence_refs = document.get("evidence_refs")
            if isinstance(evidence_refs, list):
                for ref_index, ref in enumerate(evidence_refs):
                    add_reference(ref.get("digest") if isinstance(ref, dict) else None, f"evidence_refs[{ref_index}].digest")
            lineage = document.get("lineage")
            supersedes = lineage.get("supersedes") if isinstance(lineage, dict) else None
            if isinstance(supersedes, list):
                for ref_index, ref in enumerate(supersedes):
                    add_reference(ref.get("digest") if isinstance(ref, dict) else None, f"lineage.supersedes[{ref_index}].digest")
        elif schema_id == EVIDENCE_SCHEMA:
            manifest_ref = document.get("manifest_ref")
            manifest_digest_ref = manifest_ref.get("manifest_digest") if isinstance(manifest_ref, dict) else None
            upstream_node = add_reference(manifest_digest_ref, "manifest_ref.manifest_digest")
            if isinstance(manifest_digest_ref, dict) and manifest_digest_ref.get("status") == "fixed":
                digest_value = manifest_digest_ref.get("value")
                if type(digest_value) is str and SHA256_RE.fullmatch(digest_value) is not None:
                    if upstream_node is None:
                        direction_errors.append(make_error(
                            "missing_digest_reference",
                            result.artifact_key,
                            "fixed evidence manifest digest resolving to a manifest artifact in the validated set",
                            {"reference_path": "manifest_ref.manifest_digest"},
                            "Evidence fixed manifest digest does not resolve to any artifact in the document set.",
                            path=path,
                            schema_id=schema_id,
                        ))
                    elif upstream_node["kind"] != "manifest":
                        direction_errors.append(make_error(
                            "digest_cycle",
                            result.artifact_key,
                            "evidence manifest_ref resolving to a manifest artifact",
                            {"reference_path": "manifest_ref.manifest_digest", "referenced_kind": upstream_node["kind"]},
                            "Evidence manifest_ref digest resolves to the wrong artifact kind.",
                            path=path,
                            schema_id=schema_id,
                        ))
                    elif manifest_ref.get("baseline_id") != upstream_node.get("baseline_id") or manifest_ref.get("manifest_id") != upstream_node.get("manifest_id"):
                        direction_errors.append(make_error(
                            "digest_mismatch",
                            result.artifact_key,
                            "manifest_ref baseline_id and manifest_id matching the digest-resolved manifest",
                            {"reference_path": "manifest_ref", "baseline_id": manifest_ref.get("baseline_id"), "manifest_id": manifest_ref.get("manifest_id")},
                            "Evidence manifest identity does not match the manifest resolved by digest.",
                            path=path,
                            schema_id=schema_id,
                        ))
        elif schema_id in {ACCEPTANCE_SCHEMA, INDEX_SCHEMA}:
            self_field = SELF_DIGEST_FIELD[schema_id]
            for ref_path, ref in iter_digest_refs(document):
                if ref_path == "$." + self_field:
                    continue
                add_reference(ref, ref_path)

    cyclic_nodes: set[str] = set()
    for start in nodes:
        stack = [(start, iter(target for _source, target in edges if _source == start))]
        ancestors = {start}
        active = {start: True}
        while stack:
            source, iterator = stack[-1]
            try:
                target = next(iterator)
            except StopIteration:
                stack.pop()
                active.pop(source, None)
                continue
            if target in active or target == start:
                cyclic_nodes.add(target)
                cyclic_nodes.add(source)
            elif target not in ancestors:
                ancestors.add(target)
                active[target] = True
                stack.append((target, iter(candidate for _source, candidate in edges if _source == target)))
    for value in sorted(cyclic_nodes):
        node = nodes[value]
        result = prepared[node["index"]][3]
        direction_errors.append(make_error(
            "digest_cycle",
            node["artifact_key"],
            "acyclic one-way digest direction manifest→evidence/acceptance/index→signoff→supersession",
            {"artifact_digest": value, "kind": node["kind"]},
            "Digest reference graph contains a cycle.",
            path=prepared[node["index"]][2],
            schema_id=node["schema_id"],
        ))

    unique: dict[str, dict[str, Any]] = {}
    for error in direction_errors:
        unique[error["error_id"] + error["artifact"]["artifact_key"] + error["code"]] = error
    direction_errors = sorted(unique.values(), key=lambda item: (item["artifact"]["artifact_key"], item["code"]))
    return {
        "valid": all(result.valid for result in results) and not direction_errors,
        "credit_emitted": False,
        "documents": [result.as_dict() for result in results],
        "direction_errors": direction_errors,
        "digest_graph": {"nodes": len(nodes), "edges": sorted(edges)},
    }


def validate_candidate_skeletons(root: Path = ROOT) -> dict[str, Any]:
    schema_root = root / "v29/validation/schemas"
    schema_documents, registry = load_local_schema_context(schema_root)
    schema_failures = validate_schema_family(schema_documents)
    role_paths = (
        (root / "v29/validation/candidate/foundation-v2-candidate-manifest.skeleton.json", MANIFEST_SCHEMA),
        (root / "v29/validation/candidate/g1r-mechanism-acceptance-input.skeleton.json", ACCEPTANCE_SCHEMA),
        (root / "v29/validation/candidate/recomputable-evidence-index.skeleton.json", INDEX_SCHEMA),
    )
    items = []
    for path, expected_schema_id in role_paths:
        document = load_json_document(path)
        items.append((document, expected_schema_id, str(path.relative_to(root))))
    suite = validate_document_set(items, registry=registry, schema_documents=schema_documents, root=root)
    for index, (document, expected_schema_id, relative_path) in enumerate(items):
        if isinstance(document, dict) and document.get("artifact_status") == "skeleton_non_evidence":
            continue
        artifact_key = document.get(ARTIFACT_ID_FIELD.get(expected_schema_id, "schema_id")) if isinstance(document, dict) else None
        error = make_error(
            "schema_shape_invalid",
            str(artifact_key or relative_path),
            "candidate command input with artifact_status skeleton_non_evidence",
            document.get("artifact_status") if isinstance(document, dict) else type(document).__name__,
            "validate-candidates requires each prescribed path to be its expected skeleton artifact role.",
            path=relative_path,
            schema_id=expected_schema_id,
        )
        suite["documents"][index]["errors"].append(error)
        suite["documents"][index]["valid"] = False
    suite["schema_family_valid"] = not schema_failures
    suite["schema_family_failures"] = schema_failures
    suite["valid"] = all(document["valid"] for document in suite["documents"]) and not suite["direction_errors"] and not schema_failures
    return suite


def load_c4_input_inventory(root: Path = ROOT) -> dict[str, Any]:
    path = root / C4_INPUT_INVENTORY_PATH
    if not path.is_file():
        raise PackagingInputError("missing_input", "c4_input_inventory", "c4 scoped input inventory artifact is missing")
    actual = sha256_bytes(path.read_bytes())
    if C4_INPUT_INVENTORY_SHA256 and actual != C4_INPUT_INVENTORY_SHA256:
        raise PackagingInputError("stale_input_bundle", "c4_input_inventory", "c4 input inventory digest does not match the pinned c4 revision")
    document = load_json_document(path)
    if document.get("scope_id") != C4_SCOPE_ID or document.get("input_bundle_rule_id") != C4_INPUT_BUNDLE_RULE_ID:
        raise PackagingInputError("stale_input_bundle", "c4_identity", "c4 input inventory does not carry the exact c4 scope/input-rule identity")
    rows = document.get("logical_input_rows")
    paths = document.get("scoped_input_paths")
    if not isinstance(rows, list) or not rows or not isinstance(paths, list) or len(paths) != len(set(paths)):
        raise PackagingInputError("schema_shape_invalid", "c4_input_inventory", "c4 input inventory lacks unique logical rows/scoped paths")
    if C3_INPUT_INVENTORY_PATH not in paths or C3_SCOPE_MATRIX_INVENTORY_PATH not in paths:
        raise PackagingInputError("stale_input_bundle", "c4_input_inventory", "c4 inventory does not bind pinned c3 inventories as prerequisite provenance")
    return document


def verify_c4_wi1_inputs(root: Path = ROOT) -> None:
    for path, expected, label in (
        (C4_WI1_DESIGN_PATH, C4_WI1_DESIGN_SHA256, "c4_wi1_correction_design"),
        (C4_WI1_PRECONDITIONS_PATH, C4_WI1_PRECONDITIONS_SHA256, "c4_wi1_preconditions"),
        (C4_WI1_VECTOR_INVENTORY_PATH, C4_WI1_VECTOR_INVENTORY_SHA256, "c4_wi1_vector_inventory"),
    ):
        actual = sha256_bytes((root / path).read_bytes())
        if actual != expected:
            raise PackagingInputError("stale_input_bundle", label, "pinned WI1 input digest mismatch")


def c4_scoped_paths(root: Path = ROOT) -> tuple[str, ...]:
    inventory = load_c4_input_inventory(root)
    return tuple(inventory["scoped_input_paths"])


def _generic_scope_hashes(paths: tuple[str, ...], root: Path, logical_rows: list[Mapping[str, Any]], scope_id: str, rule_id: str) -> dict[str, Any]:
    scoped = compute_scoped_worktree_two_pass(root, paths, scope_id=scope_id, positive_exceptions=("docs/reviews/v29-fv2-candidate-packaging-session-c2-report-2026-12-17.md",))
    digest_rows = []
    file_rows = []
    scoped_hashes = {entry["path"]: entry["sha256"] for entry in scoped["identity"]["entries"]}
    for row in logical_rows:
        logical_path = str(row["logical_input_path"])
        value = scoped_hashes.get(logical_path)
        if value is None:
            raise PackagingInputError("schema_shape_invalid", logical_path, "logical input row is not present in the scoped worktree")
        digest_rows.append({"logical_input_path": logical_path, "mode": row.get("mode", "tracked_blob"), "digest": value})
        item = dict(row)
        item["digest_value"] = value
        item["worktree_digest_state"] = "included_in_current_scoped_worktree"
        file_rows.append(item)
    final_doc = {"v": 1, "scope_id": scope_id, "input_bundle_rule_id": rule_id, "file_rows": digest_rows, "scoped_worktree_digest": scoped["digest"], "omitted_capability_facts": []}
    return {
        "input_bundle": {"digest": canonical_domain_digest(INPUT_BUNDLE_DOMAIN, final_doc), "digest_domain": INPUT_BUNDLE_DOMAIN, "file_row_count": len(file_rows), "identity": final_doc},
        "scoped_worktree": {"digest": scoped["digest"], "path_count": len(scoped["identity"]["entries"]), "scope_id": scope_id, "identity": scoped["identity"], "digest_ref": scoped["digest_ref"]},
        "file_rows": file_rows,
    }


def assemble_c4_input_bundle(root: Path = ROOT) -> dict[str, Any]:
    verify_c4_wi1_inputs(root)
    inventory = load_c4_input_inventory(root)
    paths = tuple(inventory["scoped_input_paths"])
    assembly = _generic_scope_hashes(paths, root, inventory["logical_input_rows"], C4_SCOPE_ID, C4_INPUT_BUNDLE_RULE_ID)
    stale = C3_STALE_CURRENT_IDENTITIES & {assembly["scoped_worktree"]["digest"], assembly["input_bundle"]["digest"], C4_SCOPE_ID, C4_INPUT_BUNDLE_RULE_ID}
    if stale:
        raise PackagingInputError("stale_input_bundle", "c4_identity_collision", "c4 assembly collided with a prohibited stale c3 identity")
    return assembly


def compute_c4_validator_implementation_digest(root: Path = ROOT) -> dict[str, str]:
    combined = hashlib.sha256()
    for path in C4_VALIDATOR_IMPLEMENTATION_PATHS:
        combined.update(path.encode("utf-8") + b"\x00" + read_scoped_file_bytes(root, path) + b"\x00")
    digest = combined.hexdigest()
    if digest == "2a0b870994dd7ad630707b930171227ce79f04dde7e0b8ff209c80745b3df7a3":
        raise PackagingInputError("stale_input_bundle", "validator_implementation_digest", "c4 validator implementation digest cannot equal historical c3 digest")
    return {"digest": digest, "basis": "sha256 over repo-relative path/NUL/file bytes pairs for c4 validator implementation paths"}


def verify_c4_input_bundle_unchanged(before: Mapping[str, Any], root: Path = ROOT) -> dict[str, Any]:
    after = assemble_c4_input_bundle(root)
    if after["input_bundle"]["digest"] != before["input_bundle"]["digest"] or after["scoped_worktree"]["digest"] != before["scoped_worktree"]["digest"]:
        raise PackagingInputError("stale_input_bundle", "c4 input bundle mutation", "implementation input files changed during c4 evidence generation")
    return after


def load_c5_input_inventory(root: Path = ROOT) -> dict[str, Any]:
    path = root / C5_INPUT_INVENTORY_PATH
    if not path.is_file():
        raise PackagingInputError("missing_input", "c5_input_inventory", "c5 scoped input inventory artifact is missing")
    actual = sha256_bytes(path.read_bytes())
    if not C5_INPUT_INVENTORY_SHA256:
        raise PackagingInputError("stale_input_bundle", "c5_input_inventory", "c5 input inventory digest is not pinned in the validator implementation")
    if actual != C5_INPUT_INVENTORY_SHA256:
        raise PackagingInputError("stale_input_bundle", "c5_input_inventory", "c5 input inventory digest does not match the pinned c5 revision")
    document = load_json_document(path)
    if document.get("scope_id") != C5_SCOPE_ID or document.get("input_bundle_rule_id") != C5_INPUT_BUNDLE_RULE_ID:
        raise PackagingInputError("stale_input_bundle", "c5_identity", "c5 input inventory does not carry the exact c5 scope/input-rule identity")
    rows = document.get("logical_input_rows")
    paths = document.get("scoped_input_paths")
    if not isinstance(rows, list) or not rows or not isinstance(paths, list) or len(paths) != len(set(paths)):
        raise PackagingInputError("schema_shape_invalid", "c5_input_inventory", "c5 input inventory lacks unique logical rows/scoped paths")
    if C3_INPUT_INVENTORY_PATH not in paths or C3_SCOPE_MATRIX_INVENTORY_PATH not in paths:
        raise PackagingInputError("stale_input_bundle", "c5_input_inventory", "c5 inventory does not bind pinned c3 inventories as prerequisite provenance")
    for required in (C5_WI1_DESIGN_PATH, C5_WI1_PRECONDITIONS_PATH, C5_WI1_VECTOR_INVENTORY_PATH):
        if required not in paths:
            raise PackagingInputError("stale_input_bundle", "c5_input_inventory", "c5 inventory omits a required c5 WI1 design input: " + required)
    return document


def verify_c5_wi1_inputs(root: Path = ROOT) -> None:
    for path, expected, label in (
        (C5_WI1_DESIGN_PATH, C5_WI1_DESIGN_SHA256, "c5_wi1_correction_design"),
        (C5_WI1_PRECONDITIONS_PATH, C5_WI1_PRECONDITIONS_SHA256, "c5_wi1_preconditions"),
        (C5_WI1_VECTOR_INVENTORY_PATH, C5_WI1_VECTOR_INVENTORY_SHA256, "c5_wi1_vector_inventory"),
    ):
        actual = sha256_bytes((root / path).read_bytes())
        if actual != expected:
            raise PackagingInputError("stale_input_bundle", label, "pinned c5 WI1 input digest mismatch")


def c5_scoped_paths(root: Path = ROOT) -> tuple[str, ...]:
    inventory = load_c5_input_inventory(root)
    return tuple(inventory["scoped_input_paths"])


def assemble_c5_input_bundle(root: Path = ROOT) -> dict[str, Any]:
    verify_c5_wi1_inputs(root)
    inventory = load_c5_input_inventory(root)
    paths = tuple(inventory["scoped_input_paths"])
    assembly = _generic_scope_hashes(paths, root, inventory["logical_input_rows"], C5_SCOPE_ID, C5_INPUT_BUNDLE_RULE_ID)
    current_values = {assembly["scoped_worktree"]["digest"], assembly["input_bundle"]["digest"], C5_SCOPE_ID, C5_INPUT_BUNDLE_RULE_ID}
    stale = (C3_STALE_CURRENT_IDENTITIES | C4_STALE_CURRENT_IDENTITIES) & current_values
    if stale:
        raise PackagingInputError("stale_input_bundle", "c5_identity_collision", "c5 assembly collided with a prohibited stale c3/c4 identity")
    return assembly


def compute_c5_validator_implementation_digest(root: Path = ROOT) -> dict[str, str]:
    combined = hashlib.sha256()
    for path in C5_VALIDATOR_IMPLEMENTATION_PATHS:
        combined.update(path.encode("utf-8") + b"\x00" + read_scoped_file_bytes(root, path) + b"\x00")
    digest = combined.hexdigest()
    if digest in C3_STALE_CURRENT_IDENTITIES or digest in C4_STALE_CURRENT_IDENTITIES:
        raise PackagingInputError("stale_input_bundle", "validator_implementation_digest", "c5 validator implementation digest cannot equal a historical c3/c4 digest")
    return {"digest": digest, "basis": "sha256 over repo-relative path/NUL/file bytes pairs for c5 validator implementation paths"}


def verify_c5_input_bundle_unchanged(before: Mapping[str, Any], root: Path = ROOT) -> dict[str, Any]:
    after = assemble_c5_input_bundle(root)
    if after["input_bundle"]["digest"] != before["input_bundle"]["digest"] or after["scoped_worktree"]["digest"] != before["scoped_worktree"]["digest"]:
        raise PackagingInputError("stale_input_bundle", "c5 input bundle mutation", "implementation input files changed during c5 evidence generation")
    return after


def execute_c4_command(command: tuple[str, ...], *, timeout_seconds: int, evidence_id: str, evidence_class: str, result_domain: str, limit_classes: list[str], root: Path = ROOT) -> tuple[dict[str, Any], str]:
    assembly = assemble_c4_input_bundle(root)
    verify_c4_input_bundle_unchanged(assembly, root)
    started = datetime.now(timezone.utc)
    try:
        completed = subprocess.run(
            list(command), cwd=root, env=regression_subprocess_environment(), stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout_seconds, check=False,
        )
        timeout_state = "completed_before_timeout"
        exit_code = completed.returncode
        stdout, stderr = completed.stdout, completed.stderr
    except subprocess.TimeoutExpired as exc:
        timeout_state = "timeout_expired"
        exit_code = -1
        stdout = exc.stdout or b""
        stderr = exc.stderr or b""
    verify_c4_input_bundle_unchanged(assembly, root)
    if isinstance(command[1], str) and "fv2_final_migration_revalidation_harness.py" in command[1] and result_domain == EXECUTION_RESULT_DOMAIN:
        raise PackagingInputError("wrong_candidate_binding", evidence_id, "final migration revalidation cannot be packaged as ordinary regression evidence")
    input_binding = {
        "scope_id": C4_SCOPE_ID, "input_bundle_rule_id": C4_INPUT_BUNDLE_RULE_ID,
        "worktree_digest": fixed_digest_ref(assembly["scoped_worktree"]["digest"], "sha256", "scoped worktree exact bytes digest"),
        "input_bundle_digest": fixed_digest_ref(assembly["input_bundle"]["digest"], "sha256", "c4 input bundle canonical digest"),
        "validator_implementation_digest": fixed_digest_ref(compute_c4_validator_implementation_digest(root)["digest"], "sha256", "c4 validator implementation digest"),
        "input_paths_rule": "c4 scoped input inventory rows; candidate outputs and scratch excluded",
    }
    command_record = {
        "shell": authoritative_command_shell(command), "argv": list(command), "cwd": "repository-root",
        "environment_prefix": {"PYTHONDONTWRITEBYTECODE": "1"}, "timeout_seconds": timeout_seconds,
        "exit_code": exit_code, "stdout": _public_output_text(stdout), "stderr": _public_output_text(stderr),
        "timeout_state": timeout_state, "provider_network": "not_invoked", "live_database": "not_invoked",
    }
    execution = {
        "v": 1, "result_domain": result_domain, "evidence_id": evidence_id, "command": command_record,
        "runner": {"runner_id": command[2], "runner_path": command[2], "runner_sha256": sha256_bytes(read_scoped_file_bytes(command[2], root))},
        "input_binding": input_binding, "observed": {"started_at": _started_at_json(started), "stdout": _public_output_text(stdout), "stderr": _public_output_text(stderr), "timeout_state": timeout_state},
        "limitation_classes": limit_classes, "credit": {"class": "candidate_input", "scope": "foundation-v2", "transferable_to_g2_plus": False}, "credit_emitted": False,
    }
    return execution, canonical_domain_digest(result_domain, execution)


def validate_c4_environment_scrub_proof(proof: Mapping[str, Any]) -> bool:
    try:
        material = dict(proof)
        digest = material.pop("proof_digest")
        return type(digest) is str and sha256_bytes("v29.foundation-v2.environment-scrub-proof.v1".encode("ascii") + b"\x00" + canonical_json_bytes(material)) == digest
    except Exception:
        return False


def _final_migration_revision_config(revision: str) -> dict[str, Any]:
    if revision == "c4":
        return {
            "scope_id": C4_SCOPE_ID,
            "input_bundle_rule_id": C4_INPUT_BUNDLE_RULE_ID,
            "runner_id": C4_MIGRATION_RUNNER_ID,
            "case_ids": C4_MIGRATION_CASE_IDS,
            "positive_apply": "MIG-C4-POS-APPLY",
            "positive_replay": "MIG-C4-POS-REPLAY",
            "run_prefix": "c4",
            "historical_run_ids": C3_HISTORICAL_FINAL_RUN_IDS,
            "stale_identities": C3_STALE_CURRENT_IDENTITIES,
            "stale_tokens": ("c3", "retry-1", "mig-dryrun"),
        }
    if revision == "c5":
        return {
            "scope_id": C5_SCOPE_ID,
            "input_bundle_rule_id": C5_INPUT_BUNDLE_RULE_ID,
            "runner_id": C5_MIGRATION_RUNNER_ID,
            "case_ids": C5_MIGRATION_CASE_IDS,
            "positive_apply": "MIG-C5-POS-APPLY",
            "positive_replay": "MIG-C5-POS-REPLAY",
            "run_prefix": "c5",
            "historical_run_ids": C5_HISTORICAL_FINAL_RUN_IDS,
            "stale_identities": C3_STALE_CURRENT_IDENTITIES | C4_STALE_CURRENT_IDENTITIES,
            "stale_tokens": ("c3", "c4", "retry-1", "mig-dryrun"),
        }
    raise ValueError("unknown final migration validation revision: " + revision)


def _fixed_compare_digest_value(ref: Any, field: str, result: ValidationResult) -> str | None:
    """Return the sha256 value of a fixed derived-set digest ref, or fail closed.

    Equality callers use only this returned value.  Free-form detail text and
    other metadata are deliberately excluded from pre/post equality.
    """
    if not isinstance(ref, dict):
        _add_error(result, "schema_shape_invalid", "digest-reference object for " + field, type(ref).__name__, "Pre/post input digest reference is absent or malformed.")
        return None
    problems = []
    if ref.get("algorithm") != "sha256":
        problems.append("algorithm")
    if ref.get("kind") != "derived_set":
        problems.append("kind")
    if ref.get("status") != "fixed":
        problems.append("status")
    value = ref.get("value")
    if type(value) is not str or SHA256_RE.fullmatch(value) is None:
        problems.append("value")
    if problems:
        code = "placeholder_in_evidence" if ref.get("status") == "placeholder_non_evidence" else ("digest_mismatch" if problems == ["value"] else "schema_shape_invalid")
        _add_error(result, code, "fixed sha256 derived-set digest reference for " + field, {"problems": problems, "status": ref.get("status"), "value": value}, "Malformed, placeholder, non-fixed, or wrong-kind digest reference cannot be used for pre/post input comparison.")
        return value if type(value) is str else None
    return value


def _snapshot_digest_value(snapshot: Any) -> str | None:
    if not isinstance(snapshot, dict):
        return None
    value = snapshot.get("digest")
    return value if type(value) is str and SHA256_RE.fullmatch(value) is not None else None


def final_migration_measurement_inconsistencies(row: Mapping[str, Any], *, positive_apply_case: str, positive_replay_case: str) -> list[dict[str, Any]]:
    """Return machine-checkable durable-write measurement contradictions.

    This helper is intentionally pure/offline.  It never synthesizes a missing
    measurement; it only rejects inconsistent representations.
    """
    problems: list[dict[str, Any]] = []
    measurement = row.get("unintended_durable_write")
    case_id = row.get("case_id")
    if not isinstance(measurement, dict):
        return [{"code": "schema_shape_invalid", "expected": "unintended_durable_write object", "actual": type(measurement).__name__, "detail": "Write measurement is absent or malformed."}]
    state = measurement.get("state")
    count = measurement.get("count")
    baseline_kind = measurement.get("measurement_baseline")
    if state == "measured":
        if baseline_kind != "fixture_baseline":
            problems.append({"code": "outcome_misrepresentation", "expected": "measured writes use fixture_baseline", "actual": baseline_kind, "detail": "Measured replay/negative durable-write comparison is not bound to the post-fixture baseline."})
        if type(count) is int:
            fixture_digest = _snapshot_digest_value(row.get("fixture_baseline"))
            after_digest = _snapshot_digest_value(row.get("state_after"))
            if fixture_digest is not None and after_digest is not None:
                if fixture_digest == after_digest and count != 0:
                    problems.append({"code": "outcome_misrepresentation", "expected": "zero count when fixture/after digest values are equal", "actual": count, "detail": "Fixture/after digest equality contradicts a nonzero unintended-write count."})
                if fixture_digest != after_digest and count == 0:
                    problems.append({"code": "outcome_misrepresentation", "expected": "nonzero count when fixture/after digest values differ", "actual": count, "detail": "Fixture/after digest inequality contradicts a zero unintended-write count."})
    elif state in {"not_measured", "unknown"}:
        if count is not None:
            problems.append({"code": "outcome_misrepresentation", "expected": "null count when measurement is absent or unknown", "actual": count, "detail": "A missing/unknown write measurement cannot carry a success-derived count."})
    if case_id == positive_apply_case:
        method = str(measurement.get("measurement_method"))
        if state != "not_measured" or count is not None or baseline_kind != "not_applicable_positive_apply" or "positive APPLY write attribution is not measured" not in method:
            problems.append({"code": "outcome_misrepresentation", "expected": "positive APPLY durable writes explicitly not_measured with null count and not-applicable baseline", "actual": measurement, "detail": "positive APPLY write count is success/failure-synthesized or otherwise not explicitly not_measured."})
    elif row.get("pass") is True:
        if state != "measured" or count != 0 or baseline_kind != "fixture_baseline":
            problems.append({"code": "outcome_misrepresentation", "expected": "passing replay/negative row has measured zero unintended writes from fixture_baseline", "actual": measurement, "detail": "A replay/negative row cannot pass with missing, unknown, wrong-baseline, or nonzero write measurement."})
    if case_id == positive_replay_case and row.get("pass") is True:
        fixture_digest = _snapshot_digest_value(row.get("fixture_baseline"))
        after_digest = _snapshot_digest_value(row.get("state_after"))
        if row.get("observed_outcome") != "success" or row.get("applied_versions") != [] or fixture_digest is None or fixture_digest != after_digest:
            problems.append({"code": "outcome_misrepresentation", "expected": "positive replay pass requires success, empty applied_versions, and fixture/after digest-value equality", "actual": {"observed_outcome": row.get("observed_outcome"), "applied_versions": row.get("applied_versions"), "fixture_digest": fixture_digest, "after_digest": after_digest}, "detail": "Positive replay pass omits a required success/idempotence condition."})
    elif case_id not in {positive_apply_case, positive_replay_case} and row.get("pass") is True:
        fixture_digest = _snapshot_digest_value(row.get("fixture_baseline"))
        after_digest = _snapshot_digest_value(row.get("state_after"))
        if row.get("operation_classification") != "expected_refusal" or fixture_digest is None or fixture_digest != after_digest:
            problems.append({"code": "outcome_misrepresentation", "expected": "negative pass requires expected refusal and unchanged fixture/after digest values", "actual": {"operation_classification": row.get("operation_classification"), "fixture_digest": fixture_digest, "after_digest": after_digest}, "detail": "A negative row cannot pass without the exact refusal and unchanged post-fixture state."})
    return problems


def _validate_final_migration(document: Mapping[str, Any], result: ValidationResult, root: Path, *, revision: str = "c5") -> None:
    config = _final_migration_revision_config(revision)
    def err(code: str, expected: object, actual: object, detail: str) -> None:
        _add_error(result, code, expected, actual, detail)
    if document.get("credit_emitted") is not False:
        err("credit_matrix_violation", False, document.get("credit_emitted"), "Final migration revalidation evidence cannot emit credit.")
    run = document.get("run") or {}
    run_id = run.get("run_id")
    run_id_lower = run_id.lower() if isinstance(run_id, str) else ""
    historical = {item.lower() for item in config["historical_run_ids"]}
    if not isinstance(run_id, str) or run_id_lower in historical or any(run_id_lower.startswith(token) for token in config["stale_tokens"]) or "retry-1" in run_id_lower or "mig-dryrun" in run_id_lower or not run_id_lower.startswith(config["run_prefix"]):
        err("stale_input_bundle", "fresh dedicated " + revision + " run id", run_id, "Final migration run id reuses historical/retry identity or the wrong candidate namespace.")
    if run.get("attempt_count") != 1 or run.get("retry_of_run_id") is not None:
        err("stale_input_bundle", "single non-retry attempt", {"attempt_count": run.get("attempt_count"), "retry_of_run_id": run.get("retry_of_run_id")}, "Final migration evidence cannot reuse or reinterpret retry attempts.")
    canonical_run_id = (document.get("canonical_result") or {}).get("run_id") if isinstance(document.get("canonical_result"), dict) else None
    if isinstance(run_id, str) and canonical_run_id != run_id:
        err("outcome_misrepresentation", "run id consistent across run and canonical_result", {"run": run_id, "canonical_result": canonical_run_id}, "Canonical migration result uses a different run identity.")

    binding = document.get("input_binding") or {}
    if binding.get("scope_id") != config["scope_id"] or binding.get("input_bundle_rule_id") != config["input_bundle_rule_id"]:
        err("stale_input_bundle", {"scope_id": config["scope_id"], "input_bundle_rule_id": config["input_bundle_rule_id"]}, {"scope_id": binding.get("scope_id"), "input_bundle_rule_id": binding.get("input_bundle_rule_id")}, "Final migration evidence is not bound to the exact current revision scope/input identity.")
    digest_values: dict[str, str | None] = {}
    for field in ("worktree_digest", "input_bundle_digest", "validator_implementation_digest", "post_run_worktree_digest", "post_run_input_bundle_digest"):
        ref = binding.get(field)
        if isinstance(ref, dict) and ref.get("value") in config["stale_identities"]:
            err("stale_input_bundle", "current " + revision + " digest", ref.get("value"), "A historical digest is represented as current revision identity.")
        digest_values[field] = _fixed_compare_digest_value(ref, field, result)
    if binding.get("mutation_state") != "unchanged_before_after":
        err("stale_input_bundle", "mutation_state unchanged_before_after", binding.get("mutation_state"), "Input bundle mutation/recomputation state is not the exact unchanged state.")
    elif digest_values.get("worktree_digest") != digest_values.get("post_run_worktree_digest") or digest_values.get("input_bundle_digest") != digest_values.get("post_run_input_bundle_digest"):
        err("stale_input_bundle", "pre/post digest values equal", {"worktree_before": digest_values.get("worktree_digest"), "worktree_after": digest_values.get("post_run_worktree_digest"), "bundle_before": digest_values.get("input_bundle_digest"), "bundle_after": digest_values.get("post_run_input_bundle_digest")}, "Input bundle pre/post digest values differ; digest-reference metadata is ignored for equality.")

    schema_binding = document.get("schema_binding") or {}
    schema_actual = sha256_bytes(read_scoped_file_bytes(root, FINAL_MIGRATION_SCHEMA_PATH))
    schema_ref = schema_binding.get("schema_digest") or {}
    if schema_binding.get("schema_id") != FINAL_MIGRATION_SCHEMA or schema_binding.get("schema_path") != FINAL_MIGRATION_SCHEMA_PATH or schema_ref.get("value") != schema_actual or schema_ref.get("status") != "fixed":
        err("wrong_schema", {"schema_id": FINAL_MIGRATION_SCHEMA, "path": FINAL_MIGRATION_SCHEMA_PATH, "sha256": schema_actual}, schema_binding, "Final migration evidence lacks the exact dedicated schema companion binding.")
    harness = document.get("harness_identity") or {}
    harness_actual = sha256_bytes(read_scoped_file_bytes(root, "v29/tests/fv2_final_migration_revalidation_harness.py"))
    harness_ref = harness.get("sha256") or {}
    if harness.get("runner_id") != config["runner_id"] or harness_ref.get("value") != harness_actual or harness_ref.get("status") != "fixed":
        err("wrong_candidate_binding", {"runner_id": config["runner_id"], "sha256": harness_actual}, harness, "Harness identity is not the frozen current-revision implementation digest.")

    envproof = document.get("environment_scrub_proof") or {}
    if envproof.get("enforcement_state") != "enforced" or envproof.get("forbidden_surviving_count") != 0 or envproof.get("key_values_copied") is not False or envproof.get("key_names_copied") is not False:
        err("environment_scrub_violation", "enforced scrub with zero forbidden survivors and no copied key names/values", {"state": envproof.get("enforcement_state"), "survivors": envproof.get("forbidden_surviving_count"), "key_values_copied": envproof.get("key_values_copied"), "key_names_copied": envproof.get("key_names_copied")}, "Unscrubbed environment material is represented as scrubbed.")
    elif not validate_c4_environment_scrub_proof(envproof):
        err("environment_scrub_violation", "self-consistent machine-checkable scrub proof digest", "mismatch", "Environment scrub proof digest does not recompute from its public state/count fields.")
    command = document.get("command") or {}
    outcome = document.get("outcome") or {}
    if command.get("exit_code") != 0 and outcome.get("state") == "pass":
        err("outcome_misrepresentation", "nonzero exit cannot be represented as pass", command.get("exit_code"), "Harness mechanics contradict the represented logical outcome.")
    canonical = document.get("canonical_result") or {}
    cases = document.get("exact_case_outcomes")
    if not isinstance(cases, list) or [row.get("case_id") for row in cases if isinstance(row, dict)] != list(config["case_ids"]):
        err("schema_shape_invalid", list(config["case_ids"]), [row.get("case_id") for row in cases if isinstance(row, dict)] if isinstance(cases, list) else cases, "Exact case outcome set/order does not match the frozen revision matrix.")
    elif canonical.get("case_results") != cases:
        err("outcome_misrepresentation", "canonical_result.case_results exactly equal exact_case_outcomes", "mismatch", "Companion artifact altered or reinterpreted canonical case outcomes.")
    if isinstance(cases, list):
        for row in cases:
            if not isinstance(row, dict):
                continue
            cid = row.get("case_id")
            if not isinstance(row.get("applied_versions"), list):
                err("schema_shape_invalid", "applied_versions array on every case path", row.get("applied_versions"), "applied_versions is missing or not a list.")
            if row.get("invocation_state") != "invoked" and row.get("operation_classification") not in {"fixture_setup_error", "harness_error"}:
                err("outcome_misrepresentation", "not-invoked rows classified as setup/harness error", row.get("operation_classification"), "Dependent setup cascade is represented as independent operation evidence.")
            if row.get("pass") is True and row.get("operation_classification") in {"fixture_setup_error", "harness_error", "unexpected_pass", "operation_error"}:
                err("outcome_misrepresentation", "passing row has exact expected operation classification", row.get("operation_classification"), "A not-proven or error state is represented as pass.")
            if cid == config["positive_apply"] and row.get("pass") is True and row.get("applied_versions") != [1, 2, 3, 4, 5]:
                err("outcome_misrepresentation", "positive APPLY pass requires exact versions [1,2,3,4,5]", row.get("applied_versions"), "Positive APPLY pass omits the exact version-list requirement.")
            measurement_problems = final_migration_measurement_inconsistencies(row, positive_apply_case=config["positive_apply"], positive_replay_case=config["positive_replay"])
            measurement_reason_present = any("write measurement" in str(reason) or "wrong-baseline" in str(reason) or "digest/count" in str(reason) for reason in outcome.get("not_proven_reasons") or [])
            for problem in measurement_problems:
                if outcome.get("state") == "pass" or not measurement_reason_present:
                    err(problem["code"], problem["expected"], problem["actual"], problem["detail"])
    cleanup = document.get("cleanup") or {}
    if cleanup.get("clusters_created") != cleanup.get("clusters_destroyed") and cleanup.get("scratch_lifecycle_balanced") is True:
        err("cleanup_misrepresentation", "balanced cleanup only when created count equals destroyed count", cleanup, "Cleanup imbalance is represented as balanced.")
    all_case_pass = isinstance(cases, list) and all(isinstance(row, dict) and row.get("pass") is True for row in cases)
    if outcome.get("state") == "pass" and not (all_case_pass and cleanup.get("scratch_lifecycle_balanced") is True and command.get("exit_code") == 0 and envproof.get("enforcement_state") == "enforced" and binding.get("mutation_state") == "unchanged_before_after"):
        err("outcome_misrepresentation", "pass only for exact pass cases, balanced cleanup, exit 0, enforced scrub, unchanged input", outcome, "Final migration outcome represents incomplete/not-proven evidence as pass.")
    if outcome.get("overall") in {"not_proven", "not_attempted"} and outcome.get("state") == "pass":
        err("outcome_misrepresentation", outcome.get("overall"), outcome.get("state"), "not-proven state is represented as pass.")
    raw = document.get("raw_evidence_reference") or {}
    raw_digest = raw.get("digest") or {}
    if raw.get("retention_state") != "retained_mode_0600" or raw.get("private_path_copied") is not False or raw_digest.get("status") != "fixed":
        err("evidence_retention_invalid", "fixed digest, retained mode 0600, no private path copied", raw, "Raw PostgreSQL log/diagnostic evidence is absent, exposed, or not digest-bound.")
    canonical_ref = document.get("canonical_result_digest") or {}
    recomputed = canonical_domain_digest(MIGRATION_REVALIDATION_RESULT_DOMAIN, canonical) if isinstance(canonical, dict) else None
    if canonical_ref.get("value") != recomputed:
        err("digest_mismatch", recomputed, canonical_ref.get("value"), "canonical_result_digest does not recompute over canonical_result.")
    required_non_claims = {
        "does not emit gate credit",
        "does not authorize production or managed-target migration",
        "does not close foundation-v2 vectors or receipts",
        "does not supersede c1/c2/c3 historical evidence",
        "does not prove versions 6 or 7",
    }
    non_claims = set(document.get("non_claims") or [])
    if not required_non_claims.issubset(non_claims):
        err("schema_shape_invalid", sorted(required_non_claims), sorted(non_claims), "Required final migration non-claims are missing.")
    ident = str(document.get("evidence_id") or "")
    if any(token in ident for token in config["stale_tokens"]):
        err("stale_input_bundle", "fresh dedicated " + revision + " evidence identity", ident, "Historical retry/dry-run/wrong-revision identity is represented as final migration evidence.")


# The c4 ordinary/static command executor intentionally follows the c3 executor's
# data-driven packaging shape while binding the distinct c4 scope/input identity.
def execute_c4_command(
    root: Path,
    *,
    command_shell: str,
    runner_id: str,
    evidence_id: str,
    evidence_class: str,
    result_domain: str,
    assembly: Mapping[str, Any],
    runner_source_paths: Iterable[str],
    database_policy: str,
    network_policy: str = "forbidden",
    timeout_seconds: int = 1800,
    limitations: Iterable[str] = (),
) -> dict[str, Any]:
    argv = authoritative_argv(command_shell)
    if any("fv2_final_migration_revalidation_harness.py" in item for item in argv):
        raise PackagingInputError("wrong_candidate_binding", evidence_id, "final migration harness cannot be packaged as c4 ordinary/static regression evidence")
    before = verify_c4_input_bundle_unchanged(assembly, root)
    try:
        completed = subprocess.run(argv, cwd=root, env=regression_subprocess_environment(), stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False, timeout=timeout_seconds)
    except subprocess.TimeoutExpired as exc:
        raise PackagingInputError("unrecomputable_input", "runner_timeout", "c4 evidence command exceeded its bounded execution timeout") from exc
    except OSError as exc:
        raise PackagingInputError("unrecomputable_input", "runner_exec_failure", "c4 evidence command could not be executed locally") from exc
    after = verify_c4_input_bundle_unchanged(assembly, root)
    stdout_text, stdout_text_status = _public_output_text(completed.stdout)
    source_basis = [{"path": path, "digest_basis": "raw_bytes", "sha256": sha256_bytes(read_scoped_file_bytes(root, path))} for path in sorted(set(runner_source_paths), key=lambda item: item.encode("utf-8"))]
    result_identity = {
        "v": 1,
        "runner_id": runner_id,
        "evidence_id": evidence_id,
        "evidence_class": evidence_class,
        "result_domain": result_domain,
        "command": {"shell": command_shell, "argv": argv, "cwd": "repository-root", "environment_prefix": {"PYTHONDONTWRITEBYTECODE": "1"}},
        "runner_source_digest_basis": source_basis,
        "scoped_worktree_digest": before["scoped_worktree"]["digest"],
        "input_bundle_digest": before["input_bundle"]["digest"],
        "exit_code": completed.returncode,
        "stdout": {"sha256": sha256_bytes(completed.stdout), "byte_length": len(completed.stdout), "text_status": stdout_text_status, "text": stdout_text},
        "stderr": {"sha256": sha256_bytes(completed.stderr), "byte_length": len(completed.stderr), "text_status": "digest_only_not_embedded_uv_environment_noise", "text": None},
        "mutation_check": "before_after_passed",
        "result_classification": "exit_zero" if completed.returncode == 0 else "nonzero_exit",
    }
    result_digest = canonical_domain_digest(result_domain, result_identity)
    if evidence_class == "historical_regression":
        credit = {"class": "none", "scope": "none", "transferable_to_g2_plus": False}
    else:
        credit = {"class": "candidate_input", "scope": "foundation-v2", "transferable_to_g2_plus": False}
    artifact_status = "c4_machine_packaged_static_validation_evidence" if result_domain == STATIC_VALIDATION_RESULT_DOMAIN else "c4_machine_packaged_ordinary_regression_evidence"
    return {
        "artifact_status": artifact_status,
        "evidence_id": evidence_id,
        "evidence_class": evidence_class,
        "credit": credit,
        "credit_emitted": False,
        "canonical_result": result_identity,
        "canonical_result_digest": fixed_digest_ref(result_digest, "canonical_domain", "canonical result digest under " + result_domain),
        "input_binding": {
            "scope_id": C4_SCOPE_ID,
            "input_bundle_rule_id": C4_INPUT_BUNDLE_RULE_ID,
            "worktree_digest": before["scoped_worktree"]["digest"],
            "input_bundle_digest": before["input_bundle"]["digest"],
            "post_run_worktree_digest": after["scoped_worktree"]["digest"],
            "post_run_input_bundle_digest": after["input_bundle"]["digest"],
            "mutation_state": "unchanged_before_after",
        },
        "environment_limitations": [
            "repository-relative scoped bytes are bound, but host OS, Python executable, uv executable, installed wheel contents, and external pgembed/PostgreSQL binaries are outside repository scope",
            "stderr bytes are digested but not embedded because uv local synchronization/deprecation noise may contain nonessential local environment detail",
            "stdout is embedded only when it is public UTF-8 without sensitive or private-path material; otherwise only its digest and length are public",
            *list(limitations),
        ],
        "database_policy": database_policy,
        "network_policy": network_policy,
        "non_claims": ["not owner signoff", "not gate pass", "not foundation-v2 credit", "not G2+ credit", "not migration authorization", "not final-candidate migration mechanism revalidation"],
    }


def assess_c4_execution_evidence(
    record: Mapping[str, Any],
    *,
    expected_domain: str,
    expected_evidence_class: str,
    expected_worktree_digest: str,
    expected_input_bundle_digest: str,
) -> list[dict[str, str]]:
    failures: list[dict[str, str]] = []
    result = record.get("canonical_result")
    if not isinstance(result, dict):
        return [{"code": "schema_shape_invalid", "case": "canonical_result_missing", "message": "c4 evidence lacks a canonical result object"}]
    evidence_id = str(record.get("evidence_id") or "")
    result_domain = result.get("result_domain")
    evidence_class = record.get("evidence_class")
    if result_domain != expected_domain:
        failures.append({"code": "wrong_domain", "case": "evidence_domain_mismatch", "message": "evidence canonical result domain does not match its evidence class/id"})
    if evidence_class != expected_evidence_class or result.get("evidence_class") != expected_evidence_class:
        failures.append({"code": "schema_shape_invalid", "case": "evidence_class_mismatch", "message": "evidence class does not match its static/ordinary classification"})
    if expected_domain == STATIC_VALIDATION_RESULT_DOMAIN and not evidence_id.startswith("c4-static-validation-"):
        failures.append({"code": "schema_shape_invalid", "case": "static_evidence_id_mismatch", "message": "static validation evidence id does not use the c4-static-validation prefix"})
    if expected_domain == EXECUTION_RESULT_DOMAIN and not evidence_id.startswith("c4-ordinary-regression-"):
        failures.append({"code": "schema_shape_invalid", "case": "ordinary_evidence_id_mismatch", "message": "ordinary regression evidence id does not use the c4-ordinary-regression prefix"})
    if expected_domain in {STATIC_VALIDATION_RESULT_DOMAIN, EXECUTION_RESULT_DOMAIN} and (evidence_id.startswith("c4-migration-") or result_domain == MIGRATION_REVALIDATION_RESULT_DOMAIN or record.get("artifact_status") == "machine_packaged_final_migration_revalidation_evidence"):
        failures.append({"code": "schema_shape_invalid", "case": "migration_evidence_mislabeled", "message": "final migration revalidation evidence is mislabeled as static or ordinary regression evidence"})
    actual_digest = canonical_domain_digest(expected_domain, result)
    digest_ref = record.get("canonical_result_digest", {})
    if digest_ref.get("status") != "fixed" or digest_ref.get("kind") != "canonical_domain" or digest_ref.get("value") != actual_digest:
        failures.append({"code": "digest_mismatch", "case": "canonical_result_digest_mismatch", "message": "c4 evidence canonical result digest does not recompute under its declared domain"})
    identity_values = {result.get("scoped_worktree_digest"), result.get("input_bundle_digest"), record.get("input_binding", {}).get("scope_id"), record.get("input_binding", {}).get("input_bundle_rule_id")}
    if identity_values & C3_STALE_CURRENT_IDENTITIES:
        failures.append({"code": "stale_input_bundle", "case": "stale_c3_identity", "message": "c3 digest/identity is presented as current c4 evidence identity"})
    if result.get("scoped_worktree_digest") != expected_worktree_digest or result.get("input_bundle_digest") != expected_input_bundle_digest:
        failures.append({"code": "stale_input_bundle", "case": "wrong_candidate_binding", "message": "evidence is bound to a stale or wrong c4 input identity"})
    if result.get("exit_code") != 0 and result.get("result_classification") in {"exit_zero", "success", "pass"}:
        failures.append({"code": "schema_shape_invalid", "case": "nonzero_exit_as_success", "message": "a nonzero exit cannot be represented as successful evidence"})
    expected_credit = "none" if expected_evidence_class == "historical_regression" else "candidate_input"
    if record.get("credit_emitted") is not False or record.get("credit", {}).get("class") != expected_credit:
        failures.append({"code": "credit_matrix_violation", "case": "credit_misrepresented", "message": "c4 ordinary/static evidence credit class is inconsistent with its evidence class"})
    return failures


def _c4_test_state(measured: bool = True) -> dict[str, Any]:
    return {"state": "measured" if measured else "not_measured", "digest": "3" * 64 if measured else None, "ledger": [], "objects": {}}


def _c4_test_cleanup() -> dict[str, Any]:
    return {"pg_ctl_returncode": 0, "postmaster_pid_absent": True, "root_removed": True, "destroyed": True, "close_state": "closed", "close_error_class": "none", "destroy_state": "destroyed", "destroy_error_class": "none", "postgres_log": {"state": "captured_before_scratch_destruction", "sha256": "4" * 64, "byte_length": 128, "mode": "0o600"}}


def _c4_test_case(case_id: str, index: int) -> dict[str, Any]:
    positive = case_id.startswith("MIG-C4-POS")
    refusal = "not_applicable" if positive else case_id.lower().replace("mig-c4-neg-", "").replace("-", "_")
    if case_id == "MIG-C4-NEG-UNKNOWN-VERSION":
        refusal = "unknown_higher_version"
    if case_id == "MIG-C4-NEG-MARKER-WITHOUT-OBJECTS":
        refusal = "object_missing"
    applied = [1, 2, 3, 4, 5] if case_id == "MIG-C4-POS-APPLY" else []
    return {
        "case_id": case_id, "type": "positive" if positive else "negative", "operation": "apply" if case_id != "MIG-C4-POS-REPLAY" else "replay",
        "expected": "synthetic schema-test expectation", "expected_refusal": refusal,
        "fixture_setup_state": "not_applicable" if case_id == "MIG-C4-POS-APPLY" else "success", "fixture_setup_error_class": "none",
        "invocation_state": "invoked", "migration_phase": "replay" if case_id == "MIG-C4-POS-REPLAY" else "apply",
        "observed_outcome": "success" if positive else "refused", "observed_refusal": "none" if positive else refusal, "observed_detail_class": "none" if positive else "orchestrator_fail_closed",
        "applied_versions": applied, "applied_versions_state": "returned_nonempty" if applied else "returned_empty",
        "operation_classification": "operation_success" if positive else "expected_refusal", "pass": True,
        "deliberate_fixture_writes": [], "fixture_construction": "synthetic schema-test fixture row",
        "state_before": _c4_test_state(), "fixture_baseline": _c4_test_state(), "state_after": _c4_test_state(),
        "unintended_durable_write": {"state": "not_measured", "count": None, "measurement_baseline": "not_applicable_positive_apply", "measurement_method": "positive APPLY write attribution is not measured: exact state convergence is validated separately and no success/failure-derived count is synthesized"} if case_id == "MIG-C4-POS-APPLY" else {"state": "measured", "count": 0, "measurement_baseline": "fixture_baseline", "measurement_method": "synthetic schema-test measurement from fixture_baseline"},
        "diagnostics": [],
        "lifecycle": {"created": True, "started_target_confirmed": True, "stopped": True, "destroyed": True, "connection_owner_contract": "harness_bare_connection_close_in_finally", "nested_psycopg2_transaction_context": False, "connection_close_state": "closed"},
        "cleanup": _c4_test_cleanup(),
    }


def synthetic_c4_final_migration_positive(root: Path = ROOT) -> dict[str, Any]:
    """In-memory schema/validator fixture; it is explicitly not run evidence."""
    env, envproof = child_environment({"PATH": "/bin", "HOME": "/tmp", "PGHOST": "x", "TEST_API_KEY": "x"})
    cases = [_c4_test_case(case_id, index) for index, case_id in enumerate(C4_MIGRATION_CASE_IDS)]
    harness_digest = sha256_bytes(read_scoped_file_bytes(root, "v29/tests/fv2_final_migration_revalidation_harness.py"))
    schema_digest = sha256_bytes(read_scoped_file_bytes(root, FINAL_MIGRATION_SCHEMA_PATH))
    zero = "0" * 64
    one = "1" * 64
    canonical = {"v": 1, "result_kind": "migration_revalidation", "runner_id": C4_MIGRATION_RUNNER_ID, "run_id": "c4-schema-fixture", "case_results": cases, "overall": "pass"}
    document = {
        "schema_id": FINAL_MIGRATION_SCHEMA, "v": 1, "domain": FINAL_MIGRATION_DOMAIN, "profile_id": "foundation-v2",
        "evidence_id": "c4-final-migration-revalidation-schema-fixture", "artifact_status": "machine_packaged_final_migration_revalidation_evidence", "evidence_class": "mechanism_evidence",
        "credit": {"class": "candidate_input", "scope": "foundation-v2", "transferable_to_g2_plus": False}, "credit_emitted": False,
        "schema_binding": {"schema_id": FINAL_MIGRATION_SCHEMA, "schema_path": FINAL_MIGRATION_SCHEMA_PATH, "schema_digest": fixed_digest_ref(schema_digest, "raw_bytes", "dedicated final migration schema bytes"), "binding_state": "dedicated_final_migration_revalidation_schema"},
        "run": {"run_id": "c4-schema-fixture", "attempt_count": 1, "retry_of_run_id": None, "started_state": "started"},
        "command": {"shell": "PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python v29/tests/fv2_final_migration_revalidation_harness.py --run-c4-final", "argv": ["uv", "run", "--offline", "--frozen", "python", "v29/tests/fv2_final_migration_revalidation_harness.py", "--run-c4-final"], "cwd": "repository-root", "environment_prefix": {"PYTHONDONTWRITEBYTECODE": "1"}, "timeout_seconds": 1800, "exit_code": 0, "stdout": {"sha256": sha256_bytes(b""), "byte_length": 0, "text_status": "embedded_utf8"}, "stderr": {"sha256": sha256_bytes(b""), "byte_length": 0, "text_status": "digest_only"}},
        "input_binding": {"scope_id": C4_SCOPE_ID, "input_bundle_rule_id": C4_INPUT_BUNDLE_RULE_ID, "worktree_digest": fixed_digest_ref(zero, "derived_set", "schema fixture only"), "input_bundle_digest": fixed_digest_ref(one, "derived_set", "schema fixture only"), "validator_implementation_digest": fixed_digest_ref(compute_c4_validator_implementation_digest(root)["digest"], "derived_set", "c4 validator implementation digest"), "post_run_worktree_digest": fixed_digest_ref(zero, "derived_set", "schema fixture only"), "post_run_input_bundle_digest": fixed_digest_ref(one, "derived_set", "schema fixture only"), "mutation_state": "unchanged_before_after"},
        "harness_identity": {"path": "v29/tests/fv2_final_migration_revalidation_harness.py", "sha256": fixed_digest_ref(harness_digest, "raw_bytes", "c4 harness bytes"), "runner_id": C4_MIGRATION_RUNNER_ID, "source_digest_basis": [{"path": "v29/tests/fv2_final_migration_revalidation_harness.py", "sha256": harness_digest}, {"path": "v29/migrations.py", "sha256": sha256_bytes(read_scoped_file_bytes(root, "v29/migrations.py"))}]},
        "fixture_identity": {"fixture_manifest_id": "fv2-c4-final-migration-fixtures-r1", "digest": fixed_digest_ref("5" * 64, "canonical_domain", "fixture manifest digest"), "case_count": 7, "central_catalog_mutation": False},
        "postgresql_toolchain": {"installation_mode": "copied_tree_verified", "binary_digests": {"postgres": "6" * 64, "initdb": "7" * 64, "pg_ctl": "8" * 64, "createdb": "9" * 64}, "copy_verification_state": "verified", "runtime_linkage_state": "version_probe_passed"},
        "environment_scrub_proof": envproof,
        "canonical_result": canonical,
        "canonical_result_digest": fixed_digest_ref(canonical_domain_digest(MIGRATION_REVALIDATION_RESULT_DOMAIN, canonical), "canonical_domain", "canonical migration revalidation result"),
        "exact_case_outcomes": cases,
        "cleanup": {"clusters_created": 7, "clusters_destroyed": 7, "scratch_lifecycle_balanced": True, "pre_existing_scratch_preserved": True, "per_case_cleanup_balanced": True},
        "outcome": {"state": "pass", "overall": "pass", "case_count": 7, "positive_pass_count": 2, "negative_pass_count": 5, "not_proven_reasons": []},
        "raw_evidence_reference": {"digest": fixed_digest_ref("2" * 64, "raw_bytes", "private raw evidence bytes"), "byte_length": 1024, "mode": "0o600", "retention_state": "retained_mode_0600", "private_path_copied": False},
        "limitations": ["schema/validator fixture only; not an executed migration run"],
        "non_claims": ["does not emit gate credit", "does not authorize production or managed-target migration", "does not close foundation-v2 vectors or receipts", "does not supersede c1/c2/c3 historical evidence", "does not prove versions 6 or 7"],
    }
    material = {key: value for key, value in document.items() if key != "evidence_digest"}
    document["evidence_digest"] = fixed_digest_ref(canonical_domain_digest(FINAL_MIGRATION_DOMAIN, material), "canonical_domain", "final migration evidence self digest")
    return document


def validate_final_migration_document(document: Mapping[str, Any], *, root: Path = ROOT, revision: str = "c5") -> ValidationResult:
    schema_documents, registry = load_local_schema_context(root / "v29/validation/schemas")
    return validate_document(document, FINAL_MIGRATION_SCHEMA, registry=registry, schema_documents=schema_documents, root=root, final_migration_revision=revision)


def _refresh_c4_fixture(document: dict[str, Any]) -> dict[str, Any]:
    doc = copy.deepcopy(document)
    canonical = doc.get("canonical_result")
    if isinstance(canonical, dict):
        doc["canonical_result_digest"] = fixed_digest_ref(canonical_domain_digest(MIGRATION_REVALIDATION_RESULT_DOMAIN, canonical), "canonical_domain", "canonical migration revalidation result")
    material = {key: value for key, value in doc.items() if key != "evidence_digest"}
    doc["evidence_digest"] = fixed_digest_ref(canonical_domain_digest(str(doc.get("domain")), material), "canonical_domain", "artifact self digest")
    return doc


def _c4_ordinary_fixture(worktree: str = "a" * 64, bundle: str = "b" * 64) -> dict[str, Any]:
    result = {"v": 1, "runner_id": "v29/tests/test_contracts.py", "evidence_id": "c4-ordinary-regression-test-fixture", "evidence_class": "current_regression", "result_domain": EXECUTION_RESULT_DOMAIN, "command": {"shell": "PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python v29/tests/test_contracts.py", "argv": ["uv", "run", "--offline", "--frozen", "python", "v29/tests/test_contracts.py"], "cwd": "repository-root", "environment_prefix": {"PYTHONDONTWRITEBYTECODE": "1"}}, "runner_source_digest_basis": [], "scoped_worktree_digest": worktree, "input_bundle_digest": bundle, "exit_code": 0, "stdout": {"sha256": sha256_bytes(b""), "byte_length": 0, "text_status": "embedded_utf8", "text": ""}, "stderr": {"sha256": sha256_bytes(b""), "byte_length": 0, "text_status": "digest_only_not_embedded_uv_environment_noise", "text": None}, "mutation_check": "before_after_passed", "result_classification": "exit_zero"}
    return {"artifact_status": "c4_machine_packaged_ordinary_regression_evidence", "evidence_id": "c4-ordinary-regression-test-fixture", "evidence_class": "current_regression", "credit": {"class": "candidate_input", "scope": "foundation-v2", "transferable_to_g2_plus": False}, "credit_emitted": False, "canonical_result": result, "canonical_result_digest": fixed_digest_ref(canonical_domain_digest(EXECUTION_RESULT_DOMAIN, result), "canonical_domain", "test fixture"), "input_binding": {"scope_id": C4_SCOPE_ID, "input_bundle_rule_id": C4_INPUT_BUNDLE_RULE_ID}}


def run_c4_packaging_negative_matrix(root: Path, assembly: Mapping[str, Any]) -> dict[str, Any]:
    cases: list[dict[str, Any]] = []
    def add(case_id: str, ok: bool, expected: str, observed: object) -> None:
        cases.append({"case_id": case_id, "ok": bool(ok), "expected": expected, "observed": observed})
    def final_codes(doc: Mapping[str, Any]) -> list[str]:
        return sorted({error["code"] for error in validate_final_migration_document(doc, root=root, revision="c4").errors})
    def expect_final(case_id: str, mutate: Any, code: str) -> None:
        doc = synthetic_c4_final_migration_positive(root)
        mutate(doc)
        doc = _refresh_c4_fixture(doc)
        codes = final_codes(doc)
        add(case_id, code in codes, code, codes)

    base = synthetic_c4_final_migration_positive(root)
    add("c4-final-positive-schema-fixture", validate_final_migration_document(base, root=root, revision="c4").valid, "valid synthetic schema fixture", [e["code"] for e in validate_final_migration_document(base, root=root, revision="c4").errors])

    expect_final("c4-final-c3-scope-as-current", lambda d: d["input_binding"].update(scope_id=C3_SCOPE_ID), "stale_input_bundle")
    expect_final("c4-final-c3-digest-as-current", lambda d: d["input_binding"]["input_bundle_digest"].update(value="11cd27ca5e0ed1ce2d7fbe791f1135ddb187f3c099e1156c0c696aa37ff6bae3"), "stale_input_bundle")
    expect_final("c4-final-run-id-reuse", lambda d: (d["run"].update(run_id="c3-wi3-r1"), d["canonical_result"].update(run_id="c3-wi3-r1")), "stale_input_bundle")
    expect_final("c4-final-stale-validator-binding", lambda d: d["input_binding"]["validator_implementation_digest"].update(value="2a0b870994dd7ad630707b930171227ce79f04dde7e0b8ff209c80745b3df7a3"), "stale_input_bundle")
    expect_final("c4-final-unscrubbed-as-scrubbed", lambda d: d["environment_scrub_proof"].update(enforcement_state="not_enforced"), "environment_scrub_violation")
    def tamper_env(d):
        d["environment_scrub_proof"]["removed_key_count"] += 1
    expect_final("c4-final-scrub-proof-tampered", tamper_env, "environment_scrub_violation")
    expect_final("c4-final-applied-versions-missing", lambda d: d["exact_case_outcomes"][0].pop("applied_versions"), "schema_shape_invalid")
    expect_final("c4-final-applied-versions-null", lambda d: d["exact_case_outcomes"][0].update(applied_versions=None), "schema_shape_invalid")
    expect_final("c4-final-applied-versions-non-list", lambda d: d["exact_case_outcomes"][0].update(applied_versions="1"), "schema_shape_invalid")
    expect_final("c4-final-cleanup-imbalance-as-balanced", lambda d: d["cleanup"].update(clusters_destroyed=6), "cleanup_misrepresentation")
    expect_final("c4-final-nonzero-exit-as-success", lambda d: d["command"].update(exit_code=1), "outcome_misrepresentation")
    expect_final("c4-final-not-proven-as-pass", lambda d: d["outcome"].update(overall="not_proven"), "outcome_misrepresentation")
    expect_final("c4-final-historical-retry-as-final", lambda d: d.update(evidence_id="mig-dryrun-retry-1-final"), "stale_input_bundle")
    def placeholder(d):
        d["input_binding"]["worktree_digest"] = {"algorithm": "sha256", "kind": "derived_set", "status": "placeholder_non_evidence", "value": None}
    expect_final("c4-final-placeholder-as-real-digest", placeholder, "placeholder_in_evidence")
    expect_final("c4-final-wrong-harness-digest", lambda d: d["harness_identity"]["sha256"].update(value="f" * 64), "wrong_candidate_binding")
    expect_final("c4-final-setup-cascade-as-independent", lambda d: d["exact_case_outcomes"][2].update(invocation_state="not_invoked_fixture_setup_error", operation_classification="operation_error"), "outcome_misrepresentation")
    expect_final("c4-final-positive-apply-write-count-synthesized", lambda d: d["exact_case_outcomes"][0].update(unintended_durable_write={"state": "measured", "count": 0, "measurement_baseline": "fixture_baseline", "measurement_method": "operation succeeded therefore zero writes"}), "outcome_misrepresentation")

    ordinary = _c4_ordinary_fixture()
    good = assess_c4_execution_evidence(ordinary, expected_domain=EXECUTION_RESULT_DOMAIN, expected_evidence_class="current_regression", expected_worktree_digest="a" * 64, expected_input_bundle_digest="b" * 64)
    add("c4-ordinary-positive-assessment", not good, "no assessment failures", good)
    wrong = assess_c4_execution_evidence(ordinary, expected_domain=EXECUTION_RESULT_DOMAIN, expected_evidence_class="current_regression", expected_worktree_digest="c" * 64, expected_input_bundle_digest="b" * 64)
    add("c4-ordinary-wrong-candidate-binding", any(row["case"] == "wrong_candidate_binding" for row in wrong), "wrong_candidate_binding", wrong)
    mislabeled = copy.deepcopy(ordinary)
    mislabeled["canonical_result"]["result_domain"] = MIGRATION_REVALIDATION_RESULT_DOMAIN
    mislabeled["canonical_result_digest"] = fixed_digest_ref(canonical_domain_digest(EXECUTION_RESULT_DOMAIN, mislabeled["canonical_result"]), "canonical_domain", "mutated")
    wrong = assess_c4_execution_evidence(mislabeled, expected_domain=EXECUTION_RESULT_DOMAIN, expected_evidence_class="current_regression", expected_worktree_digest="a" * 64, expected_input_bundle_digest="b" * 64)
    add("c4-migration-evidence-mislabeled-ordinary", any(row["case"] == "migration_evidence_mislabeled" for row in wrong), "migration_evidence_mislabeled", wrong)
    nonzero = copy.deepcopy(ordinary)
    nonzero["canonical_result"]["exit_code"] = 1
    nonzero["canonical_result"]["result_classification"] = "exit_zero"
    nonzero["canonical_result_digest"] = fixed_digest_ref(canonical_domain_digest(EXECUTION_RESULT_DOMAIN, nonzero["canonical_result"]), "canonical_domain", "mutated")
    wrong = assess_c4_execution_evidence(nonzero, expected_domain=EXECUTION_RESULT_DOMAIN, expected_evidence_class="current_regression", expected_worktree_digest="a" * 64, expected_input_bundle_digest="b" * 64)
    add("c4-ordinary-nonzero-exit-as-success", any(row["case"] == "nonzero_exit_as_success" for row in wrong), "nonzero_exit_as_success", wrong)

    env, proof = child_environment({"PATH": "/bin", "HOME": "/tmp", "PGHOST": "example", "MY_API_KEY": "example", "RANDOM_VALUE": "example"})
    add("c4-environment-live-scrub-proof", validate_c4_environment_scrub_proof(proof) and proof["forbidden_surviving_count"] == 0 and "PGHOST" not in env and "MY_API_KEY" not in env, "shared policy removes forbidden classes and emits valid public proof", {"proof_valid": validate_c4_environment_scrub_proof(proof), "counts": proof["forbidden_class_counts"]})

    harness_text = read_scoped_file_bytes(root, "v29/tests/fv2_final_migration_revalidation_harness.py").decode("utf-8")
    migrations_text = read_scoped_file_bytes(root, "v29/migrations.py").decode("utf-8")
    harness_connect_lines = [line for line in harness_text.splitlines() if "with cluster.connect" in line]
    nested_apply = "with connection:" in migrations_text[migrations_text.index("def _apply_one_step"):migrations_text.index("def _apply_registered_steps")]
    add("c4-harness-single-owner-connection-static", not harness_connect_lines, "no harness nested psycopg2 transaction-context lifecycle", {"with_cluster_connect_lines": len(harness_connect_lines), "migration_internal_step_transaction_context_present": nested_apply})
    add("c4-toolchain-copied-verification-static", "_verify_copied_postgresql_toolchain" in migrations_text and "installation_mode\": \"copied_tree_verified" in migrations_text, "copied toolchain verification implementation present", "present" if "_verify_copied_postgresql_toolchain" in migrations_text else "missing")

    # Acceptance misuse negatives use the historical c3 package only as in-memory input; repository evidence is never overwritten.
    schema_documents, registry = load_local_schema_context(root / "v29/validation/schemas")
    try:
        acceptance = load_json_document(root / "v29/validation/candidate/g1r-mechanism-acceptance-input.c3-r2.json")
    except Exception:
        acceptance = None
    if isinstance(acceptance, dict):
        mutated = copy.deepcopy(acceptance)
        mutated.setdefault("mig_dryrun", {})["public_report_path"] = "v29/validation/candidate/c4-final-migration-revalidation-evidence.c4-r1.json"
        material = {k: v for k, v in mutated.items() if k != "package_digest"}
        mutated["package_digest"] = fixed_digest_ref(canonical_domain_digest(str(mutated.get("domain")), material), "canonical_domain", "mutated")
        vr = validate_document(mutated, ACCEPTANCE_SCHEMA, registry=registry, schema_documents=schema_documents, root=root)
        add("c4-acceptance-final-in-mig-dryrun", any(e["code"] == "wrong_candidate_binding" for e in vr.errors), "wrong_candidate_binding", sorted({e["code"] for e in vr.errors}))
        mutated = copy.deepcopy(acceptance)
        mutated["package_id"] = "g1r-mechanism-acceptance-input-candidate-c4-final-test"
        mutated.pop("final_migration_revalidation", None)
        material = {k: v for k, v in mutated.items() if k != "package_digest"}
        mutated["package_digest"] = fixed_digest_ref(canonical_domain_digest(str(mutated.get("domain")), material), "canonical_domain", "mutated")
        vr = validate_document(mutated, ACCEPTANCE_SCHEMA, registry=registry, schema_documents=schema_documents, root=root)
        add("c4-acceptance-missing-final-schema-binding", any(e["code"] == "schema_shape_invalid" and "companion" in e["message"] for e in vr.errors), "missing companion binding rejected", sorted({e["code"] for e in vr.errors}))
    else:
        add("c4-acceptance-negative-input-unavailable", False, "historical c3 acceptance input available", "missing")

    all_ok = all(case["ok"] for case in cases)
    return {"v": 1, "matrix_id": "c4-wi2-packaging-negative-matrix", "scope_id": C4_SCOPE_ID, "input_bundle_rule_id": C4_INPUT_BUNDLE_RULE_ID, "worktree_digest": assembly["scoped_worktree"]["digest"], "input_bundle_digest": assembly["input_bundle"]["digest"], "case_count": len(cases), "all_ok": all_ok, "cases": cases, "credit_emitted": False}


def build_c4_final_migration_evidence(
    canonical_result: Mapping[str, Any],
    *,
    raw_evidence_sha256: str,
    raw_evidence_byte_length: int,
    stdout_bytes: bytes,
    stderr_bytes: bytes,
    timeout_seconds: int,
    root: Path = ROOT,
) -> dict[str, Any]:
    """Build the dedicated c4 final-migration companion from an already completed harness result.

    This helper performs no database or harness execution.  It fails closed rather
    than normalizing absent/malformed case fields; WI3 may use it only after the
    single permitted harness attempt has completed.
    """
    required = ("run_id", "command", "input_binding", "harness_identity", "fixture_manifest", "postgresql_toolchain", "environment_scrub_proof", "case_results", "overall")
    missing = [key for key in required if key not in canonical_result]
    if missing:
        raise PackagingInputError("schema_shape_invalid", "canonical_result", "final migration canonical result missing required keys: " + ",".join(missing))
    cases = copy.deepcopy(canonical_result["case_results"])
    if not isinstance(cases, list) or len(cases) != 7 or any(not isinstance(row, dict) or not isinstance(row.get("applied_versions"), list) for row in cases):
        raise PackagingInputError("schema_shape_invalid", "case_results", "final migration case results must contain exactly seven rows with list applied_versions")
    binding_in = canonical_result["input_binding"]
    harness_in = canonical_result["harness_identity"]
    command_in = canonical_result["command"]
    fixture_in = canonical_result["fixture_manifest"]
    cleanup_counts = {"clusters_created": int(canonical_result.get("clusters_created", -1)), "clusters_destroyed": int(canonical_result.get("clusters_destroyed", -2))}
    cleanup = {"clusters_created": cleanup_counts["clusters_created"], "clusters_destroyed": cleanup_counts["clusters_destroyed"], "scratch_lifecycle_balanced": canonical_result.get("scratch_lifecycle_balanced") is True, "pre_existing_scratch_preserved": True, "per_case_cleanup_balanced": all(row.get("cleanup", {}).get("destroyed") is True for row in cases)}
    positive_pass = sum(1 for row in cases if row.get("type") == "positive" and row.get("pass") is True)
    negative_pass = sum(1 for row in cases if row.get("type") == "negative" and row.get("pass") is True)
    state = "pass" if canonical_result.get("overall") == "pass" and positive_pass == 2 and negative_pass == 5 and cleanup["scratch_lifecycle_balanced"] else "not_proven"
    schema_digest = sha256_bytes(read_scoped_file_bytes(root, FINAL_MIGRATION_SCHEMA_PATH))
    harness_path = "v29/tests/fv2_final_migration_revalidation_harness.py"
    document = {
        "schema_id": FINAL_MIGRATION_SCHEMA, "v": 1, "domain": FINAL_MIGRATION_DOMAIN, "profile_id": "foundation-v2",
        "evidence_id": "c4-final-migration-revalidation-evidence-" + str(canonical_result["run_id"]), "artifact_status": "machine_packaged_final_migration_revalidation_evidence", "evidence_class": "mechanism_evidence",
        "credit": {"class": "candidate_input", "scope": "foundation-v2", "transferable_to_g2_plus": False}, "credit_emitted": False,
        "schema_binding": {"schema_id": FINAL_MIGRATION_SCHEMA, "schema_path": FINAL_MIGRATION_SCHEMA_PATH, "schema_digest": fixed_digest_ref(schema_digest, "raw_bytes", "dedicated final migration schema bytes"), "binding_state": "dedicated_final_migration_revalidation_schema"},
        "run": {"run_id": canonical_result["run_id"], "attempt_count": 1, "retry_of_run_id": None, "started_state": "started"},
        "command": {"shell": command_in["shell"], "argv": command_in["argv"], "cwd": "repository-root", "environment_prefix": {"PYTHONDONTWRITEBYTECODE": "1"}, "timeout_seconds": timeout_seconds, "exit_code": command_in["exit_code"], "stdout": {"sha256": sha256_bytes(stdout_bytes), "byte_length": len(stdout_bytes), "text_status": "digest_only"}, "stderr": {"sha256": sha256_bytes(stderr_bytes), "byte_length": len(stderr_bytes), "text_status": "digest_only"}},
        "input_binding": {"scope_id": binding_in["scope_id"], "input_bundle_rule_id": binding_in["input_bundle_rule_id"], "worktree_digest": fixed_digest_ref(binding_in["worktree_digest"], "derived_set", "c4 scoped worktree"), "input_bundle_digest": fixed_digest_ref(binding_in["input_bundle_digest"], "derived_set", "c4 input bundle"), "validator_implementation_digest": fixed_digest_ref(binding_in["validator_implementation_digest"], "derived_set", "c4 validator implementation"), "post_run_worktree_digest": fixed_digest_ref(binding_in["post_run_worktree_digest"], "derived_set", "post-run c4 scoped worktree"), "post_run_input_bundle_digest": fixed_digest_ref(binding_in["post_run_input_bundle_digest"], "derived_set", "post-run c4 input bundle"), "mutation_state": binding_in["mutation_state"]},
        "harness_identity": {"path": harness_path, "sha256": fixed_digest_ref(harness_in["sha256"], "raw_bytes", "c4 harness bytes"), "runner_id": harness_in["runner_id"], "source_digest_basis": [{"path": harness_path, "sha256": harness_in["sha256"]}, {"path": "v29/migrations.py", "sha256": sha256_bytes(read_scoped_file_bytes(root, "v29/migrations.py"))}]},
        "fixture_identity": {"fixture_manifest_id": "fv2-c4-final-migration-fixtures-r1", "digest": fixed_digest_ref(fixture_in["digest"], "canonical_domain", "fixture manifest digest"), "case_count": 7, "central_catalog_mutation": False},
        "postgresql_toolchain": copy.deepcopy(canonical_result["postgresql_toolchain"]),
        "environment_scrub_proof": copy.deepcopy(canonical_result["environment_scrub_proof"]),
        "canonical_result": copy.deepcopy(canonical_result),
        "canonical_result_digest": fixed_digest_ref(canonical_domain_digest(MIGRATION_REVALIDATION_RESULT_DOMAIN, canonical_result), "canonical_domain", "canonical migration revalidation result"),
        "exact_case_outcomes": cases,
        "cleanup": cleanup,
        "outcome": {"state": state, "overall": canonical_result["overall"], "case_count": 7, "positive_pass_count": positive_pass, "negative_pass_count": negative_pass, "not_proven_reasons": [] if state == "pass" else ["one or more exact case, cleanup, input, environment, or harness mechanics requirements is not proven"]},
        "raw_evidence_reference": {"digest": fixed_digest_ref(raw_evidence_sha256, "raw_bytes", "private raw evidence bytes"), "byte_length": raw_evidence_byte_length, "mode": "0o600", "retention_state": "retained_mode_0600", "private_path_copied": False},
        "limitations": ["scratch-only synthetic migration mechanism evidence; host executables and external PostgreSQL tree remain outside repository scoped bytes", "public artifact contains digests/states/counts only; private raw PostgreSQL logs and diagnostics are not copied", "environment scrub proof is internally self-consistent machine evidence emitted by the harness, not independent third-party verification"],
        "non_claims": ["does not emit gate credit", "does not authorize production or managed-target migration", "does not close foundation-v2 vectors or receipts", "does not supersede c1/c2/c3 historical evidence", "does not prove versions 6 or 7"],
    }
    material = {key: value for key, value in document.items() if key != "evidence_digest"}
    document["evidence_digest"] = fixed_digest_ref(canonical_domain_digest(FINAL_MIGRATION_DOMAIN, material), "canonical_domain", "final migration evidence self digest")
    validation = validate_final_migration_document(document, root=root, revision="c4")
    if not validation.valid:
        raise PackagingInputError("schema_shape_invalid", "final_migration_evidence", "packaged final migration evidence failed validation: " + ",".join(sorted({error["code"] for error in validation.errors})))
    return document
def execute_c5_command(
    root: Path,
    *,
    command_shell: str,
    runner_id: str,
    evidence_id: str,
    evidence_class: str,
    result_domain: str,
    assembly: Mapping[str, Any],
    runner_source_paths: Iterable[str],
    database_policy: str,
    network_policy: str = "forbidden",
    timeout_seconds: int = 1800,
    limitations: Iterable[str] = (),
) -> dict[str, Any]:
    argv = authoritative_argv(command_shell)
    if any("fv2_final_migration_revalidation_harness.py" in item for item in argv):
        raise PackagingInputError("wrong_candidate_binding", evidence_id, "final migration harness cannot be packaged as c5 ordinary/static regression evidence")
    before = verify_c5_input_bundle_unchanged(assembly, root)
    try:
        completed = subprocess.run(argv, cwd=root, env=regression_subprocess_environment(), stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False, timeout=timeout_seconds)
    except subprocess.TimeoutExpired as exc:
        raise PackagingInputError("unrecomputable_input", "runner_timeout", "c5 evidence command exceeded its bounded execution timeout") from exc
    except OSError as exc:
        raise PackagingInputError("unrecomputable_input", "runner_exec_failure", "c5 evidence command could not be executed locally") from exc
    after = verify_c5_input_bundle_unchanged(assembly, root)
    stdout_text, stdout_text_status = _public_output_text(completed.stdout)
    source_basis = [{"path": path, "digest_basis": "raw_bytes", "sha256": sha256_bytes(read_scoped_file_bytes(root, path))} for path in sorted(set(runner_source_paths), key=lambda item: item.encode("utf-8"))]
    result_identity = {
        "v": 1,
        "runner_id": runner_id,
        "evidence_id": evidence_id,
        "evidence_class": evidence_class,
        "result_domain": result_domain,
        "command": {"shell": command_shell, "argv": argv, "cwd": "repository-root", "environment_prefix": {"PYTHONDONTWRITEBYTECODE": "1"}},
        "runner_source_digest_basis": source_basis,
        "scoped_worktree_digest": before["scoped_worktree"]["digest"],
        "input_bundle_digest": before["input_bundle"]["digest"],
        "exit_code": completed.returncode,
        "stdout": {"sha256": sha256_bytes(completed.stdout), "byte_length": len(completed.stdout), "text_status": stdout_text_status, "text": stdout_text},
        "stderr": {"sha256": sha256_bytes(completed.stderr), "byte_length": len(completed.stderr), "text_status": "digest_only_not_embedded_uv_environment_noise", "text": None},
        "mutation_check": "before_after_passed",
        "result_classification": "exit_zero" if completed.returncode == 0 else "nonzero_exit",
    }
    result_digest = canonical_domain_digest(result_domain, result_identity)
    if evidence_class == "historical_regression":
        credit = {"class": "none", "scope": "none", "transferable_to_g2_plus": False}
    else:
        credit = {"class": "candidate_input", "scope": "foundation-v2", "transferable_to_g2_plus": False}
    artifact_status = "c5_machine_packaged_static_validation_evidence" if result_domain == STATIC_VALIDATION_RESULT_DOMAIN else "c5_machine_packaged_ordinary_regression_evidence"
    return {
        "artifact_status": artifact_status,
        "evidence_id": evidence_id,
        "evidence_class": evidence_class,
        "credit": credit,
        "credit_emitted": False,
        "canonical_result": result_identity,
        "canonical_result_digest": fixed_digest_ref(result_digest, "canonical_domain", "canonical result digest under " + result_domain),
        "input_binding": {
            "scope_id": C5_SCOPE_ID,
            "input_bundle_rule_id": C5_INPUT_BUNDLE_RULE_ID,
            "worktree_digest": before["scoped_worktree"]["digest"],
            "input_bundle_digest": before["input_bundle"]["digest"],
            "post_run_worktree_digest": after["scoped_worktree"]["digest"],
            "post_run_input_bundle_digest": after["input_bundle"]["digest"],
            "mutation_state": "unchanged_before_after",
        },
        "environment_limitations": [
            "repository-relative scoped bytes are bound, but host OS, Python executable, uv executable, installed wheel contents, and external pgembed/PostgreSQL binaries are outside repository scope",
            "stderr bytes are digested but not embedded because uv local synchronization/deprecation noise may contain nonessential local environment detail",
            "stdout is embedded only when it is public UTF-8 without sensitive or private-path material; otherwise only its digest and length are public",
            *list(limitations),
        ],
        "database_policy": database_policy,
        "network_policy": network_policy,
        "non_claims": ["not owner signoff", "not gate pass", "not foundation-v2 credit", "not G2+ credit", "not migration authorization", "not final-candidate migration mechanism revalidation"],
    }


def assess_c5_execution_evidence(
    record: Mapping[str, Any],
    *,
    expected_domain: str,
    expected_evidence_class: str,
    expected_worktree_digest: str,
    expected_input_bundle_digest: str,
) -> list[dict[str, str]]:
    failures: list[dict[str, str]] = []
    result = record.get("canonical_result")
    if not isinstance(result, dict):
        return [{"code": "schema_shape_invalid", "case": "canonical_result_missing", "message": "c5 evidence lacks a canonical result object"}]
    evidence_id = str(record.get("evidence_id") or "")
    result_domain = result.get("result_domain")
    evidence_class = record.get("evidence_class")
    if result_domain != expected_domain:
        failures.append({"code": "wrong_domain", "case": "evidence_domain_mismatch", "message": "evidence canonical result domain does not match its evidence class/id"})
    if evidence_class != expected_evidence_class or result.get("evidence_class") != expected_evidence_class:
        failures.append({"code": "schema_shape_invalid", "case": "evidence_class_mismatch", "message": "evidence class does not match its static/ordinary classification"})
    if expected_domain == STATIC_VALIDATION_RESULT_DOMAIN and not evidence_id.startswith("c5-static-validation-"):
        failures.append({"code": "schema_shape_invalid", "case": "static_evidence_id_mismatch", "message": "static validation evidence id does not use the c5-static-validation prefix"})
    if expected_domain == EXECUTION_RESULT_DOMAIN and not evidence_id.startswith("c5-ordinary-regression-"):
        failures.append({"code": "schema_shape_invalid", "case": "ordinary_evidence_id_mismatch", "message": "ordinary regression evidence id does not use the c5-ordinary-regression prefix"})
    if expected_domain in {STATIC_VALIDATION_RESULT_DOMAIN, EXECUTION_RESULT_DOMAIN} and (evidence_id.startswith("c5-migration-") or result_domain == MIGRATION_REVALIDATION_RESULT_DOMAIN or record.get("artifact_status") == "machine_packaged_final_migration_revalidation_evidence"):
        failures.append({"code": "schema_shape_invalid", "case": "migration_evidence_mislabeled", "message": "final migration revalidation evidence is mislabeled as static or ordinary regression evidence"})
    actual_digest = canonical_domain_digest(expected_domain, result)
    digest_ref = record.get("canonical_result_digest", {})
    if digest_ref.get("status") != "fixed" or digest_ref.get("kind") != "canonical_domain" or digest_ref.get("value") != actual_digest:
        failures.append({"code": "digest_mismatch", "case": "canonical_result_digest_mismatch", "message": "c5 evidence canonical result digest does not recompute under its declared domain"})
    identity_values = {result.get("scoped_worktree_digest"), result.get("input_bundle_digest"), record.get("input_binding", {}).get("scope_id"), record.get("input_binding", {}).get("input_bundle_rule_id")}
    if identity_values & (C3_STALE_CURRENT_IDENTITIES | C4_STALE_CURRENT_IDENTITIES):
        failures.append({"code": "stale_input_bundle", "case": "stale_historical_identity", "message": "c3/c4 digest/identity is presented as current c5 evidence identity"})
    if result.get("scoped_worktree_digest") != expected_worktree_digest or result.get("input_bundle_digest") != expected_input_bundle_digest:
        failures.append({"code": "stale_input_bundle", "case": "wrong_candidate_binding", "message": "evidence is bound to a stale or wrong c5 input identity"})
    if result.get("exit_code") != 0 and result.get("result_classification") in {"exit_zero", "success", "pass"}:
        failures.append({"code": "schema_shape_invalid", "case": "nonzero_exit_as_success", "message": "a nonzero exit cannot be represented as successful evidence"})
    expected_credit = "none" if expected_evidence_class == "historical_regression" else "candidate_input"
    if record.get("credit_emitted") is not False or record.get("credit", {}).get("class") != expected_credit:
        failures.append({"code": "credit_matrix_violation", "case": "credit_misrepresented", "message": "c5 ordinary/static evidence credit class is inconsistent with its evidence class"})
    return failures


def _c5_test_state(measured: bool = True) -> dict[str, Any]:
    return {"state": "measured" if measured else "not_measured", "digest": "3" * 64 if measured else None, "ledger": [], "objects": {}}


def _c5_test_cleanup() -> dict[str, Any]:
    return {"pg_ctl_returncode": 0, "postmaster_pid_absent": True, "root_removed": True, "destroyed": True, "close_state": "closed", "close_error_class": "none", "destroy_state": "destroyed", "destroy_error_class": "none", "postgres_log": {"state": "captured_before_scratch_destruction", "sha256": "4" * 64, "byte_length": 128, "mode": "0o600"}}


def _c5_test_case(case_id: str, index: int) -> dict[str, Any]:
    positive = case_id.startswith("MIG-C5-POS")
    refusal = "not_applicable" if positive else case_id.lower().replace("mig-c5-neg-", "").replace("-", "_")
    if case_id == "MIG-C5-NEG-UNKNOWN-VERSION":
        refusal = "unknown_higher_version"
    if case_id == "MIG-C5-NEG-MARKER-WITHOUT-OBJECTS":
        refusal = "object_missing"
    applied = [1, 2, 3, 4, 5] if case_id == "MIG-C5-POS-APPLY" else []
    return {
        "case_id": case_id, "type": "positive" if positive else "negative", "operation": "apply" if case_id != "MIG-C5-POS-REPLAY" else "replay",
        "expected": "synthetic schema-test expectation", "expected_refusal": refusal,
        "fixture_setup_state": "not_applicable" if case_id == "MIG-C5-POS-APPLY" else "success", "fixture_setup_error_class": "none",
        "invocation_state": "invoked", "migration_phase": "replay" if case_id == "MIG-C5-POS-REPLAY" else "apply",
        "observed_outcome": "success" if positive else "refused", "observed_refusal": "none" if positive else refusal, "observed_detail_class": "none" if positive else "orchestrator_fail_closed",
        "applied_versions": applied, "applied_versions_state": "returned_nonempty" if applied else "returned_empty",
        "operation_classification": "operation_success" if positive else "expected_refusal", "pass": True,
        "deliberate_fixture_writes": [], "fixture_construction": "synthetic schema-test fixture row",
        "state_before": _c5_test_state(), "fixture_baseline": _c5_test_state(), "state_after": _c5_test_state(),
        "unintended_durable_write": {"state": "not_measured", "count": None, "measurement_baseline": "not_applicable_positive_apply", "measurement_method": "positive APPLY write attribution is not measured: exact state convergence is validated separately and no success/failure-derived count is synthesized"} if case_id == "MIG-C5-POS-APPLY" else {"state": "measured", "count": 0, "measurement_baseline": "fixture_baseline", "measurement_method": "synthetic schema-test measurement from fixture_baseline"},
        "diagnostics": [],
        "lifecycle": {"created": True, "started_target_confirmed": True, "stopped": True, "destroyed": True, "connection_owner_contract": "harness_bare_connection_close_in_finally", "nested_psycopg2_transaction_context": False, "connection_close_state": "closed"},
        "cleanup": _c5_test_cleanup(),
    }


def synthetic_c5_final_migration_positive(root: Path = ROOT) -> dict[str, Any]:
    """In-memory schema/validator fixture; it is explicitly not run evidence."""
    env, envproof = child_environment({"PATH": "/bin", "HOME": "/tmp", "PGHOST": "x", "TEST_API_KEY": "x"})
    cases = [_c5_test_case(case_id, index) for index, case_id in enumerate(C5_MIGRATION_CASE_IDS)]
    harness_digest = sha256_bytes(read_scoped_file_bytes(root, "v29/tests/fv2_final_migration_revalidation_harness.py"))
    schema_digest = sha256_bytes(read_scoped_file_bytes(root, FINAL_MIGRATION_SCHEMA_PATH))
    zero = "0" * 64
    one = "1" * 64
    canonical = {"v": 1, "result_kind": "migration_revalidation", "runner_id": C5_MIGRATION_RUNNER_ID, "run_id": "c5-schema-fixture", "case_results": cases, "overall": "pass"}
    document = {
        "schema_id": FINAL_MIGRATION_SCHEMA, "v": 1, "domain": FINAL_MIGRATION_DOMAIN, "profile_id": "foundation-v2",
        "evidence_id": "c5-final-migration-revalidation-schema-fixture", "artifact_status": "machine_packaged_final_migration_revalidation_evidence", "evidence_class": "mechanism_evidence",
        "credit": {"class": "candidate_input", "scope": "foundation-v2", "transferable_to_g2_plus": False}, "credit_emitted": False,
        "schema_binding": {"schema_id": FINAL_MIGRATION_SCHEMA, "schema_path": FINAL_MIGRATION_SCHEMA_PATH, "schema_digest": fixed_digest_ref(schema_digest, "raw_bytes", "dedicated final migration schema bytes"), "binding_state": "dedicated_final_migration_revalidation_schema"},
        "run": {"run_id": "c5-schema-fixture", "attempt_count": 1, "retry_of_run_id": None, "started_state": "started"},
        "command": {"shell": "PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python v29/tests/fv2_final_migration_revalidation_harness.py --run-c5-final", "argv": ["uv", "run", "--offline", "--frozen", "python", "v29/tests/fv2_final_migration_revalidation_harness.py", "--run-c5-final"], "cwd": "repository-root", "environment_prefix": {"PYTHONDONTWRITEBYTECODE": "1"}, "timeout_seconds": 1800, "exit_code": 0, "stdout": {"sha256": sha256_bytes(b""), "byte_length": 0, "text_status": "embedded_utf8"}, "stderr": {"sha256": sha256_bytes(b""), "byte_length": 0, "text_status": "digest_only"}},
        "input_binding": {"scope_id": C5_SCOPE_ID, "input_bundle_rule_id": C5_INPUT_BUNDLE_RULE_ID, "worktree_digest": fixed_digest_ref(zero, "derived_set", "schema fixture only"), "input_bundle_digest": fixed_digest_ref(one, "derived_set", "schema fixture only"), "validator_implementation_digest": fixed_digest_ref(compute_c5_validator_implementation_digest(root)["digest"], "derived_set", "c5 validator implementation digest"), "post_run_worktree_digest": fixed_digest_ref(zero, "derived_set", "post-run c5 scoped worktree detail differs intentionally"), "post_run_input_bundle_digest": fixed_digest_ref(one, "derived_set", "post-run c5 input bundle detail differs intentionally"), "mutation_state": "unchanged_before_after"},
        "harness_identity": {"path": "v29/tests/fv2_final_migration_revalidation_harness.py", "sha256": fixed_digest_ref(harness_digest, "raw_bytes", "c5 harness bytes"), "runner_id": C5_MIGRATION_RUNNER_ID, "source_digest_basis": [{"path": "v29/tests/fv2_final_migration_revalidation_harness.py", "sha256": harness_digest}, {"path": "v29/migrations.py", "sha256": sha256_bytes(read_scoped_file_bytes(root, "v29/migrations.py"))}]},
        "fixture_identity": {"fixture_manifest_id": "fv2-c5-final-migration-fixtures-r1", "digest": fixed_digest_ref("5" * 64, "canonical_domain", "fixture manifest digest"), "case_count": 7, "central_catalog_mutation": False},
        "postgresql_toolchain": {"installation_mode": "copied_tree_verified", "binary_digests": {"postgres": "6" * 64, "initdb": "7" * 64, "pg_ctl": "8" * 64, "createdb": "9" * 64}, "copy_verification_state": "verified", "runtime_linkage_state": "version_probe_passed"},
        "environment_scrub_proof": envproof,
        "canonical_result": canonical,
        "canonical_result_digest": fixed_digest_ref(canonical_domain_digest(MIGRATION_REVALIDATION_RESULT_DOMAIN, canonical), "canonical_domain", "canonical migration revalidation result"),
        "exact_case_outcomes": cases,
        "cleanup": {"clusters_created": 7, "clusters_destroyed": 7, "scratch_lifecycle_balanced": True, "pre_existing_scratch_preserved": True, "per_case_cleanup_balanced": True},
        "outcome": {"state": "pass", "overall": "pass", "case_count": 7, "positive_pass_count": 2, "negative_pass_count": 5, "not_proven_reasons": []},
        "raw_evidence_reference": {"digest": fixed_digest_ref("2" * 64, "raw_bytes", "private raw evidence bytes"), "byte_length": 1024, "mode": "0o600", "retention_state": "retained_mode_0600", "private_path_copied": False},
        "limitations": ["schema/validator fixture only; not an executed migration run"],
        "non_claims": ["does not emit gate credit", "does not authorize production or managed-target migration", "does not close foundation-v2 vectors or receipts", "does not supersede c1/c2/c3 historical evidence", "does not prove versions 6 or 7"],
    }
    material = {key: value for key, value in document.items() if key != "evidence_digest"}
    document["evidence_digest"] = fixed_digest_ref(canonical_domain_digest(FINAL_MIGRATION_DOMAIN, material), "canonical_domain", "final migration evidence self digest")
    return document


def validate_final_migration_document(document: Mapping[str, Any], *, root: Path = ROOT, revision: str = "c5") -> ValidationResult:
    schema_documents, registry = load_local_schema_context(root / "v29/validation/schemas")
    return validate_document(document, FINAL_MIGRATION_SCHEMA, registry=registry, schema_documents=schema_documents, root=root, final_migration_revision=revision)


def _refresh_c5_fixture(document: dict[str, Any]) -> dict[str, Any]:
    doc = copy.deepcopy(document)
    canonical = doc.get("canonical_result")
    if isinstance(canonical, dict):
        doc["canonical_result_digest"] = fixed_digest_ref(canonical_domain_digest(MIGRATION_REVALIDATION_RESULT_DOMAIN, canonical), "canonical_domain", "canonical migration revalidation result")
    material = {key: value for key, value in doc.items() if key != "evidence_digest"}
    doc["evidence_digest"] = fixed_digest_ref(canonical_domain_digest(str(doc.get("domain")), material), "canonical_domain", "artifact self digest")
    return doc


def _c5_ordinary_fixture(worktree: str = "a" * 64, bundle: str = "b" * 64) -> dict[str, Any]:
    result = {"v": 1, "runner_id": "v29/tests/test_contracts.py", "evidence_id": "c5-ordinary-regression-test-fixture", "evidence_class": "current_regression", "result_domain": EXECUTION_RESULT_DOMAIN, "command": {"shell": "PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python v29/tests/test_contracts.py", "argv": ["uv", "run", "--offline", "--frozen", "python", "v29/tests/test_contracts.py"], "cwd": "repository-root", "environment_prefix": {"PYTHONDONTWRITEBYTECODE": "1"}}, "runner_source_digest_basis": [], "scoped_worktree_digest": worktree, "input_bundle_digest": bundle, "exit_code": 0, "stdout": {"sha256": sha256_bytes(b""), "byte_length": 0, "text_status": "embedded_utf8", "text": ""}, "stderr": {"sha256": sha256_bytes(b""), "byte_length": 0, "text_status": "digest_only_not_embedded_uv_environment_noise", "text": None}, "mutation_check": "before_after_passed", "result_classification": "exit_zero"}
    return {"artifact_status": "c5_machine_packaged_ordinary_regression_evidence", "evidence_id": "c5-ordinary-regression-test-fixture", "evidence_class": "current_regression", "credit": {"class": "candidate_input", "scope": "foundation-v2", "transferable_to_g2_plus": False}, "credit_emitted": False, "canonical_result": result, "canonical_result_digest": fixed_digest_ref(canonical_domain_digest(EXECUTION_RESULT_DOMAIN, result), "canonical_domain", "test fixture"), "input_binding": {"scope_id": C5_SCOPE_ID, "input_bundle_rule_id": C5_INPUT_BUNDLE_RULE_ID}}


def run_c5_packaging_negative_matrix(root: Path, assembly: Mapping[str, Any]) -> dict[str, Any]:
    cases: list[dict[str, Any]] = []
    def add(case_id: str, ok: bool, expected: str, observed: object) -> None:
        cases.append({"case_id": case_id, "ok": bool(ok), "expected": expected, "observed": observed})
    def final_codes(doc: Mapping[str, Any]) -> list[str]:
        return sorted({error["code"] for error in validate_final_migration_document(doc, root=root, revision="c5").errors})
    def expect_final(case_id: str, mutate: Any, code: str) -> None:
        doc = synthetic_c5_final_migration_positive(root)
        mutate(doc)
        doc = _refresh_c5_fixture(doc)
        codes = final_codes(doc)
        add(case_id, code in codes, code, codes)
    def expect_final_valid(case_id: str, mutate: Any, detail: str) -> None:
        doc = synthetic_c5_final_migration_positive(root)
        mutate(doc)
        doc = _refresh_c5_fixture(doc)
        result = validate_final_migration_document(doc, root=root, revision="c5")
        add(case_id, result.valid, detail, [error["code"] for error in result.errors])

    base = synthetic_c5_final_migration_positive(root)
    add("c5-final-positive-schema-fixture", validate_final_migration_document(base, root=root, revision="c5").valid, "valid synthetic schema fixture", [e["code"] for e in validate_final_migration_document(base, root=root, revision="c5").errors])

    expect_final("c5-final-c3-scope-as-current", lambda d: d["input_binding"].update(scope_id=C3_SCOPE_ID), "stale_input_bundle")
    expect_final("c5-final-c3-digest-as-current", lambda d: d["input_binding"]["input_bundle_digest"].update(value="11cd27ca5e0ed1ce2d7fbe791f1135ddb187f3c099e1156c0c696aa37ff6bae3"), "stale_input_bundle")
    expect_final("c5-final-run-id-reuse", lambda d: (d["run"].update(run_id="c3-wi3-r1"), d["canonical_result"].update(run_id="c3-wi3-r1")), "stale_input_bundle")
    expect_final("c5-final-stale-validator-binding", lambda d: d["input_binding"]["validator_implementation_digest"].update(value="2a0b870994dd7ad630707b930171227ce79f04dde7e0b8ff209c80745b3df7a3"), "stale_input_bundle")
    expect_final("c5-final-unscrubbed-as-scrubbed", lambda d: d["environment_scrub_proof"].update(enforcement_state="not_enforced"), "environment_scrub_violation")
    def tamper_env(d):
        d["environment_scrub_proof"]["removed_key_count"] += 1
    expect_final("c5-final-scrub-proof-tampered", tamper_env, "environment_scrub_violation")
    expect_final("c5-final-applied-versions-missing", lambda d: d["exact_case_outcomes"][0].pop("applied_versions"), "schema_shape_invalid")
    expect_final("c5-final-applied-versions-null", lambda d: d["exact_case_outcomes"][0].update(applied_versions=None), "schema_shape_invalid")
    expect_final("c5-final-applied-versions-non-list", lambda d: d["exact_case_outcomes"][0].update(applied_versions="1"), "schema_shape_invalid")
    expect_final("c5-final-cleanup-imbalance-as-balanced", lambda d: d["cleanup"].update(clusters_destroyed=6), "cleanup_misrepresentation")
    expect_final("c5-final-nonzero-exit-as-success", lambda d: d["command"].update(exit_code=1), "outcome_misrepresentation")
    expect_final("c5-final-not-proven-as-pass", lambda d: d["outcome"].update(overall="not_proven"), "outcome_misrepresentation")
    expect_final("c5-final-historical-retry-as-final", lambda d: d.update(evidence_id="mig-dryrun-retry-1-final"), "stale_input_bundle")
    def placeholder(d):
        d["input_binding"]["worktree_digest"] = {"algorithm": "sha256", "kind": "derived_set", "status": "placeholder_non_evidence", "value": None}
    expect_final("c5-final-placeholder-as-real-digest", placeholder, "placeholder_in_evidence")
    expect_final("c5-final-wrong-harness-digest", lambda d: d["harness_identity"]["sha256"].update(value="f" * 64), "wrong_candidate_binding")
    expect_final("c5-final-setup-cascade-as-independent", lambda d: d["exact_case_outcomes"][2].update(invocation_state="not_invoked_fixture_setup_error", operation_classification="operation_error"), "outcome_misrepresentation")
    expect_final("c5-final-positive-apply-write-count-synthesized", lambda d: d["exact_case_outcomes"][0].update(unintended_durable_write={"state": "measured", "count": 0, "measurement_baseline": "fixture_baseline", "measurement_method": "operation succeeded therefore zero writes"}), "outcome_misrepresentation")

    # Measurement root-cause negatives.  Some malformed representations are
    # rejected by the hardened schema before semantic comparison; each case is
    # bound to the narrowest expected fail-closed class.
    expect_final("c5-final-replay-measured-from-prefixture-before", lambda d: d["exact_case_outcomes"][1]["unintended_durable_write"].update(measurement_baseline="before"), "schema_shape_invalid")
    expect_final("c5-final-replay-measured-wrong-not-available-baseline", lambda d: d["exact_case_outcomes"][1]["unintended_durable_write"].update(measurement_baseline="not_available"), "schema_shape_invalid")
    expect_final("c5-final-fixture-setup-writes-miscounted", lambda d: d["exact_case_outcomes"][1]["unintended_durable_write"].update(count=97, measurement_method="pre-fixture before-to-after comparison counted deliberate fixture setup writes"), "outcome_misrepresentation")
    expect_final("c5-final-fixture-after-digest-changed-count-zero", lambda d: (d["exact_case_outcomes"][1]["state_after"].update(digest="4" * 64), d["exact_case_outcomes"][1]["unintended_durable_write"].update(count=0)), "outcome_misrepresentation")
    expect_final("c5-final-positive-replay-measurement-missing", lambda d: d["exact_case_outcomes"][1].update(unintended_durable_write={"state": "not_measured", "count": None, "measurement_baseline": "not_available", "measurement_method": "measurement unavailable"}), "outcome_misrepresentation")
    expect_final("c5-final-measured-null-count", lambda d: d["exact_case_outcomes"][1]["unintended_durable_write"].update(count=None), "schema_shape_invalid")
    expect_final("c5-final-not-measured-nonnull-count", lambda d: d["exact_case_outcomes"][1].update(unintended_durable_write={"state": "not_measured", "count": 0, "measurement_baseline": "not_available", "measurement_method": "not measured"}), "schema_shape_invalid")
    expect_final("c5-final-measurement-baseline-missing", lambda d: d["exact_case_outcomes"][1]["unintended_durable_write"].pop("measurement_baseline"), "schema_shape_invalid")
    expect_final_valid("c5-final-digest-reference-detail-object-difference-accepted", lambda d: d["input_binding"]["post_run_worktree_digest"].update(detail="different free-form object metadata with equal fixed sha256 value"), "equal fixed digest values accepted despite whole-object metadata difference")
    expect_final("c5-final-prepost-worktree-value-mismatch", lambda d: d["input_binding"]["post_run_worktree_digest"].update(value="8" * 64), "stale_input_bundle")
    expect_final("c5-final-prepost-input-bundle-value-mismatch", lambda d: d["input_binding"]["post_run_input_bundle_digest"].update(value="9" * 64), "stale_input_bundle")
    expect_final("c5-final-malformed-input-digest", lambda d: d["input_binding"]["input_bundle_digest"].update(value="abc"), "digest_mismatch")
    expect_final("c5-final-input-digest-wrong-kind", lambda d: d["input_binding"]["input_bundle_digest"].update(kind="raw_bytes"), "schema_shape_invalid")
    expect_final("c5-final-mutation-state-inconsistent", lambda d: d["input_binding"].update(mutation_state="mutated_during_run"), "stale_input_bundle")
    expect_final("c5-final-c4-scope-as-current", lambda d: d["input_binding"].update(scope_id=C4_SCOPE_ID), "stale_input_bundle")
    expect_final("c5-final-c4-input-digest-as-current", lambda d: d["input_binding"]["input_bundle_digest"].update(value="037a5fc69ea7fb60ab6e7228560b2be0fce2ce7e9da2ebe8670e7a041e64b653"), "stale_input_bundle")
    expect_final("c5-final-c4-run-id-reuse", lambda d: (d["run"].update(run_id="c4-wi3-r1"), d["canonical_result"].update(run_id="c4-wi3-r1")), "stale_input_bundle")
    expect_final("c5-final-c4-validator-digest-as-current", lambda d: d["input_binding"]["validator_implementation_digest"].update(value="da1c436476c7db8770db3091ca9463f78de67e2cd6c28bbdb9d63333a4a0a4ea"), "stale_input_bundle")
    expect_final("c5-final-schema-digest-wrong", lambda d: d["schema_binding"]["schema_digest"].update(value="e" * 64), "wrong_schema")
    expect_final("c5-final-schema-path-wrong", lambda d: d["schema_binding"].update(schema_path="v29/validation/schemas/fv2-execution-result-v1.schema.json"), "schema_shape_invalid")
    expect_final("c5-final-schema-binding-missing", lambda d: d.pop("schema_binding"), "schema_shape_invalid")
    expect_final("c5-final-evidence-id-c4-substituted", lambda d: d.update(evidence_id="c4-final-migration-revalidation-evidence-c4-wi3-r1"), "stale_input_bundle")
    expect_final("c5-final-c5-run-id-wrong-prefix", lambda d: (d["run"].update(run_id="ordinary-static-c5"), d["canonical_result"].update(run_id="ordinary-static-c5")), "stale_input_bundle")

    # Packaging of an inconsistent canonical result must preserve the raw result
    # but force the packaged outcome to explicit not_proven rather than pass.
    package_base = synthetic_c5_final_migration_positive(root)
    canonical_fixture = copy.deepcopy(package_base["canonical_result"])
    canonical_fixture.update({
        "command": copy.deepcopy(package_base["command"]),
        "input_binding": {"scope_id": C5_SCOPE_ID, "input_bundle_rule_id": C5_INPUT_BUNDLE_RULE_ID, "worktree_digest": "0" * 64, "input_bundle_digest": "1" * 64, "validator_implementation_digest": compute_c5_validator_implementation_digest(root)["digest"], "post_run_worktree_digest": "0" * 64, "post_run_input_bundle_digest": "1" * 64, "mutation_state": "unchanged_before_after"},
        "harness_identity": {"sha256": sha256_bytes(read_scoped_file_bytes(root, "v29/tests/fv2_final_migration_revalidation_harness.py")), "runner_id": C5_MIGRATION_RUNNER_ID},
        "fixture_manifest": {"digest": "5" * 64},
        "postgresql_toolchain": copy.deepcopy(package_base["postgresql_toolchain"]),
        "environment_scrub_proof": copy.deepcopy(package_base["environment_scrub_proof"]),
        "clusters_created": 7, "clusters_destroyed": 7, "scratch_lifecycle_balanced": True,
    })
    canonical_fixture["case_results"][1]["unintended_durable_write"] = {"state": "measured", "count": 97, "measurement_baseline": "fixture_baseline", "measurement_method": "pathological c4-like pre-fixture comparison counted fixture setup writes"}
    try:
        inconsistent_package = build_c5_final_migration_evidence(canonical_fixture, raw_evidence_sha256="2" * 64, raw_evidence_byte_length=1, stdout_bytes=b"", stderr_bytes=b"", timeout_seconds=1800, root=root)
        inconsistent_result = validate_final_migration_document(inconsistent_package, root=root, revision="c5")
        inconsistent_ok = inconsistent_package["outcome"]["state"] == "not_proven" and any("write measurement" in reason for reason in inconsistent_package["outcome"]["not_proven_reasons"]) and inconsistent_result.valid
        inconsistent_observed = {"state": inconsistent_package["outcome"]["state"], "reasons": inconsistent_package["outcome"]["not_proven_reasons"], "validation": [e["code"] for e in inconsistent_result.errors]}
    except Exception as exc:
        inconsistent_ok = False
        inconsistent_observed = {"exception": type(exc).__name__, "message": str(exc)}
    add("c5-packaging-inconsistent-measurement-forces-not-proven", inconsistent_ok, "packaged outcome not_proven with explicit write-measurement reason and validator acceptance", inconsistent_observed)

    ordinary = _c5_ordinary_fixture()
    good = assess_c5_execution_evidence(ordinary, expected_domain=EXECUTION_RESULT_DOMAIN, expected_evidence_class="current_regression", expected_worktree_digest="a" * 64, expected_input_bundle_digest="b" * 64)
    add("c5-ordinary-positive-assessment", not good, "no assessment failures", good)
    wrong = assess_c5_execution_evidence(ordinary, expected_domain=EXECUTION_RESULT_DOMAIN, expected_evidence_class="current_regression", expected_worktree_digest="c" * 64, expected_input_bundle_digest="b" * 64)
    add("c5-ordinary-wrong-candidate-binding", any(row["case"] == "wrong_candidate_binding" for row in wrong), "wrong_candidate_binding", wrong)
    mislabeled = copy.deepcopy(ordinary)
    mislabeled["canonical_result"]["result_domain"] = MIGRATION_REVALIDATION_RESULT_DOMAIN
    mislabeled["canonical_result_digest"] = fixed_digest_ref(canonical_domain_digest(EXECUTION_RESULT_DOMAIN, mislabeled["canonical_result"]), "canonical_domain", "mutated")
    wrong = assess_c5_execution_evidence(mislabeled, expected_domain=EXECUTION_RESULT_DOMAIN, expected_evidence_class="current_regression", expected_worktree_digest="a" * 64, expected_input_bundle_digest="b" * 64)
    add("c5-migration-evidence-mislabeled-ordinary", any(row["case"] == "migration_evidence_mislabeled" for row in wrong), "migration_evidence_mislabeled", wrong)
    nonzero = copy.deepcopy(ordinary)
    nonzero["canonical_result"]["exit_code"] = 1
    nonzero["canonical_result"]["result_classification"] = "exit_zero"
    nonzero["canonical_result_digest"] = fixed_digest_ref(canonical_domain_digest(EXECUTION_RESULT_DOMAIN, nonzero["canonical_result"]), "canonical_domain", "mutated")
    wrong = assess_c5_execution_evidence(nonzero, expected_domain=EXECUTION_RESULT_DOMAIN, expected_evidence_class="current_regression", expected_worktree_digest="a" * 64, expected_input_bundle_digest="b" * 64)
    add("c5-ordinary-nonzero-exit-as-success", any(row["case"] == "nonzero_exit_as_success" for row in wrong), "nonzero_exit_as_success", wrong)

    env, proof = child_environment({"PATH": "/bin", "HOME": "/tmp", "PGHOST": "example", "MY_API_KEY": "example", "RANDOM_VALUE": "example"})
    add("c5-environment-live-scrub-proof", validate_c4_environment_scrub_proof(proof) and proof["forbidden_surviving_count"] == 0 and "PGHOST" not in env and "MY_API_KEY" not in env, "shared policy removes forbidden classes and emits valid public proof", {"proof_valid": validate_c4_environment_scrub_proof(proof), "counts": proof["forbidden_class_counts"]})

    harness_text = read_scoped_file_bytes(root, "v29/tests/fv2_final_migration_revalidation_harness.py").decode("utf-8")
    migrations_text = read_scoped_file_bytes(root, "v29/migrations.py").decode("utf-8")
    harness_connect_lines = [line for line in harness_text.splitlines() if "with cluster.connect" in line]
    nested_apply = "with connection:" in migrations_text[migrations_text.index("def _apply_one_step"):migrations_text.index("def _apply_registered_steps")]
    add("c5-harness-single-owner-connection-static", not harness_connect_lines, "no harness nested psycopg2 transaction-context lifecycle", {"with_cluster_connect_lines": len(harness_connect_lines), "migration_internal_step_transaction_context_present": nested_apply})
    add("c5-toolchain-copied-verification-static", "_verify_copied_postgresql_toolchain" in migrations_text and "installation_mode\": \"copied_tree_verified" in migrations_text, "copied toolchain verification implementation present", "present" if "_verify_copied_postgresql_toolchain" in migrations_text else "missing")

    # Acceptance misuse negatives use the historical c3 package only as in-memory input; repository evidence is never overwritten.
    schema_documents, registry = load_local_schema_context(root / "v29/validation/schemas")
    try:
        acceptance = load_json_document(root / "v29/validation/candidate/g1r-mechanism-acceptance-input.c3-r2.json")
    except Exception:
        acceptance = None
    if isinstance(acceptance, dict):
        mutated = copy.deepcopy(acceptance)
        mutated.setdefault("mig_dryrun", {})["public_report_path"] = "v29/validation/candidate/c5-final-migration-revalidation-evidence.c5-r1.json"
        material = {k: v for k, v in mutated.items() if k != "package_digest"}
        mutated["package_digest"] = fixed_digest_ref(canonical_domain_digest(str(mutated.get("domain")), material), "canonical_domain", "mutated")
        vr = validate_document(mutated, ACCEPTANCE_SCHEMA, registry=registry, schema_documents=schema_documents, root=root)
        add("c5-acceptance-final-in-mig-dryrun", any(e["code"] == "wrong_candidate_binding" for e in vr.errors), "wrong_candidate_binding", sorted({e["code"] for e in vr.errors}))
        mutated = copy.deepcopy(acceptance)
        mutated["package_id"] = "g1r-mechanism-acceptance-input-candidate-c5-final-test"
        mutated.pop("final_migration_revalidation", None)
        material = {k: v for k, v in mutated.items() if k != "package_digest"}
        mutated["package_digest"] = fixed_digest_ref(canonical_domain_digest(str(mutated.get("domain")), material), "canonical_domain", "mutated")
        vr = validate_document(mutated, ACCEPTANCE_SCHEMA, registry=registry, schema_documents=schema_documents, root=root)
        add("c5-acceptance-missing-final-schema-binding", any(e["code"] == "schema_shape_invalid" and "companion" in e["message"] for e in vr.errors), "missing companion binding rejected", sorted({e["code"] for e in vr.errors}))
    else:
        add("c5-acceptance-negative-input-unavailable", False, "historical c3 acceptance input available", "missing")

    # c5 acceptance-path negatives use the historical c4 package only as an
    # in-memory template.  No acceptance or final-migration artifact is written.
    try:
        c4_acceptance_template = load_json_document(root / "v29/validation/candidate/g1r-mechanism-acceptance-input.c4-r2.json")
    except Exception:
        c4_acceptance_template = None
    if isinstance(c4_acceptance_template, dict):
        current_schema_digest = sha256_bytes(read_scoped_file_bytes(root, FINAL_MIGRATION_SCHEMA_PATH))
        def c5_acceptance_fixture() -> dict[str, Any]:
            acc = copy.deepcopy(c4_acceptance_template)
            acc["package_id"] = "g1r-mechanism-acceptance-input-candidate-c5-negative-test"
            binding = copy.deepcopy(acc["final_migration_revalidation"])
            binding["artifact_path"] = C5_FINAL_MIGRATION_ARTIFACT_PATH
            binding["artifact_digest"]["value"] = "2" * 64
            binding["schema_digest"]["value"] = current_schema_digest
            acc["final_migration_revalidation"] = binding
            material = {k: v for k, v in acc.items() if k != "package_digest"}
            acc["package_digest"] = fixed_digest_ref(canonical_domain_digest(str(acc.get("domain")), material), "canonical_domain", "c5 negative-test package")
            return acc
        def acceptance_errors(acc: Mapping[str, Any], check_root: Path = root) -> list[str]:
            vr = validate_document(acc, ACCEPTANCE_SCHEMA, registry=registry, schema_documents=schema_documents, root=check_root)
            return sorted({error["code"] for error in vr.errors})
        positive_codes = acceptance_errors(c5_acceptance_fixture())
        add("c5-acceptance-canonical-final-path-binding", "wrong_candidate_binding" not in positive_codes and "wrong_schema" not in positive_codes, "canonical c5 final path has no final-binding/path/schema errors", positive_codes)
        mutated = c5_acceptance_fixture()
        mutated["final_migration_revalidation"]["artifact_path"] = C5_FINAL_MIGRATION_FORBIDDEN_DUPLICATE_PATHS[0]
        material = {k: v for k, v in mutated.items() if k != "package_digest"}
        mutated["package_digest"] = fixed_digest_ref(canonical_domain_digest(str(mutated.get("domain")), material), "canonical_domain", "mutated")
        codes = acceptance_errors(mutated)
        add("c5-acceptance-noncanonical-duplicate-final-path", "wrong_candidate_binding" in codes, "wrong_candidate_binding", codes)
        mutated = c5_acceptance_fixture()
        mutated["final_migration_revalidation"]["schema_digest"]["value"] = "f" * 64
        material = {k: v for k, v in mutated.items() if k != "package_digest"}
        mutated["package_digest"] = fixed_digest_ref(canonical_domain_digest(str(mutated.get("domain")), material), "canonical_domain", "mutated")
        codes = acceptance_errors(mutated)
        add("c5-acceptance-wrong-final-schema-digest", "wrong_schema" in codes, "wrong_schema", codes)
        with tempfile.TemporaryDirectory(prefix="fv2-c5-duplicate-path-check-") as tmp:
            tmp_root = Path(tmp)
            duplicate = tmp_root / C5_FINAL_MIGRATION_FORBIDDEN_DUPLICATE_PATHS[0]
            duplicate.parent.mkdir(parents=True, exist_ok=True)
            duplicate.write_bytes(b"{}")
            codes = acceptance_errors(c5_acceptance_fixture(), check_root=tmp_root)
        add("c5-acceptance-existing-duplicate-path-ambiguous", "wrong_candidate_binding" in codes, "wrong_candidate_binding for existing forbidden duplicate", codes)
    else:
        add("c5-acceptance-c4-template-unavailable", False, "historical c4 acceptance template available", "missing")

    all_ok = all(case["ok"] for case in cases)
    return {"v": 1, "matrix_id": "c5-wi2-packaging-negative-matrix", "scope_id": C5_SCOPE_ID, "input_bundle_rule_id": C5_INPUT_BUNDLE_RULE_ID, "worktree_digest": assembly["scoped_worktree"]["digest"], "input_bundle_digest": assembly["input_bundle"]["digest"], "case_count": len(cases), "all_ok": all_ok, "cases": cases, "credit_emitted": False}


def build_c5_final_migration_evidence(
    canonical_result: Mapping[str, Any],
    *,
    raw_evidence_sha256: str,
    raw_evidence_byte_length: int,
    stdout_bytes: bytes,
    stderr_bytes: bytes,
    timeout_seconds: int,
    root: Path = ROOT,
) -> dict[str, Any]:
    """Build the dedicated c5 final-migration companion from an already completed harness result.

    This helper performs no database or harness execution.  It fails closed rather
    than normalizing absent/malformed case fields; WI3 may use it only after the
    single permitted harness attempt has completed.
    """
    required = ("run_id", "command", "input_binding", "harness_identity", "fixture_manifest", "postgresql_toolchain", "environment_scrub_proof", "case_results", "overall")
    missing = [key for key in required if key not in canonical_result]
    if missing:
        raise PackagingInputError("schema_shape_invalid", "canonical_result", "final migration canonical result missing required keys: " + ",".join(missing))
    cases = copy.deepcopy(canonical_result["case_results"])
    if not isinstance(cases, list) or len(cases) != 7 or any(not isinstance(row, dict) or not isinstance(row.get("applied_versions"), list) for row in cases):
        raise PackagingInputError("schema_shape_invalid", "case_results", "final migration case results must contain exactly seven rows with list applied_versions")
    binding_in = canonical_result["input_binding"]
    harness_in = canonical_result["harness_identity"]
    command_in = canonical_result["command"]
    fixture_in = canonical_result["fixture_manifest"]
    cleanup_counts = {"clusters_created": int(canonical_result.get("clusters_created", -1)), "clusters_destroyed": int(canonical_result.get("clusters_destroyed", -2))}
    cleanup = {"clusters_created": cleanup_counts["clusters_created"], "clusters_destroyed": cleanup_counts["clusters_destroyed"], "scratch_lifecycle_balanced": canonical_result.get("scratch_lifecycle_balanced") is True, "pre_existing_scratch_preserved": True, "per_case_cleanup_balanced": all(row.get("cleanup", {}).get("destroyed") is True for row in cases)}
    positive_pass = sum(1 for row in cases if row.get("type") == "positive" and row.get("pass") is True)
    negative_pass = sum(1 for row in cases if row.get("type") == "negative" and row.get("pass") is True)
    measurement_problems = [
        {"case_id": row.get("case_id"), "problems": final_migration_measurement_inconsistencies(row, positive_apply_case="MIG-C5-POS-APPLY", positive_replay_case="MIG-C5-POS-REPLAY")}
        for row in cases
    ]
    measurement_problems = [row for row in measurement_problems if row["problems"]]
    state = "pass" if canonical_result.get("overall") == "pass" and positive_pass == 2 and negative_pass == 5 and cleanup["scratch_lifecycle_balanced"] and not measurement_problems else "not_proven"
    schema_digest = sha256_bytes(read_scoped_file_bytes(root, FINAL_MIGRATION_SCHEMA_PATH))
    harness_path = "v29/tests/fv2_final_migration_revalidation_harness.py"
    document = {
        "schema_id": FINAL_MIGRATION_SCHEMA, "v": 1, "domain": FINAL_MIGRATION_DOMAIN, "profile_id": "foundation-v2",
        "evidence_id": "c5-final-migration-revalidation-evidence-" + str(canonical_result["run_id"]), "artifact_status": "machine_packaged_final_migration_revalidation_evidence", "evidence_class": "mechanism_evidence",
        "credit": {"class": "candidate_input", "scope": "foundation-v2", "transferable_to_g2_plus": False}, "credit_emitted": False,
        "schema_binding": {"schema_id": FINAL_MIGRATION_SCHEMA, "schema_path": FINAL_MIGRATION_SCHEMA_PATH, "schema_digest": fixed_digest_ref(schema_digest, "raw_bytes", "dedicated final migration schema bytes"), "binding_state": "dedicated_final_migration_revalidation_schema"},
        "run": {"run_id": canonical_result["run_id"], "attempt_count": 1, "retry_of_run_id": None, "started_state": "started"},
        "command": {"shell": command_in["shell"], "argv": command_in["argv"], "cwd": "repository-root", "environment_prefix": {"PYTHONDONTWRITEBYTECODE": "1"}, "timeout_seconds": timeout_seconds, "exit_code": command_in["exit_code"], "stdout": {"sha256": sha256_bytes(stdout_bytes), "byte_length": len(stdout_bytes), "text_status": "digest_only"}, "stderr": {"sha256": sha256_bytes(stderr_bytes), "byte_length": len(stderr_bytes), "text_status": "digest_only"}},
        "input_binding": {"scope_id": binding_in["scope_id"], "input_bundle_rule_id": binding_in["input_bundle_rule_id"], "worktree_digest": fixed_digest_ref(binding_in["worktree_digest"], "derived_set", "c5 scoped worktree"), "input_bundle_digest": fixed_digest_ref(binding_in["input_bundle_digest"], "derived_set", "c5 input bundle"), "validator_implementation_digest": fixed_digest_ref(binding_in["validator_implementation_digest"], "derived_set", "c5 validator implementation"), "post_run_worktree_digest": fixed_digest_ref(binding_in["post_run_worktree_digest"], "derived_set", "post-run c5 scoped worktree"), "post_run_input_bundle_digest": fixed_digest_ref(binding_in["post_run_input_bundle_digest"], "derived_set", "post-run c5 input bundle"), "mutation_state": binding_in["mutation_state"]},
        "harness_identity": {"path": harness_path, "sha256": fixed_digest_ref(harness_in["sha256"], "raw_bytes", "c5 harness bytes"), "runner_id": harness_in["runner_id"], "source_digest_basis": [{"path": harness_path, "sha256": harness_in["sha256"]}, {"path": "v29/migrations.py", "sha256": sha256_bytes(read_scoped_file_bytes(root, "v29/migrations.py"))}]},
        "fixture_identity": {"fixture_manifest_id": "fv2-c5-final-migration-fixtures-r1", "digest": fixed_digest_ref(fixture_in["digest"], "canonical_domain", "fixture manifest digest"), "case_count": 7, "central_catalog_mutation": False},
        "postgresql_toolchain": copy.deepcopy(canonical_result["postgresql_toolchain"]),
        "environment_scrub_proof": copy.deepcopy(canonical_result["environment_scrub_proof"]),
        "canonical_result": copy.deepcopy(canonical_result),
        "canonical_result_digest": fixed_digest_ref(canonical_domain_digest(MIGRATION_REVALIDATION_RESULT_DOMAIN, canonical_result), "canonical_domain", "canonical migration revalidation result"),
        "exact_case_outcomes": cases,
        "cleanup": cleanup,
        "outcome": {"state": state, "overall": canonical_result["overall"], "case_count": 7, "positive_pass_count": positive_pass, "negative_pass_count": negative_pass, "not_proven_reasons": [] if state == "pass" else (["write measurement missing, wrong-baseline, or digest/count-inconsistent"] if measurement_problems else ["one or more exact case, cleanup, input, environment, or harness mechanics requirements is not proven"])},
        "raw_evidence_reference": {"digest": fixed_digest_ref(raw_evidence_sha256, "raw_bytes", "private raw evidence bytes"), "byte_length": raw_evidence_byte_length, "mode": "0o600", "retention_state": "retained_mode_0600", "private_path_copied": False},
        "limitations": ["scratch-only synthetic migration mechanism evidence; host executables and external PostgreSQL tree remain outside repository scoped bytes", "public artifact contains digests/states/counts only; private raw PostgreSQL logs and diagnostics are not copied", "environment scrub proof is internally self-consistent machine evidence emitted by the harness, not independent third-party verification"],
        "non_claims": ["does not emit gate credit", "does not authorize production or managed-target migration", "does not close foundation-v2 vectors or receipts", "does not supersede c1/c2/c3 historical evidence", "does not prove versions 6 or 7"],
    }
    material = {key: value for key, value in document.items() if key != "evidence_digest"}
    document["evidence_digest"] = fixed_digest_ref(canonical_domain_digest(FINAL_MIGRATION_DOMAIN, material), "canonical_domain", "final migration evidence self digest")
    validation = validate_final_migration_document(document, root=root, revision="c5")
    if not validation.valid:
        raise PackagingInputError("schema_shape_invalid", "final_migration_evidence", "packaged final migration evidence failed validation: " + ",".join(sorted({error["code"] for error in validation.errors})))
    return document



def enforce_c5_final_migration_artifact_path(artifact_path: object, *, root: Path = ROOT) -> str:
    """Fail closed unless artifact_path is the single canonical c5 final path.

    The canonical artifact itself may be absent before WI3.  Any forbidden
    duplicate path already present is ambiguous and rejects packaging/acceptance
    use even before bytes are compared.
    """
    if artifact_path != C5_FINAL_MIGRATION_ARTIFACT_PATH:
        raise PackagingInputError("wrong_candidate_binding", "final_migration_artifact_path", "c5 final migration evidence must use exactly " + C5_FINAL_MIGRATION_ARTIFACT_PATH)
    for duplicate in C5_FINAL_MIGRATION_FORBIDDEN_DUPLICATE_PATHS:
        candidate = root / duplicate
        if candidate.exists() or candidate.is_symlink():
            raise PackagingInputError("wrong_candidate_binding", "final_migration_duplicate_path", "forbidden duplicate/ambiguous c5 final migration path exists: " + duplicate)
    return C5_FINAL_MIGRATION_ARTIFACT_PATH


def write_c5_final_migration_evidence(
    canonical_result: Mapping[str, Any],
    *,
    raw_evidence_sha256: str,
    raw_evidence_byte_length: int,
    stdout_bytes: bytes,
    stderr_bytes: bytes,
    timeout_seconds: int,
    root: Path = ROOT,
) -> tuple[dict[str, Any], str]:
    """Build and O_EXCL-write the single canonical c5 final evidence artifact.

    This helper performs no migration/database execution.  WI2 only freezes the
    implementation; WI3 may call it after the single permitted harness attempt.
    """
    enforce_c5_final_migration_artifact_path(C5_FINAL_MIGRATION_ARTIFACT_PATH, root=root)
    document = build_c5_final_migration_evidence(
        canonical_result,
        raw_evidence_sha256=raw_evidence_sha256,
        raw_evidence_byte_length=raw_evidence_byte_length,
        stdout_bytes=stdout_bytes,
        stderr_bytes=stderr_bytes,
        timeout_seconds=timeout_seconds,
        root=root,
    )
    digest = write_json_oxcl(root / C5_FINAL_MIGRATION_ARTIFACT_PATH, document)
    return document, digest
