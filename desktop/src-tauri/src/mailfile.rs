// Open an attachment of an e-mail. The webview fetches it from the backend and
// passes its bytes here; they go to a file in the app's cache folder, which
// is emptied at the next start, and open in the default program.
//
// Attachments come from strangers. Only document and picture types open, no
// programs, scripts, shortcuts or web pages, and on Windows the file is marked
// as coming from the internet, so Office opens it in Protected View.

use std::fs;
use std::path::{Path, PathBuf};

use tauri::ipc::{InvokeBody, Request};
use tauri::{AppHandle, Manager};

/// Keep in step with `openable` in src/api/mail.ts.
const OPENABLE: &[&str] = &[
    "txt", "md", "csv", "pdf", "docx", "doc", "xlsx", "xls", "pptx", "png", "jpg", "jpeg", "tif",
    "tiff", "bmp", "webp",
];
const MAX_STEM_CHARS: usize = 80;

fn folder(app: &AppHandle) -> Result<PathBuf, String> {
    let cache = app.path().app_cache_dir().map_err(|e| e.to_string())?;
    Ok(cache.join("attachments"))
}

/// Delete the attachments opened in earlier runs (one still in use stays until the next start).
pub fn clean_up(app: &AppHandle) {
    if let Ok(dir) = folder(app) {
        let _ = fs::remove_dir_all(dir);
    }
}

/// A safe file name for an attachment; None for a type that is not opened.
fn file_name(name: &str) -> Option<String> {
    let (stem, extension) = name.rsplit_once('.')?;
    let extension = extension.to_ascii_lowercase();
    if !OPENABLE.contains(&extension.as_str()) {
        return None;
    }
    let clean: String = stem
        .chars()
        .map(|c| {
            if c.is_control() || r#"<>:"/\|?*"#.contains(c) {
                '_'
            } else {
                c
            }
        })
        .take(MAX_STEM_CHARS)
        .collect();
    // The prefix keeps names such as "CON" and ".." ordinary.
    let clean = clean.trim_matches([' ', '.']);
    let device = matches!(
        clean
            .split('.')
            .next()
            .unwrap_or("")
            .trim_end()
            .to_ascii_uppercase()
            .as_str(),
        "CON" | "PRN" | "AUX" | "NUL"
    ) || (clean.len() >= 4
        && clean.is_char_boundary(3)
        && matches!(clean[..3].to_ascii_uppercase().as_str(), "COM" | "LPT"));
    let prefix = if clean.is_empty() || device { "_" } else { "" };
    Some(format!("{prefix}{clean}.{extension}"))
}

fn save(dir: &Path, name: &str, data: &[u8]) -> Result<PathBuf, String> {
    let name = file_name(name).ok_or("This file type is not opened")?;
    let mut id = [0u8; 8];
    getrandom::fill(&mut id).map_err(|e| e.to_string())?;
    let dir = dir.join(format!("{:016x}", u64::from_ne_bytes(id)));
    fs::create_dir_all(&dir).map_err(|e| e.to_string())?;
    let path = dir.join(name);
    fs::write(&path, data).map_err(|e| e.to_string())?;
    #[cfg(windows)]
    {
        let mut mark = path.clone().into_os_string();
        mark.push(":Zone.Identifier");
        fs::write(mark, "[ZoneTransfer]\r\nZoneId=3\r\n").map_err(|e| e.to_string())?;
    }
    Ok(path)
}

/// Body: the attachment. Headers: `x-name` (percent-encoded) and `x-page`
/// (the page of a PDF to open, 0 for none).
#[tauri::command]
pub async fn open_mail_attachment(app: AppHandle, request: Request<'_>) -> Result<(), String> {
    let InvokeBody::Raw(data) = request.body() else {
        return Err("no file".into());
    };
    let header = |key: &str| request.headers().get(key).and_then(|v| v.to_str().ok());
    let name = percent_encoding::percent_decode_str(header("x-name").unwrap_or_default())
        .decode_utf8_lossy()
        .into_owned();
    let page = header("x-page").and_then(|v| v.parse().ok()).unwrap_or(0);
    let path = save(&folder(&app)?, &name, data)?;
    if page > 0 && crate::pdfpage::open_pdf_page(path.clone(), page).await {
        return Ok(());
    }
    tauri_plugin_opener::open_path(path, None::<&str>).map_err(|e| e.to_string())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn opens_documents_and_nothing_that_runs() {
        assert_eq!(
            file_name("Rechnung März.PDF").as_deref(),
            Some("Rechnung März.pdf")
        );
        for name in [
            "a.exe",
            "a.pdf.exe",
            "a.js",
            "a.lnk",
            "a.html",
            "a.htm",
            "a.svg",
            "a.docm",
            "a.zip",
            "a.pdf.",
            "pdf",
            "",
        ] {
            assert_eq!(file_name(name), None, "{name}");
        }
    }

    #[test]
    fn names_stay_inside_the_folder() {
        assert_eq!(file_name("../../a.pdf").as_deref(), Some("_.._a.pdf"));
        assert_eq!(file_name(r"C:\x\a.txt").as_deref(), Some("C__x_a.txt"));
        assert_eq!(
            file_name("evil.exe:a.txt").as_deref(),
            Some("evil.exe_a.txt")
        );
        assert_eq!(file_name("con.txt").as_deref(), Some("_con.txt"));
        assert_eq!(file_name("lpt1.txt").as_deref(), Some("_lpt1.txt"));
        assert_eq!(file_name("...pdf").as_deref(), Some("_.pdf"));
        assert!(
            file_name(&format!("{}.pdf", "ä".repeat(300)))
                .unwrap()
                .chars()
                .count()
                < 100
        );
    }

    #[test]
    fn saves_each_attachment_in_its_own_folder() {
        let root = std::env::temp_dir().join(format!("rootmind-mail-{}", std::process::id()));
        let first = save(&root, "a.txt", b"one").unwrap();
        let second = save(&root, "a.txt", b"two").unwrap();
        assert_ne!(first, second);
        assert_eq!(fs::read(&first).unwrap(), b"one");
        assert!(save(&root, "a.exe", b"x").is_err());
        fs::remove_dir_all(root).unwrap();
    }
}
