//! Append one step receipt through `pgagent_wasm.step_receipt_append`.
//!
//! The helper owns the table write. This module does not insert into the catalog.

use pgrx::prelude::*;
use pgrx::spi::SpiClient;

use crate::budget::Budget;

pub struct StepReceipt {
    pub step_execution_id: String,
    pub build_id: String,
    pub attestation_id: String,
    pub approval_id: String,
    pub abi_coordinate: String,
    pub input_commitment: String,
    pub output_commitment: String,
    pub fuel_limit: u64,
    pub fuel_consumed: u64,
    pub budget: Budget,
    pub outcome: String,
}

pub fn append(receipt: &StepReceipt) {
    if receipt.fuel_consumed > receipt.fuel_limit {
        pgrx::error!("fuel_consumed exceeds fuel_limit");
    }
    if receipt.outcome != "ok" && receipt.outcome != "trap" && receipt.outcome != "denied" {
        pgrx::error!("receipt outcome is not ok, trap, or denied");
    }
    let body = canonical(receipt);
    let sql = format!(
        "SELECT pgagent_wasm.step_receipt_append(decode('{}', 'hex'))",
        hex_encode(body.as_bytes())
    );
    let response = Spi::connect_mut(|client| one_bytea(client, &sql)).unwrap_or_else(|err| {
        pgrx::error!("step_receipt_append failed: {err}");
    });
    let text = String::from_utf8(response).unwrap_or_else(|_| {
        pgrx::error!("step_receipt_append returned non-UTF-8");
    });
    if !text.contains("\"disposition\":\"committed\"") {
        pgrx::error!("step_receipt_append did not commit");
    }
}

fn canonical(receipt: &StepReceipt) -> String {
    let budget = format!(
        "{{\"depth\":{},\"fuel\":{},\"input_bytes\":{},\"memory_bytes\":{},\"output_bytes\":{},\"table_elements\":{}}}",
        receipt.budget.depth,
        receipt.budget.fuel,
        receipt.budget.input_bytes,
        receipt.budget.memory_bytes,
        receipt.budget.output_bytes,
        receipt.budget.table_elements
    );
    format!(
        "{{\"abi_coordinate\":{},\"approval_id\":{},\"attestation_id\":{},\"budget\":{},\"build_id\":{},\"fuel_consumed\":{},\"fuel_limit\":{},\"input_commitment\":{},\"outcome\":{},\"output_commitment\":{},\"step_execution_id\":{},\"v\":1}}",
        json_string(&receipt.abi_coordinate),
        json_string(&receipt.approval_id),
        json_string(&receipt.attestation_id),
        budget,
        json_string(&receipt.build_id),
        receipt.fuel_consumed,
        receipt.fuel_limit,
        json_string(&receipt.input_commitment),
        json_string(&receipt.outcome),
        json_string(&receipt.output_commitment),
        json_string(&receipt.step_execution_id)
    )
}

fn one_bytea(client: &mut SpiClient, sql: &str) -> Result<Vec<u8>, pgrx::spi::SpiError> {
    let table = client.update(sql, Some(1), &[])?;
    let mut found = None;
    for tuple in table {
        if found.is_some() {
            pgrx::error!("step_receipt_append returned more than one row");
        }
        found = Some(tuple.get::<Vec<u8>>(1)?.ok_or(pgrx::spi::SpiError::NoTupleTable)?);
    }
    found.ok_or(pgrx::spi::SpiError::NoTupleTable)
}

fn json_string(text: &str) -> String {
    let mut out = String::from("\"");
    for ch in text.chars() {
        match ch {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            other if (other as u32) < 0x20 => out.push_str(&format!("\\u{:04x}", other as u32)),
            other => out.push(other),
        }
    }
    out.push('"');
    out
}

fn hex_encode(bytes: &[u8]) -> String {
    const HEX: &[u8] = b"0123456789abcdef";
    let mut out = String::with_capacity(bytes.len() * 2);
    for byte in bytes {
        out.push(HEX[(byte >> 4) as usize] as char);
        out.push(HEX[(byte & 0x0f) as usize] as char);
    }
    out
}
