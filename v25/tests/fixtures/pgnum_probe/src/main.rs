//! Disposable P0 probe, not a product workspace. tokio process is compiled per
//! the approved feature set; this probe never calls its execution APIs.
//! Only two LOGIN connections; observer and independent SQL oracle live in Python.
use serde_json::{Value, json};
use std::error::Error;
use std::io::{self, BufRead, Write};
use std::time::Duration;
use tokio_postgres::types::{FromSql, IsNull, ToSql, Type, private::BytesMut};
use tokio_postgres::{Client, NoTls};

type ProbeError = Box<dyn Error + Send + Sync>;
const READER: &str = "SELECT v24.host_run_pins($1,$2,$3)";

// The JSONB version byte and source text are kept before any semantic decode.
// There is deliberately no constructor from Value, descriptor, or Python view.
struct RawJsonbSnapshot(Box<[u8]>);
impl<'a> FromSql<'a> for RawJsonbSnapshot {
    fn from_sql(_: &Type, raw: &'a [u8]) -> Result<Self, ProbeError> {
        if raw.first() != Some(&1) { return Err("jsonb_wire_version".into()); }
        std::str::from_utf8(&raw[1..]).map_err(|_| "jsonb_utf8")?;
        // PostgreSQL is the JSON grammar authority. Check the complete source
        // extent with an iterative scanner; never impose serde's depth 128 limit.
        let text = &raw[1..];
        let end = value_end(text, ws(text, 0))?;
        if ws(text, end) != text.len() { return Err("jsonb_truncated_or_invalid".into()); }
        Ok(Self(raw.to_vec().into_boxed_slice()))
    }
    fn accepts(ty: &Type) -> bool { *ty == Type::JSONB }
}

// Test-only raw JSONB input for the independent fixture numeric oracle.
#[derive(Debug)]
struct OracleJsonb(Vec<u8>);
impl ToSql for OracleJsonb {
    fn to_sql(&self, _: &Type, out: &mut BytesMut) -> Result<IsNull, ProbeError> {
        out.extend_from_slice(&[1]); out.extend_from_slice(&self.0); Ok(IsNull::No)
    }
    fn accepts(ty: &Type) -> bool { *ty == Type::JSONB }
    tokio_postgres::types::to_sql_checked!();
}
fn unhex(s: &str) -> Result<Vec<u8>, ProbeError> {
    if !s.is_ascii() || !s.len().is_multiple_of(2) { return Err("invalid_hex".into()); }
    (0..s.len()).step_by(2).map(|i| u8::from_str_radix(&s[i..i+2],16)
        .map_err(|_| "invalid_hex".into())).collect()
}

// Test-only UUID binder: fixed 16-byte PostgreSQL format, no new uuid feature.
// BytesMut is the pinned postgres-types re-export, not a new direct dependency.
#[derive(Debug)]
struct ProbeUuid([u8; 16]);
impl ProbeUuid {
    fn parse(s: &str) -> Result<Self, ProbeError> {
        let h: String = s.chars().filter(|c| *c != '-').collect();
        if h.len() != 32 || !h.is_ascii() { return Err("probe_uuid".into()); }
        let mut out = [0; 16];
        for (i, byte) in out.iter_mut().enumerate() {
            *byte = u8::from_str_radix(&h[i*2..i*2+2], 16).map_err(|_| "probe_uuid")?;
        }
        Ok(Self(out))
    }
}
impl ToSql for ProbeUuid {
    fn to_sql(&self, _: &Type, out: &mut BytesMut) -> Result<IsNull, ProbeError> {
        out.extend_from_slice(&self.0); Ok(IsNull::No)
    }
    fn accepts(ty: &Type) -> bool { *ty == Type::UUID }
    tokio_postgres::types::to_sql_checked!();
}

