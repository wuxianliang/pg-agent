//! K0.3 closed frame reader for the native embedded runner, not a general CBOR codec.
use crate::policy::{Action, FactKind, Input, ModelMode, Observation, Offer, Point};
use sha2::{Digest, Sha256};
use std::str;

pub const MAX_INPUT: usize = 1 << 20;
pub const MAX_STATE: usize = 1 << 16;
const MAX_OFFERS: u64 = 64;
const PREFIX: &[u8] = b"pgagent:v30:point.binding:v1\0";

type Result<T> = std::result::Result<T, &'static str>;
struct Reader<'a>(&'a [u8]);
impl<'a> Reader<'a> {
    fn take(&mut self, n: usize) -> Result<&'a [u8]> {
        let (head, tail) = self.0.split_at_checked(n).ok_or("TRUNCATED")?;
        self.0 = tail;
        Ok(head)
    }
    fn token(&mut self) -> Result<u8> {
        let b = self.take(1)?[0];
        match (b >> 5, b & 31) {
            (_, 28..=30) | (0..=1 | 6..=7, 31) => Err("INVALID_HEADER"),
            (_, 31) => Err("INDEFINITE"),
            _ => Ok(b),
        }
    }
    fn arg(&mut self, major: u8) -> Result<u64> {
        let b = self.token()?;
        if b >> 5 != major {
            return Err("WRONG_TYPE");
        }
        let n = b & 31;
        if n < 24 {
            return Ok(n as u64);
        }
        let exp = usize::from(n - 24);
        let x = self
            .take(1 << exp)?
            .iter()
            .fold(0_u64, |a, byte| (a << 8) | *byte as u64);
        if x < [24, 256, 65536, 1 << 32][exp] {
            return Err("NON_SHORTEST");
        }
        Ok(x)
    }
    fn uint(&mut self) -> Result<u64> {
        self.arg(0)
    }
    fn u32(&mut self) -> Result<u32> {
        self.uint()?.try_into().map_err(|_| "INTEGER_RANGE")
    }
    fn text(&mut self, identity: bool) -> Result<&'a str> {
        let n = self.arg(3)?;
        if identity && n == 0 {
            return Err("EMPTY_IDENTITY");
        }
        str::from_utf8(self.take(n.try_into().map_err(|_| "TRUNCATED")?)?)
            .map_err(|_| "INVALID_UTF8")
    }
    fn digest(&mut self) -> Result<[u8; 32]> {
        if self.arg(2)? != 32 {
            return Err("DIGEST_LENGTH");
        }
        self.take(32)?.try_into().map_err(|_| "TRUNCATED")
    }
    fn arity(&mut self, n: u64) -> Result<()> {
        if self.arg(4)? == n {
            Ok(())
        } else {
            Err("ARRAY_LENGTH")
        }
    }
    fn key(&mut self, expected: u64, seen: &mut u32) -> Result<()> {
        let k = self.uint()?;
        if k > 21 {
            return Err("UNKNOWN_KEY");
        }
        let bit = 1 << k;
        if *seen & bit != 0 {
            return Err("DUPLICATE_KEY");
        }
        if k != expected {
            return Err("KEY_ORDER");
        }
        *seen |= bit;
        Ok(())
    }
    fn facts(&mut self) -> Result<Vec<(FactKind, u32, &'a str, bool)>> {
        let n = self.arg(4)?;
        if n > self.0.len() as u64 / 5 {
            return Err("TRUNCATED");
        }
        let mut facts = Vec::new();
        for _ in 0..n {
            self.arity(4)?;
            let kind = match self.uint()? {
                0 => FactKind::Started,
                1 => FactKind::ModelBatch,
                2 => FactKind::ToolsDone,
                3 => FactKind::AnswerCandidate,
                4 => FactKind::UserReply,
                5 => FactKind::ChildDone,
                6 => FactKind::KnownFailure,
                _ => return Err("INVALID_DISCRIMINANT"),
            };
            let reference = self.u32()?;
            let summary = self.text(false)?;
            let truncated = match self.token()? {
                0xf4 => false,
                0xf5 => true,
                _ => return Err("WRONG_TYPE"),
            };
            facts.push((kind, reference, summary, truncated));
        }
        Ok(facts)
    }
    fn offers(&mut self) -> Result<Vec<Offer>> {
        let n = self.arg(4)?;
        if n > MAX_OFFERS {
            return Err("TOO_MANY_OFFERS");
        }
        if n > self.0.len() as u64 / 5 {
            return Err("TRUNCATED");
        }
        let mut offers: Vec<Offer> = Vec::new();
        for _ in 0..n {
            self.arity(3)?;
            let id = self.u32()?;
            if offers.iter().any(|o| o.id == id) {
                return Err("DUPLICATE_OFFER_ID");
            }
            let n = self.arg(4)?;
            if !(1..=2).contains(&n) {
                return Err("ARRAY_LENGTH");
            }
            let tag = self.uint()?;
            if tag > 5 {
                return Err("INVALID_DISCRIMINANT");
            }
            if n != if tag == 5 { 1 } else { 2 } {
                return Err("ARRAY_LENGTH");
            }
            let operation = match tag {
                0 => Action::Ask(match self.uint()? {
                    0 => ModelMode::Normal,
                    1 => ModelMode::AnswerOnly,
                    2 => ModelMode::ReviewOnly,
                    _ => return Err("INVALID_DISCRIMINANT"),
                }),
                1 => Action::RunBatch(self.u32()?),
                2 => Action::Publish(self.u32()?),
                3 => Action::RequestInput(self.u32()?),
                4 => Action::Delegate(self.u32()?),
                _ => Action::Stop,
            };
            offers.push(Offer {
                id,
                operation,
                min_steps: self.u32()?,
            });
        }
        Ok(offers)
    }
}

