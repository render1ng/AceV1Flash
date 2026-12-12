//! Ship the matching Python sources inside each native release, without weights.
use flate2::{Compression, write::GzEncoder};
use sha2::{Digest, Sha256};
use std::{env, fs, path::Path};

fn append(builder: &mut tar::Builder<GzEncoder<Vec<u8>>>, root: &Path, path: &Path) {
    if path.is_dir() {
        println!("cargo:rerun-if-changed={}", path.display());
        let mut entries: Vec<_> = fs::read_dir(path)
            .unwrap()
            .map(|entry| entry.unwrap().path())
            .collect();
        entries.sort();
        for entry in entries {
            let name = entry.file_name().unwrap().to_string_lossy();
            if !matches!(name.as_ref(), "__pycache__" | "node_modules" | ".DS_Store") {
                append(builder, root, &entry);
            }
        }
    } else if path.is_file() {
        // Only source and package data belong in the installer. Never embed compiled
        // Python, model weights, development environments or generated recordings.
        let extension = path.extension().and_then(|s| s.to_str()).unwrap_or("");
        if !matches!(
            extension,
            "py" | "json" | "toml" | "lock" | "in" | "html" | "css" | "js" | "txt" | "md"
        ) {
            return;
        }
        println!("cargo:rerun-if-changed={}", path.display());
        let bytes = fs::read(path).unwrap();
        let mut header = tar::Header::new_gnu();
        header.set_size(bytes.len() as u64);
        header.set_mode(0o644);
        header.set_mtime(0);
        header.set_cksum();
        builder
            .append_data(&mut header, path.strip_prefix(root).unwrap(), &bytes[..])
            .unwrap();
    }
}

fn main() {
    let manifest = env::var("CARGO_MANIFEST_DIR").unwrap();
    let root = Path::new(&manifest).join("../../..");
    assert!(
        root.join("uv.lock").is_file(),
        "Run uv lock before building a native release"
    );
    let mut builder = tar::Builder::new(GzEncoder::new(Vec::new(), Compression::default()));
    for name in ["pyproject.toml", "uv.lock", "acemusic"] {
        let path = root.join(name);
        println!("cargo:rerun-if-changed={}", path.display());
        append(&mut builder, &root, &path);
    }
    let bytes = builder.into_inner().unwrap().finish().unwrap();
    let revision = format!("{:x}", Sha256::digest(&bytes));
    fs::write(
        Path::new(&env::var("OUT_DIR").unwrap()).join("runtime.tar.gz"),
        bytes,
    )
    .unwrap();
    println!("cargo:rustc-env=ACEMUSIC_RUNTIME_REVISION={revision}");
}