fn ws(b: &[u8], mut i: usize) -> usize {
    while i < b.len() && b" \r\n\t".contains(&b[i]) { i += 1; } i
}
fn string_end(b: &[u8], start: usize) -> Result<usize, ProbeError> {
    let mut i = start + 1;
    while i < b.len() {
        match b[i] {
            b'\\' => i += 2,
            b'"' => return Ok(i+1),
            _ => i += 1,
        }
    }
    Err("unterminated_string".into())
}
// Iterative span scanner: it never formats numbers or recurses into descriptors.
fn value_end(b: &[u8], start: usize) -> Result<usize, ProbeError> {
    match b.get(start) {
        Some(b'"') => string_end(b, start),
        Some(b'{' | b'[') => {
            let mut stack = vec![b[start]];
            let mut i = start + 1;
            while i < b.len() {
                match b[i] {
                    b'"' => { i = string_end(b, i)?; continue; }
                    b'{' | b'[' => stack.push(b[i]),
                    b'}' | b']' => {
                        let open = stack.pop().ok_or("span_unbalanced")?;
                        if (open == b'{') != (b[i] == b'}') { return Err("span_unbalanced".into()); }
                        if stack.is_empty() { return Ok(i+1); }
                    }
                    _ => (),
                }
                i += 1;
            }
            Err("span_truncated".into())
        }
        Some(_) => {
            let mut i = start;
            while i < b.len() && !b",]} \r\n\t".contains(&b[i]) { i += 1; }
            if i == start { return Err("span_empty".into()); } Ok(i)
        }
        None => Err("span_missing".into()),
    }
}
fn member(b: &[u8], object: usize, key: &str) -> Result<(usize, usize), ProbeError> {
    if b.get(object) != Some(&b'{') { return Err("span_not_object".into()); }
    let mut i = ws(b, object+1);
    while b.get(i) != Some(&b'}') {
        if b.get(i) != Some(&b'"') { return Err("span_key".into()); }
        let e = string_end(b, i)?;
        let k: String = serde_json::from_slice(&b[i..e])?;
        i = ws(b, e);
        if b.get(i) != Some(&b':') { return Err("span_colon".into()); }
        i = ws(b, i+1);
        let end = value_end(b, i)?;
        if k == key { return Ok((i, end)); }
        i = ws(b, end);
        if b.get(i) == Some(&b',') { i = ws(b, i+1); }
        else if b.get(i) != Some(&b'}') { return Err("span_separator".into()); }
    }
    Err("span_member_missing".into())
}
fn descriptor_span(raw: &RawJsonbSnapshot) -> Result<(usize, usize), ProbeError> {
    let b = &raw.0[1..];
    let (items, _) = member(b, ws(b, 0), "items")?;
    if b.get(items) != Some(&b'[') { return Err("span_not_array".into()); }
    let item = ws(b, items+1);
    let (start, end) = member(b, item, "descriptor")?;
    Ok((start+1, end+1)) // Offsets in the original wire snapshot including version.
}
fn hex(b: &[u8]) -> String { b.iter().map(|x| format!("{x:02x}")).collect() }
fn emit(v: Value) -> Result<(), ProbeError> {
    let mut out = io::stdout().lock();
    serde_json::to_writer(&mut out, &v)?; out.write_all(b"\n")?; out.flush()?; Ok(())
}
fn read_line(input: &mut impl BufRead) -> Result<Option<Value>, ProbeError> {
    let mut line = String::new();
    if input.read_line(&mut line)? == 0 { return Ok(None); }
    if line.len() > 1024*1024 { return Err("probe_input_limit".into()); }
    Ok(Some(serde_json::from_str(&line)?))
}
async fn setup(dsn: &str, tag: &str) -> Result<(Client, tokio::task::JoinHandle<Result<(), tokio_postgres::Error>>), ProbeError> {
    let mut cfg: tokio_postgres::Config = dsn.parse()?;
    cfg.application_name(tag);
    let (client, connection) = cfg.connect(NoTls).await?;
    let driver = tokio::spawn(connection);
    // Exactly the old five statements, each awaited through ReadyForQuery.
    for sql in [
        "SET SESSION CHARACTERISTICS AS TRANSACTION ISOLATION LEVEL READ COMMITTED",
        "SET default_transaction_isolation = 'read committed'",
        "SET statement_timeout = '30s'", "SET lock_timeout = '5s'",
        "SET idle_in_transaction_session_timeout = '5s'",
    ] { client.batch_execute(sql).await?; }
    Ok((client, driver))
}
fn source_negatives() -> Result<Value, ProbeError> {
    let good = b"\x01{\"decoy\": {\"descriptor\": 9}, \"items\": [{\"a\": \"descriptor\", \"descriptor\": {\"x\": 1.2300, \"y\": 10000000000000000}}]}";
    let snapshot = RawJsonbSnapshot::from_sql(&Type::JSONB, good)?;
    let (start, end) = descriptor_span(&snapshot)?;
    if &snapshot.0[start..end] != b"{\"x\": 1.2300, \"y\": 10000000000000000}" { return Err("span_positive".into()); }
    let mut rejected = Vec::new();
    for (name, b) in [
        ("empty", &b""[..]), ("wrong_version", &b"\x02{}"[..]),
        ("truncated", &good[..good.len()-1]), ("bad_utf8", &b"\x01{\"x\":\"\xff\"}"[..]),
        ("missing_source", &b"\x01{\"items\":[]}"[..]),
    ] {
        let result = RawJsonbSnapshot::from_sql(&Type::JSONB, b).and_then(|r| descriptor_span(&r));
        if result.is_ok() { return Err("source_negative_escaped".into()); }
        rejected.push(name);
    }
    Ok(json!(rejected))
}
async fn run() -> Result<(), ProbeError> {
    let mut input = io::stdin().lock();
    let init = read_line(&mut input)?.ok_or("bootstrap_missing")?;
    let tag = init["tag"].as_str().ok_or("tag_missing")?;
    let (control, control_driver) = setup(init["control"].as_str().ok_or("control_missing")?, &format!("{tag}-control")).await?;
    let (service, service_driver) = setup(init["service"].as_str().ok_or("service_missing")?, &format!("{tag}-service")).await?;
    emit(json!({"ready":true,"connections_opened":2,"source_negatives":source_negatives()?}))?;
    let mut poisoned = false;
    while let Some(request) = read_line(&mut input)? {
        let op = request["op"].as_str().ok_or("operation_missing")?;
        if op == "stop" {
            // stdin is deliberately blocking in this disposable probe. Give the
            // driver an I/O turn before deciding a close is intentional; a
            // terminal idle-service error must not be hidden by dropping it.
            tokio::time::sleep(Duration::from_millis(5)).await;
            if control.is_closed() || service.is_closed() || control_driver.is_finished() || service_driver.is_finished() {
                return Err("driver_closed_before_stop".into());
            }
            break;
        }
        if op == "capability_canary" {
            let spawn = std::process::Command::new("/usr/bin/true").spawn();
            let fork_denied = match spawn { Err(e) => e.kind()==io::ErrorKind::PermissionDenied,
                Ok(mut child) => { let _=child.wait(); false } };
            let port = request["port"].as_u64().ok_or("port_missing")? as u16;
            let address = std::net::SocketAddr::from(([127,0,0,1],port));
            let inet_denied = match std::net::TcpStream::connect_timeout(&address,Duration::from_secs(2)) {
                Err(e) => e.kind()==io::ErrorKind::PermissionDenied, Ok(_) => false };
            emit(json!({"fork_denied":fork_denied,"inet_denied":inet_denied}))?;
            continue;
        }
        if poisoned { emit(json!({"state":"Poisoned","admission":false,"snapshot":null}))?; continue; }
        if op == "oracle" {
            // Fixture-only SQL oracle; never a new product reader/interface.
            let source = OracleJsonb(unhex(request["source_hex"].as_str().ok_or("source_missing")?)?);
            control.batch_execute("BEGIN").await?;
            match control.query("SELECT $1::jsonb, jsonb_build_object('items',jsonb_build_array(jsonb_build_object('descriptor',$1::jsonb)))", &[&source]).await {
                Ok(rows) => {
                    let raw: RawJsonbSnapshot = rows.first().ok_or("oracle_row_missing")?.try_get(0)?;
                    let wrapped: RawJsonbSnapshot = rows[0].try_get(1)?;
                    let (start,end) = descriptor_span(&wrapped)?;
                    if wrapped.0[start..end] != raw.0[1..] { return Err("oracle_span_binding".into()); }
                    control.batch_execute("COMMIT").await?;
                    emit(json!({"wire_hex":hex(&raw.0),"sqlstate":null,
                        "wrapped_wire_hex":hex(&wrapped.0),"descriptor_span":[start,end]}))?;
                }
                Err(error) => {
                    let code = error.code().ok_or("oracle_infrastructure_error")?.code().to_owned();
                    control.batch_execute("ROLLBACK").await?;
                    emit(json!({"wire_hex":null,"sqlstate":code,"wrapped_wire_hex":null,"descriptor_span":null}))?;
                }
            }
            continue;
        }
        if op == "hold_transaction" {
            control.batch_execute("BEGIN").await?;
            poisoned = true;
            emit(json!({"state":"InTx","admission":false,"snapshot":null}))?;
            continue;
        }
        if op != "read" && op != "cancel_read" { return Err("unknown_probe_operation".into()); }
        let run = request["run"].as_str().map(ProbeUuid::parse).transpose()?;
        let after: Option<ProbeUuid> = None;
        let limit: i32 = 64;
        control.batch_execute("BEGIN").await?;
        let params: [&(dyn ToSql + Sync); 3] = [&run, &after, &limit];
        let query = control.query(READER, &params);
        let rows = if op == "cancel_read" {
            match tokio::time::timeout(Duration::from_millis(40), query).await {
                Ok(r) => r,
                Err(_) => {
                    // Dropping a future is not an IDLE witness. No cancel socket,
                    // retry, raw reconstruction, rollback-to-permit, or new query.
                    poisoned = true;
                    emit(json!({"state":"Poisoned","reason":"cancelled_future","admission":false,"snapshot":null}))?;
                    continue;
                }
            }
        } else { query.await };
        let rows = match rows {
            Ok(rows) => rows,
            Err(_) => {
                let rollback = control.batch_execute("ROLLBACK").await.is_ok();
                poisoned = true;
                emit(json!({"state":"Poisoned","reason":"driver_error","rollback_completed":rollback,"admission":false,"snapshot":null}))?;
                continue;
            }
        };
        let snapshot: RawJsonbSnapshot = rows.first().ok_or("reader_row_missing")?.try_get(0)?;
        control.batch_execute("COMMIT").await?;
        // Only a real error envelope may omit the descriptor. Scanner errors
        // on successful pin replies stop the process without admission.
        let is_domain = member(&snapshot.0[1..], ws(&snapshot.0[1..],0), "error").is_ok();
        let span = if is_domain { None } else { Some(descriptor_span(&snapshot)?) };
        emit(json!({"state":"ProtocolComplete","admission":true,"wire_hex":hex(&snapshot.0),
                    "descriptor_span":span.map(|(s,e)|[s,e]),
                    "descriptor_hex":span.map(|(s,e)|hex(&snapshot.0[s..e]))}))?;
    }
    drop(control); drop(service);
    // Drivers terminate on connection close. A failed driver is observed, never
    // treated as an admission witness. Both JoinError and driver error propagate.
    control_driver.await??;
    service_driver.await??;
    Ok(())
}
fn main() {
    let result = tokio::runtime::Builder::new_current_thread().enable_all().build()
        .map_err(|_| ()).and_then(|runtime| runtime.block_on(run()).map_err(|_| ()));
    if result.is_err() { eprintln!("pgnum_probe_failed"); std::process::exit(1); }
}
