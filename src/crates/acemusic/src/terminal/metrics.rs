//! Display-only measurements from executor events, on the same time axis as the web page.
use serde_json::Value;

const NAMES: [&str; 5] = ["Plan", "Score", "Music", "DiT", "Decoder"];

#[derive(Clone, Copy)]
struct Sample {
    seconds: f64,
    end: Option<f64>,
    tokens: Option<u64>,
}

#[derive(Default)]
struct Lane {
    completed: Vec<Sample>,
    active: Option<Sample>,
    supplied: bool,
}

#[derive(Default)]
pub(super) struct Metrics {
    lanes: [Lane; 5],
    pub elapsed: f64,
    pub first_audio: Option<f64>,
    pub score_requested: Option<bool>,
}

fn number(event: &Value, key: &str) -> Option<f64> {
    event[key].as_f64().filter(|v| v.is_finite() && *v >= 0.0)
}

impl Metrics {
    pub fn event(&mut self, event: &Value) {
        let end = number(event, "elapsed");
        self.elapsed = self.elapsed.max(end.unwrap_or(0.0));
        let kind = event["event"].as_str().unwrap_or_default();
        if kind == "first_pcm" && self.first_audio.is_none() {
            self.first_audio = end;
        }
        let index = match kind {
            "stage_end" | "lm_progress" => match event["stage"].as_str() {
                Some("plan") => 0,
                Some("abc") => 1,
                Some("music") => 2,
                _ => return,
            },
            "dit" => 3,
            "decoder" => 4,
            _ => return,
        };
        let lane = &mut self.lanes[index];
        if index == 1 {
            self.score_requested = Some(true);
        } else if index == 2 && self.score_requested.is_none() {
            self.score_requested = Some(false);
        }
        if index == 1
            && matches!(
                event["reason"].as_str(),
                Some("given" | "retained" | "transcribed")
            )
        {
            lane.supplied = true;
            return;
        }
        let Some(seconds) = number(event, "seconds") else {
            return;
        };
        let sample = Sample {
            seconds,
            end,
            tokens: event["tokens"].as_u64(),
        };
        if kind == "lm_progress" {
            if seconds == 0.0
                && sample.tokens == Some(0)
                && let Some(previous) = lane.active.take()
                && previous.seconds > 0.0
            {
                // Resume starts a new pass; keep the partial pass recorded before pausing.
                lane.completed.push(previous);
            }
            // Each progress packet is cumulative within the current sampling pass.
            lane.active = Some(sample);
        } else {
            lane.active = None;
            lane.completed.push(sample);
        }
    }

    pub fn rows(&self, cells: usize) -> Vec<(String, &'static str)> {
        self.lanes
            .iter()
            .enumerate()
            .map(|(index, lane)| {
                let samples: Vec<_> = lane.completed.iter().chain(lane.active.iter()).collect();
                let seconds: f64 = samples.iter().map(|s| s.seconds).sum();
                let stats =
                    if index == 1 && self.score_requested == Some(false) && samples.is_empty() {
                        "not enabled".to_string()
                    } else if lane.supplied && samples.is_empty() {
                        "provided score".to_string()
                    } else if samples.is_empty() {
                        "--".to_string()
                    } else if index < 3 {
                        let tokens: Option<u64> = samples.iter().map(|s| s.tokens).sum();
                        match tokens.filter(|_| seconds > 0.0) {
                            Some(tokens) => format!(
                                "{seconds:.2} s · {tokens} tok · {:.1} tok/s",
                                tokens as f64 / seconds
                            ),
                            None => format!("{seconds:.2} s · tok/s --"),
                        }
                    } else {
                        format!(
                            "{seconds:.2} s · {:.2} s/win · {} win",
                            seconds / samples.len() as f64,
                            samples.len()
                        )
                    };
                // elapsed - seconds matches the existing web timeline; overlapping windows stay overlapping.
                let mut track = vec!['·'; cells];
                if self.elapsed > 0.0 {
                    for sample in &samples {
                        if let Some(end) = sample.end.filter(|_| sample.seconds > 0.0) {
                            let start = ((end - sample.seconds).max(0.0) / self.elapsed
                                * cells as f64)
                                .floor() as usize;
                            let stop = (end / self.elapsed * cells as f64).ceil() as usize;
                            for cell in track
                                .iter_mut()
                                .take(stop.min(cells))
                                .skip(start.min(cells))
                            {
                                *cell = '█';
                            }
                        }
                    }
                }
                let name = NAMES[index];
                let row = if cells == 0 {
                    format!("  {name:<7} {stats}")
                } else {
                    format!("  {name:<7} {}  {stats}", track.iter().collect::<String>())
                };
                (
                    row,
                    if index < 3 {
                        "35"
                    } else if index == 3 {
                        "34"
                    } else {
                        "32"
                    },
                )
            })
            .collect()
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn cumulative_updates_are_replaced_and_completed_passes_are_summed() {
        let mut metrics = Metrics::default();
        for event in [
            json!({"event":"lm_progress","stage":"plan","seconds":1.0,"elapsed":1.0,"tokens":20}),
            json!({"event":"lm_progress","stage":"plan","seconds":2.0,"elapsed":2.0,"tokens":60}),
            json!({"event":"stage_end","stage":"plan","seconds":3.0,"elapsed":3.0,"tokens":90}),
            json!({"event":"stage_end","stage":"plan","seconds":1.0,"elapsed":4.0,"tokens":30}),
            json!({"event":"dit","seconds":2.0,"elapsed":5.0}),
            json!({"event":"dit","seconds":4.0,"elapsed":10.0}),
            json!({"event":"decoder","seconds":0.5,"elapsed":5.5}),
            json!({"event":"decoder","seconds":1.5,"elapsed":11.5}),
            json!({"event":"first_pcm","elapsed":5.5}),
        ] {
            metrics.event(&event);
        }
        let rows = metrics.rows(23);
        assert!(rows[0].0.contains("4.00 s · 120 tok · 30.0 tok/s"));
        assert!(rows[3].0.contains("6.00 s · 3.00 s/win · 2 win"));
        assert!(rows[4].0.contains("2.00 s · 1.00 s/win · 2 win"));
        assert_eq!(metrics.first_audio, Some(5.5));
        assert_eq!(metrics.elapsed, 11.5);
        assert_eq!(rows[0].0.matches('█').count(), 8);
    }

    #[test]
    fn old_events_do_not_invent_tokens_or_count_supplied_scores() {
        let mut metrics = Metrics::default();
        metrics.event(&json!({"event":"stage_end","stage":"plan","seconds":1.0}));
        metrics.event(&json!({"event":"stage_end","stage":"abc","reason":"given","seconds":0.0}));
        let rows = metrics.rows(20);
        assert!(rows[0].0.contains("tok/s --"));
        assert!(!rows[0].0.contains('█'));
        assert!(rows[1].0.contains("provided score"));
    }

    #[test]
    fn resume_retains_partial_pass_without_counting_its_prefix_again() {
        let mut metrics = Metrics::default();
        for event in [
            json!({"event":"lm_progress","stage":"music","seconds":2.0,"elapsed":3.0,"tokens":100}),
            json!({"event":"lm_progress","stage":"music","seconds":0.0,"elapsed":3.0,"tokens":0}),
            json!({"event":"stage_end","stage":"music","seconds":1.0,"elapsed":4.0,"tokens":50}),
        ] {
            metrics.event(&event);
        }
        assert!(
            metrics.rows(20)[2]
                .0
                .contains("3.00 s · 150 tok · 50.0 tok/s")
        );
    }
}
