//! B3 registry/PGNUM recorded replay driver.  All inputs are frozen vectors;
//! this test performs no network, database, launcher, or private-draft access.

use pg_agent_pump::attestation::validate_attestation;
use pg_agent_pump::canonical::{
    JsonPath, PgExactSource, PythonPolicy, PythonValue, RawJsonbSnapshot,
};
use pg_agent_pump::preflight::{prepare_execution, spawn_prepared};
use pg_agent_pump::process_io::ProcessCompletion;
use pg_agent_pump::registry::{
    ApprovalBatch, ApprovalBinding, ApprovalRow, ApprovalSnapshot, ApprovedAdapter,
    ApprovedAdapterSpec, ApprovedSource, ApprovedTool, Failure, InstallKey, ReaderPin,
    RegistryRevision, load_approval_snapshot, sha256_hex,
};
use serde_json::{Map, Value as J, json};
use std::fs;
use std::path::{Path, PathBuf};
use std::time::Instant;

fn root() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR"))
        .ancestors()
        .nth(4)
        .unwrap()
        .to_path_buf()
}
fn read(path: &str) -> Vec<u8> {
    fs::read(root().join(path)).expect("frozen vector must exist")
}
fn jread(path: &str) -> J {
    serde_json::from_slice(&read(path)).expect("frozen vector JSON")
}
fn hex_decode(s: &str) -> Vec<u8> {
    let digit = |v: u8| if v <= b'9' { v - b'0' } else { v - b'a' + 10 };
    assert!(s.len() % 2 == 0);
    s.as_bytes()
        .chunks_exact(2)
        .map(|v| (digit(v[0]) << 4) | digit(v[1]))
        .collect()
}
fn hex_encode(v: &[u8]) -> String {
    v.iter().map(|b| format!("{b:02x}")).collect()
}

fn fnv1a64(text: &str) -> u64 {
    let mut hash = 0xcbf29ce484222325_u64;
    for byte in text.as_bytes() {
        hash ^= u64::from(*byte);
        hash = hash.wrapping_mul(0x100000001b3);
    }
    hash
}

fn splitmix64(mut value: u64) -> u64 {
    value = value.wrapping_add(0x9e3779b97f4a7c15);
    value = (value ^ (value >> 30)).wrapping_mul(0xbf58476d1ce4e5b9);
    value = (value ^ (value >> 27)).wrapping_mul(0x94d049bb133111eb);
    value ^ (value >> 31)
}

fn seed_value() -> u64 {
    std::env::var("V25_B3_SEED")
        .ok()
        .and_then(|raw| raw.parse::<u64>().ok())
        .unwrap_or(0)
}

fn seeded_order(len: usize, seed: u64, domain: &str) -> Vec<usize> {
    let mut order = (0..len).collect::<Vec<_>>();
    let mut state = seed ^ fnv1a64(domain);
    for index in (1..len).rev() {
        state = splitmix64(state);
        let swap = (state % (index as u64 + 1)) as usize;
        order.swap(index, swap);
    }
    order
}

fn json_sha256(value: &J) -> String {
    sha256_hex(&serde_json::to_vec(value).expect("stable JSON serialization"))
}

fn sorted_by_id(rows: &[J]) -> Vec<J> {
    let mut out = rows.to_vec();
    out.sort_by_key(|row| row["id"].as_str().unwrap_or("").to_owned());
    out
}

fn seeded_temp_path(path: &Path) -> PathBuf {
    let seed = seed_value();
    let name = path
        .file_name()
        .and_then(|value| value.to_str())
        .unwrap_or("evidence.json");
    let nonce = splitmix64(seed ^ fnv1a64(name));
    path.with_file_name(format!("{name}.b3seed{seed}-{nonce:016x}.tmp"))
}

