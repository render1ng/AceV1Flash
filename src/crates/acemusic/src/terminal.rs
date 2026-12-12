//! Interactive progress only. HTTP events remain the source of truth; scripts keep plain output.
mod metrics;

use metrics::Metrics;
use serde_json::Value;
use std::{
    env,
    io::{self, IsTerminal, Write},
    time::Instant,
};
use unicode_width::UnicodeWidthStr;

pub fn enabled(quiet: bool, json: bool) -> bool {
    !quiet
        && !json
        && io::stderr().is_terminal()
        && io::stdout().is_terminal()
        && env::var("TERM").is_ok_and(|term| !term.is_empty() && term != "dumb")
}

fn colored(text: &str, code: &str) -> String {
    if env::var_os("NO_COLOR").is_some_and(|value| !value.is_empty()) {
        text.to_string()
    } else {
        format!("\x1b[{code}m{text}\x1b[0m")
    }
}

/// User descriptions and server messages are text, never terminal control sequences.
fn clean(text: &str) -> String {
    text.chars()
        .map(|c| if c.is_control() { ' ' } else { c })
        .collect()
}

fn fit(text: &str, width: usize) -> String {
    if width == 0 {
        return String::new();
    }
    let text = clean(text);
    if text.width() <= width {
        return text;
    }
    let mut result = String::new();
    for c in text.chars() {
        let next = format!("{result}{c}");
        if next.width() + 1 > width {
            break;
        }
        result.push(c);
    }
    result.push('…');
    result
}

/// Wrap full captions at word boundaries; split long words and CJK text by display cells.
fn wrap(text: &str, width: usize) -> Vec<String> {
    let width = width.max(2);
    let mut lines = Vec::new();
    let mut line = String::new();
    for word in clean(text).split_whitespace() {
        if !line.is_empty() && line.width() + 1 + word.width() > width {
            lines.push(std::mem::take(&mut line));
        }
        if !line.is_empty() {
            line.push(' ');
        }
        for character in word.chars() {
            if format!("{line}{character}").width() > width {
                lines.push(std::mem::take(&mut line));
            }
            line.push(character);
        }
    }
    if !line.is_empty() {
        lines.push(line);
    }
    lines
}

fn plan_rows(plan: &Value, width: usize) -> Vec<String> {
    let mut rows = Vec::new();
    let Some(fields) = plan.as_object() else {
        return rows;
    };
    // Keep every supplied field, including future plan fields, without exposing JSON syntax.
    for (key, value) in fields {
        let label = match key.as_str() {
            "caption" => "Caption",
            "bpm" => "Tempo",
            "keyscale" => "Key",
            "timesignature" => "Meter",
            "duration" => "Duration",
            "language" => "Language",
            _ => key,
        };
        let raw = value
            .as_str()
            .map(str::to_owned)
            .unwrap_or_else(|| value.to_string());
        let value = match key.as_str() {
            "bpm" => format!("{raw} BPM"),
            "duration" => format!("{raw} s"),
            _ => raw,
        };
        let prefix = format!("  │ {:<9} ", fit(label, 9));
        let indent = prefix.width();
        let wrapped = wrap(&value, width.saturating_sub(indent));
        for (index, line) in wrapped.iter().enumerate() {
            rows.push(if index == 0 {
                format!("{prefix}{line}")
            } else {
                format!("  │ {}{line}", " ".repeat(indent - 4))
            });
        }
    }
    rows
}

fn audio_bar(seconds: f64, total: f64, width: usize) -> String {
    let ratio = (seconds / total).clamp(0.0, 1.0);
    let counter = format!("{seconds:.1} / {total:.1} s  {:>3.0}%", ratio * 100.0);
    let cells = width.saturating_sub(counter.width() + 5).min(40);
    if cells == 0 {
        return fit(&counter, width);
    }
    let filled = (ratio * cells as f64) as usize;
    format!(
        "  [{}{}] {counter}",
        "█".repeat(filled),
        "░".repeat(cells - filled)
    )
}

fn dimensions() -> (usize, usize) {
    #[cfg(unix)]
    {
        let mut size: libc::winsize = unsafe { std::mem::zeroed() };
        // TIOCGWINSZ writes exactly one winsize to this valid pointer; stderr is the UI.
        if unsafe { libc::ioctl(libc::STDERR_FILENO, libc::TIOCGWINSZ, &mut size) } == 0
            && size.ws_col > 0
        {
            return (usize::from(size.ws_col), usize::from(size.ws_row).max(2));
        }
    }
    let columns = env::var("COLUMNS")
        .ok()
        .and_then(|value| value.parse().ok())
        .filter(|width| *width > 0)
        .unwrap_or(80);
    (columns, 24)
}

