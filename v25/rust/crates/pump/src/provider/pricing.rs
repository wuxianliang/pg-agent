use std::str::FromStr;

use bigdecimal::num_bigint::BigInt;

use crate::provider::pydecimal::{DecError, PyCtx, PyDec};
use crate::provider::request::MODEL;
use crate::provider::tz::{At, Zone, is_peak};
use crate::types::ExactInteger;

pub const PRICING_REVISION: &str = "deepseek-2026-09-29";
pub type PricingInstant = At;

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum UsageCount {
    Exact(ExactInteger),
    Invalid,
}

impl UsageCount {
    fn non_negative_pydec(&self) -> Option<PyDec> {
        let Self::Exact(value) = self else {
            return None;
        };
        let decimal = value.decimal();
        if decimal.starts_with('-') {
            return None;
        }
        BigInt::from_str(&decimal).ok().map(PyDec::from_int)
    }
}

impl From<ExactInteger> for UsageCount {
    fn from(value: ExactInteger) -> Self {
        Self::Exact(value)
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Usage {
    pub prompt_tokens: UsageCount,
    pub prompt_cache_hit_tokens: Option<UsageCount>,
    pub prompt_cache_miss_tokens: Option<UsageCount>,
    pub completion_tokens: UsageCount,
}

pub fn decimal_quantize_case(input: &str) -> Result<String, DecError> {
    let value = PyDec::from_decimal_str(input)?;
    PyCtx::quantize_e12_half_up(&value).map(|value| value.to_sci_string())
}

fn count_from_string(input: &str) -> Result<PyDec, DecError> {
    if input.is_empty() || !input.bytes().all(|byte| byte.is_ascii_digit()) {
        return Err(DecError::UnsupportedInput);
    }
    BigInt::from_str(input)
        .map(PyDec::from_int)
        .map_err(|_| DecError::UnsupportedInput)
}

fn rate(input: &str) -> PyDec {
    PyDec::from_decimal_str(input).expect("static finite rate")
}

fn cost_string(peak: bool, hit: &PyDec, miss: &PyDec, output: &PyDec) -> Result<String, DecError> {
    let (miss_rate, hit_rate, output_rate) = if peak {
        (rate("0.00000030"), rate("0.000000006"), rate("0.00000120"))
    } else {
        (rate("0.00000015"), rate("0.000000003"), rate("0.00000060"))
    };
    let miss_cost = PyCtx::mul(miss, &miss_rate)?;
    let hit_cost = PyCtx::mul(hit, &hit_rate)?;
    let subtotal = PyCtx::add(&miss_cost, &hit_cost)?;
    let output_cost = PyCtx::mul(output, &output_rate)?;
    let cost = PyCtx::add(&subtotal, &output_cost)?;
    PyCtx::quantize_e12_half_up(&cost).map(|value| value.to_sci_string())
}

pub fn price_arithmetic(
    peak: bool,
    hit: &str,
    miss: &str,
    output: &str,
) -> Result<String, DecError> {
    let hit = count_from_string(hit)?;
    let miss = count_from_string(miss)?;
    let output = count_from_string(output)?;
    cost_string(peak, &hit, &miss, &output)
}

pub fn adapter_price(model: &str, usage: &Usage, at: &PricingInstant) -> Option<String> {
    if model != MODEL {
        return None;
    }
    let prompt = usage.prompt_tokens.non_negative_pydec()?;
    let completion = usage.completion_tokens.non_negative_pydec()?;
    let hit = usage
        .prompt_cache_hit_tokens
        .as_ref()
        .and_then(UsageCount::non_negative_pydec);
    let miss = usage
        .prompt_cache_miss_tokens
        .as_ref()
        .and_then(UsageCount::non_negative_pydec);
    let (hit, miss) = if let (Some(hit), Some(miss)) = (hit, miss) {
        (hit, miss)
    } else {
        (PyDec::from_int(BigInt::from(0)), prompt)
    };
    let zone = Zone::embedded().ok()?;
    let peak = is_peak(&zone, at).ok()??;
    cost_string(peak, &hit, &miss, &completion).ok()
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::provider::tz::Civil;

    const PRICING_VECTORS: &str = include_str!("../../../../../vectors/v5/provider/pricing.json");
    const CONTROLS: &str = include_str!("../../../../../tests/fixtures/c1_controls.json");

    fn civil(year: i32, month: u8, day: u8, hour: u8, minute: u8, second: u8) -> Civil {
        Civil {
            year,
            month,
            day,
            hour,
            minute,
            second,
            microsecond: 0,
            fold: false,
        }
    }

    fn utc_at(local: Civil) -> PricingInstant {
        At::Fixed {
            local,
            offset_microseconds: 0,
        }
    }

    fn exact(value: &str) -> UsageCount {
        UsageCount::Exact(ExactInteger::parse(value).expect("exact integer"))
    }

    fn make_usage(
        prompt: &str,
        hit: Option<UsageCount>,
        miss: Option<UsageCount>,
        output: &str,
    ) -> Usage {
        Usage {
            prompt_tokens: exact(prompt),
            prompt_cache_hit_tokens: hit,
            prompt_cache_miss_tokens: miss,
            completion_tokens: exact(output),
        }
    }

    fn error_text(error: DecError) -> String {
        format!("ERR:{error:?}")
    }

    fn parse_aware_iso(text: &str) -> PricingInstant {
        let offset = &text[text.len() - 6..];
        let main = &text[..text.len() - 6];
        let sign = if offset.starts_with('-') {
            -1_i64
        } else {
            1_i64
        };
        let offset_hour: i64 = offset[1..3].parse().unwrap();
        let offset_minute: i64 = offset[4..6].parse().unwrap();
        let offset_microseconds = sign * (offset_hour * 3_600 + offset_minute * 60) * 1_000_000;
        let date = &main[..10];
        let time = &main[11..];
        let mut date_parts = date.split('-');
        let time_clock = time.split('.').next().unwrap();
        let mut time_parts = time_clock.split(':');
        let microsecond = if let Some((_, fraction)) = time.split_once('.') {
            let mut digits = fraction.to_owned();
            while digits.len() < 6 {
                digits.push('0');
            }
            digits[..6].parse().unwrap()
        } else {
            0
        };
        let local = Civil {
            year: date_parts.next().unwrap().parse().unwrap(),
            month: date_parts.next().unwrap().parse().unwrap(),
            day: date_parts.next().unwrap().parse().unwrap(),
            hour: time_parts.next().unwrap().parse().unwrap(),
            minute: time_parts.next().unwrap().parse().unwrap(),
            second: time_parts.next().unwrap().parse().unwrap(),
            microsecond,
            fold: false,
        };
        At::Fixed {
            local,
            offset_microseconds,
        }
    }

    fn control_count(value: &serde_json::Value) -> UsageCount {
        if !value.is_number() {
            return UsageCount::Invalid;
        }
        if let Some(value) = value.as_i64() {
            return exact(&value.to_string());
        }
        if let Some(value) = value.as_u64() {
            return exact(&value.to_string());
        }
        UsageCount::Invalid
    }

    fn control_usage(value: &serde_json::Value) -> Usage {
        Usage {
            prompt_tokens: control_count(&value["prompt_tokens"]),
            prompt_cache_hit_tokens: value.get("prompt_cache_hit_tokens").map(control_count),
            prompt_cache_miss_tokens: value.get("prompt_cache_miss_tokens").map(control_count),
            completion_tokens: control_count(&value["completion_tokens"]),
        }
    }

    #[test]
    fn all_frozen_quantize_and_price_arithmetic_vectors_match() {
        let vectors: serde_json::Value = serde_json::from_str(PRICING_VECTORS).unwrap();
        let mut quantize_count = 0;
        let mut price_count = 0;
        for case in vectors["cases"].as_array().unwrap() {
            let expected = case["expected"].as_str().unwrap();
            match case["kind"].as_str().unwrap() {
                "quantize" => {
                    quantize_count += 1;
                    let input = case["input"].as_str().unwrap();
                    let actual = decimal_quantize_case(input).unwrap_or_else(error_text);
                    assert_eq!(actual, expected, "{}", case["id"]);
                }
                "price" => {
                    price_count += 1;
                    let input = &case["input"];
                    let actual = price_arithmetic(
                        input["peak"].as_bool().unwrap(),
                        input["hit"].as_str().unwrap(),
                        input["miss"].as_str().unwrap(),
                        input["output"].as_str().unwrap(),
                    )
                    .unwrap_or_else(error_text);
                    assert_eq!(actual, expected, "{}", case["id"]);
                }
                kind => panic!("unknown pricing vector kind {kind}"),
            }
        }
        assert_eq!(quantize_count, 21);
        assert_eq!(price_count, 15);
    }

    #[test]
    fn low_level_count_validation_is_fail_closed() {
        for input in ["", "-1", "+1", "1.0", "true"] {
            assert_eq!(
                price_arithmetic(false, input, "0", "0"),
                Err(DecError::UnsupportedInput),
                "{input}"
            );
        }
        assert_eq!(
            decimal_quantize_case("NaN"),
            Err(DecError::UnsupportedInput)
        );
    }

    #[test]
    fn adapter_price_uses_embedded_peak_timezone() {
        let usage = make_usage("1", Some(exact("0")), Some(exact("1")), "0");
        let peak = adapter_price(MODEL, &usage, &utc_at(civil(2026, 1, 5, 1, 0, 0)));
        assert_eq!(peak.as_deref(), Some("3.00000E-7"));
        let off_peak = adapter_price(MODEL, &usage, &utc_at(civil(2026, 1, 5, 0, 0, 0)));
        assert_eq!(off_peak.as_deref(), Some("1.50000E-7"));
        let weekend = adapter_price(MODEL, &usage, &utc_at(civil(2026, 1, 3, 2, 0, 0)));
        assert_eq!(weekend.as_deref(), Some("1.50000E-7"));
    }

    #[test]
    fn adapter_price_falls_back_to_hit_zero_miss_prompt() {
        let usage = make_usage("3", None, None, "2");
        let at = utc_at(civil(2026, 1, 5, 1, 0, 0));
        assert_eq!(
            adapter_price(MODEL, &usage, &at).as_deref(),
            Some("0.000003300000")
        );

        let invalid_miss = make_usage("1", Some(exact("0")), Some(UsageCount::Invalid), "0");
        assert_eq!(
            adapter_price(MODEL, &invalid_miss, &at).as_deref(),
            Some("3.00000E-7")
        );
        let negative_miss = make_usage("1", Some(exact("0")), Some(exact("-1")), "0");
        assert_eq!(
            adapter_price(MODEL, &negative_miss, &at).as_deref(),
            Some("3.00000E-7")
        );
    }

    #[test]
    fn adapter_price_maps_invalid_inputs_and_invalid_operation_to_none() {
        let at = utc_at(civil(2026, 1, 5, 1, 0, 0));
        let valid = make_usage("1", Some(exact("0")), Some(exact("1")), "0");
        assert_eq!(adapter_price("other", &valid, &at), None);
        assert_eq!(adapter_price(MODEL, &valid, &At::Naive), None);
        assert_eq!(adapter_price(MODEL, &valid, &At::NotDatetime), None);

        let negative_prompt = make_usage("-1", Some(exact("0")), Some(exact("1")), "0");
        assert_eq!(adapter_price(MODEL, &negative_prompt, &at), None);
        let invalid_prompt = Usage {
            prompt_tokens: UsageCount::Invalid,
            ..valid.clone()
        };
        assert_eq!(adapter_price(MODEL, &invalid_prompt, &at), None);

        let huge = make_usage(
            "9999999999999999999999999999",
            Some(exact("0")),
            Some(exact("9999999999999999999999999999")),
            "0",
        );
        assert_eq!(adapter_price(MODEL, &huge, &at), None);
    }

    #[test]
    fn adapter_price_maps_datetime_overflow_to_none() {
        let usage = make_usage("1", Some(exact("0")), Some(exact("1")), "0");
        let farthest = utc_at(civil(9999, 12, 31, 23, 59, 59));
        assert_eq!(adapter_price(MODEL, &usage, &farthest), None);
    }

    #[test]
    fn all_86_synthetic_adapter_price_controls_match() {
        let controls: serde_json::Value = serde_json::from_str(CONTROLS).unwrap();
        let mut count = 0;
        for case in controls["cases"].as_array().unwrap() {
            if case["kind"] != "adapter_price" {
                continue;
            }
            count += 1;
            let input = &case["input"];
            let at_input = &input["at"];
            let at = match at_input["kind"].as_str().unwrap() {
                "aware_iso" => parse_aware_iso(at_input["value"].as_str().unwrap()),
                "naive_iso" => At::Naive,
                "non_datetime" => At::NotDatetime,
                kind => panic!("unknown control instant kind {kind}"),
            };
            let usage = control_usage(&input["usage"]);
            let actual = adapter_price(input["model"].as_str().unwrap(), &usage, &at);
            let expected = case["expect"]["value"].as_str();
            assert_eq!(actual.as_deref(), expected, "{}", case["id"]);
        }
        assert_eq!(count, 86);
    }

    #[test]
    fn all_low_level_decimal_controls_match() {
        let controls: serde_json::Value = serde_json::from_str(CONTROLS).unwrap();
        let mut quantize_count = 0;
        let mut price_count = 0;
        for case in controls["cases"].as_array().unwrap() {
            match case["kind"].as_str().unwrap_or_default() {
                "decimal_quantize" => {
                    quantize_count += 1;
                    let expected = case["expect"]["value"].as_str().unwrap();
                    let actual = decimal_quantize_case(case["input"].as_str().unwrap())
                        .unwrap_or_else(error_text);
                    assert_eq!(actual, expected, "{}", case["id"]);
                }
                "price_arithmetic" => {
                    price_count += 1;
                    let expected = case["expect"]["value"].as_str().unwrap();
                    let input = &case["input"];
                    let actual = if let (Some(hit), Some(miss), Some(output)) = (
                        input["hit"].as_str(),
                        input["miss"].as_str(),
                        input["output"].as_str(),
                    ) {
                        price_arithmetic(input["peak"].as_bool().unwrap(), hit, miss, output)
                            .unwrap_or_else(error_text)
                    } else {
                        error_text(DecError::UnsupportedInput)
                    };
                    assert_eq!(actual, expected, "{}", case["id"]);
                }
                _ => {}
            }
        }
        assert_eq!((quantize_count, price_count), (2, 2));
    }
}
