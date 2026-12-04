pub const EMBEDDED_ASIA_SHANGHAI: &[u8] = include_bytes!("../../resources/asia_shanghai.tzif");
pub const ASIA_SHANGHAI_SHA256: &str =
    "64ffc2e43a94435a043c040d1d3af7e92d031adc78e7737af1861baa4eeef3e6";

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum TimeError {
    Tzif(&'static str),
    ValueError,
    OverflowError,
    OracleBoundary(&'static str),
}

type TzResult<T> = Result<T, TimeError>;

#[derive(Clone, Debug)]
pub struct LocalType {
    pub offset: i32,
    pub dst: bool,
    pub abbreviation: Vec<u8>,
}

#[derive(Clone, Debug)]
pub struct Transition {
    pub utc: i64,
    pub kind: usize,
}

#[derive(Clone, Debug)]
pub struct Leap {
    pub utc: i64,
    pub correction: i32,
}

#[derive(Clone, Debug)]
pub struct Block {
    pub transitions: Vec<Transition>,
    pub types: Vec<LocalType>,
    pub leaps: Vec<Leap>,
    pub standard: Vec<bool>,
    pub universal: Vec<bool>,
}

#[derive(Clone, Debug)]
pub struct Zone {
    pub legacy: Block,
    pub block: Block,
    pub footer: String,
    pub footer_offset: i32,
    pub initial: usize,
}

struct Reader<'a> {
    raw: &'a [u8],
    at: usize,
}

impl<'a> Reader<'a> {
    fn take(&mut self, count: usize) -> TzResult<&'a [u8]> {
        let end = self
            .at
            .checked_add(count)
            .ok_or(TimeError::Tzif("length_overflow"))?;
        let out = self
            .raw
            .get(self.at..end)
            .ok_or(TimeError::Tzif("truncated"))?;
        self.at = end;
        Ok(out)
    }

    fn i32(&mut self) -> TzResult<i32> {
        Ok(i32::from_be_bytes(
            self.take(4)?.try_into().expect("four bytes"),
        ))
    }

    fn stamp(&mut self, width: usize) -> TzResult<i64> {
        if width == 4 {
            Ok(i64::from(self.i32()?))
        } else {
            Ok(i64::from_be_bytes(
                self.take(8)?.try_into().expect("eight bytes"),
            ))
        }
    }

    fn header(&mut self) -> TzResult<(u8, [usize; 6])> {
        if self.take(4)? != b"TZif" {
            return Err(TimeError::Tzif("magic"));
        }
        let version = self.take(1)?[0];
        if !matches!(version, 0 | b'2' | b'3' | b'4') {
            return Err(TimeError::Tzif("version"));
        }
        if self.take(15)?.iter().any(|value| *value != 0) {
            return Err(TimeError::Tzif("reserved"));
        }
        let mut counts = [0usize; 6];
        for count in &mut counts {
            *count = u32::from_be_bytes(self.take(4)?.try_into().expect("four bytes")) as usize;
        }
        let [universal, standard, _, _, types, chars] = counts;
        if types == 0
            || types > 256
            || chars == 0
            || ![0, types].contains(&universal)
            || ![0, types].contains(&standard)
        {
            return Err(TimeError::Tzif("counts"));
        }
        Ok((version, counts))
    }

    fn block(&mut self, counts: [usize; 6], width: usize) -> TzResult<Block> {
        let [
            universal,
            standard,
            leap_count,
            time_count,
            type_count,
            chars,
        ] = counts;
        let needed = time_count
            .checked_mul(width + 1)
            .and_then(|value| {
                type_count
                    .checked_mul(6)
                    .and_then(|add| value.checked_add(add))
            })
            .and_then(|value| value.checked_add(chars))
            .and_then(|value| {
                leap_count
                    .checked_mul(width + 4)
                    .and_then(|add| value.checked_add(add))
            })
            .and_then(|value| value.checked_add(standard))
            .and_then(|value| value.checked_add(universal))
            .ok_or(TimeError::Tzif("length_overflow"))?;
        if needed > self.raw.len().saturating_sub(self.at) {
            return Err(TimeError::Tzif("truncated_block"));
        }

        let mut transitions = Vec::with_capacity(time_count);
        for _ in 0..time_count {
            let utc = self.stamp(width)?;
            if transitions
                .last()
                .is_some_and(|last: &Transition| last.utc >= utc)
            {
                return Err(TimeError::Tzif("transition_order"));
            }
            transitions.push(Transition { utc, kind: 0 });
        }
        for transition in &mut transitions {
            transition.kind = self.take(1)?[0] as usize;
            if transition.kind >= type_count {
                return Err(TimeError::Tzif("type_index"));
            }
        }

        let mut raw_types = Vec::with_capacity(type_count);
        for _ in 0..type_count {
            let offset = self.i32()?;
            if !(-89_999..=93_599).contains(&offset) {
                return Err(TimeError::Tzif("offset"));
            }
            let dst = self.take(1)?[0];
            let index = self.take(1)?[0] as usize;
            if dst > 1 || index >= chars {
                return Err(TimeError::Tzif("type_fields"));
            }
            raw_types.push((offset, dst != 0, index));
        }
        let abbreviations = self.take(chars)?;
        let mut types = Vec::with_capacity(type_count);
        for (offset, dst, index) in raw_types {
            let end = abbreviations[index..]
                .iter()
                .position(|byte| *byte == 0)
                .ok_or(TimeError::Tzif("abbreviation_nul"))?;
            types.push(LocalType {
                offset,
                dst,
                abbreviation: abbreviations[index..index + end].to_vec(),
            });
        }

        let mut leaps: Vec<Leap> = Vec::new();
        for _ in 0..leap_count {
            let utc = self.stamp(width)?;
            let correction = self.i32()?;
            if let Some(previous) = leaps.last() {
                if utc <= previous.utc
                    || (i64::from(correction) - i64::from(previous.correction)).abs() != 1
                {
                    return Err(TimeError::Tzif("leap_order"));
                }
            } else if i64::from(correction).abs() != 1 {
                return Err(TimeError::Tzif("first_leap"));
            }
            leaps.push(Leap { utc, correction });
        }

        let mut indicators = |count| -> TzResult<Vec<bool>> {
            self.take(count)?
                .iter()
                .map(|value| match value {
                    0 => Ok(false),
                    1 => Ok(true),
                    _ => Err(TimeError::Tzif("indicator")),
                })
                .collect()
        };
        let standard = indicators(standard)?;
        let universal = indicators(universal)?;
        Ok(Block {
            transitions,
            types,
            leaps,
            standard,
            universal,
        })
    }
}

