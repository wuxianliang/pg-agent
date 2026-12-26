use bigdecimal::num_bigint::{BigInt, Sign};
use bigdecimal::{BigDecimal, Signed};
use std::str::FromStr;

pub const PYTHON_PRECISION: usize = 28;
pub const QUANTIZE_E12_SCALE: i64 = 12;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum DecError {
    InvalidOperation,
    UnsupportedInput,
}

type DecResult<T> = Result<T, DecError>;

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct PyDec {
    negative: bool,
    magnitude: BigDecimal,
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct PyCtx;

fn pow10(count: u64) -> DecResult<BigInt> {
    let count = u32::try_from(count).map_err(|_| DecError::InvalidOperation)?;
    Ok(BigInt::from(10u8).pow(count))
}

fn increment_digits(digits: &mut String) {
    let mut bytes = digits.as_bytes().to_vec();
    for index in (0..bytes.len()).rev() {
        if bytes[index] != b'9' {
            bytes[index] += 1;
            *digits = String::from_utf8(bytes).expect("ascii digits");
            return;
        }
        bytes[index] = b'0';
    }
    bytes.insert(0, b'1');
    *digits = String::from_utf8(bytes).expect("ascii digits");
}

fn bigint_from_digits(digits: &str) -> DecResult<BigInt> {
    BigInt::from_str(digits).map_err(|_| DecError::UnsupportedInput)
}

fn checked_scale(scale: i64, delta: i64) -> DecResult<i64> {
    scale.checked_add(delta).ok_or(DecError::InvalidOperation)
}

impl PyDec {
    fn from_coefficient(coefficient: BigInt, scale: i64, negative: bool) -> Self {
        let coefficient = if coefficient.sign() == Sign::Minus {
            -coefficient
        } else {
            coefficient
        };
        Self {
            negative,
            magnitude: BigDecimal::new(coefficient, scale),
        }
    }

    fn parts(&self) -> (BigInt, i64) {
        let (coefficient, scale) = self.magnitude.as_bigint_and_exponent();
        if coefficient.sign() == Sign::Minus {
            (-coefficient, scale)
        } else {
            (coefficient, scale)
        }
    }

    pub fn from_int(value: impl Into<BigInt>) -> Self {
        let value = value.into();
        let negative = value.sign() == Sign::Minus;
        Self::from_coefficient(value, 0, negative)
    }

    pub fn from_decimal_str(input: &str) -> DecResult<Self> {
        let text = input.trim();
        if text.is_empty() {
            return Err(DecError::UnsupportedInput);
        }
        let (negative, unsigned) = if let Some(rest) = text.strip_prefix('-') {
            (true, rest)
        } else if let Some(rest) = text.strip_prefix('+') {
            (false, rest)
        } else {
            (false, text)
        };
        let lowered = unsigned.to_ascii_lowercase();
        if lowered.starts_with("nan")
            || lowered.starts_with("snan")
            || lowered == "inf"
            || lowered == "infinity"
        {
            return Err(DecError::UnsupportedInput);
        }

        let mut exponent_mark = None;
        for (index, byte) in unsigned.bytes().enumerate() {
            if matches!(byte, b'e' | b'E') {
                if exponent_mark.is_some() {
                    return Err(DecError::UnsupportedInput);
                }
                exponent_mark = Some(index);
            }
        }
        let (mantissa, exponent_text) = if let Some(index) = exponent_mark {
            (&unsigned[..index], &unsigned[index + 1..])
        } else {
            (unsigned, "")
        };
        if mantissa.is_empty() {
            return Err(DecError::UnsupportedInput);
        }
        let exponent_value = if exponent_mark.is_some() {
            if exponent_text.is_empty() {
                return Err(DecError::UnsupportedInput);
            }
            let digits = exponent_text
                .strip_prefix(['-', '+'])
                .unwrap_or(exponent_text);
            if digits.is_empty() || !digits.bytes().all(|byte| byte.is_ascii_digit()) {
                return Err(DecError::UnsupportedInput);
            }
            exponent_text
                .parse::<i128>()
                .map_err(|_| DecError::UnsupportedInput)?
        } else {
            0
        };

        if mantissa.bytes().filter(|byte| *byte == b'.').count() > 1 {
            return Err(DecError::UnsupportedInput);
        }
        let (integer, fraction) = if let Some(dot) = mantissa.find('.') {
            (&mantissa[..dot], &mantissa[dot + 1..])
        } else {
            (mantissa, "")
        };
        if integer.len() + fraction.len() == 0
            || !integer.bytes().all(|byte| byte.is_ascii_digit())
            || !fraction.bytes().all(|byte| byte.is_ascii_digit())
        {
            return Err(DecError::UnsupportedInput);
        }
        let mut coefficient_text = String::with_capacity(integer.len() + fraction.len());
        coefficient_text.push_str(integer);
        coefficient_text.push_str(fraction);
        if coefficient_text.is_empty() || !coefficient_text.bytes().any(|byte| byte != b'0') {
            coefficient_text = "0".to_owned();
        }
        let coefficient = bigint_from_digits(&coefficient_text)?;
        let scale = i128::from(fraction.len() as u64)
            .checked_sub(exponent_value)
            .ok_or(DecError::UnsupportedInput)?;
        let scale = i64::try_from(scale).map_err(|_| DecError::UnsupportedInput)?;
        Ok(Self::from_coefficient(coefficient, scale, negative))
    }

    pub fn is_zero(&self) -> bool {
        self.parts().0.sign() == Sign::NoSign
    }

    pub fn is_negative(&self) -> bool {
        self.negative
    }

    pub fn is_negative_zero(&self) -> bool {
        self.negative && self.is_zero()
    }

    pub fn scale(&self) -> i64 {
        self.parts().1
    }

    pub fn to_sci_string(&self) -> String {
        let sign = if self.negative { "-" } else { "" };
        let (coefficient, scale) = self.parts();
        let digits = coefficient.to_string();
        let exponent = -i128::from(scale);
        let adjusted = if coefficient.sign() == Sign::NoSign {
            exponent
        } else {
            exponent + digits.len() as i128 - 1
        };
        if exponent <= 0 && adjusted >= -6 {
            if scale == 0 {
                return format!("{sign}{digits}");
            }
            let scale = scale as usize;
            if digits.len() > scale {
                let split = digits.len() - scale;
                return format!("{sign}{}.{}", &digits[..split], &digits[split..]);
            }
            return format!("{sign}0.{}{digits}", "0".repeat(scale - digits.len()));
        }
        let mantissa = if digits.len() == 1 {
            digits
        } else {
            format!("{}.{}", &digits[..1], &digits[1..])
        };
        if adjusted >= 0 {
            format!("{sign}{mantissa}E+{adjusted}")
        } else {
            format!("{sign}{mantissa}E{adjusted}")
        }
    }
}

fn finish_context(magnitude: BigDecimal, negative: bool) -> DecResult<PyDec> {
    let (coefficient, scale) = magnitude.as_bigint_and_exponent();
    if coefficient.sign() == Sign::NoSign {
        return Ok(PyDec::from_coefficient(coefficient, scale, negative));
    }
    let digits = coefficient.abs().to_string();
    if digits.len() <= PYTHON_PRECISION {
        return Ok(PyDec::from_coefficient(coefficient, scale, negative));
    }

    let drop_count = digits.len() - PYTHON_PRECISION;
    let mut kept = digits[..PYTHON_PRECISION].to_owned();
    let dropped = &digits[PYTHON_PRECISION..];
    let first = dropped.as_bytes()[0];
    let exact_half = first == b'5' && dropped[1..].bytes().all(|byte| byte == b'0');
    let round_up = first > b'5'
        || (first == b'5' && (!exact_half || kept.as_bytes()[PYTHON_PRECISION - 1] % 2 == 1));
    if round_up {
        increment_digits(&mut kept);
    }
    let mut new_scale = checked_scale(scale, -(drop_count as i64))?;
    if kept.len() > PYTHON_PRECISION {
        if !kept.ends_with('0') {
            return Err(DecError::InvalidOperation);
        }
        kept.pop();
        new_scale = checked_scale(new_scale, -1)?;
    }
    let coefficient = bigint_from_digits(&kept).map_err(|_| DecError::InvalidOperation)?;
    Ok(PyDec::from_coefficient(coefficient, new_scale, negative))
}

fn signed_parts(value: &PyDec) -> (BigInt, i64) {
    let (coefficient, scale) = value.parts();
    if value.negative {
        (-coefficient, scale)
    } else {
        (coefficient, scale)
    }
}

fn aligned_coefficient(coefficient: &BigInt, scale: i64, target_scale: i64) -> DecResult<BigInt> {
    if scale == target_scale {
        return Ok(coefficient.clone());
    }
    let diff = target_scale
        .checked_sub(scale)
        .ok_or(DecError::InvalidOperation)?;
    if diff < 0 {
        return Err(DecError::InvalidOperation);
    }
    Ok(coefficient * pow10(diff as u64)?)
}

impl PyCtx {
    pub fn mul(left: &PyDec, right: &PyDec) -> DecResult<PyDec> {
        let (left_coefficient, left_scale) = left.parts();
        let (right_coefficient, right_scale) = right.parts();
        let scale = checked_scale(left_scale, right_scale)?;
        let magnitude = BigDecimal::new(left_coefficient * right_coefficient, scale);
        finish_context(magnitude, left.negative ^ right.negative)
    }

    pub fn add(left: &PyDec, right: &PyDec) -> DecResult<PyDec> {
        let (left_coefficient, left_scale) = signed_parts(left);
        let (right_coefficient, right_scale) = signed_parts(right);
        let target_scale = left_scale.max(right_scale);
        let left_coefficient = aligned_coefficient(&left_coefficient, left_scale, target_scale)?;
        let right_coefficient = aligned_coefficient(&right_coefficient, right_scale, target_scale)?;
        let sum = left_coefficient + right_coefficient;
        let negative = if sum.sign() == Sign::NoSign {
            left.negative && right.negative
        } else {
            sum.sign() == Sign::Minus
        };
        let coefficient = if sum.sign() == Sign::Minus { -sum } else { sum };
        finish_context(BigDecimal::new(coefficient, target_scale), negative)
    }

    pub fn quantize_e12_half_up(input: &PyDec) -> DecResult<PyDec> {
        let (coefficient, scale) = input.parts();
        if coefficient.sign() == Sign::NoSign {
            return Ok(PyDec::from_coefficient(
                coefficient,
                QUANTIZE_E12_SCALE,
                input.negative,
            ));
        }
        let digits = coefficient.to_string();
        let quantized = match scale.cmp(&QUANTIZE_E12_SCALE) {
            std::cmp::Ordering::Equal => digits.clone(),
            std::cmp::Ordering::Less => {
                let zeros = QUANTIZE_E12_SCALE
                    .checked_sub(scale)
                    .ok_or(DecError::InvalidOperation)?;
                let zeros = usize::try_from(zeros).map_err(|_| DecError::InvalidOperation)?;
                if digits
                    .len()
                    .checked_add(zeros)
                    .is_none_or(|total| total > PYTHON_PRECISION)
                {
                    return Err(DecError::InvalidOperation);
                }
                let mut out = digits.clone();
                out.push_str(&"0".repeat(zeros));
                out
            }
            std::cmp::Ordering::Greater => {
                let drop_count = scale
                    .checked_sub(QUANTIZE_E12_SCALE)
                    .ok_or(DecError::InvalidOperation)?;
                let drop_count =
                    usize::try_from(drop_count).map_err(|_| DecError::InvalidOperation)?;
                let digit_len = digits.len();
                let (mut kept, round_digit) = if drop_count < digit_len {
                    (
                        digits[..digit_len - drop_count].to_owned(),
                        digits.as_bytes()[digit_len - drop_count],
                    )
                } else if drop_count == digit_len {
                    ("0".to_owned(), digits.as_bytes()[0])
                } else {
                    ("0".to_owned(), b'0')
                };
                if round_digit >= b'5' {
                    increment_digits(&mut kept);
                }
                kept
            }
        };
        let coefficient = bigint_from_digits(&quantized).map_err(|_| DecError::InvalidOperation)?;
        if coefficient.sign() != Sign::NoSign
            && coefficient.abs().to_string().len() > PYTHON_PRECISION
        {
            return Err(DecError::InvalidOperation);
        }
        Ok(PyDec::from_coefficient(
            coefficient,
            QUANTIZE_E12_SCALE,
            input.negative,
        ))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn parse(input: &str) -> PyDec {
        PyDec::from_decimal_str(input).unwrap()
    }

    #[test]
    fn scientific_string_matches_python_decimal_shape() {
        for (input, expected) in [
            ("0", "0"),
            ("-0", "-0"),
            ("0.0", "0.0"),
            ("0.000000", "0.000000"),
            ("0E-12", "0E-12"),
            ("-0E-12", "-0E-12"),
            ("0E+3", "0E+3"),
            ("1E+3", "1E+3"),
            ("123E+3", "1.23E+5"),
            ("123E-3", "0.123"),
            ("1E-6", "0.000001"),
            ("1E-7", "1E-7"),
            ("0.000001000000", "0.000001000000"),
            ("0.000000100000", "1.00000E-7"),
        ] {
            assert_eq!(parse(input).to_sci_string(), expected, "{input}");
        }
    }

    #[test]
    fn quantize_e12_matches_frozen_decimal_cases() {
        for (input, expected) in [
            ("0", "0E-12"),
            ("-0", "-0E-12"),
            ("0.0000000000004", "0E-12"),
            ("0.0000000000005", "1E-12"),
            ("-0.0000000000005", "-1E-12"),
            ("0.0000000000004999999999999999", "0E-12"),
            ("0.0000000000005000000000000001", "1E-12"),
            ("0.000000000001", "1E-12"),
            ("-0.0000000000015", "-2E-12"),
            ("0.000000100000", "1.00000E-7"),
            ("0.000001000000", "0.000001000000"),
            ("0.0000009999994", "9.99999E-7"),
            ("1.0000000000005", "1.000000000001"),
            ("-1.0000000000005", "-1.000000000001"),
            ("1.234567890123456789012345678901", "1.234567890123"),
            (
                "9999999999999999.9999999999994",
                "9999999999999999.999999999999",
            ),
            ("1E-100", "0E-12"),
            ("-1E-100", "-0E-12"),
        ] {
            assert_eq!(
                PyCtx::quantize_e12_half_up(&parse(input))
                    .unwrap()
                    .to_sci_string(),
                expected,
                "{input}"
            );
        }
    }

    #[test]
    fn quantize_e12_reports_python_invalid_operation() {
        for input in [
            "9999999999999999.9999999999995",
            "9999999999999999999999999999",
            "1E+100",
        ] {
            assert_eq!(
                PyCtx::quantize_e12_half_up(&parse(input)),
                Err(DecError::InvalidOperation),
                "{input}"
            );
        }
    }

    #[test]
    fn signed_zero_addition_rules_are_python_rules() {
        let pos_zero = parse("0.00");
        let neg_zero = parse("-0.0");
        assert!(!PyCtx::add(&pos_zero, &neg_zero).unwrap().is_negative_zero());
        assert!(PyCtx::add(&neg_zero, &neg_zero).unwrap().is_negative_zero());
        assert!(
            !PyCtx::add(&parse("1.00"), &parse("-1.0"))
                .unwrap()
                .is_negative_zero()
        );
        assert_eq!(
            PyCtx::add(&pos_zero, &neg_zero).unwrap().to_sci_string(),
            "0.00"
        );
    }

    #[test]
    fn multiplication_rounds_half_even_at_precision_28() {
        for (input, expected) in [
            (
                "1.0000000000000000000000000005",
                "1.000000000000000000000000000",
            ),
            (
                "1.0000000000000000000000000015",
                "1.000000000000000000000000002",
            ),
        ] {
            let result = PyCtx::mul(&parse(input), &parse("1")).unwrap();
            assert_eq!(result.to_sci_string(), expected);
        }
    }

    #[test]
    fn multiplication_preserves_negative_zero() {
        let result = PyCtx::mul(&parse("-0.00"), &parse("0.0")).unwrap();
        assert!(result.is_negative_zero());
        assert_eq!(result.to_sci_string(), "-0.000");
    }

    #[test]
    fn addition_carry_rounding_matches_python_precision() {
        assert_eq!(
            PyCtx::add(&parse("999999999999999999999999999.95"), &parse("0"),)
                .unwrap()
                .to_sci_string(),
            "1000000000000000000000000000"
        );
        assert_eq!(
            PyCtx::add(&parse("9999999999999999999999999999"), &parse("1"),)
                .unwrap()
                .to_sci_string(),
            "1.000000000000000000000000000E+28"
        );
    }

    #[test]
    fn quantize_precision_boundary_and_zero_exponent() {
        assert_eq!(
            PyCtx::quantize_e12_half_up(&parse("1E+15"))
                .unwrap()
                .to_sci_string(),
            "1000000000000000.000000000000"
        );
        assert_eq!(
            PyCtx::quantize_e12_half_up(&parse("1E+16")),
            Err(DecError::InvalidOperation)
        );
        assert_eq!(
            PyCtx::quantize_e12_half_up(&parse("0E+100"))
                .unwrap()
                .to_sci_string(),
            "0E-12"
        );
    }

    #[test]
    fn unsupported_and_non_finite_inputs_fail_closed() {
        assert_eq!(
            PyDec::from_decimal_str("1E-170141183460469231731687303715884105728"),
            Err(DecError::UnsupportedInput)
        );
        for input in ["", "NaN", "Infinity", "1_000", ".", "1e", "1.2.3"] {
            assert_eq!(
                PyDec::from_decimal_str(input),
                Err(DecError::UnsupportedInput),
                "{input}"
            );
        }
    }
}
