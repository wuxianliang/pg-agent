//! Minimal native point dispatch port. Its caller is the trusted, post-COMMIT host.
//! No database, scheduler, owner or effect-execution capability lives here.
use k04_host::{load, Outcome, Profile};
use k04_host::exports::pgagent::harness::policy::Fault;
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::fs::{self, File};
use std::io::{self, Read};
use std::path::Path;

fn hex(bytes: &[u8]) -> String {
    bytes.iter().map(|b| format!("{b:02x}")).collect::<String>()
}

fn bytes(s: &str, max: usize) -> Result<Vec<u8>, &'static str> {
    if s.len() % 2 != 0 || s.len() / 2 > max || !s.is_ascii() {
        return Err("INVALID_PACKET");
    }
    s.as_bytes().chunks_exact(2).map(|p| {
        let bit = |b| match b {
            b'0'..=b'9' => Ok(b-b'0'),
            b'a'..=b'f' => Ok(b-b'a'+10),
            _ => Err("INVALID_PACKET"),
        };
        Ok(bit(p[0])? * 16 + bit(p[1])?)
    }).collect()
}

fn read_pinned(path: &Path, maximum: usize, expected: &[u8; 32]) -> Result<Vec<u8>, &'static str> {
    if !path.is_absolute() || path.canonicalize().ok().as_deref() != Some(path) ||
        !fs::symlink_metadata(path).map_err(|_| "ARTIFACT_BLOCKED")?.file_type().is_file() {
        return Err("ARTIFACT_BLOCKED");
    }
    let mut raw = Vec::new();
    File::open(path).map_err(|_| "ARTIFACT_BLOCKED")?
        .take((maximum + 1) as u64).read_to_end(&mut raw).map_err(|_| "ARTIFACT_BLOCKED")?;
    if raw.len() > maximum || <[u8; 32]>::from(Sha256::digest(&raw)) != *expected {
        return Err("ARTIFACT_BLOCKED");
    }
    Ok(raw)
}

fn text<'a>(x: &'a Value, key: &str) -> Result<&'a str, &'static str> {
    x[key].as_str().ok_or("INVALID_PACKET")
}

fn digest(x: &Value, name: &str) -> Result<[u8; 32], &'static str> {
    bytes(text(x, name)?, 32)?.try_into().map_err(|_| "INVALID_PACKET")
}

fn frame_pins(frame: &[u8]) -> Option<([u8; 32], [u8; 32])> {
    fn argument(tail: &mut &[u8], major: u8) -> Option<u64> {
        let (head, rest) = tail.split_first()?;
        if head >> 5 != major { return None; }
        *tail = rest;
        let width = match head & 31 {
            small @ 0..=23 => return Some(u64::from(small)),
            24 => 1, 25 => 2, 26 => 4, 27 => 8,
            _ => return None,
        };
        let (arg, rest) = tail.split_at_checked(width)?;
        *tail = rest;
        Some(arg.iter().fold(0u64, |v, b| (v << 8) | u64::from(*b)))
    }
    let mut tail = frame.strip_prefix(&[0xb6])?;
    let mut graph = [0; 32];
    let mut input = [0; 32];
    for key in 0..=15 {
        tail = tail.strip_prefix(&[key])?;
        match key {
            0 | 6 | 7 => { argument(&mut tail, 0)?; }
            1..=5 => {
                let n = usize::try_from(argument(&mut tail, 3)?).ok()?;
                tail = tail.get(n..)?;
            }
            13 if tail.first() == Some(&0xf6) => tail = &tail[1..],
            _ => {
                // K0 Loaded::decide still checks the complete grammar and binding.
                tail = tail.strip_prefix(&[0x58, 0x20])?;
                let (hash, rest) = tail.split_at_checked(32)?;
                tail = rest;
                if key == 8 { graph.copy_from_slice(hash); }
                if key == 15 { input.copy_from_slice(hash); }
            }
        }
    }
    Some((graph,input))
}

fn run(v: &Value) -> Result<Value, &'static str> {
    if text(v, "delivery")? != "accepted" || v["committed"] != true || v["connection_released"] != true {
        return Err("NOT_ISSUED");
    }
    let r = bytes(text(v, "reply")?, 1048576+38)?;
    if r.len() <= 38 || &r[..5] != b"K13R\x01" || !matches!(r[5], 1 | 2) {
        return Err("INVALID_PACKET");
    }
    let frame = &r[38..];
    let (graph, input_ref) = frame_pins(frame).ok_or("INVALID_PACKET")?;
    let input_sha = digest(v, "input_sha")?;
    let mut material = [0u8;37];
    material[..5].copy_from_slice(b"K12I\x01");
    material[5..].copy_from_slice(&input_sha);
    if graph != digest(v, "pin_graph_sha")? || <[u8;32]>::from(Sha256::digest(material)) != input_ref {
        return Err("INPUT_REFERENCE_MISMATCH");
    }
    let profile = read_pinned(Path::new(text(v, "profile")?), 16384, &digest(v, "profile_sha")?)?;
    let limits = Profile::parse(&profile)?;
    let expected = digest(v, "policy_sha")?;
    let wasm = read_pinned(Path::new(text(v, "policy")?), 262144, &expected)?;
    read_pinned(Path::new(text(v, "input")?), 1048576, &input_sha)?;
    let mut loaded = load(&wasm, expected, limits).map_err(|_| "ARTIFACT_ADMISSION_REFUSED")?;
    let reply = loaded.decide(frame, &r[6..38]);
    let (class, code, selected) = match reply.outcome {
        Outcome::Selection(s) => ("selection", None, json!({
            "point_no":s.decision.point_no.to_string(), "revision":s.decision.revision.to_string(),
            "binding":hex(&s.decision.binding), "offer_id":s.offer_id, "next_state":s.next_state
        })),
        Outcome::PolicyFault(f) => ("fault", Some(match f {
            Fault::InvalidInput => "invalid-input",
            Fault::UnsupportedState => "unsupported-state",
            Fault::NoChoice => "no-choice",
        }), Value::Null),
        Outcome::Refusal(code) => ("refusal", Some(code), Value::Null),
        Outcome::Trap(code) => ("trap", Some(code), Value::Null),
    };
    Ok(json!({"class":class,"code":code,"selection":selected,"fuel":reply.fuel_used,
              "call_started":reply.call_started,"elapsed_us":reply.elapsed_us as u64}))
}

fn main() {
    let mut raw=Vec::new();
    let result=io::stdin().take(2200001).read_to_end(&mut raw).ok().filter(|&n| n<=2200000)
        .and_then(|_|serde_json::from_slice::<Value>(&raw).ok()).ok_or("INVALID_PACKET")
        .and_then(|v|run(&v));
    match result {
        Ok(v) => println!("{v}"),
        Err(code) => println!("{}",json!({"class":"refusal","code":code,"call_started":false})),
    }
}