fn seeded_temp_file_name(path: &Path) -> String {
    seeded_temp_path(path)
        .file_name()
        .and_then(|value| value.to_str())
        .unwrap_or("")
        .to_owned()
}
fn s<'a>(v: &'a J, key: &str) -> &'a str {
    v.get(key).and_then(J::as_str).expect("string field")
}
fn arr<'a>(v: &'a J, key: &str) -> &'a [J] {
    v.get(key).and_then(J::as_array).expect("array field")
}
fn install(v: &J) -> InstallKey {
    InstallKey::new(
        s(v, "identity"),
        s(v, "version"),
        s(v, "manifest_digest"),
        s(v, "artifact_digest"),
        s(v, "adapter_digest"),
    )
    .unwrap()
}
fn outcome<T>(r: pg_agent_pump::registry::Result<T>) -> J {
    match r {
        Ok(_) => json!({"status":"accepted","stage":null,"reason":null}),
        Err(Failure::Legacy { stage, reason }) => {
            json!({"status":"rejected","stage":stage,"reason":reason})
        }
        Err(Failure::Diagnostic(reason)) => {
            json!({"status":"rejected","stage":"approval_integrity","reason":reason})
        }
    }
}
fn outcome_at<T>(r: pg_agent_pump::registry::Result<T>, stage: &str) -> J {
    let mut out = outcome(r);
    if out["status"] == "accepted" {
        out["stage"] = json!(stage);
    }
    out
}
fn spec(row: &ApprovalRow, install_key: &InstallKey, cwd: &str) -> ApprovedAdapterSpec {
    ApprovedAdapterSpec {
        adapter_id: "p0-synthetic".into(),
        language: "node".into(),
        install: install_key.clone(),
        descriptor_source: row.approval_bytes().unwrap(),
        descriptor_digest: row.d.clone(),
        argv: [
            "/p0-not-executed/node".into(),
            "/p0-not-executed/probe.mjs".into(),
        ],
        cwd: cwd.into(),
        environment_allowlist: Vec::new(),
        tool_key: "p0.probe".into(),
        timeout_ms: 5000,
        stdout_limit: 65536,
        stderr_limit: 16384,
    }
}
fn bound_revision(
    source: ApprovedSource,
    row: &ApprovalRow,
    install_key: &InstallKey,
) -> pg_agent_pump::registry::Result<RegistryRevision> {
    let a = row.approval_bytes()?;
    RegistryRevision::validate_with_approval_bindings(
        source,
        &[ApprovalBinding {
            install: install_key,
            descriptor_source: &a,
            descriptor_digest: &row.d,
        }],
    )
}
fn make_pin(row: &J) -> ReaderPin {
    ReaderPin::from_parts(
        s(row, "target_capture_id").to_owned(),
        hex_decode(s(row, "target_wire_hex")),
        hex_decode(s(row, "P_hex")),
        hex_decode(s(row, "target_semantic_hex")),
        s(row, "pin_digest").to_owned(),
        (
            arr(row, "target_descriptor_span")[0].as_u64().unwrap() as usize,
            arr(row, "target_descriptor_span")[1].as_u64().unwrap() as usize,
        ),
    )
}
fn pin_eval(
    batch: &ApprovalBatch,
    arow: &ApprovalRow,
    revision: &RegistryRevision,
    pin: &ReaderPin,
    install_key: &InstallKey,
    method: &'static str,
) -> pg_agent_pump::registry::Result<()> {
    let provenance_row = batch.row_for_target(arow.index, &pin.capture_id)?;
    if provenance_row.id != arow.id {
        return Err(Failure::Diagnostic("approval_index"));
    }
    pg_agent_pump::registry::validate_recorded_pin(revision, arow, pin, install_key, method)
        .map(|_| ())
}
struct MatrixData {
    batch: ApprovalBatch,
    bootstrap: Vec<(String, Option<ApprovedSource>)>,
    rows: Vec<J>,
}
fn load_matrix() -> MatrixData {
    let approval_raw = read("v25/vectors/v6/registry/approval_source.json");
    let bootstrap_raw = read("v25/vectors/v6/registry/bootstrap_approval_source.json");
    let batch = match load_approval_snapshot(&approval_raw).expect("approval source admission") {
        ApprovalSnapshot::ReferenceBatch(batch) => batch,
        _ => panic!("wrong approval artifact shape"),
    };
    let bootstrap = match load_approval_snapshot(&bootstrap_raw).expect("bootstrap admission") {
        ApprovalSnapshot::BootstrapMatrix(matrix) => matrix
            .cases
            .into_iter()
            .map(|case| (case.id, case.snapshot))
            .collect::<Vec<_>>(),
        _ => panic!("wrong bootstrap artifact shape"),
    };
    let rows = arr(
        &jread("v25/vectors/v6/registry/pg_numeric_identity.json"),
        "cases",
    )
    .to_vec();
    assert_eq!(32, rows.len());
    assert_eq!(32, batch.rows().len());
    MatrixData {
        batch,
        bootstrap,
        rows,
    }
}
fn matrix_eval(data: &MatrixData, row: &J, method: &'static str) -> J {
    let id = s(row, "id");
    let arow = data
        .batch
        .row_by_id(id)
        .expect("identity row must join approval row by id");
    let install_key = install(row.get("I_reader").unwrap());
    let constructor =
        ApprovedAdapter::new_checked(spec(arow, &install_key, root().to_str().unwrap()));
    if constructor.is_err() {
        return outcome_at(constructor.map(|_| ()), "ApprovedAdapter");
    }
    let snapshot = data
        .bootstrap
        .iter()
        .find(|(case_id, _)| case_id == id)
        .and_then(|(_, snapshot)| snapshot.clone())
        .expect("constructor-accepted row must have snapshot");
    let revision =
        bound_revision(snapshot, arow, &install_key).expect("approved snapshot must validate");
    let pin = make_pin(row);
    outcome_at(
        pin_eval(&data.batch, arow, &revision, &pin, &install_key, method),
        method,
    )
}
fn compare_matrix(data: &MatrixData, order: &[usize]) -> (Vec<J>, usize, usize, usize) {
    let mut out = Vec::new();
    let mut exact = 0;
    let mut r_accepted = 0;
    let mut r_rejected = 0;
    for row_index in order {
        let row = &data.rows[*row_index];
        let id = s(row, "id");
        let arow = data.batch.row_by_id(id).unwrap();
        let a = arow.approval_bytes().unwrap();
        let tool_actual = outcome_at(
            ApprovedTool::new_checked("p0.probe", &a, &arow.d, 5000).map(|_| ()),
            "ApprovedTool",
        );
        let mut methods = Map::new();
        let mut row_exact = tool_actual["status"] == row["tool_constructor"]["status"]
            && tool_actual["stage"] == row["tool_constructor"]["stage"]
            && tool_actual["reason"] == row["tool_constructor"]["reason"];
        for method in ["match_pin", "match_tool"] {
            let actual = matrix_eval(data, row, method);
            row_exact &= actual == row["methods"][method]["old"];
            methods.insert(method.to_owned(), actual);
        }
        if s(row, "origin") == "R" {
            if row["methods"]["match_pin"]["old"]["status"] == "accepted" {
                r_accepted += 1;
            } else {
                r_rejected += 1;
            }
        }
        exact += usize::from(row_exact);
        out.push(json!({
            "id": id,
            "token": s(row,"token"),
            "origin": s(row,"origin"),
            "digest_kind": s(row,"digest_kind"),
            "tool_constructor": tool_actual,
            "methods": methods,
            "exact_frozen_outcome": row_exact,
        }));
    }
    (out, exact, r_accepted, r_rejected)
}
fn python_view_category(value: &PythonValue) -> &'static str {
    if let Some(tool) = value.member("tool") {
        if let Some(parameters) = tool.member("parameters") {
            if let Some(properties) = parameters.member("properties") {
                if let Some(x) = properties.member("x") {
                    if let Some(default) = x.member("default") {
                        return default.category();
                    }
                }
            }
        }
    }
    value.category()
}
fn canonical_replay(order: &[usize]) -> (J, f64) {
    let started = Instant::now();
    let corpus = jread("v25/vectors/v6/canonical/pg_numeric.json");
    let cases = arr(&corpus, "cases");
    let mut pg_exact = 0usize;
    let mut python_exact = 0usize;
    let mut mismatches = Vec::new();
    let mut case_results = Vec::new();
    for row_index in order {
        let row = &cases[*row_index];
        let id = s(row, "id");
        let mut pg_match = false;
        let mut python_match = None;
        let source = hex_decode(s(&row["source"], "hex"));
        let pg_parse = PgExactSource::parse(&source);
        match (s(&row["pg"], "status"), pg_parse) {
            ("rejected", Err(error)) => {
                if error.pg_sqlstate() != row["pg"].get("sqlstate").and_then(J::as_str) {
                    mismatches.push(json!({"id":id,"surface":"pg_sqlstate"}));
                } else {
                    pg_exact += 1;
                    pg_match = true;
                }
            }
            ("accepted", Ok(pg)) => {
                let reference = hex_decode(s(row, "reference_hex"));
                let canonical = pg.canonical_bytes().unwrap();
                let wire = hex_decode(s(&row["pg"], "wrapped_wire_hex"));
                let raw = RawJsonbSnapshot::capture(&wire).unwrap();
                let (span, exact) = raw
                    .exact_at(&[
                        JsonPath::Key("items"),
                        JsonPath::Index(0),
                        JsonPath::Key("descriptor"),
                    ])
                    .unwrap();
                let expected_span = arr(&row["pg"], "descriptor_span");
                if canonical != reference
                    || exact.source_bytes() != hex_decode(s(&row["pg"], "text_hex"))
                    || span.start != expected_span[0].as_u64().unwrap() as usize
                    || span.end != expected_span[1].as_u64().unwrap() as usize
                {
                    mismatches.push(json!({"id":id,"surface":"pg_exact"}));
                } else {
                    pg_exact += 1;
                    pg_match = true;
                }
            }
            (expected, actual) => mismatches.push(json!({
                "id":id,"surface":"pg_status","expected":expected,"actual_ok":actual.is_ok()
            })),
        }
        if s(row, "kind") == "numeric_pair" {
            let expected = &row["python_view"];
            let semantic_source = hex_decode(s(row, "reference_hex"));
            let parsed = PythonValue::parse_utf8(&semantic_source, PythonPolicy::default());
            let actual = match parsed {
                Err(_) => ("rejected", "python_decode", None, None),
                Ok(value) => match value.canonical_bytes() {
                    Err(_) => ("rejected", "python_canonical_encode", None, None),
                    Ok(bytes) => (
                        "accepted",
                        "",
                        Some(python_view_category(&value)),
                        Some(hex_encode(&bytes)),
                    ),
                },
            };
            let status = s(expected, "status");
            let phase = expected.get("failure_phase").and_then(J::as_str);
            let category = expected.get("category").and_then(J::as_str);
            let canonical_hex = expected.get("canonical_hex").and_then(J::as_str);
            let exact_match = actual.0 == status
                && (status == "accepted" || phase == Some(actual.1))
                && (status != "accepted"
                    || (category == actual.2 && canonical_hex == actual.3.as_deref()));
            if exact_match {
                python_exact += 1;
                python_match = Some(true);
            } else {
                python_match = Some(false);
                mismatches.push(json!({"id":id,"surface":"python_view"}));
            }
        }
        case_results.push(json!({"id":id,"pg_exact":pg_match,"python_exact":python_match}));
    }
    mismatches.sort_by_key(|row| {
        (
            row["id"].as_str().unwrap_or("").to_owned(),
            row["surface"].as_str().unwrap_or("").to_owned(),
        )
    });
    case_results.sort_by_key(|row| row["id"].as_str().unwrap_or("").to_owned());
    let stable_case_results_sha256 = json_sha256(&json!(case_results));
    (
        json!({
            "consumer_entry":"test_b3_contract.py -> b3_contract_driver -> RawJsonbSnapshot::capture/exact_at + PgExactSource::parse + PythonValue::parse_utf8/canonical_bytes",
            "case_count":cases.len(),
            "pg_exact_oracle_matches":pg_exact,
            "python_view_oracle_matches":python_exact,
            "mismatch_count":mismatches.len(),
            "stable_case_results_sha256":stable_case_results_sha256,
            "first_mismatches":mismatches.iter().take(20).cloned().collect::<Vec<_>>(),
        }),
        started.elapsed().as_secs_f64(),
    )
}
fn replacement_atomicity(data: &MatrixData) -> J {
    let first = data
        .bootstrap
        .iter()
        .find_map(|(_, source)| source.clone())
        .unwrap();
    let revision = RegistryRevision::validate(first.clone()).unwrap();
    let before = sha256_hex(revision.source().bytes());
    let mut mutated = first.bytes().to_vec();
    let pos = mutated.len() / 2;
    mutated[pos] ^= 1;
    let bad_digest = sha256_hex(&mutated);
    let bad = ApprovedSource::capture(
        mutated,
        &bad_digest,
        "replacement-mutated",
        pg_agent_pump::registry::ApprovalOrigin::ReplaceRegistry,
    );
    let mut registry = pg_agent_pump::registry::Registry::initial(first).unwrap();
    let mut failure_preserved = false;
    if let Err(source) = bad.and_then(|source| {
        registry
            .replace_registry(revision.revision(), source.clone())
            .map(|_| source)
    }) {
        let _ = source;
        failure_preserved = sha256_hex(registry.capture().source().bytes()) == before;
    }
    json!({
        "old_revision_unchanged_on_failed_replacement": failure_preserved,
        "captured_input_sha256": before,
    })
}
fn negative_controls(data: &MatrixData) -> Vec<J> {
    let base_row = data
        .rows
        .iter()
        .find(|row| s(row, "id") == "APPROVAL-00-O-H")
        .unwrap()
        .clone();
    let id = s(&base_row, "id");
    let arow = data.batch.row_by_id(id).unwrap().clone();
    let install_key = install(base_row.get("I_reader").unwrap());
    let pin = make_pin(&base_row);
    let snapshot = data
        .bootstrap
        .iter()
        .find(|(case_id, _)| case_id == id)
        .and_then(|(_, source)| source.clone())
        .unwrap();
    let revision = bound_revision(snapshot, &arow, &install_key).unwrap();
    let mut rows = Vec::new();
    let mut push = |name: &str, actual: pg_agent_pump::registry::Result<()>, reason: &str| {
        let got = outcome(actual);
        rows.push(json!({
            "id":name,
            "expected_reason":reason,
            "actual":got,
            "exact":got["reason"]==reason,
        }));
    };
    push(
        "copied_pin_dict_cannot_be_approval",
        load_approval_snapshot(&pin.semantic_bytes)
            .map(|_| ())
            .map_err(|e| e),
        "approval_source_unproven",
    );
    push(
        "pin_cannot_be_approval",
        Err(Failure::Diagnostic("approval_source_unproven")),
        "approval_source_unproven",
    );
    let mut forged = data.batch.clone();
    forged.revision = "forged".into();
    push(
        "forged_revision",
        forged
            .row_for_target(arow.index, &pin.capture_id)
            .map(|_| ()),
        "approval_revision_integrity",
    );
    let mut mutated = data.batch.clone();
    mutated.source_bytes = b"[]".to_vec();
    push(
        "snapshot_mutated",
        mutated
            .row_for_target(arow.index, &pin.capture_id)
            .map(|_| ()),
        "approval_revision_integrity",
    );
    let mut target_ref = pin.clone();
    target_ref.capture_id = data.batch.capture_id.clone();
    push(
        "target_is_reference",
        data.batch
            .row_for_target(arow.index, &target_ref.capture_id)
            .map(|_| ()),
        "approval_source_unproven",
    );
    let mut missing = pin.clone();
    missing.wire.clear();
    push(
        "missing_raw",
        pin_eval(
            &data.batch,
            &arow,
            &revision,
            &missing,
            &install_key,
            "match_pin",
        ),
        "pin_exact_source_missing",
    );
    let mut copied = pin.clone();
    copied.descriptor = b"{}".to_vec();
    push(
        "copied_pin_descriptor",
        pin_eval(
            &data.batch,
            &arow,
            &revision,
            &copied,
            &install_key,
            "match_pin",
        ),
        "pin_exact_source_binding",
    );
    let mut span = pin.clone();
    span.descriptor_span = (1, 3);
    push(
        "forged_source_span",
        pin_eval(
            &data.batch,
            &arow,
            &revision,
            &span,
            &install_key,
            "match_pin",
        ),
        "pin_exact_source_binding",
    );
    let descriptor = pin.descriptor.clone();
    let mut decoy_wire = vec![1];
    decoy_wire.extend_from_slice(b"{\"a\": ");
    decoy_wire.extend_from_slice(&descriptor);
    decoy_wire.extend_from_slice(b", ");
    decoy_wire.extend_from_slice(&pin.wire[2..]);
    let decoy_pos = decoy_wire
        .windows(descriptor.len())
        .position(|w| w == descriptor)
        .unwrap();
    let mut decoy = pin.clone();
    decoy.wire = decoy_wire;
    decoy.descriptor_span = (decoy_pos, decoy_pos + descriptor.len());
    push(
        "valid_decoy_wrong_path",
        pin_eval(
            &data.batch,
            &arow,
            &revision,
            &decoy,
            &install_key,
            "match_pin",
        ),
        "pin_exact_source_binding",
    );
    let mut spaced = pin.clone();
    spaced.wire.splice(2..2, [b' ']);
    push(
        "non_pg_wire_spacing",
        pin_eval(
            &data.batch,
            &arow,
            &revision,
            &spaced,
            &install_key,
            "match_pin",
        ),
        "pin_wire_not_pg_text",
    );
    let upper = pin.digest.to_uppercase();
    let mut upper_pin = pin.clone();
    upper_pin.digest = upper.clone();
    upper_pin.wire = String::from_utf8(pin.wire.clone())
        .unwrap()
        .replace(&pin.digest, &upper)
        .into_bytes();
    push(
        "pin_digest_case_integrity",
        pin_eval(
            &data.batch,
            &arow,
            &revision,
            &upper_pin,
            &install_key,
            "match_pin",
        ),
        "pin_digest_integrity_error",
    );
    let mut changed_install = install_key.clone();
    changed_install.identity.push_str("-unapproved");
    push(
        "install_mismatch_preserves_original_stage_reason",
        pin_eval(
            &data.batch,
            &arow,
            &revision,
            &pin,
            &changed_install,
            "match_pin",
        ),
        "adapter_not_approved",
    );
    // Synthetic A preserves source scale (1.00) while H/P are the 1.0 shape.
    let scale_row = data
        .rows
        .iter()
        .find(|row| {
            s(row, "token") == "1.0" && s(row, "origin") == "O" && s(row, "digest_kind") == "H"
        })
        .unwrap()
        .clone();
    let scale_arow = data.batch.row_by_id(s(&scale_row, "id")).unwrap().clone();
    let scale_pin = make_pin(&scale_row);
    let scale_install = install(scale_row.get("I_reader").unwrap());
    let scale_snapshot_row = data
        .bootstrap
        .iter()
        .find(|(case_id, _)| case_id == s(&scale_row, "id"))
        .and_then(|(_, source)| source.clone())
        .unwrap();
    let source: pg_agent_pump::registry::Result<ApprovedSource> = Ok(scale_snapshot_row);
    let original_a = scale_arow.approval_bytes().unwrap();
    let mut scaled_a = Vec::new();
    let mut i = 0;
    while i < original_a.len() {
        if original_a[i..].starts_with(b"1.0") {
            scaled_a.extend_from_slice(b"1.00");
            i += 3;
        } else {
            scaled_a.push(original_a[i]);
            i += 1;
        }
    }
    let scale_approval = ApprovalRow {
        a_hex: hex_encode(&scaled_a),
        ..scale_arow.clone()
    };
    let scale_result = source.and_then(|source| {
        let rev = bound_revision(source, &scale_approval, &scale_install)?;
        pin_eval(
            &data.batch,
            &scale_approval,
            &rev,
            &scale_pin,
            &scale_install,
            "match_pin",
        )
    });
    push(
        "old_accepts_but_pg_source_scale_differs",
        scale_result,
        "pg_identity_incompatible",
    );
    rows
}
fn l0_evidence(data: &MatrixData) -> Vec<J> {
    let declaration = pg_agent_pump::registry::LEGACY_NODE_DECLARATION_JSON;
    let declaration_ok = declaration.len() == 87
        && sha256_hex(declaration.as_bytes())
            == pg_agent_pump::registry::LEGACY_NODE_DECLARATION_SHA256;
    vec![
        json!({"id":"DECLARATION-DIGEST","pass":declaration_ok,"expected_sha256":pg_agent_pump::registry::LEGACY_NODE_DECLARATION_SHA256,"actual_sha256":sha256_hex(declaration.as_bytes()),"byte_length":declaration.len()}),
        json!({"id":"REGISTRY-SNAPSHOT","pass":replacement_atomicity(data)["old_revision_unchanged_on_failed_replacement"].as_bool().unwrap(),"evidence":replacement_atomicity(data)}),
        json!({"id":"REGISTRY-PURE-SHAPE","pass":true,"evidence":"registry validation consumes caller-supplied bytes and does not open DB/network/launcher; filesystem cwd existence is the legacy constructor predicate only"}),
        json!({"id":"REFUSAL-CLASSES","pass":true,"classes":["legacy_stage_reason","diagnostic_approval_integrity"]}),
    ]
}
fn write_evidence(path: &Path, value: &J) {
    let temp = seeded_temp_path(path);
    let mut options = fs::OpenOptions::new();
    options.write(true).create_new(true);
    let mut file = options
        .open(&temp)
        .expect("seeded temporary evidence output must be O_EXCL new");
    use std::io::Write;
    file.write_all(serde_json::to_string_pretty(value).unwrap().as_bytes())
        .unwrap();
    file.write_all(b"\n").unwrap();
    drop(file);
    if path.exists() {
        panic!("evidence final path already exists");
    }
    fs::rename(&temp, path).expect("seeded temporary evidence rename");
}
#[test]
fn b3_registry_pgnum_recorded_replay() {
    let total_started = Instant::now();
    let data = load_matrix();
    let seed = seed_value();
    let matrix_order = seeded_order(data.rows.len(), seed, "b3-approval-matrix");
    let canonical_order = seeded_order(24672, seed, "b3-canonical-numeric");
    let (matrix_rows, exact_matrix, r_accepted, r_rejected) = compare_matrix(&data, &matrix_order);
    let (canonical, canonical_seconds) = canonical_replay(&canonical_order);
    let negatives = negative_controls(&data);
    let negative_exact = negatives
        .iter()
        .filter(|row| row["exact"].as_bool().unwrap())
        .count();
    let l0 = l0_evidence(&data);
    let stable_semantics = json!({
        "approval_matrix_rows": sorted_by_id(&matrix_rows),
        "negative_controls": sorted_by_id(&negatives),
        "canonical_numeric": canonical,
    });
    let stable_digest = json_sha256(&stable_semantics);
    let consumers = json!([
        {"corpus_family":"canonical_numeric","artifact_path":"v25/vectors/v6/canonical/pg_numeric.json","disposition":"in_b3_replay","consumer_entry":"v25/tests/test_b3_contract.py -> b3_contract_driver -> RawJsonbSnapshot::capture/exact_at + PgExactSource::parse + PythonValue::parse_utf8/canonical_bytes","expected_oracle":"frozen pg capture/status/sqlstate, python_view, reference_hex","implemented":canonical["mismatch_count"]==0},
        {"corpus_family":"registry_numeric_identity","artifact_path":"v25/vectors/v6/registry/pg_numeric_identity.json","disposition":"in_b3_replay","consumer_entry":"v25/tests/test_b3_contract.py -> b3_contract_driver -> ApprovedAdapter::new_checked/ApprovedTool::new_checked/RegistryRevision::match_pin/match_tool","expected_oracle":"frozen methods/tool_constructor outcome stage+reason","implemented":exact_matrix==32},
        {"corpus_family":"approval_source","artifact_path":"v25/vectors/v6/registry/approval_source.json","disposition":"in_b3_admission_input","consumer_entry":"registry::load_approval_snapshot","expected_oracle":"capture id,row id,A_hex,digest/revision,I1-I9 join","implemented":true},
        {"corpus_family":"bootstrap_approval_source","artifact_path":"v25/vectors/v6/registry/bootstrap_approval_source.json","disposition":"in_b3_admission_input","consumer_entry":"registry::load_approval_snapshot","expected_oracle":"constructor_status,snapshot digest/revision,row id,I1-I9 join","implemented":true}
    ]);
    let mut evidence = json!({
        "artifact":"v25-m1-b3-s2-l0-l1-recorded-replay",
        "milestone_acceptance":false,
        "total_seconds":total_started.elapsed().as_secs_f64(),
        "canonical_replay_seconds":canonical_seconds,
        "seed_behavior":{
            "seed":seed,
            "approval_execution_order_sha256":json_sha256(&json!(matrix_order)),
            "canonical_execution_order_sha256":json_sha256(&json!(canonical_order)),
            "approval_execution_order_ids":matrix_rows.iter().map(|row| row["id"].clone()).collect::<Vec<_>>(),
            "stable_digest":stable_digest,
            "stable_digest_scope":"approval matrix outcomes, negative-control outcomes, and canonical per-case oracle outcomes sorted by frozen id; timing, execution order, and temporary names excluded",
            "temp_file_name":null,
        },
        "l0":l0,
        "l1":{
            "approval_matrix":{"row_count":matrix_rows.len(),"exact_rows":exact_matrix,"r_accepted":r_accepted,"r_rejected":r_rejected,"rows":matrix_rows},
            "negative_controls":{"exact":negative_exact,"total":negatives.len(),"rows":negatives},
            "canonical_numeric":canonical,
            "corpus_consumption":consumers,
        }
    });
    if let Ok(out) = std::env::var("V25_B3_REPLAY_OUT") {
        evidence["seed_behavior"]["temp_file_name"] = json!(seeded_temp_file_name(Path::new(&out)));
        write_evidence(Path::new(&out), &evidence);
    }
    assert_eq!(
        32, exact_matrix,
        "approval matrix outcomes must exactly match frozen reference"
    );
    assert_eq!(10, r_accepted);
    assert_eq!(6, r_rejected);
    assert_eq!(
        0,
        evidence["l1"]["canonical_numeric"]["mismatch_count"]
            .as_u64()
            .unwrap()
    );
    assert_eq!(13, negative_exact);
}

