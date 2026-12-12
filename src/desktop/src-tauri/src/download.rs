//! Native Save As for the existing HTTP exports. Keep dialogs off the UI thread.
use crate::menu_text::Current;
use anyhow::{Context, Result};
use std::{collections::HashMap, path::PathBuf, sync::Mutex, time::Duration};
use tauri::Manager;
use tauri_plugin_dialog::DialogExt;

#[derive(Default)]
pub struct LastDownload(pub Mutex<Option<PathBuf>>);

pub fn save(app: tauri::AppHandle, url: url::Url, suggested: String) {
    std::thread::spawn(move || {
        let labels = app.state::<Current>().0.lock().unwrap().clone();
        if let Err(error) = save_file(&app, &url, &suggested, &labels) {
            let text = labels["save_failed"].replace("{error}", &format!("{error:#}"));
            app.dialog()
                .message(text)
                .title("ACE Music")
                .blocking_show();
        }
    });
}

/// Ask where to save, then receive the file there. `labels` word the errors in the desktop
/// language.
fn save_file(
    app: &tauri::AppHandle,
    url: &url::Url,
    suggested: &str,
    labels: &HashMap<String, String>,
) -> Result<()> {
    let Some(selected) = app
        .dialog()
        .file()
        .set_file_name(suggested)
        .blocking_save_file()
    else {
        return Ok(());
    };
    let destination = selected
        .into_path()
        .context(labels["save_local_path"].clone())?;
    receive(url, &destination, labels)?;
    *app.state::<LastDownload>().0.lock().unwrap() = Some(destination);
    Ok(())
}

fn receive(
    url: &url::Url,
    destination: &std::path::Path,
    labels: &HashMap<String, String>,
) -> Result<()> {
    let parent = destination
        .parent()
        .context(labels["save_no_folder"].clone())?;
    let agent: ureq::Agent = ureq::Agent::config_builder()
        .timeout_global(Some(Duration::from_secs(300)))
        .proxy(None)
        .build()
        .into();
    let mut response = agent.get(url.as_str()).call()?;
    // Only replace the selected file after the full response has been received.
    let mut temporary = tempfile::NamedTempFile::new_in(parent)?;
    let length = response
        .headers()
        .get("content-length")
        .and_then(|value| value.to_str().ok())
        .and_then(|value| value.parse::<u64>().ok());
    let copied = std::io::copy(&mut response.body_mut().as_reader(), &mut temporary)?;
    if length.is_some_and(|length| length != copied) {
        anyhow::bail!(labels["save_incomplete"].clone());
    }
    temporary.as_file().sync_all()?;
    temporary.persist(destination)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::{Read, Write};

    fn response(body: &'static [u8]) -> url::Url {
        let listener = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
        let address = listener.local_addr().unwrap();
        std::thread::spawn(move || {
            let (mut stream, _) = listener.accept().unwrap();
            let mut request = [0; 2048];
            assert!(stream.read(&mut request).unwrap() > 0);
            stream.write_all(body).unwrap();
        });
        format!("http://{address}/audio").parse().unwrap()
    }

    #[test]
    fn interrupted_download_preserves_the_existing_file() {
        let directory = tempfile::tempdir().unwrap();
        let path = directory.path().join("song.flac");
        std::fs::write(&path, b"original audio").unwrap();
        let url =
            response(b"HTTP/1.1 200 OK\r\nContent-Length: 20\r\nConnection: close\r\n\r\npartial");
        let labels = crate::menu_text::for_languages(["en".into()]);
        assert!(receive(&url, &path, &labels).is_err());
        assert_eq!(std::fs::read(path).unwrap(), b"original audio");
        assert_eq!(std::fs::read_dir(directory.path()).unwrap().count(), 1);
    }

    #[test]
    fn successful_download_replaces_only_the_selected_file() {
        let directory = tempfile::tempdir().unwrap();
        let path = directory.path().join("score 中文.abc");
        std::fs::write(&path, b"old score").unwrap();
        let url = response(b"HTTP/1.1 200 OK\r\nContent-Length: 3\r\nConnection: close\r\n\r\nX:1");
        receive(&url, &path, &crate::menu_text::for_languages(["en".into()])).unwrap();
        assert_eq!(std::fs::read(path).unwrap(), b"X:1");
    }
}
