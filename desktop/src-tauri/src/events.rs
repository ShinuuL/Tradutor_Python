use crate::contracts::{JobOutcome, LogLevel};
use serde_json::Value;
use std::collections::BTreeMap;

#[derive(Debug, Clone, PartialEq)]
pub enum ParsedWorkerLine {
    Progress {
        completed: u64,
        total: u64,
    },
    Artifact {
        kind: String,
        path: String,
    },
    Summary {
        outcome: JobOutcome,
        counts: BTreeMap<String, u64>,
    },
    Error {
        message: String,
        exit_code: i32,
    },
    Warning(String),
    Log {
        message: String,
        level: LogLevel,
    },
}

pub fn parse_worker_line(line: &str) -> ParsedWorkerLine {
    let trimmed = line.trim();
    if let Some(progress) = parse_legacy_progress(trimmed) {
        return progress;
    }
    let value: Value = match serde_json::from_str(trimmed) {
        Ok(value) => value,
        Err(_) => {
            return ParsedWorkerLine::Log {
                message: line.to_owned(),
                level: LogLevel::Info,
            }
        }
    };
    let object = match value.as_object() {
        Some(object) => object,
        None => {
            return ParsedWorkerLine::Log {
                message: line.to_owned(),
                level: LogLevel::Info,
            }
        }
    };
    if object.get("schemaVersion").and_then(Value::as_u64) != Some(1) {
        return ParsedWorkerLine::Warning("unsupported worker event schema".into());
    }
    match object.get("event").and_then(Value::as_str) {
        Some("progress") => match (number(object, "completed"), number(object, "total")) {
            (Some(completed), Some(total)) if total > 0 && completed <= total => {
                ParsedWorkerLine::Progress { completed, total }
            }
            _ => ParsedWorkerLine::Warning("invalid progress event".into()),
        },
        Some("artifact") => match (text(object, "kind"), text(object, "path")) {
            (Some(kind), Some(path)) => ParsedWorkerLine::Artifact { kind, path },
            _ => ParsedWorkerLine::Warning("invalid artifact event".into()),
        },
        Some("summary") => match text(object, "outcome").and_then(parse_outcome) {
            Some(outcome) => ParsedWorkerLine::Summary {
                outcome,
                counts: counts(object.get("counts")),
            },
            None => ParsedWorkerLine::Warning("invalid summary event".into()),
        },
        Some("error") => match (text(object, "message"), signed_number(object, "exitCode")) {
            (Some(message), Some(exit_code)) => match i32::try_from(exit_code) {
                Ok(exit_code) => ParsedWorkerLine::Error { message, exit_code },
                Err(_) => ParsedWorkerLine::Warning("invalid error event".into()),
            },
            _ => ParsedWorkerLine::Warning("invalid error event".into()),
        },
        Some("log") => match (
            text(object, "message"),
            text(object, "level").and_then(parse_log_level),
        ) {
            (Some(message), Some(level)) => ParsedWorkerLine::Log { message, level },
            _ => ParsedWorkerLine::Warning("invalid log event".into()),
        },
        Some(_) | None => ParsedWorkerLine::Warning("unknown worker event".into()),
    }
}

fn number(object: &serde_json::Map<String, Value>, name: &str) -> Option<u64> {
    object.get(name).and_then(Value::as_u64)
}
fn signed_number(object: &serde_json::Map<String, Value>, name: &str) -> Option<i64> {
    object.get(name).and_then(Value::as_i64)
}
fn text(object: &serde_json::Map<String, Value>, name: &str) -> Option<String> {
    object.get(name).and_then(Value::as_str).map(str::to_owned)
}
fn parse_outcome(value: String) -> Option<JobOutcome> {
    match value.as_str() {
        "succeeded" => Some(JobOutcome::Succeeded),
        "needs_review" => Some(JobOutcome::NeedsReview),
        "failed" => Some(JobOutcome::Failed),
        "cancelled" => Some(JobOutcome::Cancelled),
        _ => None,
    }
}
fn parse_log_level(value: String) -> Option<LogLevel> {
    match value.as_str() {
        "info" => Some(LogLevel::Info),
        "warning" => Some(LogLevel::Warning),
        "error" => Some(LogLevel::Error),
        _ => None,
    }
}
fn counts(value: Option<&Value>) -> BTreeMap<String, u64> {
    value
        .and_then(Value::as_object)
        .map(|map| {
            map.iter()
                .filter_map(|(key, value)| value.as_u64().map(|number| (key.clone(), number)))
                .collect()
        })
        .unwrap_or_default()
}
fn parse_legacy_progress(line: &str) -> Option<ParsedWorkerLine> {
    let remaining = line.strip_prefix("PROGRESS ")?;
    let (completed, total) = remaining.split_once('/')?;
    Some(ParsedWorkerLine::Progress {
        completed: completed.parse().ok()?,
        total: total.parse().ok()?,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn parses_versioned_progress_event() {
        assert_eq!(
            parse_worker_line(r#"{"schemaVersion":1,"event":"progress","completed":4,"total":10}"#),
            ParsedWorkerLine::Progress {
                completed: 4,
                total: 10
            }
        );
    }
    #[test]
    fn keeps_invalid_json_as_log() {
        assert_eq!(
            parse_worker_line("worker output"),
            ParsedWorkerLine::Log {
                message: "worker output".into(),
                level: LogLevel::Info
            }
        );
    }
    #[test]
    fn warns_for_unknown_schema() {
        assert!(matches!(
            parse_worker_line(r#"{"schemaVersion":2,"event":"progress"}"#),
            ParsedWorkerLine::Warning(_)
        ));
    }
    #[test]
    fn parses_legacy_progress() {
        assert_eq!(
            parse_worker_line("PROGRESS 4/10"),
            ParsedWorkerLine::Progress {
                completed: 4,
                total: 10
            }
        );
    }
    #[test]
    fn parses_needs_review_and_rejects_impossible_progress() {
        assert!(matches!(
            parse_worker_line(
                r#"{"schemaVersion":1,"event":"summary","outcome":"needs_review","counts":{}}"#
            ),
            ParsedWorkerLine::Summary {
                outcome: JobOutcome::NeedsReview,
                ..
            }
        ));
        assert!(matches!(
            parse_worker_line(r#"{"schemaVersion":1,"event":"progress","completed":2,"total":1}"#),
            ParsedWorkerLine::Warning(_)
        ));
    }
    #[test]
    fn rejects_out_of_range_exit_codes() {
        assert!(matches!(
            parse_worker_line(
                r#"{"schemaVersion":1,"event":"error","message":"x","exitCode":4294967296}"#
            ),
            ParsedWorkerLine::Warning(_)
        ));
    }
    #[test]
    fn parses_json_log_event() {
        assert_eq!(
            parse_worker_line(
                r#"{"schemaVersion":1,"event":"log","message":"olá","level":"warning"}"#
            ),
            ParsedWorkerLine::Log {
                message: "olá".into(),
                level: LogLevel::Warning
            }
        );
    }
    #[test]
    fn rejects_log_without_a_valid_level() {
        assert!(matches!(
            parse_worker_line(r#"{"schemaVersion":1,"event":"log","message":"x","level":"fatal"}"#),
            ParsedWorkerLine::Warning(_)
        ));
    }
}
