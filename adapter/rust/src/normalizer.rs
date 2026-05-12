use chrono::NaiveDate;
use rust_decimal::Decimal;
use std::str::FromStr;

/// Parse dates in any of the accepted formats → ISO YYYY-MM-DD string.
pub fn normalize_date(raw: &str) -> Result<String, String> {
    let s = raw.trim();
    if s.is_empty() {
        return Ok(String::new());
    }

    // YYYYMMDD
    if s.len() == 8 && s.chars().all(|c| c.is_ascii_digit()) {
        return NaiveDate::parse_from_str(s, "%Y%m%d")
            .map(|d| d.format("%Y-%m-%d").to_string())
            .map_err(|e| e.to_string());
    }

    // YYYY-MM-DD
    if let Ok(d) = NaiveDate::parse_from_str(s, "%Y-%m-%d") {
        return Ok(d.format("%Y-%m-%d").to_string());
    }

    // DD.MM.YYYY
    if let Ok(d) = NaiveDate::parse_from_str(s, "%d.%m.%Y") {
        return Ok(d.format("%Y-%m-%d").to_string());
    }

    Err(format!("unrecognised date format: '{}'", s))
}

/// Normalize interest/KKDF/BSMV rates to decimal fraction NUMERIC(10,6).
/// Heuristic: >1.0 and <=100 → percent; >100 → basis points; <=1.0 → fraction.
pub fn normalize_rate(raw: &str) -> Result<Decimal, String> {
    let s = raw.trim().trim_end_matches('%');
    let val = Decimal::from_str(s).map_err(|e| e.to_string())?;
    let one = Decimal::ONE;
    let hundred = Decimal::from(100u32);
    let ten_k = Decimal::from(10_000u32);

    if raw.trim().ends_with('%') {
        return Ok(val / hundred);
    }

    if val > hundred {
        Ok(val / ten_k)
    } else if val > one {
        Ok(val / hundred)
    } else {
        Ok(val)
    }
}

/// Normalize money values — strip locale separators, return Decimal.
pub fn normalize_money(raw: &str) -> Result<Decimal, String> {
    let s = raw.trim().replace(',', "");
    Decimal::from_str(&s).map_err(|e| e.to_string())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn date_formats() {
        assert_eq!(normalize_date("20250901").unwrap(), "2025-09-01");
        assert_eq!(normalize_date("2025-09-01").unwrap(), "2025-09-01");
        assert_eq!(normalize_date("01.09.2025").unwrap(), "2025-09-01");
        assert_eq!(normalize_date("").unwrap(), "");
    }

    #[test]
    fn rate_formats() {
        use rust_decimal_macros::dec;
        assert_eq!(normalize_rate("18.5%").unwrap(), dec!(0.185));
        assert_eq!(normalize_rate("0.185").unwrap(), dec!(0.185));
        assert_eq!(normalize_rate("1850").unwrap(), dec!(0.185));
        assert_eq!(normalize_rate("18.5").unwrap(), dec!(0.185));
    }
}