pub(crate) fn columns() -> usize {
    dimensions().0
}

fn clock(seconds: f64) -> String {
    let seconds = seconds.max(0.0) as u64;
    format!("{}:{:02}", seconds / 60, seconds % 60)
}

pub fn song(key: &str, title: &str) {
    eprintln!("\n  {}  {}", colored("acemusic", "1;36"), colored(key, "2"));
    eprintln!("  {}", fit(title, columns().saturating_sub(3)));
}

pub struct Progress {
    started: Instant,
    phase: &'static str,
    seconds: f64,
    duration: Option<f64>,
    drawn: Vec<usize>,
    metrics: Metrics,
}

impl Progress {
    pub fn new() -> Self {
        Self {
            started: Instant::now(),
            phase: "Waiting",
            seconds: 0.0,
            duration: None,
            drawn: Vec::new(),
            metrics: Metrics::default(),
        }
    }

    pub fn set_score_requested(&mut self, enabled: bool) {
        self.metrics.score_requested = Some(enabled);
    }

    fn clear(&mut self) {
        if !self.drawn.is_empty() {
            // Account for reflow when the terminal becomes narrower between refreshes.
            let columns = columns().max(1);
            let lines: usize = self
                .drawn
                .iter()
                .map(|width| width.div_ceil(columns).max(1))
                .sum();
            if lines > 1 {
                eprint!("\x1b[{}A", lines - 1);
            }
            eprint!("\r\x1b[J\x1b[2K");
            let _ = io::stderr().flush();
            self.drawn.clear();
        }
    }

    pub fn message(&mut self, message: &str) {
        self.clear();
        eprintln!("  {}", clean(message));
    }

    pub fn event(&mut self, event: &Value) {
        self.metrics.event(event);
        match event["event"].as_str().unwrap_or_default() {
            "metadata" => {
                let plan = &event["metadata"];
                self.duration = plan["duration"].as_f64().filter(|v| *v > 0.0);
                self.clear();
                eprintln!("\n  {}", colored("PLAN", "1;36"));
                for row in plan_rows(plan, columns().saturating_sub(1)) {
                    eprintln!("{row}");
                }
                eprintln!();
                self.phase = "Composing";
            }
            "delta" => {
                self.phase = match event["stage"].as_str() {
                    Some("plan") => "Planning",
                    Some("abc") => "Writing score",
                    Some("music") => "Composing",
                    _ => self.phase,
                };
            }
            "lm_progress" => {
                self.phase = match event["stage"].as_str() {
                    Some("plan") => "Planning",
                    Some("abc") => "Writing score",
                    Some("music") => "Composing",
                    _ => self.phase,
                };
            }
            "abc" | "abc_final" => {
                self.metrics.score_requested = Some(true);
                self.phase = "Writing score";
            }
            "stage_end" if event["stage"] == "music" => self.phase = "Rendering",
            "audio" => {
                self.seconds = event["end"].as_f64().unwrap_or(0.0) / 48000.0;
                self.phase = "Generating";
            }
            "dit" | "decoder" => self.phase = "Rendering",
            "warning" => self.message(&format!(
                "Warning: {}",
                event["message"].as_str().unwrap_or_default()
            )),
            _ => {}
        }
    }

    pub fn draw(&mut self, status: &str) {
        self.clear();
        let (_, height) = dimensions();
        let rows = self.panel(status);
        // Stay inside the viewport; full measurements are printed on completion.
        for (index, (line, color)) in rows.iter().take(height.saturating_sub(1)).enumerate() {
            if index > 0 {
                eprintln!();
            }
            eprint!("{}", colored(line, color));
            self.drawn.push(line.width());
        }
        let _ = io::stderr().flush();
    }

