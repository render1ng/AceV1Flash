//! Human-readable startup events. Timing comes from the model loader, not polling.
use serde_json::Value;
use std::{
    env,
    io::{self, IsTerminal, Write},
};
use unicode_width::UnicodeWidthStr;

fn text(value: &Value) -> String {
    value
        .as_str()
        .unwrap_or("unknown")
        .chars()
        .map(|ch| if ch.is_control() { ' ' } else { ch })
        .collect()
}

pub(crate) fn model_line(model: &Value) -> Option<String> {
    let name = text(&model["name"]);
    let backend = text(&model["backend"]);
    let path = text(&model["path"]);
    let timing = model["seconds"]
        .as_f64()
        .filter(|seconds| seconds.is_finite() && *seconds >= 0.0)
        .map(|seconds| format!(" in {seconds:.2} s"))
        .unwrap_or_default();
    match model["status"].as_str()? {
        "loading" => Some(format!("Loading {name} [{backend}] — {path}")),
        "loaded" => Some(format!("Loaded {name} [{backend}]{timing} — {path}")),
        "failed" => Some(format!(
            "Failed to load {name} [{backend}]{timing}: {}",
            text(&model["error"])
        )),
        _ => None,
    }
}

/// A bounded block on stderr. Piped output receives one final tree, with no ANSI.
pub(super) struct Progress {
    interactive: bool,
    rows: usize,
    finished: bool,
}

impl Default for Progress {
    fn default() -> Self {
        Self {
            interactive: io::stderr().is_terminal()
                && env::var("TERM").is_ok_and(|term| !term.is_empty() && term != "dumb"),
            rows: 0,
            finished: false,
        }
    }
}

impl Progress {
    pub(super) fn active(&self) -> bool {
        self.interactive && self.rows > 0
    }

    pub(super) fn update(&mut self, snapshot: &Value, elapsed: f64) {
        let finished = matches!(snapshot["readiness"].as_str(), Some("ready" | "failed"));
        if self.finished || (!self.interactive && !finished) {
            return;
        }
        let width = if self.interactive {
            crate::terminal::columns().saturating_sub(1)
        } else {
            1000
        };
        let mut rows = tree(snapshot, elapsed, width);
        let spinner = ["⠋", "⠙", "⠹", "⠸"][(elapsed as usize) % 4];
        if self.interactive && !finished {
            for row in &mut rows {
                *row = row.replace('◌', spinner);
            }
        }
        let mut stderr = io::stderr().lock();
        if self.interactive && self.rows > 0 {
            let _ = write!(stderr, "\x1b[{}A\r\x1b[J", self.rows);
        }
        for row in &rows {
            let line = if self.interactive && env::var_os("NO_COLOR").is_none() {
                row.replace('✓', "\x1b[32m✓\x1b[0m")
                    .replace('✗', "\x1b[31m✗\x1b[0m")
                    .replace('◌', "\x1b[33m◌\x1b[0m")
                    .replace('○', "\x1b[90m○\x1b[0m")
                    .replace(spinner, &format!("\x1b[33m{spinner}\x1b[0m"))
            } else {
                row.clone()
            };
            let _ = writeln!(stderr, "{line}");
        }
        let _ = stderr.flush();
        self.rows = rows.len();
        self.finished = finished;
    }
}

fn seconds(value: &Value) -> Option<f64> {
    value.as_f64().filter(|v| v.is_finite() && *v >= 0.0)
}

fn gib(value: &Value) -> String {
    seconds(value)
        .map(|bytes| format!("{:.1} GiB", bytes / 1073741824.0))
        .unwrap_or_else(|| "Unavailable".into())
}

pub(crate) fn fit(line: &str, width: usize) -> String {
    if line.width() <= width {
        return line.into();
    }
    let mut result = String::new();
    for ch in line.chars() {
        if result.width() + ch.to_string().width() + 1 > width {
            break;
        }
        result.push(ch);
    }
    if width > 0 {
        result.push('…');
    }
    result
}

