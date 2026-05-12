use pyo3::prelude::*;

mod normalizer;
mod validator;
mod profiler;
mod models;

/// Process a batch of raw NDJSON loan rows.
/// Returns (normalized_rows, validation_events, profiling_stats) as Python objects.
#[pyfunction]
#[pyo3(signature = (raw_rows, loan_type, known_loan_ids=None))]
fn process_rows(
    py: Python<'_>,
    raw_rows: Vec<String>,
    loan_type: &str,
    known_loan_ids: Option<Vec<String>>,
) -> PyResult<PyObject> {
    let known = known_loan_ids
        .map(|ids| ids.into_iter().collect::<std::collections::HashSet<_>>())
        .unwrap_or_default();

    let mut normalized: Vec<serde_json::Value> = Vec::with_capacity(raw_rows.len());
    let mut events: Vec<serde_json::Value> = Vec::new();
    let mut profiler = profiler::Profiler::new();

    for (line_no, raw) in raw_rows.iter().enumerate() {
        let parsed: serde_json::Value = match serde_json::from_str(raw) {
            Ok(v) => v,
            Err(e) => {
                events.push(serde_json::json!({
                    "severity": "ERROR",
                    "line": line_no + 1,
                    "field": null,
                    "message": format!("JSON parse error: {}", e),
                    "raw_value": raw,
                }));
                continue;
            }
        };

        let (row_events, maybe_norm) =
            validator::validate_and_normalize(&parsed, loan_type, &known, line_no + 1);

        events.extend(row_events);

        if let Some(norm) = maybe_norm {
            profiler.observe(&norm);
            normalized.push(norm);
        }
    }

    let stats = profiler.finalize();

    let result = serde_json::json!({
        "rows": normalized,
        "events": events,
        "profiling": stats,
    });

    Ok(pythonize::pythonize(py, &result)?.into())
}

#[pymodule]
fn adapter_core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(process_rows, m)?)?;
    Ok(())
}
