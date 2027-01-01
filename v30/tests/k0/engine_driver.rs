//! Offline K0.4 test transport, not a product entry point or authority boundary.
use k04_host::exports::pgagent::harness::policy::*;
use k04_host::{Decision, Loaded, Outcome, Profile, Surface, load};
use serde_json::{Value, json};
use std::{
    env,
    fs::File,
    io::{self, BufRead, Read},
    path::Path,
};

type Result<T> = std::result::Result<T, &'static str>;
fn read_bounded(path: &Path, cap: u64) -> Result<Vec<u8>> {
    let file = File::open(path).map_err(|_| "FIXTURE_FILE")?;
    let mut buf = Vec::new();
    file.take(cap + 1)
        .read_to_end(&mut buf)
        .map_err(|_| "FIXTURE_FILE")?;
    if buf.len() as u64 > cap {
        return Err("FIXTURE_SIZE");
    }
    Ok(buf)
}
fn unhex(s: &str) -> Result<Vec<u8>> {
    let n = |b: u8| match b {
        b'0'..=b'9' => Ok(b - b'0'),
        b'a'..=b'f' => Ok(b - b'a' + 10),
        _ => Err("FIXTURE_HEX"),
    };
    if s.len() % 2 != 0 {
        return Err("FIXTURE_HEX");
    }
    s.as_bytes()
        .chunks_exact(2)
        .map(|p| Ok(n(p[0])? << 4 | n(p[1])?))
        .collect()
}
#[cfg(k04_fixtures)]
fn hex(bytes: &[u8]) -> String {
    bytes.iter().map(|x| format!("{x:02x}")).collect()
}
fn str_field<'a>(v: &'a Value, k: &str) -> Result<&'a str> {
    v[k].as_str().ok_or("FIXTURE_FIELD")
}
#[cfg(k04_fixtures)]
fn dec(v: &Value, k: &str) -> Result<u64> {
    let s = str_field(v, k)?;
    let u: u64 = s.parse().map_err(|_| "FIXTURE_INTEGER")?;
    if u.to_string() != s {
        return Err("FIXTURE_INTEGER");
    }
    Ok(u)
}
#[cfg(k04_fixtures)]
fn num(v: &Value, k: &str) -> Result<u32> {
    v[k].as_u64()
        .ok_or("FIXTURE_INTEGER")?
        .try_into()
        .map_err(|_| "FIXTURE_INTEGER")
}
#[cfg(k04_fixtures)]
fn array<'a>(v: &'a Value, k: &str) -> Result<&'a [Value]> {
    v[k].as_array().map(Vec::as_slice).ok_or("FIXTURE_ARRAY")
}
#[cfg(k04_fixtures)]
fn fixture(v: &Value) -> Result<Input> {
    let p = &v["decision"];
    let point = Point {
        point_no: dec(p, "point_no")?,
        revision: dec(p, "revision")?,
        binding: unhex(str_field(p, "binding")?)?,
    };
    let facts = array(v, "facts")?
        .iter()
        .map(|x| {
            let kind = match str_field(x, "kind")? {
                "started" => FactKind::Started,
                "model-batch" => FactKind::ModelBatch,
                "tools-done" => FactKind::ToolsDone,
                "answer-candidate" => FactKind::AnswerCandidate,
                "user-reply" => FactKind::UserReply,
                "child-done" => FactKind::ChildDone,
                "known-failure" => FactKind::KnownFailure,
                _ => return Err("FIXTURE_FACT"),
            };
            Ok(Observation {
                kind,
                reference: num(x, "reference")?,
                summary: str_field(x, "summary")?.to_owned(),
                truncated: x["truncated"].as_bool().ok_or("FIXTURE_FACT")?,
            })
        })
        .collect::<Result<Vec<_>>>()?;
    let offers = array(v, "offers")?
        .iter()
        .map(|x| {
            let op = &x["operation"];
            let operation = match str_field(op, "op")? {
                "ask" => Action::Ask(match str_field(op, "arg")? {
                    "normal" => ModelMode::Normal,
                    "answer-only" => ModelMode::AnswerOnly,
                    "review-only" => ModelMode::ReviewOnly,
                    _ => return Err("FIXTURE_MODE"),
                }),
                "run-batch" => Action::RunBatch(num(op, "arg")?),
                "publish" => Action::Publish(num(op, "arg")?),
                "request-input" => Action::RequestInput(num(op, "arg")?),
                "delegate" => Action::Delegate(num(op, "arg")?),
                "stop" => Action::Stop,
                _ => return Err("FIXTURE_ACTION"),
            };
            Ok(Offer {
                id: num(x, "id")?,
                min_steps: num(x, "min_steps")?,
                operation,
            })
        })
        .collect::<Result<Vec<_>>>()?;
    let state = array(v, "state")?
        .iter()
        .map(|n| {
            n.as_u64()
                .ok_or("FIXTURE_STATE")?
                .try_into()
                .map_err(|_| "FIXTURE_STATE")
        })
        .collect::<Result<Vec<u8>>>()?;
    Ok(Input {
        decision: point,
        steps_left: num(v, "steps_left")?,
        tokens_left: dec(v, "tokens_left")?,
        time_left_ms: dec(v, "time_left_ms")?,
        facts,
        offers,
        state,
    })
}