pub(crate) fn verify(raw: &[u8], expected: &[u8], artifact: &[u8; 32]) -> Result<Input> {
    if raw.is_empty() {
        return Err("EMPTY_FRAME");
    }
    if raw.len() > MAX_INPUT {
        return Err("FRAME_TOO_LARGE");
    }
    let mut r = Reader(raw);
    let mut seen = 0;
    if r.arg(5)? != 22 {
        return Err("ROOT_LENGTH");
    }
    r.key(0, &mut seen)?;
    if r.uint()? != 1 {
        return Err("UNSUPPORTED_VERSION");
    }
    for k in 1..=5 {
        r.key(k, &mut seen)?;
        r.text(true)?;
    }
    r.key(6, &mut seen)?;
    let point_no = r.uint()?;
    r.key(7, &mut seen)?;
    let revision = r.uint()?;
    r.key(8, &mut seen)?;
    r.digest()?;
    r.key(9, &mut seen)?;
    let policy = r.digest()?;
    r.key(10, &mut seen)?;
    r.digest()?;
    r.key(11, &mut seen)?;
    let state_digest = r.digest()?;
    r.key(12, &mut seen)?;
    r.digest()?;
    r.key(13, &mut seen)?;
    if r.0.first() == Some(&0xf6) {
        r.token()?;
    } else {
        r.digest()?;
    }
    r.key(14, &mut seen)?;
    r.digest()?;
    r.key(15, &mut seen)?;
    r.digest()?;
    r.key(16, &mut seen)?;
    r.uint()?;
    r.key(17, &mut seen)?;
    r.digest()?;
    r.key(18, &mut seen)?;
    r.arity(3)?;
    let steps_left = r.u32()?;
    let tokens_left = r.uint()?;
    let time_left_ms = r.uint()?;
    r.key(19, &mut seen)?;
    let facts = r.facts()?;
    r.key(20, &mut seen)?;
    let offers = r.offers()?;
    r.key(21, &mut seen)?;
    let n = r.arg(2)?;
    if n > MAX_STATE as u64 {
        return Err("STATE_TOO_LARGE");
    }
    let state = r.take(n as usize)?;
    if !r.0.is_empty() {
        return Err("TRAILING_BYTES");
    }
    if <[u8; 32]>::from(Sha256::digest(state)) != state_digest {
        return Err("STATE_DIGEST_MISMATCH");
    }
    if expected.len() != 32 {
        return Err("BINDING_LENGTH");
    }
    let mut h = Sha256::new();
    h.update(PREFIX);
    h.update(raw);
    let binding: [u8; 32] = h.finalize().into();
    if binding != expected {
        return Err("BINDING_MISMATCH");
    }
    if &policy != artifact {
        return Err("FRAME_ARTIFACT_MISMATCH");
    }
    Ok(Input {
        decision: Point {
            point_no,
            revision,
            binding: binding.to_vec(),
        },
        steps_left,
        tokens_left,
        time_left_ms,
        facts: facts
            .into_iter()
            .map(|(kind, reference, summary, truncated)| Observation {
                kind,
                reference,
                summary: summary.to_owned(),
                truncated,
            })
            .collect(),
        offers,
        state: state.to_vec(),
    })
}
