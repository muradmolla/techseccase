use serde_json::{Value, json};

use crate::models::LoanStatus;
use crate::normalizer::{normalize_date, normalize_rate, normalize_money};

/// Validate and normalize a single row.
/// Returns (validation_events, Option<normalized_row>).
/// None is returned only on ERROR severity findings.
/// Cross-file checks (e.g. payment → loan reference) are handled by the Python pipeline layer.
pub fn validate_and_normalize(
    row: &Value,
    loan_type: &str,
    line_no: usize,
) -> (Vec<Value>, Option<Value>) {
    let mut events: Vec<Value> = Vec::new();
    let mut norm = row.clone();

    let _ = loan_type; // retained for future type-specific rules

    // ── Required field: loan_account_number ────────────────────────────────
    match row.get("loan_account_number").and_then(|v| v.as_str()) {
        Some(id) if !id.is_empty() => {}
        _ => {
            events.push(error(line_no, "loan_account_number", "missing required field", ""));
            return (events, None);
        }
    };

    // ── Date fields ────────────────────────────────────────────────────────
    for field in &["final_maturity_date", "loan_start_date", "loan_closing_date",
                   "first_payment_date", "scheduled_payment_date", "actual_payment_date"] {
        if let Some(raw) = row.get(*field).and_then(|v| v.as_str()) {
            match normalize_date(raw) {
                Ok(normalized) => { norm[field] = Value::String(normalized); }
                Err(e) => {
                    events.push(warn(line_no, field, &format!("invalid date: {}", e), raw));
                    norm[field] = Value::Null;
                }
            }
        }
    }

    // ── Rate fields ────────────────────────────────────────────────────────
    for field in &["nominal_interest_rate", "kkdf_rate", "bsmv_rate"] {
        if let Some(raw) = row.get(*field).and_then(|v| v.as_str()) {
            if raw.is_empty() { continue; }
            match normalize_rate(raw) {
                Ok(d) => { norm[field] = Value::String(d.to_string()); }
                Err(e) => {
                    events.push(warn(line_no, field, &format!("invalid rate: {}", e), raw));
                    norm[field] = Value::Null;
                }
            }
        }
    }

    // ── Money fields ──────────────────────────────────────────────────────
    for field in &["original_loan_amount", "outstanding_principal_balance",
                   "total_interest_amount", "kkdf_amount", "bsmv_amount",
                   "installment_amount", "principal_component", "interest_component",
                   "kkdf_component", "bsmv_component",
                   "remaining_principal", "remaining_interest",
                   "remaining_kkdf", "remaining_bsmv"] {
        if let Some(raw) = row.get(*field).and_then(|v| v.as_str()) {
            if raw.is_empty() { continue; }
            match normalize_money(raw) {
                Ok(d) => { norm[field] = Value::String(d.to_string()); }
                Err(e) => {
                    events.push(warn(line_no, field, &format!("invalid money: {}", e), raw));
                    norm[field] = Value::Null;
                }
            }
        }
    }

    // ── Status normalization ───────────────────────────────────────────────
    for field in &["loan_status_code", "loan_status_flag", "installment_status"] {
        if let Some(raw) = row.get(*field).and_then(|v| v.as_str()) {
            norm[field] = Value::String(LoanStatus::from_raw(raw).as_str().to_string());
        }
    }

    // ── days_past_due: must be non-negative integer ────────────────────────
    if let Some(raw) = row.get("days_past_due").and_then(|v| v.as_str()) {
        if !raw.is_empty() {
            match raw.parse::<i64>() {
                Ok(n) if n < 0 => {
                    events.push(warn(line_no, "days_past_due", "negative days_past_due", raw));
                }
                Err(_) => {
                    events.push(warn(line_no, "days_past_due", "non-numeric days_past_due", raw));
                }
                _ => {}
            }
        }
    }

    (events, Some(norm))
}

fn error(line: usize, field: &str, msg: &str, raw: &str) -> Value {
    json!({"severity":"ERROR","line":line,"field":field,"message":msg,"raw_value":raw})
}
fn warn(line: usize, field: &str, msg: &str, raw: &str) -> Value {
    json!({"severity":"WARN","line":line,"field":field,"message":msg,"raw_value":raw})
}
