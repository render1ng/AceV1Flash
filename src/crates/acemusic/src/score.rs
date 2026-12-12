//! Score exports stay local to the client. ABC is copied directly; optional
//! format conversion runs once after generation and never loads the models.
use anyhow::{Context, Result, bail};
use std::{
    env, fs,
    io::Write,
    path::Path,
    process::{Command, Stdio},
};

pub fn format(explicit: Option<&str>, output: Option<&str>) -> Result<String> {
    let extension = output
        .filter(|path| *path != "-")
        .and_then(|path| Path::new(path).extension())
        .and_then(|value| value.to_str())
        .map(str::to_ascii_lowercase);
    let kind = explicit.or(extension.as_deref()).unwrap_or("abc");
    match kind {
        "abc" => Ok("abc".into()),
        "mid" | "midi" => Ok("midi".into()),
        "xml" | "musicxml" => Ok("musicxml".into()),
        _ => bail!("Unknown score format '{kind}': use abc, midi or musicxml"),
    }
}

pub fn extension(kind: &str) -> &str {
    if kind == "midi" { "mid" } else { kind }
}

pub fn encode(source: &str, kind: &str) -> Result<Vec<u8>> {
    if source.trim().is_empty() {
        bail!(
            "This song has no score. Generate with --abc, or use `acemusic score ID` to transcribe it."
        );
    }
    if kind == "abc" {
        return Ok(format!("{}\n", source.trim_end()).into_bytes());
    }

    // Converters are optional executables, as with other audio command-line
    // tools. Keep their runtime and dependencies out of the native CLI.
    let directory = env::temp_dir().join(format!("acemusic-score-{}", uuid::Uuid::new_v4()));
    fs::create_dir(&directory)?;
    let result = convert(source, kind, &directory);
    let _ = fs::remove_dir_all(&directory);
    result
}

fn convert(source: &str, kind: &str, directory: &Path) -> Result<Vec<u8>> {
    let input = directory.join("score.abc");
    let output = directory.join("score.mid");
    fs::write(&input, format!("{}\n", source.trim_end()))?;
    let (variable, name) = match kind {
        "midi" => ("ACEMUSIC_ABC2MIDI", "abc2midi"),
        "musicxml" => ("ACEMUSIC_ABC2XML", "abc2xml"),
        _ => bail!("Unknown score format '{kind}'"),
    };
    let executable = env::var_os(variable).unwrap_or_else(|| {
        // A wheel/virtual environment may keep converters beside acemusic even
        // when the user launches the CLI through a symlink outside that folder.
        if let Ok(binary) = env::current_exe().and_then(fs::canonicalize)
            && let Some(parent) = binary.parent()
        {
            for suffix in [std::env::consts::EXE_SUFFIX, ".py"] {
                let candidate = parent.join(format!("{name}{suffix}"));
                if candidate.is_file() {
                    return candidate.into_os_string();
                }
            }
        }
        name.into()
    });
    let mut command = if Path::new(&executable)
        .extension()
        .is_some_and(|ext| ext == "py")
    {
        let mut command = crate::service::python_command();
        command.arg(&executable);
        command
    } else {
        Command::new(&executable)
    };
    command
        .arg(&input)
        .stdin(Stdio::null())
        .env("PYTHONIOENCODING", "utf-8");
    if kind == "midi" {
        command.arg("-o").arg(&output);
    }
    // Includes in generated ABC must never read unrelated local files during
    // conversion. Ordinary score text, including comments, passes through unchanged.
    if source.lines().any(|line| {
        let line = line.trim_start();
        line.starts_with("%%abc-include") || line.starts_with("I:abc-include")
    }) {
        bail!("Score exports do not support external abc-include files");
    }
    let result = command.output().with_context(|| {
        format!("{kind} export needs {name}; install it on PATH or set {variable} to its path")
    })?;
    let diagnostics = format!(
        "{}\n{}",
        String::from_utf8_lossy(&result.stderr),
        if kind == "midi" {
            String::from_utf8_lossy(&result.stdout).into_owned()
        } else {
            String::new()
        }
    );
    // abc2midi can return success while reporting a parse error on stdout.
    let parse_error = diagnostics.lines().any(|line| {
        let line = line.trim_start_matches(['-', ' ']).to_ascii_lowercase();
        line.starts_with("error") || line.starts_with("conversion error")
    });
    if !result.status.success() || parse_error {
        bail!("{name} failed: {}", diagnostics.trim());
    }
    let bytes = if kind == "midi" {
        fs::read(output).context("abc2midi produced no MIDI file")?
    } else {
        result.stdout
    };
    let valid = if kind == "midi" {
        bytes.starts_with(b"MThd")
    } else {
        String::from_utf8_lossy(&bytes).contains("<score-partwise")
    };
    if !valid {
        bail!(
            "{name} produced no valid {kind} score: {}",
            diagnostics.trim()
        );
    }
    Ok(bytes)
}

/// Commit a complete export only after conversion succeeds. A failed conversion
/// or write leaves any previous score at the destination untouched.
pub fn save(path: &Path, bytes: &[u8]) -> Result<String> {
    if let Some(parent) = path
        .parent()
        .filter(|parent| !parent.as_os_str().is_empty())
    {
        fs::create_dir_all(parent)?;
    }
    let name = path.file_name().context("Invalid score output path")?;
    let temporary = path.with_file_name(format!(
        ".{}.{}.tmp",
        name.to_string_lossy(),
        rand::random::<u64>()
    ));
    let result = (|| -> Result<()> {
        let mut file = fs::OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(&temporary)?;
        file.write_all(bytes)?;
        file.flush()?;
        drop(file);
        fs::rename(&temporary, path)?;
        Ok(())
    })();
    if result.is_err() {
        let _ = fs::remove_file(&temporary);
    }
    result?;
    Ok(crate::service::canonical(path)?
        .to_string_lossy()
        .into_owned())
}
