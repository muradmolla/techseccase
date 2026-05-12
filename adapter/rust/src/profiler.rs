use std::collections::HashMap;
use serde_json::{Value, json};
use rust_decimal::Decimal;
use std::str::FromStr;

const TOP_K: usize = 10;

struct NumericStats {
    count: u64,
    null_count: u64,
    min: Option<Decimal>,
    max: Option<Decimal>,
    // Welford's online algorithm for mean/variance
    m: Decimal,
    s: Decimal,
}

impl NumericStats {
    fn new() -> Self {
        Self {
            count: 0,
            null_count: 0,
            min: None,
            max: None,
            m: Decimal::ZERO,
            s: Decimal::ZERO,
        }
    }

    fn observe(&mut self, val: Option<&str>) {
        match val.and_then(|v| if v.is_empty() { None } else { Decimal::from_str(v).ok() }) {
            None => self.null_count += 1,
            Some(x) => {
                self.count += 1;
                let k = Decimal::from(self.count);
                let old_m = self.m;
                self.m += (x - old_m) / k;
                self.s += (x - old_m) * (x - self.m);
                self.min = Some(self.min.map_or(x, |m| m.min(x)));
                self.max = Some(self.max.map_or(x, |m| m.max(x)));
            }
        }
    }

    fn to_json(&self) -> Value {
        let total = self.count + self.null_count;
        let avg = if self.count > 0 {
            Some(self.m.to_string())
        } else {
            None
        };
        let stddev = if self.count > 1 {
            let variance = self.s / Decimal::from(self.count - 1);
            // Approximation — square root via Newton's method
            Some(sqrt_decimal(variance).to_string())
        } else {
            None
        };
        json!({
            "type": "numeric",
            "count": self.count,
            "null_count": self.null_count,
            "null_ratio": if total > 0 { self.null_count as f64 / total as f64 } else { 0.0 },
            "min": self.min.map(|v| v.to_string()),
            "max": self.max.map(|v| v.to_string()),
            "avg": avg,
            "stddev": stddev,
        })
    }
}

struct CategoricalStats {
    count: u64,
    null_count: u64,
    freq: HashMap<String, u64>,
}

impl CategoricalStats {
    fn new() -> Self {
        Self { count: 0, null_count: 0, freq: HashMap::new() }
    }

    fn observe(&mut self, val: Option<&str>) {
        match val {
            None | Some("") => self.null_count += 1,
            Some(v) => {
                self.count += 1;
                // Bound map size to avoid unbounded memory
                if self.freq.len() < 10_000 || self.freq.contains_key(v) {
                    *self.freq.entry(v.to_string()).or_insert(0) += 1;
                }
            }
        }
    }

    fn to_json(&self) -> Value {
        let total = self.count + self.null_count;
        let mut top: Vec<(&String, &u64)> = self.freq.iter().collect();
        top.sort_by(|a, b| b.1.cmp(a.1));
        top.truncate(TOP_K);
        let most_frequent = top.first().map(|(k, _)| k.as_str());
        json!({
            "type": "categorical",
            "count": self.count,
            "unique_count": self.freq.len(),
            "null_count": self.null_count,
            "null_ratio": if total > 0 { self.null_count as f64 / total as f64 } else { 0.0 },
            "most_frequent": most_frequent,
            "top_values": top.iter().map(|(k, v)| json!({"value": k, "count": v})).collect::<Vec<_>>(),
        })
    }
}

enum FieldStats {
    Numeric(NumericStats),
    Categorical(CategoricalStats),
}

pub struct Profiler {
    fields: HashMap<String, FieldStats>,
}

impl Profiler {
    pub fn new() -> Self {
        Self { fields: HashMap::new() }
    }

    pub fn observe(&mut self, row: &Value) {
        if let Value::Object(map) = row {
            for (key, val) in map {
                let raw = val.as_str();
                let is_numeric = is_numeric_field(key);
                let entry = self.fields.entry(key.clone()).or_insert_with(|| {
                    if is_numeric {
                        FieldStats::Numeric(NumericStats::new())
                    } else {
                        FieldStats::Categorical(CategoricalStats::new())
                    }
                });
                match entry {
                    FieldStats::Numeric(n) => n.observe(raw),
                    FieldStats::Categorical(c) => c.observe(raw),
                }
            }
        }
    }

    pub fn finalize(&self) -> Value {
        let stats: HashMap<String, Value> = self.fields.iter()
            .map(|(k, v)| (k.clone(), match v {
                FieldStats::Numeric(n) => n.to_json(),
                FieldStats::Categorical(c) => c.to_json(),
            }))
            .collect();
        json!(stats)
    }
}

fn is_numeric_field(field: &str) -> bool {
    matches!(field,
        "days_past_due" | "total_installment_count" | "outstanding_installment_count" |
        "paid_installment_count" | "original_loan_amount" | "outstanding_principal_balance" |
        "nominal_interest_rate" | "total_interest_amount" | "kkdf_rate" | "kkdf_amount" |
        "bsmv_rate" | "bsmv_amount" | "grace_period_months" | "installment_frequency" |
        "default_probability" | "risk_class" | "internal_rating" | "external_rating" |
        "installment_amount" | "principal_component" | "interest_component" |
        "kkdf_component" | "bsmv_component" | "remaining_principal" | "remaining_interest" |
        "remaining_kkdf" | "remaining_bsmv" | "installment_number"
    )
}

/// Integer square root via Newton's method on Decimal (≥0).
fn sqrt_decimal(n: Decimal) -> Decimal {
    if n <= Decimal::ZERO { return Decimal::ZERO; }
    let mut x = n / Decimal::from(2u32);
    for _ in 0..20 {
        let next = (x + n / x) / Decimal::from(2u32);
        if (next - x).abs() < Decimal::new(1, 9) { return next; }
        x = next;
    }
    x
}
