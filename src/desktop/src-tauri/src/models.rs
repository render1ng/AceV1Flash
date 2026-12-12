//! Model downloads for the setup page: what this computer's configuration needs from the
//! hub, and one download at a time that the page follows and can stop.
use acemusic::fetch::{self, Hub, Progress, Source};
use acemusic::plan::{Precision, Runtime};
use anyhow::Result;
use serde::Serialize;
use serde_json::{Value, json};
use std::path::PathBuf;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};

/// What the page asks for: a folder (empty for the default one), the chosen precision,
/// a hub or "auto", and a token the user typed, which is used for this request and
/// never saved.
#[derive(Clone, serde::Deserialize)]
pub struct Request {
    pub path: String,
    pub precision: Option<String>,
    pub source: String,
    pub token: Option<String>,
}

struct Wanted {
    hub: Hub,
    root: PathBuf,
    folders: Vec<&'static str>,
    files: Vec<fetch::RemoteFile>,
}

fn wanted(request: &Request) -> Result<Wanted> {
    let token = request.token.clone().filter(|text| !text.trim().is_empty());
    let hub = match Source::parse(&request.source) {
        Some(source) => Hub::new(source, token),
        // Hugging Face when it answers from here, else ModelScope.
        None => {
            let first = Hub::new(Source::HuggingFace, token.clone());
            if first.reachable() {
                first
            } else {
                Hub::new(Source::ModelScope, token)
            }
        }
    };
    let plan = acemusic::plan::recommend(&acemusic::hardware::detect());
    let runtime = plan.as_ref().map_or(Runtime::Vllm, |plan| plan.runtime);
    let precision = request
        .precision
        .as_deref()
        .and_then(Precision::parse)
        .or(plan.as_ref().map(|plan| plan.precision))
        .unwrap_or(Precision::Bf16);
    let root = match request.path.trim() {
        "" => fetch::default_directory(),
        path => PathBuf::from(path),
    };
    let remote = hub.list()?;
    let mut folders = fetch::folders(runtime, precision, &remote);
    fetch::include_installed(&mut folders, &remote, &root);
    let files = fetch::select(&remote, &folders);
    Ok(Wanted {
        hub,
        root,
        folders,
        files,
    })
}

/// A failure as the page shows it: `kind` picks the page's own words, `message` is the
/// detail under them.
pub fn failure(error: &anyhow::Error) -> Value {
    let (kind, endpoint) = if let Some(refused) = error.downcast_ref::<fetch::Refused>() {
        let kind = if refused.token {
            "forbidden"
        } else {
            "private"
        };
        (kind, Some(&refused.endpoint))
    } else if let Some(silent) = error.downcast_ref::<fetch::Unreachable>() {
        ("unreachable", Some(&silent.endpoint))
    } else {
        ("other", None)
    };
    // Which hub answered so: with "auto" the page does not know which one was asked.
    let source = endpoint.map(|endpoint| {
        if endpoint.contains("modelscope") {
            Source::ModelScope
        } else {
            Source::HuggingFace
        }
    });
    json!({"kind": kind, "source": source, "message": format!("{error:#}")})
}

/// What a download would fetch, without fetching it.
pub fn offer(request: &Request) -> Result<Value> {
    let wanted = wanted(request)?;
    Ok(json!({
        "source": wanted.hub.source,
        "repository": wanted.hub.repository,
        "path": wanted.root,
        "folders": wanted.folders,
        "bytes": wanted.files.iter().map(|file| file.size).sum::<u64>(),
        "remaining_bytes": fetch::remaining(&wanted.root, &wanted.files),
    }))
}

#[derive(Clone, Default, Serialize)]
pub struct Status {
    pub running: bool,
    /// The last download finished and its files are in `path`.
    pub done: bool,
    pub stopped: bool,
    pub error: Option<Value>,
    pub path: Option<PathBuf>,
    pub progress: Progress,
}

#[derive(Default)]
pub struct Downloads {
    pub status: Mutex<Status>,
    cancel: AtomicBool,
}

impl Downloads {
    /// Start a download unless one is running.
    pub fn start(self: &Arc<Self>, request: Request) {
        {
            let mut status = self.status.lock().unwrap();
            if status.running {
                return;
            }
            *status = Status {
                running: true,
                ..Status::default()
            };
        }
        self.cancel.store(false, Ordering::Relaxed);
        let downloads = self.clone();
        std::thread::spawn(move || {
            let result = wanted(&request).and_then(|wanted| {
                downloads.status.lock().unwrap().path = Some(wanted.root.clone());
                fetch::download(
                    &wanted.hub,
                    &wanted.files,
                    &wanted.root,
                    &downloads.cancel,
                    &mut |progress| downloads.status.lock().unwrap().progress = progress.clone(),
                )
            });
            let mut status = downloads.status.lock().unwrap();
            status.running = false;
            match result {
                Ok(()) => status.done = true,
                Err(error) if error.is::<fetch::Cancelled>() => status.stopped = true,
                Err(error) => status.error = Some(failure(&error)),
            }
        });
    }

    /// Ask the running download to stop; what arrived is kept for the next one.
    pub fn stop(&self) {
        self.cancel.store(true, Ordering::Relaxed);
    }
}