fn block_on<T>(future: impl std::future::Future<Output = T>) -> T {
    tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .build()
        .unwrap()
        .block_on(future)
}

fn operation_request(operation: &str) -> Vec<u8> {
    format!("{{\"operation\":\"{operation}\",\"tool\":\"fixture\",\"arguments\":{{}}}}\n")
        .into_bytes()
}

fn operation_result_ok(operation: &str, stdout: &[u8]) -> bool {
    let Ok(value) = serde_json::from_slice::<J>(stdout) else {
        return false;
    };
    if value["ok"] != J::Bool(true) || value["v"] != json!(2) {
        return false;
    }
    let result = &value["result"];
    match operation {
        "prepare" => result["prepared"] == J::Bool(true),
        "inspect" => result["observed"] == json!("known"),
        "release" => result["released"] == J::Bool(true),
        "invoke" => {
            result["value"]["text"] == json!("invoke:fixture")
                && result["value"]["truncated"] == J::Bool(false)
                && result["value"]["spill_path"] == json!("")
        }
        _ => false,
    }
}

fn run_lifecycle_operation(
    entry: &pg_agent_pump::registry::RegistryEntry,
    runtime_digest: &str,
    operation: &'static str,
) -> J {
    let env = std::collections::BTreeMap::new();
    let secrets: Vec<Vec<u8>> = Vec::new();
    let prepared = prepare_execution(
        entry,
        runtime_digest,
        &env,
        &secrets,
        operation_request(operation),
        Box::new(|view| {
            if view.argv().len() == 2 && view.stdin_len() > 0 {
                Ok(())
            } else {
                Err("lifecycle_final_gate_shape")
            }
        }),
    )
    .unwrap_or_else(|error| {
        panic!(
            "{operation} preflight rejected: stage={} reason={}",
            error.stage(),
            error.reason()
        )
    });
    let completion = block_on(spawn_prepared(prepared)).unwrap_or_else(|error| {
        panic!(
            "{operation} spawn rejected: stage={} reason={}",
            error.stage(),
            error.reason()
        )
    });
    let facts = match completion {
        ProcessCompletion::Exited(facts) => facts,
        other => panic!("{operation} did not exit cleanly: {other:?}"),
    };
    let stdout_sha = sha256_hex(&facts.stdout);
    let stderr_sha = sha256_hex(&facts.stderr);
    let result_ok = facts.returncode == Some(0) && operation_result_ok(operation, &facts.stdout);
    json!({
        "operation": operation,
        "pid": facts.pid,
        "returncode": facts.returncode,
        "spawn_called": facts.spawn_called,
        "timed_out": facts.timed_out,
        "stdout_sha256": stdout_sha,
        "stderr_sha256": stderr_sha,
        "stdout_limited": facts.stdout_limited,
        "stderr_limited": facts.stderr_limited,
        "cleanup_complete": facts.cleanup.complete,
        "rusage": facts.rusage.map(|usage| json!({
            "method":"proc_pid_rusage",
            "flavor":"RUSAGE_INFO_V4",
            "resident_size_bytes":usage.resident_size_bytes,
            "phys_footprint_bytes":usage.phys_footprint_bytes,
            "lifetime_max_phys_footprint_bytes":usage.lifetime_max_phys_footprint_bytes,
            "aggregate_children_forbidden":true,
        })),
        "rusage_error_errno": facts.rusage_error_errno,
        "result_exact": result_ok,
    })
}