    fn panel(&self, status: &str) -> Vec<(String, &'static str)> {
        let phase = match status {
            "queued" => "Queued",
            "pausing" => "Pausing",
            _ => self.phase,
        };
        let width = columns().saturating_sub(1);
        // The original audio event's seconds divided by the plan's duration: no time estimate.
        let line = if let Some(total) = self.duration {
            audio_bar(self.seconds, total, width)
        } else {
            format!("  {phase} · {:.1} s audio", self.seconds)
        };
        let mut rows = vec![(fit(&line, width), "36")];
        let first = self
            .metrics
            .first_audio
            .map(|s| format!("{s:.2} s"))
            .unwrap_or_else(|| "--".into());
        let summary = format!(
            "Elapsed {} (CLI) · First audio {first} (engine)",
            clock(self.started.elapsed().as_secs_f64())
        );
        for line in wrap(&summary, width.saturating_sub(2)) {
            rows.push((format!("  {line}"), "2"));
        }
        let cells = if width >= 70 {
            width.saturating_sub(58).min(30)
        } else {
            0
        };
        for (line, color) in self.metrics.rows(cells) {
            if line.width() <= width {
                rows.push((line, color));
            } else {
                for line in wrap(&line, width.saturating_sub(2)) {
                    rows.push((format!("  {line}"), color));
                }
            }
        }
        rows.push((
            fit(
                &format!("  Timeline: 0 → {:.2} s (engine)", self.metrics.elapsed),
                width,
            ),
            "2",
        ));
        rows
    }

    pub fn finish(&mut self, status: &str) {
        self.clear();
        for (line, color) in self.panel(status) {
            eprintln!("{}", colored(&line, color));
        }
        let (icon, label, color) = match status {
            "complete" => ("✓", "Audio ready", "32"),
            "paused" => ("Ⅱ", "Paused", "33"),
            "stopped" => ("■", "Stopped", "33"),
            _ => ("×", "Failed", "31"),
        };
        eprintln!(
            "  {} {label}  ·  {:.1} s audio  ·  {} elapsed",
            colored(icon, color),
            self.seconds,
            clock(self.started.elapsed().as_secs_f64())
        );
    }
}

impl Drop for Progress {
    fn drop(&mut self) {
        // Leave the shell and error messages on a clean line, including Ctrl-C/HTTP failures.
        // No raw mode, alternate screen or hidden cursor needs restoring.
        self.clear();
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn labels_fit_terminal_cells_and_strip_controls() {
        assert_eq!(fit("尼龙吉他 guitar", 7), "尼龙吉…");
        assert_eq!(fit("cafe\u{301}", 4), "cafe\u{301}");
        assert!(!fit("title\x1b[2J\n", 80).contains('\x1b'));
    }

    #[test]
    fn audio_progress_uses_samples_and_plan_without_forcing_completion() {
        let mut progress = Progress::new();
        progress.event(&serde_json::json!({"event":"audio","end":984000}));
        assert_eq!(progress.seconds, 20.5);
        assert_eq!(progress.duration, None);
        assert_eq!(progress.phase, "Generating");
        assert_eq!(clock(149.0), "2:29");
    }

    #[test]
    fn progress_is_audio_seconds_divided_by_planned_seconds() {
        let bar = audio_bar(41.0, 149.0, 80);
        assert!(bar.contains("41.0 / 149.0 s   28%"));
        assert_eq!(bar.matches('█').count(), 11);
        let short = audio_bar(41.0, 149.0, 37);
        assert!(short.contains('█'));
        assert!(short.contains("41.0 / 149.0 s"));
        assert!(short.width() <= 37);
        assert!(audio_bar(148.0, 149.0, 80).contains("99%"));
    }

    #[test]
    fn full_caption_and_all_plan_fields_survive_narrow_layout() {
        let caption = "尼龙声学吉他，温暖的西部风格。 An expressive guitar solo with gentle drums.";
        let rows = plan_rows(
            &serde_json::json!({
                "caption": caption, "bpm": 73, "keyscale": "G minor",
                "timesignature": "4", "duration": 149, "language": "unknown"
            }),
            37,
        );
        assert!(rows.iter().all(|line| line.width() <= 37));
        let content = rows.join("\n");
        for label in ["Caption", "Tempo", "Key", "Meter", "Duration", "Language"] {
            assert!(content.contains(label));
        }
        let compact: String = rows
            .iter()
            .flat_map(|line| line.chars().skip(14))
            .filter(|c| !c.is_whitespace())
            .collect();
        let caption: String = caption.chars().filter(|c| !c.is_whitespace()).collect();
        assert!(compact.contains(&caption));
    }
}
