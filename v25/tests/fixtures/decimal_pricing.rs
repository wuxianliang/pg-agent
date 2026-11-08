use bigdecimal::{BigDecimal, Context, RoundingMode, Signed};
use bigdecimal::num_bigint::Sign;
use std::num::NonZeroU64;
use std::str::FromStr;

fn python_string(value: &BigDecimal, negative_zero: bool) -> String {
    let (coefficient, scale) = value.as_bigint_and_exponent();
    let zero = coefficient.sign() == Sign::NoSign;
    let negative = coefficient.sign() == Sign::Minus || (zero && negative_zero);
    let digits = coefficient.abs().to_string();
    let sign = if negative { "-" } else { "" };
    if zero {
        return format!("{}0E-{}", sign, scale);
    }
    let adjusted = digits.len() as i64 - scale - 1;
    if scale >= 0 && adjusted >= -6 {
        if scale == 0 {
            return format!("{}{}", sign, digits);
        }
        let scale = scale as usize;
        if digits.len() > scale {
            let split = digits.len() - scale;
            format!("{}{}.{}", sign, &digits[..split], &digits[split..])
        } else {
            format!("{}0.{}{}", sign, "0".repeat(scale - digits.len()), digits)
        }
    } else {
        let mantissa = if digits.len() == 1 {
            digits
        } else {
            format!("{}.{}", &digits[..1], &digits[1..])
        };
        format!("{}{}E{}{}", sign, mantissa, if adjusted >= 0 { "+" } else { "" }, adjusted)
    }
}

fn quantize(input: &str) -> Result<String, String> {
    let negative_zero = input.starts_with('-');
    let value = BigDecimal::from_str(input).map_err(|_| "parse".to_string())?;
    let rounded = value.with_scale_round(12, RoundingMode::HalfUp);
    if rounded.digits() > 28 {
        return Err("InvalidOperation".to_string());
    }
    Ok(python_string(&rounded, negative_zero))
}

fn price(miss: &str, hit: &str, output: &str, peak: bool) -> Result<String, String> {
    let context = Context::new(NonZeroU64::new(28).unwrap(), RoundingMode::HalfEven);
    let million = BigDecimal::from(1_000_000);
    let inverse = million.inverse_with_context(&context);
    let rates = if peak { ("0.30", "0.006", "1.20") } else { ("0.15", "0.003", "0.60") };
    let miss_rate = context.multiply(&BigDecimal::from_str(rates.0).unwrap(), &inverse);
    let hit_rate = context.multiply(&BigDecimal::from_str(rates.1).unwrap(), &inverse);
    let output_rate = context.multiply(&BigDecimal::from_str(rates.2).unwrap(), &inverse);
    let miss = BigDecimal::from_str(miss).unwrap();
    let hit = BigDecimal::from_str(hit).unwrap();
    let output = BigDecimal::from_str(output).unwrap();
    let first = context.multiply(&miss, &miss_rate);
    let second = context.multiply(&hit, &hit_rate);
    let third = context.multiply(&output, &output_rate);
    let sum = context.add_refs(&first, &second);
    let cost = context.add_refs(&sum, &third);
    if cost.digits() > 28 {
        return Err("InvalidOperation".to_string());
    }
    let rounded = cost.with_scale_round(12, RoundingMode::HalfUp);
    if rounded.digits() > 28 {
        return Err("InvalidOperation".to_string());
    }
    Ok(python_string(&rounded, false))
}

fn main() {
    for line in include_str!("cases.txt").lines() {
        let fields: Vec<&str> = line.split('|').collect();
        match fields.as_slice() {
            ["Q", input] => {
                println!("Q|{}|{}", input, quantize(input).unwrap_or_else(|e| format!("ERR:{}", e)));
            }
            ["P", miss, hit, output, peak] => {
                let result = price(miss, hit, output, *peak == "true")
                    .unwrap_or_else(|e| format!("ERR:{}", e));
                println!("P|{}|{}|{}|{}|{}", miss, hit, output, peak, result);
            }
            _ => panic!("invalid fixture"),
        }
    }
}