#[cfg(k04_fixtures)]
fn point(p: &Point) -> Value {
    json!({"point_no":p.point_no.to_string(),"revision":p.revision.to_string(),"binding":hex(&p.binding)})
}
#[cfg(k04_fixtures)]
fn projection(v: &Input) -> Value {
    let facts:Vec<_>=v.facts.iter().map(|f|json!({"kind":match f.kind {FactKind::Started=>"started",FactKind::ModelBatch=>"model-batch",
            FactKind::ToolsDone=>"tools-done",FactKind::AnswerCandidate=>"answer-candidate",FactKind::UserReply=>"user-reply",
            FactKind::ChildDone=>"child-done",FactKind::KnownFailure=>"known-failure"},"reference":f.reference,"summary":f.summary,"truncated":f.truncated})).collect();
    let offers:Vec<_>=v.offers.iter().map(|o|json!({"id":o.id,"min_steps":o.min_steps,"operation":match o.operation {
        Action::Ask(m)=>json!({"op":"ask","arg":match m {ModelMode::Normal=>"normal",ModelMode::AnswerOnly=>"answer-only",ModelMode::ReviewOnly=>"review-only"}}),
        Action::RunBatch(n)=>json!({"op":"run-batch","arg":n}),Action::Publish(n)=>json!({"op":"publish","arg":n}),
        Action::RequestInput(n)=>json!({"op":"request-input","arg":n}),Action::Delegate(n)=>json!({"op":"delegate","arg":n}),Action::Stop=>json!({"op":"stop"})}})).collect();
    json!({"decision":point(&v.decision),"steps_left":v.steps_left,"tokens_left":v.tokens_left.to_string(),"time_left_ms":v.time_left_ms.to_string(),"facts":facts,"offers":offers,"state":v.state})
}
fn outcome(d: Decision) -> Value {
    let (class, code, selected) = match d.outcome {
        Outcome::Selection(s) => (
            "selection",
            None,
            json!({"point_no":s.decision.point_no.to_string(),"revision":s.decision.revision.to_string(),
            "binding":s.decision.binding.iter().map(|b|format!("{b:02x}")).collect::<String>(),"offer_id":s.offer_id,"next_state":s.next_state}),
        ),
        Outcome::PolicyFault(f) => (
            "fault",
            Some(match f {
                Fault::InvalidInput => "invalid-input",
                Fault::UnsupportedState => "unsupported-state",
                Fault::NoChoice => "no-choice",
            }),
            Value::Null,
        ),
        Outcome::Refusal(code) => ("refusal", Some(code), Value::Null),
        Outcome::Trap(code) => ("trap", Some(code), Value::Null),
    };
    json!({"class":class,"code":code,"selection":selected,"stage":d.stage,"fuel":d.fuel_used,
        "call_started":d.call_started,"watchdog_expired":d.watchdog_expired,"typed_interrupt":d.typed_interrupt,
        "memory_requested":d.memory_requested,"elapsed_us":d.elapsed_us as u64})
}
fn surface(s: &Surface) -> Value {
    json!({"imports":s.imports,"exports":s.exports,"policy_members":s.policy_members})
}
fn dispatch(loaded: &mut Loaded, v: Value) -> Result<Value> {
    match str_field(&v, "op")? {
        "frame" => Ok(outcome(loaded.decide(
            &unhex(str_field(&v, "frame")?)?,
            &unhex(str_field(&v, "expected")?)?,
        ))),
        #[cfg(k04_fixtures)]
        "fixture" => Ok(outcome(loaded.fixture(fixture(&v["input"])?))),
        #[cfg(k04_fixtures)]
        "project" => Ok(
            match loaded.fixture_verify(
                &unhex(str_field(&v, "frame")?)?,
                &unhex(str_field(&v, "expected")?)?,
            ) {
                Ok(s) => json!({"projection":projection(&s)}),
                Err(e) => json!({"code":e}),
            },
        ),
        _ => Err("FIXTURE_COMMAND"),
    }
}
fn run() -> Result<()> {
    let args: Vec<_> = env::args().collect();
    if args.len() != 4 {
        return Err("USAGE");
    }
    let p = match Profile::parse(&read_bounded(Path::new(&args[1]), 4096)?) {
        Ok(p) => p,
        Err(code) => {
            println!("{}", json!({"admitted":false,"code":code}));
            return Ok(());
        }
    };
    let bytes = read_bounded(Path::new(&args[2]), 1_048_577)?;
    let digest: [u8; 32] = unhex(&args[3])?.try_into().map_err(|_| "FIXTURE_HEX")?;
    let mut loaded = match load(&bytes, digest, p) {
        Ok(v) => {
            println!("{}", json!({"admitted":true,"surface":surface(&v.surface)}));
            v
        }
        Err(e) => {
            println!(
                "{}",
                json!({"admitted":false,"code":e.code,"surface":surface(&e.surface)})
            );
            return Ok(());
        }
    };
    for line in io::stdin().lock().lines() {
        let line = line.map_err(|_| "FIXTURE_STDIN")?;
        if line.len() > 2_100_000 {
            return Err("FIXTURE_SIZE");
        }
        let value = serde_json::from_str(&line).map_err(|_| "FIXTURE_JSON")?;
        println!("{}", dispatch(&mut loaded, value)?);
    }
    Ok(())
}
fn main() {
    if let Err(e) = run() {
        eprintln!("{e}");
        std::process::exit(2);
    }
}