/// Measurements stay separate: load is once per model, warmup is cumulative
/// request wall time. Speculative LM + drafter inference has one shared timer.
pub(crate) fn tree(snapshot: &Value, elapsed: f64, width: usize) -> Vec<String> {
    let ready = snapshot["readiness"] == "ready";
    let failed = snapshot["readiness"] == "failed";
    let models = snapshot["models"].as_array().cloned().unwrap_or_default();
    let mut backends: Vec<_> = models
        .iter()
        .filter_map(|m| m["backend"].as_str().map(|_| text(&m["backend"])))
        .collect();
    backends.sort_unstable();
    backends.dedup();
    let mut lines = vec![if backends.is_empty() {
        "ACE Music".into()
    } else {
        format!("ACE Music · {}", backends.join(" / ").to_uppercase())
    }];
    let hardware = &snapshot["hardware"];
    if hardware.is_object() {
        lines.push(format!(
            "Device    {}",
            hardware["device"]
                .as_str()
                .map(|_| text(&hardware["device"]))
                .unwrap_or_else(|| "Unavailable".into())
        ));
        lines.push(format!("Platform  {}", text(&hardware["platform"])));
        if let Some(gpus) = hardware["gpus"].as_array().filter(|v| !v.is_empty()) {
            for gpu in gpus {
                let index = gpu["index"]
                    .as_str()
                    .map(|_| format!(" {}", text(&gpu["index"])))
                    .unwrap_or_default();
                lines.push(format!("GPU{index}       {}", text(&gpu["name"])));
                let estimate = if gpu["available_estimate"] == true {
                    " (est.)"
                } else {
                    ""
                };
                lines.push(format!(
                    "{}  {} total · {} available{estimate}",
                    text(&gpu["memory_kind"]),
                    gib(&gpu["total_bytes"]),
                    gib(&gpu["available_bytes"])
                ));
            }
            lines.push("Memory sampled at startup".into());
        } else {
            lines.push("GPU       Unavailable".into());
        }
    } else {
        lines.push(if ready || failed {
            "Device    Unavailable".into()
        } else {
            "Device    Detecting…".into()
        });
    }
    let root = snapshot["models_root"]
        .as_str()
        .map(|_| text(&snapshot["models_root"]))
        .unwrap_or_else(|| "Unavailable".into());
    let root = env::var("HOME")
        .ok()
        .and_then(|home| {
            root.strip_prefix(&(home + "/"))
                .map(|tail| format!("~/{tail}"))
        })
        .unwrap_or(root);
    lines.push(format!("Models    {root}"));
    lines.push(String::new());

    let mut entries = models;
    // Keep expected rows visible while the workers are still importing or loading.
    for name in ["Language model", "DiT", "Audio decoder"] {
        let present = entries.iter().any(|m| match name {
            "Language model" => m["name"]
                .as_str()
                .is_some_and(|n| n.starts_with("Language model")),
            "DiT" => m["name"].as_str().is_some_and(|n| n.contains("DiT")),
            _ => m["name"].as_str().is_some_and(|n| n.contains("decoder")),
        });
        if !present {
            entries.push(serde_json::json!({"name":name}));
        }
    }
    if entries.iter().any(|m| m["backend"] == "mlx")
        && !entries.iter().any(|m| m["name"] == "DSpark drafter")
    {
        entries.push(serde_json::json!({"name":"DSpark drafter"}));
    }
    entries.sort_by_key(|m| match m["name"].as_str().unwrap_or("") {
        n if n.starts_with("Language model") => 0,
        "DSpark drafter" => 1,
        n if n.contains("DiT") => 2,
        n if n.contains("decoder") => 3,
        _ => 4,
    });
    let label_width = entries
        .iter()
        .map(|m| text(&m["name"]).width())
        .max()
        .unwrap_or(0);
    for (i, model) in entries.iter().enumerate() {
        let name = text(&model["name"]);
        let component = if name.starts_with("Language model") || name.contains("drafter") {
            "lm"
        } else if name.contains("DiT") {
            "dit"
        } else {
            "decoder"
        };
        let warm = &snapshot["warmup"][component];
        let load = seconds(&model["seconds"])
            .map(|s| format!("{s:.2}s"))
            .unwrap_or_else(|| "—".into());
        let combined = name.contains("DiT") && name.contains("decoder");
        let warm_seconds = if combined {
            seconds(&snapshot["warmup"]["dit"]["seconds"])
                .zip(seconds(&snapshot["warmup"]["decoder"]["seconds"]))
                .map(|(a, b)| a + b)
        } else {
            seconds(&warm["seconds"])
        };
        let state = if model["status"] == "failed" || warm["status"] == "failed" {
            "failed"
        } else if ready && model["status"] == "loaded" {
            "ready"
        } else if model["status"] == "loading" {
            "loading"
        } else if warm["status"] == "warming" {
            "warming"
        } else {
            "waiting"
        };
        let symbol = match state {
            "ready" => "✓",
            "failed" => "✗",
            "loading" | "warming" => "◌",
            _ => "○",
        };
        let warm_label = if name == "DSpark drafter" {
            "shared with LM".into()
        } else if name.contains("tokenizer") {
            "n/a".into()
        } else {
            warm_seconds.map(|s| format!("{s:.2}s")).unwrap_or_else(|| {
                if ready {
                    "Unavailable".into()
                } else {
                    "—".into()
                }
            })
        };
        let suffix = match state {
            "loading" => " · Loading",
            "warming" => " · Warming up",
            "failed" => " · Failed",
            _ => "",
        };
        let branch = if i + 1 == entries.len() {
            "└─"
        } else {
            "├─"
        };
        lines.push(format!(
            "{branch} {symbol} {name:label_width$}  load {load:>6} · warmup {warm_label}{suffix}"
        ));
        if state == "failed" {
            let error = if model["status"] == "failed" {
                &model["error"]
            } else {
                &warm["error"]
            };
            lines.push(format!("   {}", text(error)));
        }
    }
    lines.push(String::new());
    let total = if ready {
        seconds(&snapshot["seconds"]).unwrap_or(elapsed)
    } else {
        elapsed
    };
    lines.push(if ready {
        format!("✓ Ready · Startup {total:.1}s")
    } else if failed {
        format!("✗ Startup failed · {total:.1}s")
    } else {
        format!("◌ Loading / warming up · {total:.1}s elapsed")
    });
    lines.into_iter().map(|line| fit(&line, width)).collect()
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn snapshot() -> Value {
        json!({"models_root":"/models", "readiness":"ready", "seconds":13.2,
            "models":[
                {"name":"Language model","backend":"mlx","path":"/models/lm","status":"loaded","seconds":1.62},
                {"name":"DSpark drafter","backend":"mlx","path":"/models/drafter","status":"loaded","seconds":0.39},
                {"name":"DiT","backend":"mlx","path":"/models/dit","status":"loaded","seconds":0.67},
                {"name":"Audio decoder","backend":"mlx","path":"/models/decoder","status":"loaded","seconds":0.27}],
            "warmup":{"lm":{"status":"warmed","seconds":4.2},"dit":{"status":"warmed","seconds":2.3},"decoder":{"status":"warmed","seconds":1.1}},
            "hardware":{"device":"MacBook Pro", "platform":"macOS · arm64", "gpus":[{"name":"Apple Silicon","memory_kind":"Unified memory","total_bytes":68719476736u64,"available_bytes":34359738368u64,"available_estimate":true}]}})
    }

    #[test]
    fn tree_has_one_path_and_separate_measured_times() {
        let tree = tree(&snapshot(), 15.0, 120).join("\n");
        assert_eq!(tree.matches("/models").count(), 1);
        assert!(tree.contains("load  1.62s · warmup 4.20s"));
        assert!(tree.contains("warmup shared with LM"));
        assert!(tree.contains("Unified memory  64.0 GiB total · 32.0 GiB available (est.)"));
        assert!(tree.contains("✓ Ready · Startup 13.2s"));
        assert!(!tree.contains("\x1b"));
    }

    #[test]
    fn missing_measurements_and_failures_are_honest() {
        let mut snapshot = snapshot();
        snapshot["readiness"] = json!("failed");
        snapshot["models"][0] =
            json!({"name":"Language model", "status":"failed", "error":"bad weights\x1b[2J"});
        snapshot["warmup"] = Value::Null;
        let tree = tree(&snapshot, 2.0, 120).join("\n");
        assert!(tree.contains("load      —"));
        assert!(tree.contains("bad weights"));
        assert!(!tree.contains('\x1b'));
        assert!(tree.contains("✗ Startup failed"));
    }

    #[test]
    fn narrow_terminal_rows_do_not_wrap() {
        for width in [1, 32, 60, 80] {
            assert!(
                tree(&snapshot(), 15.0, width)
                    .iter()
                    .all(|row| row.width() <= width)
            );
        }
    }
}