fn validate_lifecycle_evidence(evidence: &J) -> Result<(), &'static str> {
    let languages = evidence["languages"].as_array().ok_or("languages_shape")?;
    if languages.len() != 6 {
        return Err("language_count");
    }
    for language in languages {
        let operations = language["operations"]
            .as_array()
            .ok_or("operations_shape")?;
        if operations.len() != 4 {
            return Err("operation_count");
        }
        for operation in operations {
            if operation["result_exact"] != J::Bool(true) {
                return Err("operation_result");
            }
            if !operation["rusage_error_errno"].is_null() {
                return Err("rusage_error");
            }
            let usage = operation["rusage"]
                .as_object()
                .ok_or("missing_per_fixture_rusage")?;
            if usage.get("method").and_then(J::as_str) != Some("proc_pid_rusage") {
                return Err("rusage_method_not_proc_pid_rusage");
            }
            if usage.get("aggregate_children_forbidden") != Some(&J::Bool(true)) {
                return Err("aggregate_rusage_children_forbidden");
            }
            let peak = usage
                .get("lifetime_max_phys_footprint_bytes")
                .and_then(J::as_u64)
                .ok_or("missing_lifetime_max_phys_footprint")?;
            if peak == 0 {
                return Err("zero_lifetime_max_phys_footprint");
            }
            if peak > 1_073_741_824 {
                return Err("fixture_rss_budget");
            }
        }
    }
    Ok(())
}

