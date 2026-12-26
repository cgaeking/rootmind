// Open a source PDF at a page. Windows has no general way to pass a page to
// the default viewer, so this looks up which program that is and starts it
// with the option it knows: browsers take "#page=N" on a file: URL, Adobe
// Acrobat and Reader take /A "page=N". For any other viewer (and on Linux)
// nothing is started and the UI opens the file as usual, at its start.
//
// The webview only passes a path and a page number. The program comes from
// the user's file association, never from the webview, and the path must be an
// existing .pdf file, as for the opener scope (capabilities/default.json).

use std::ffi::OsString;
use std::path::{Path, PathBuf};

use tauri::Url;

/// The arguments that open `path` at `page` in `viewer` (the program's path);
/// None when the viewer has no known page option.
#[cfg_attr(not(windows), allow(dead_code))]
fn page_args(viewer: &Path, path: &Path, page: u32) -> Option<Vec<OsString>> {
    let name = viewer.file_name()?.to_str()?.to_ascii_lowercase();
    match name.as_str() {
        "msedge.exe" | "chrome.exe" | "firefox.exe" | "brave.exe" => {
            // from_file_path percent-encodes spaces, '#', '%' and the like, so
            // the URL is one argument and the fragment is only the page.
            let mut url = Url::from_file_path(path).ok()?;
            url.set_fragment(Some(&format!("page={page}")));
            Some(vec![String::from(url).into()])
        }
        "acrobat.exe" | "acrord32.exe" => Some(vec![
            "/A".into(),
            format!("page={page}").into(),
            path.into(),
        ]),
        _ => None,
    }
}

fn has_pdf_extension(path: &Path) -> bool {
    path.extension()
        .is_some_and(|ext| ext.eq_ignore_ascii_case("pdf"))
}

/// An absolute path to an existing PDF; a link must lead to a PDF as well.
fn is_pdf(path: &Path) -> bool {
    path.is_absolute()
        && has_pdf_extension(path)
        && path
            .canonicalize()
            .is_ok_and(|real| real.is_file() && has_pdf_extension(&real))
}

/// Open the PDF `path` at `page` (from 1). False when that is not possible
/// here; the UI then opens the file normally.
#[tauri::command]
pub async fn open_pdf_page(path: PathBuf, page: u32) -> bool {
    tauri::async_runtime::spawn_blocking(move || page > 0 && is_pdf(&path) && open(&path, page))
        .await
        .unwrap_or(false)
}

#[cfg(windows)]
fn open(path: &Path, page: u32) -> bool {
    let Some(viewer) = default_pdf_viewer() else {
        return false;
    };
    let Some(args) = page_args(&viewer, path, page) else {
        return false;
    };
    std::process::Command::new(viewer)
        .args(args)
        .spawn()
        .is_ok()
}

#[cfg(not(windows))]
fn open(_path: &Path, _page: u32) -> bool {
    false
}

/// The program that opens .pdf files for this user.
#[cfg(windows)]
fn default_pdf_viewer() -> Option<PathBuf> {
    use std::os::windows::ffi::OsStringExt;
    use std::ptr;
    use windows_sys::Win32::UI::Shell::{AssocQueryStringW, ASSOCF_NONE, ASSOCSTR_EXECUTABLE};

    let extension = crate::win::wide(".pdf").ok()?;
    let mut buf = [0u16; 1024];
    let mut len = buf.len() as u32;
    // SAFETY: `extension` is NUL-terminated and lives until the call returns;
    // `len` holds the capacity of `buf` in characters, as the call expects.
    let hr = unsafe {
        AssocQueryStringW(
            ASSOCF_NONE,
            ASSOCSTR_EXECUTABLE,
            extension.as_ptr(),
            ptr::null(),
            buf.as_mut_ptr(),
            &mut len,
        )
    };
    if hr != 0 {
        return None;
    }
    let end = buf.iter().position(|&c| c == 0)?;
    let viewer = PathBuf::from(OsString::from_wide(&buf[..end]));
    viewer.is_absolute().then_some(viewer)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[cfg(windows)]
    const DOC: &str = r"C:\My files\50% #1.pdf";
    #[cfg(windows)]
    const DOC_URL: &str = "file:///C:/My%20files/50%25%20%231.pdf#page=7";
    #[cfg(not(windows))]
    const DOC: &str = "/My files/50% #1.pdf";
    #[cfg(not(windows))]
    const DOC_URL: &str = "file:///My%20files/50%25%20%231.pdf#page=7";

    fn args(viewer: &str) -> Option<Vec<OsString>> {
        page_args(Path::new(viewer), Path::new(DOC), 7)
    }

    #[test]
    fn browsers_get_a_file_url_with_the_page() {
        for viewer in ["msedge.exe", "chrome.exe", "Firefox.EXE", "brave.exe"] {
            assert_eq!(args(viewer), Some(vec![DOC_URL.into()]), "{viewer}");
        }
    }

    #[test]
    fn adobe_gets_its_page_option() {
        for viewer in ["Acrobat.exe", "AcroRd32.exe"] {
            assert_eq!(
                args(viewer),
                Some(vec!["/A".into(), "page=7".into(), DOC.into()]),
                "{viewer}"
            );
        }
    }

    #[test]
    fn other_viewers_have_no_page_option() {
        for viewer in ["SumatraPDF.exe", "msedge", "cmd.exe", ""] {
            assert_eq!(args(viewer), None, "{viewer}");
        }
    }

    #[test]
    fn only_existing_pdf_files_count() {
        let dir = std::env::temp_dir().join(format!("rootmind-pdfpage-{}", std::process::id()));
        std::fs::create_dir_all(dir.join("folder.pdf")).unwrap();
        for name in ["a.PDF", "page.html"] {
            std::fs::write(dir.join(name), b"x").unwrap();
        }
        assert!(is_pdf(&dir.join("a.PDF")));
        assert!(!is_pdf(&dir.join("page.html")));
        assert!(!is_pdf(&dir.join("missing.pdf")));
        assert!(!is_pdf(&dir.join("folder.pdf")));
        assert!(!is_pdf(Path::new("a.PDF")));
        std::fs::remove_dir_all(&dir).unwrap();
    }

    /// The association lookup itself: whatever is set, it is a full path.
    #[cfg(windows)]
    #[test]
    fn the_default_viewer_is_an_absolute_path() {
        if let Some(viewer) = default_pdf_viewer() {
            assert!(viewer.is_absolute(), "{}", viewer.display());
        }
    }
}