fn fixed_footer(footer: &str) -> TzResult<i32> {
    let bytes = footer.as_bytes();
    let mut at = 0;
    if bytes.first() == Some(&b'<') {
        at = bytes
            .iter()
            .position(|byte| *byte == b'>')
            .ok_or(TimeError::Tzif("footer_name"))?
            + 1;
        if at < 5 {
            return Err(TimeError::Tzif("footer_name"));
        }
    } else {
        while bytes.get(at).is_some_and(|byte| byte.is_ascii_alphabetic()) {
            at += 1;
        }
        if at < 3 {
            return Err(TimeError::Tzif("footer_name"));
        }
    }
    let number = footer.get(at..).ok_or(TimeError::Tzif("footer_offset"))?;
    let (negative, number) = if let Some(rest) = number.strip_prefix('-') {
        (true, rest)
    } else {
        (false, number.strip_prefix('+').unwrap_or(number))
    };
    let fields = number.split(':').collect::<Vec<_>>();
    if fields.is_empty() || fields.len() > 3 {
        return Err(TimeError::Tzif("unsupported_footer"));
    }
    let mut values = [0i32; 3];
    for (index, field) in fields.iter().enumerate() {
        if field.is_empty() || !field.bytes().all(|byte| byte.is_ascii_digit()) {
            return Err(TimeError::Tzif("unsupported_footer"));
        }
        values[index] = field
            .parse()
            .map_err(|_| TimeError::Tzif("footer_offset"))?;
    }
    if values[0] > 24 || values[1] > 59 || values[2] > 59 {
        return Err(TimeError::Tzif("footer_offset"));
    }
    let west = values[0] * 3600 + values[1] * 60 + values[2];
    Ok(if negative { west } else { -west })
}

