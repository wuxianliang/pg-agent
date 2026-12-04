//! Gate-only file replay. Not linked into the product binary or host IPC.
#![cfg(feature = "gate-fake")]
use pg_agent_pump::canonical::{
    CompactValue, JsonPath, PgExactSource, PythonPolicy, PythonValue, RawJsonbSnapshot,
    python_float_repr,
};
use pg_agent_pump::types::{ClaimToken, RoundStats};
use serde_json::{Value, json};
use std::fs::OpenOptions;
use std::io::{BufRead, BufReader, BufWriter, Write};
use std::os::unix::fs::OpenOptionsExt;

fn decode(text: &str) -> Vec<u8> {
    assert!(text.len().is_multiple_of(2));
    (0..text.len())
        .step_by(2)
        .map(|i| u8::from_str_radix(&text[i..i + 2], 16).unwrap())
        .collect()
}
fn hex(raw: &[u8]) -> String {
    raw.iter().map(|b| format!("{b:02x}")).collect()
}
fn field(request: &PythonValue, key: &str) -> PythonValue {
    request.member(key).expect("gate field")
}
fn text(request: &PythonValue, key: &str) -> String {
    field(request, key).text().expect("gate string")
}
fn failure(error: pg_agent_pump::canonical::CodecError) -> Value {
    let mut output = json!({"reason": error.reason, "sqlstate": error.pg_sqlstate(), "class": error.error_class(), "offset": error.offset});
    if let Some(failure) = error.python_failure {
        output["failure_phase"] = json!(failure.phase);
        output["error"] = json!(failure.error);
    }
    output
}
fn call(request: &PythonValue) -> Value {
    let codec = text(request, "codec");
    if codec == "policy" {
        let policy = PythonPolicy::default();
        return json!({"int_limit":policy.int_max_str_digits(),"depth_limit":policy.max_container_depth()});
    }
    if codec == "float" {
        let bits = u64::from_str_radix(&text(request, "bits"), 16).unwrap();
        return json!({"hex":hex(python_float_repr(f64::from_bits(bits)).as_bytes())});
    }
    if codec == "stats" {
        let load = |key| {
            PythonValue::parse_utf8(
                &decode(&text(request, key)),
                PythonPolicy::checked(0, None).unwrap(),
            )
            .map_err(|_| "stats_input")
        };
        return match (
            load("left_hex").and_then(|v| RoundStats::from_python(&v)),
            load("right_hex").and_then(|v| RoundStats::from_python(&v)),
        ) {
            (Ok(mut left), Ok(right)) => {
                left.merge(&right);
                let merged = left.value().unwrap().canonical_bytes().unwrap();
                let mut raw = b"{\"merged\":".to_vec();
                raw.extend_from_slice(&merged);
                raw.extend_from_slice(b",\"progress\":");
                raw.extend_from_slice(&serde_json::to_vec(&left.progress().decimal()).unwrap());
                raw.push(b'}');
                json!({"hex":hex(&raw)})
            }
            (Err(reason), _) | (_, Err(reason)) => json!({"reason":reason,"class":"data"}),
        };
    }
    if codec == "token" {
        return match ClaimToken::from_python(&field(request, "left")) {
            Ok(left) => {
                json!({"equal":ClaimToken::from_python(&field(request,"right")).is_ok_and(|v|left==v),"token":left.value()})
            }
            Err(reason) => json!({"reason":reason,"class":"data"}),
        };
    }
    let int_limit = match request.member("int_limit") {
        None => 4300,
        Some(value) => match value.number().and_then(|n| n.parse::<usize>().ok()) {
            Some(n) => n,
            None => return json!({"reason":"invalid_python_integer_policy","class":"data"}),
        },
    };
    let policy = PythonPolicy::checked(int_limit, PythonPolicy::default().max_container_depth());
    if codec == "policy-check" {
        return match policy {
            Ok(_) => json!({"hex":""}),
            Err(error) => failure(error),
        };
    }
    let raw = decode(&text(request, "hex"));
    let output = match codec.as_str() {
        "py" => policy
            .and_then(|policy| PythonValue::parse(&raw, policy))
            .and_then(|v| v.canonical_bytes()),
        "py-utf8" => policy
            .and_then(|policy| PythonValue::parse_utf8(&raw, policy))
            .and_then(|v| v.canonical_bytes()),
        "helper" => policy
            .and_then(|policy| PythonValue::parse(&raw, policy))
            .and_then(|v| v.legacy_pg_bytes()),
        "j" => CompactValue::parse(&raw).and_then(|v| v.canonical_bytes()),
        "pg" => PgExactSource::parse(&raw).and_then(|v| v.canonical_bytes()),
        "strict-py" => CompactValue::parse(&raw)
            .and_then(|v| v.canonical_bytes())
            .and_then(|raw| PythonValue::parse_utf8(&raw, PythonPolicy::default()))
            .and_then(|v| v.canonical_bytes()),
        "strict-pg" => CompactValue::parse(&raw)
            .and_then(|v| v.canonical_bytes())
            .and_then(|raw| PgExactSource::parse(&raw))
            .and_then(|v| v.canonical_bytes()),
        "snapshot" => {
            return match RawJsonbSnapshot::capture(&raw).and_then(|snapshot| {
                let (span,exact) = snapshot.exact_at(&[JsonPath::Key("items"),JsonPath::Index(0),JsonPath::Key("descriptor")])?;
                let numbers: Vec<_> = exact.numeric_sources().iter().map(|number| {
                    let local = number.source_span();
                    json!({"token_hex":hex(number.source_token().as_bytes()),"local_span":[local.start,local.end],"wire_span":[span.start+local.start,span.start+local.end]})
                }).collect();
                Ok(json!({"hex":hex(&exact.canonical_bytes()?),"span":[span.start,span.end],"source_hex":hex(exact.source_bytes()),"wire_hex":hex(snapshot.wire_bytes()),"slice_hex":hex(&snapshot.wire_bytes()[span.clone()]),"numbers":numbers}))
            }) { Ok(value)=>value, Err(error)=>failure(error) };
        }
        "pg-python" => policy
            .and_then(|policy| PythonValue::parse(&raw, policy))
            .and_then(|v| v.pg_from_transmission())
            .and_then(|v| v.canonical_bytes()),
        "view" => policy
            .and_then(|policy| PgExactSource::parse(&raw)?.python_view(policy))
            .and_then(|v| v.canonical_bytes()),
        _ => panic!("unknown gate codec"),
    };
    match output {
        Ok(raw) => json!({"hex":hex(&raw)}),
        Err(error) => failure(error),
    }
}

#[test]
fn replay() {
    let input = std::env::var_os("V25_A2_REQUEST_FILE").expect("request file");
    let output = std::env::var_os("V25_A2_RESPONSE_FILE").expect("response file");
    let reader = BufReader::new(OpenOptions::new().read(true).open(input).unwrap());
    let mut writer = BufWriter::new(
        OpenOptions::new()
            .write(true)
            .create_new(true)
            .mode(0o600)
            .open(output)
            .unwrap(),
    );
    let mut count = 0;
    for line in reader.lines() {
        // Transport envelopes are arena parsed too. A hex-encoded stats input
        // is decoded separately under the actual Python policy, not a serde cap.
        let request = PythonValue::parse_utf8(
            line.unwrap().as_bytes(),
            PythonPolicy::checked(0, None).unwrap(),
        )
        .unwrap();
        let result = json!({"id":text(&request,"id"),"output":call(&request)});
        serde_json::to_writer(&mut writer, &result).unwrap();
        writer.write_all(b"\n").unwrap();
        count += 1;
    }
    assert!(count > 0, "empty A2 replay is not a business PASS");
    writer.flush().unwrap();
    writer.get_ref().sync_all().unwrap();
    println!("a2_replayed={count}");
}
