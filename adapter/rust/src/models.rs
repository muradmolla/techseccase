/// Canonical loan status codes.
#[derive(Debug, Clone, PartialEq)]
pub enum LoanStatus {
    Open,
    Paid,
    Defaulted,
    Unknown(String),
}

impl LoanStatus {
    pub fn from_raw(s: &str) -> Self {
        match s.trim().to_uppercase().as_str() {
            "A" | "ACTIVE" | "OPEN" | "ACIK" | "AÇ" => Self::Open,
            "K" | "KAPALI" | "PAID" | "CLOSED" => Self::Paid,
            "D" | "DEFAULT" | "DEFAULTED" | "NPL" => Self::Defaulted,
            other => Self::Unknown(other.to_string()),
        }
    }

    pub fn as_str(&self) -> &str {
        match self {
            Self::Open => "OPEN",
            Self::Paid => "PAID",
            Self::Defaulted => "DEFAULTED",
            Self::Unknown(s) => s.as_str(),
        }
    }
}