impl Zone {
    pub fn parse(raw: &[u8]) -> TzResult<Self> {
        let mut reader = Reader { raw, at: 0 };
        let (version, counts) = reader.header()?;
        if !matches!(version, b'2' | b'3' | b'4') {
            return Err(TimeError::Tzif("resource_requires_v2_plus"));
        }
        let legacy = reader.block(counts, 4)?;
        let (second, counts) = reader.header()?;
        if second != version {
            return Err(TimeError::Tzif("version_mismatch"));
        }
        let block = reader.block(counts, 8)?;
        let tail = reader.take(reader.raw.len() - reader.at)?;
        if tail.len() < 2 || tail[0] != b'\n' || tail[tail.len() - 1] != b'\n' {
            return Err(TimeError::Tzif("footer_framing"));
        }
        let footer = std::str::from_utf8(&tail[1..tail.len() - 1])
            .map_err(|_| TimeError::Tzif("footer_encoding"))?
            .to_owned();
        let footer_offset = fixed_footer(&footer)?;
        let initial = block.types.iter().position(|kind| !kind.dst).unwrap_or(0);
        Ok(Self {
            legacy,
            block,
            footer,
            footer_offset,
            initial,
        })
    }

    pub fn embedded() -> TzResult<Self> {
        Self::parse(EMBEDDED_ASIA_SHANGHAI)
    }

    pub fn offset_at(&self, utc: i64) -> i32 {
        let count = self
            .block
            .transitions
            .partition_point(|transition| transition.utc <= utc);
        if count == 0 {
            self.block.types[self.initial].offset
        } else if count == self.block.transitions.len()
            && self
                .block
                .transitions
                .last()
                .is_some_and(|transition| utc > transition.utc)
        {
            self.footer_offset
        } else {
            self.block.types[self.block.transitions[count - 1].kind].offset
        }
    }

    pub fn to_local(&self, utc: Civil) -> TzResult<Civil> {
        let second = utc.epoch_seconds()?;
        let offset = self.offset_at(second);
        let count = self
            .block
            .transitions
            .partition_point(|transition| transition.utc <= second);
        let fold = if count > 0 {
            let transition = &self.block.transitions[count - 1];
            let previous = if count == 1 {
                self.block.types[self.initial].offset
            } else {
                self.block.types[self.block.transitions[count - 2].kind].offset
            };
            previous > offset && second - transition.utc < i64::from(previous - offset)
        } else {
            false
        };
        Civil::from_epoch(
            second
                .checked_add(i64::from(offset))
                .ok_or(TimeError::OverflowError)?,
            utc.microsecond,
            fold,
        )
    }