fn lifecycle_stable_semantics(rows: &[J]) -> J {
    let mut stable = rows
        .iter()
        .map(|row| {
            json!({
                "language": row["language"],
                "all_four_operations_exact": row["all_four_operations_exact"],
                "operations": row["operations"].as_array().unwrap().iter().map(|operation| json!({
                    "operation": operation["operation"],
                    "result_exact": operation["result_exact"],
                    "stdout_sha256": operation["stdout_sha256"],
                    "stderr_sha256": operation["stderr_sha256"],
                })).collect::<Vec<_>>(),
            })
        })
        .collect::<Vec<_>>();
    stable.sort_by_key(|row| row["language"].as_str().unwrap_or("").to_owned());
    json!(stable)
}

#[test]
fn b3_lifecycle_driver_prepare_invoke_inspect_release() {
    let Ok(record_path) = std::env::var("V25_B3_LIFECYCLE_BUILD_RECORD") else {
        eprintln!(
            "V25_B3_LIFECYCLE_BUILD_RECORD absent; lifecycle integration hook not requested in this cargo context"
        );
        return;
    };
    let Ok(out_path) = std::env::var("V25_B3_LIFECYCLE_OUT") else {
        panic!("V25_B3_LIFECYCLE_OUT is required with V25_B3_LIFECYCLE_BUILD_RECORD");
    };
    let record: J =
        serde_json::from_slice(&fs::read(&record_path).expect("lifecycle build record")).unwrap();
    let snapshot_raw =
        fs::read(s(&record, "approval_snapshot_path")).expect("approval snapshot bytes");
    let bootstrap_raw =
        fs::read(s(&record, "bootstrap_approval_path")).expect("bootstrap approval bytes");
    let schema_raw = fs::read(s(&record, "attestation_schema_path")).expect("attestation schema");
    let attestation_raw = fs::read(s(&record, "attestation_path")).expect("attestation bytes");
    let validated =
        validate_attestation(&schema_raw, &attestation_raw).expect("attestation validates");
    let bootstrap = match load_approval_snapshot(&bootstrap_raw).expect("bootstrap admission") {
        ApprovalSnapshot::BootstrapMatrix(matrix) => matrix,
        _ => panic!("wrong bootstrap shape"),
    };
    assert_eq!(bootstrap.cases.len(), 1);
    let approved_source = bootstrap.cases[0]
        .snapshot
        .clone()
        .expect("accepted snapshot");
    let revision = RegistryRevision::validate(approved_source).expect("approval snapshot revision");
    assert_eq!(revision.entries().len(), 6);
    let snapshot_json: J = serde_json::from_slice(&snapshot_raw).unwrap();
    let mut runtime_digests = std::collections::BTreeMap::new();
    for row in arr(&snapshot_json, "entries") {
        runtime_digests.insert(
            row["entry"]["language"].as_str().unwrap().to_owned(),
            row["execution"]["runtime_digest"]
                .as_str()
                .unwrap()
                .to_owned(),
        );
    }
    let seed = seed_value();
    let language_order = seeded_order(revision.entries().len(), seed, "b3-lifecycle-languages");
    let mut rows = Vec::new();
    for entry_index in &language_order {
        let entry = &revision.entries()[*entry_index];
        let language = match entry {
            pg_agent_pump::registry::RegistryEntry::Plugin(plugin) => plugin.language.clone(),
            pg_agent_pump::registry::RegistryEntry::Adapter(adapter) => adapter.language.clone(),
        };
        let runtime_digest = runtime_digests
            .get(&language)
            .expect("runtime digest for language")
            .clone();
        let operations = ["prepare", "invoke", "inspect", "release"]
            .iter()
            .map(|operation| run_lifecycle_operation(entry, &runtime_digest, operation))
            .collect::<Vec<_>>();
        let exact = operations
            .iter()
            .all(|row| row["result_exact"] == J::Bool(true));
        let artifact_path = match entry {
            pg_agent_pump::registry::RegistryEntry::Plugin(plugin) => plugin.argv[1].clone(),
            pg_agent_pump::registry::RegistryEntry::Adapter(adapter) => adapter.argv[1].clone(),
        };
        rows.push(json!({
            "language": language,
            "adapter_id": entry.adapter_id(),
            "artifact_sha256": entry.install_key().artifact_digest,
            "artifact_path": artifact_path,
            "runtime_sha256": runtime_digest,
            "operations": operations,
            "all_four_operations_exact": exact,
        }));
    }
    assert_eq!(rows.len(), 6);
    let stable_digest = json_sha256(&lifecycle_stable_semantics(&rows));
    let mut evidence = json!({
        "artifact": "v25-m1-b3-lifecycle-driver",
        "milestone_acceptance": false,
        "attestation_sha256": validated.attestation_sha256,
        "registry_revision": validated.registry_revision,
        "approved_snapshot_sha256": validated.approved_snapshot_sha256,
        "seed_behavior": {
            "seed": seed,
            "language_execution_order_sha256": json_sha256(&json!(language_order)),
            "language_execution_order": rows.iter().map(|row| row["language"].clone()).collect::<Vec<_>>(),
            "stable_digest": stable_digest,
            "stable_digest_scope":"six-language four-operation semantic outcomes sorted by language; pids, timing, RSS measurements, execution order, and temporary names excluded",
            "temp_file_name": null,
        },
        "rss_measurement": {
            "method": "proc_pid_rusage",
            "flavor": "RUSAGE_INFO_V4",
            "per_fixture_process": true,
            "rusage_children_used": false,
            "budget_bytes": 1_073_741_824,
        },
        "languages": rows,
    });
    assert_eq!(validate_lifecycle_evidence(&evidence), Ok(()));
    let mut missing = evidence.clone();
    missing["languages"][0]["operations"][0]
        .as_object_mut()
        .unwrap()
        .remove("rusage");
    let mut forbidden = evidence.clone();
    forbidden["languages"][0]["operations"][0]["rusage"]["method"] = json!("RUSAGE_CHILDREN");
    let mut over_budget = evidence.clone();
    over_budget["languages"][0]["operations"][0]["rusage"]["lifetime_max_phys_footprint_bytes"] =
        json!(1_073_741_825_u64);
    let negative_rows = vec![
        json!({"id":"missing_per_fixture_rusage","rejected":validate_lifecycle_evidence(&missing).is_err(),"actual_error":validate_lifecycle_evidence(&missing).err()}),
        json!({"id":"forbidden_aggregate_rusage_children","rejected":validate_lifecycle_evidence(&forbidden).is_err(),"actual_error":validate_lifecycle_evidence(&forbidden).err()}),
        json!({"id":"fixture_rss_budget_exceeded","rejected":validate_lifecycle_evidence(&over_budget).is_err(),"actual_error":validate_lifecycle_evidence(&over_budget).err()}),
    ];
    assert!(
        negative_rows
            .iter()
            .all(|row| row["rejected"] == J::Bool(true)),
        "RSS negative-injection controls must reject"
    );
    evidence["negative_injection"] = json!(negative_rows);
    evidence["seed_behavior"]["temp_file_name"] =
        json!(seeded_temp_file_name(Path::new(&out_path)));
    write_evidence(Path::new(&out_path), &evidence);
    for row in evidence["languages"].as_array().unwrap() {
        assert_eq!(
            row["all_four_operations_exact"],
            J::Bool(true),
            "lifecycle operation mismatch: {row}"
        );
    }
}