    pub fn local_offset(&self, local: Civil) -> TzResult<i32> {
        let wall = local.epoch_seconds()?;
        let mut offsets = self
            .block
            .types
            .iter()
            .map(|kind| kind.offset)
            .collect::<Vec<_>>();
        offsets.push(self.footer_offset);
        offsets.sort_unstable();
        offsets.dedup();
        let mut candidates = offsets
            .into_iter()
            .filter_map(|offset| {
                let utc = wall.checked_sub(i64::from(offset))?;
                (self.offset_at(utc) == offset).then_some((utc, offset))
            })
            .collect::<Vec<_>>();
        candidates.sort_unstable();
        if !candidates.is_empty() {
            return Ok(if local.fold {
                candidates.last().expect("nonempty").1
            } else {
                candidates[0].1
            });
        }
        for (index, transition) in self.block.transitions.iter().enumerate() {
            let old = if index == 0 {
                self.block.types[self.initial].offset
            } else {
                self.block.types[self.block.transitions[index - 1].kind].offset
            };
            let new = self.block.types[transition.kind].offset;
            if new > old
                && wall >= transition.utc + i64::from(old)
                && wall < transition.utc + i64::from(new)
            {
                return Ok(if local.fold { new } else { old });
            }
        }
        Err(TimeError::Tzif("unresolved_local"))
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Civil {
    pub year: i32,
    pub month: u8,
    pub day: u8,
    pub hour: u8,
    pub minute: u8,
    pub second: u8,
    pub microsecond: u32,
    pub fold: bool,
}

fn leap_year(year: i32) -> bool {
    year % 4 == 0 && (year % 100 != 0 || year % 400 == 0)
}

fn year_days(year: i32) -> i64 {
    let year = i64::from(year - 1);
    365 * year + year / 4 - year / 100 + year / 400
}

fn month_days(year: i32, month: u8) -> u8 {
    match month {
        2 if leap_year(year) => 29,
        2 => 28,
        4 | 6 | 9 | 11 => 30,
        _ => 31,
    }
}

const EPOCH_DAYS: i64 = 719_162;

impl Civil {
    pub fn epoch_seconds(self) -> TzResult<i64> {
        if !(1..=9999).contains(&self.year)
            || !(1..=12).contains(&self.month)
            || self.day == 0
            || self.day > month_days(self.year, self.month)
            || self.hour > 23
            || self.minute > 59
            || self.second > 59
            || self.microsecond > 999_999
        {
            return Err(TimeError::ValueError);
        }
        let day = year_days(self.year)
            + (1..self.month)
                .map(|month| i64::from(month_days(self.year, month)))
                .sum::<i64>()
            + i64::from(self.day - 1);
        Ok((day - EPOCH_DAYS) * 86_400
            + i64::from(self.hour) * 3_600
            + i64::from(self.minute) * 60
            + i64::from(self.second))
    }

    pub fn from_epoch(second: i64, microsecond: u32, fold: bool) -> TzResult<Self> {
        let day = second
            .div_euclid(86_400)
            .checked_add(EPOCH_DAYS)
            .ok_or(TimeError::OverflowError)?;
        if !(0..year_days(10_000)).contains(&day) {
            return Err(TimeError::OverflowError);
        }
        let mut low = 1;
        let mut high = 10_000;
        while low + 1 < high {
            let middle = (low + high) / 2;
            if year_days(middle) <= day {
                low = middle;
            } else {
                high = middle;
            }
        }
        let mut remainder = day - year_days(low);
        let mut month = 1;
        while remainder >= i64::from(month_days(low, month)) {
            remainder -= i64::from(month_days(low, month));
            month += 1;
        }
        let clock = second.rem_euclid(86_400);
        let out = Self {
            year: low,
            month,
            day: (remainder + 1) as u8,
            hour: (clock / 3_600) as u8,
            minute: ((clock % 3_600) / 60) as u8,
            second: (clock % 60) as u8,
            microsecond,
            fold,
        };
        out.epoch_seconds()?;
        Ok(out)
    }

    pub fn weekday(self) -> TzResult<u8> {
        Ok((self.epoch_seconds()?.div_euclid(86_400) + EPOCH_DAYS).rem_euclid(7) as u8)
    }
}

#[derive(Clone, Debug)]
pub enum At {
    NotDatetime,
    Naive,
    OffsetNone,
    Shanghai(Civil),
    Fixed {
        local: Civil,
        offset_microseconds: i64,
    },
    TzinfoException(&'static str),
}

pub fn shanghai_local(zone: &Zone, at: &At) -> TzResult<Option<Civil>> {
    match at {
        At::NotDatetime | At::Naive | At::OffsetNone => Ok(None),
        At::TzinfoException(name) => Err(TimeError::OracleBoundary(name)),
        At::Shanghai(local) => {
            local.epoch_seconds()?;
            zone.local_offset(*local)?;
            Ok(Some(*local))
        }
        At::Fixed {
            local,
            offset_microseconds,
        } => {
            if !(-86_399_999_999..=86_399_999_999).contains(offset_microseconds) {
                return Err(TimeError::ValueError);
            }
            let wall = local
                .epoch_seconds()?
                .checked_mul(1_000_000)
                .and_then(|value| value.checked_add(i64::from(local.microsecond)))
                .ok_or(TimeError::OverflowError)?;
            let utc = wall
                .checked_sub(*offset_microseconds)
                .ok_or(TimeError::OverflowError)?;
            zone.to_local(Civil::from_epoch(
                utc.div_euclid(1_000_000),
                utc.rem_euclid(1_000_000) as u32,
                false,
            )?)
            .map(Some)
        }
    }
}

pub fn is_peak(zone: &Zone, at: &At) -> TzResult<Option<bool>> {
    let Some(local) = shanghai_local(zone, at)? else {
        return Ok(None);
    };
    Ok(Some(
        local.weekday()? < 5 && ((9..12).contains(&local.hour) || (14..18).contains(&local.hour)),
    ))
}

#[cfg(test)]
mod tests {
    use super::*;
    use sha2::{Digest, Sha256};

    fn civil(
        year: i32,
        month: u8,
        day: u8,
        hour: u8,
        minute: u8,
        second: u8,
        microsecond: u32,
    ) -> Civil {
        Civil {
            year,
            month,
            day,
            hour,
            minute,
            second,
            microsecond,
            fold: false,
        }
    }

    fn hex(bytes: &[u8]) -> String {
        let mut out = String::with_capacity(bytes.len() * 2);
        for byte in bytes {
            out.push_str(&format!("{byte:02x}"));
        }
        out
    }

    #[test]
    fn embedded_resource_identity_and_structure_match_pin() {
        assert_eq!(EMBEDDED_ASIA_SHANGHAI.len(), 561);
        assert_eq!(
            hex(&Sha256::digest(EMBEDDED_ASIA_SHANGHAI)),
            ASIA_SHANGHAI_SHA256
        );
        let zone = Zone::embedded().unwrap();
        assert_eq!(zone.block.transitions.len(), 29);
        assert_eq!(zone.block.transitions[0].utc, -2_177_481_943);
        assert_eq!(zone.block.transitions[28].utc, 684_867_600);
        assert_eq!(zone.block.types.len(), 3);
        assert_eq!(zone.footer, "CST-8");
        assert_eq!(zone.footer_offset, 28_800);
    }

    #[test]
    fn transitions_include_1986_1991_dst_and_roundtrip() {
        let zone = Zone::embedded().unwrap();
        assert_eq!(zone.offset_at(515_527_199), 28_800);
        assert_eq!(zone.offset_at(515_527_200), 32_400);
        assert_eq!(zone.offset_at(684_867_599), 32_400);
        assert_eq!(zone.offset_at(684_867_600), 28_800);
        assert_eq!(zone.offset_at(684_867_601), 28_800);
        for transition in &zone.block.transitions {
            for delta in [-1, 0, 1] {
                let utc_second = transition.utc + delta;
                let utc = Civil::from_epoch(utc_second, 0, false).unwrap();
                let local = zone.to_local(utc).unwrap();
                let offset = zone.local_offset(local).unwrap();
                assert_eq!(
                    local.epoch_seconds().unwrap() - i64::from(offset),
                    utc_second
                );
            }
        }
    }

    #[test]
    fn peak_windows_are_half_open_weekday_windows() {
        let zone = Zone::embedded().unwrap();
        for (hour, minute, second, microsecond, expected) in [
            (8, 59, 59, 999_999, false),
            (9, 0, 0, 0, true),
            (11, 59, 59, 999_999, true),
            (12, 0, 0, 0, false),
            (13, 59, 59, 999_999, false),
            (14, 0, 0, 0, true),
            (17, 59, 59, 999_999, true),
            (18, 0, 0, 0, false),
        ] {
            let local = civil(2026, 11, 9, hour, minute, second, microsecond);
            assert_eq!(
                is_peak(&zone, &At::Shanghai(local)).unwrap(),
                Some(expected),
                "{hour}:{minute}:{second}.{microsecond}"
            );
        }
        let saturday = civil(2026, 11, 7, 10, 0, 0, 0);
        assert_eq!(
            is_peak(&zone, &At::Shanghai(saturday)).unwrap(),
            Some(false)
        );
        assert_eq!(is_peak(&zone, &At::Naive).unwrap(), None);
        assert_eq!(is_peak(&zone, &At::NotDatetime).unwrap(), None);
    }

    #[test]
    fn fixed_offset_input_is_converted_to_shanghai() {
        let zone = Zone::embedded().unwrap();
        let utc_0100 = civil(2026, 11, 9, 1, 0, 0, 0);
        assert_eq!(
            is_peak(
                &zone,
                &At::Fixed {
                    local: utc_0100,
                    offset_microseconds: 0,
                },
            )
            .unwrap(),
            Some(true)
        );
        let plus_nine_1000 = civil(2026, 11, 9, 10, 0, 0, 0);
        assert_eq!(
            is_peak(
                &zone,
                &At::Fixed {
                    local: plus_nine_1000,
                    offset_microseconds: 9 * 3_600 * 1_000_000,
                },
            )
            .unwrap(),
            Some(true)
        );
    }

    #[test]
    fn malformed_inputs_and_historical_gap_are_fail_closed_or_deterministic() {
        assert!(matches!(
            Zone::parse(b""),
            Err(TimeError::Tzif("truncated"))
        ));
        let mut bad_magic = EMBEDDED_ASIA_SHANGHAI.to_vec();
        bad_magic[..4].copy_from_slice(b"BAD!");
        assert!(matches!(
            Zone::parse(&bad_magic),
            Err(TimeError::Tzif("magic"))
        ));
        let mut v1_only = EMBEDDED_ASIA_SHANGHAI.to_vec();
        v1_only[4] = 0;
        assert!(matches!(
            Zone::parse(&v1_only),
            Err(TimeError::Tzif("resource_requires_v2_plus"))
        ));

        let mut v4_fixed = EMBEDDED_ASIA_SHANGHAI.to_vec();
        v4_fixed[4] = b'4';
        let first_block_len = 29 * 5 + 3 * 6 + 12;
        v4_fixed[44 + first_block_len + 4] = b'4';
        assert!(Zone::parse(&v4_fixed).is_ok());

        let zone = Zone::embedded().unwrap();
        let mut gap_fold0 = civil(1986, 5, 4, 2, 30, 0, 0);
        assert_eq!(zone.local_offset(gap_fold0).unwrap(), 28_800);
        gap_fold0.fold = true;
        assert_eq!(zone.local_offset(gap_fold0).unwrap(), 32_400);
    }

    #[test]
    fn dst_footer_is_fail_closed() {
        let fixed = b"\nCST-8\n";
        assert!(EMBEDDED_ASIA_SHANGHAI.ends_with(fixed));
        let mut raw = EMBEDDED_ASIA_SHANGHAI[..EMBEDDED_ASIA_SHANGHAI.len() - fixed.len()].to_vec();
        raw.extend_from_slice(b"\nCST-8CDT,M3.2.0/2,M11.1.0/2\n");
        assert!(matches!(
            Zone::parse(&raw),
            Err(TimeError::Tzif("unsupported_footer"))
        ));
    }
}
