// Update check: the UI calls update_check once at start and then once a day,
// and only while the setting "Check for updates" is on (Settings ›
// Appearance). It asks GitHub for the latest release and reports it when it
// is newer than this app; prereleases and drafts never count.
//
// Only after the user agrees does update_install (Windows) download the
// installer and the release's SHA256SUMS.txt, check the installer against its
// line there and start it. The installer updates the app and the service in
// place (one UAC prompt); the app then quits so the installer can replace it.
// On a checksum mismatch the download is deleted and nothing is started. The
// downloaded file stays open without write or delete sharing from the check
// until the installer runs, so it cannot be swapped in between.
//
// On Linux the app installs nothing: the notice offers the package that fits
// how RootMind was installed (.deb, .rpm or AppImage) and the command for it.
//
// Requests go over HTTPS only, to api.github.com and github.com and the
// asset host GitHub redirects downloads to. They carry "RootMind/<version>"
// as User-Agent and nothing about documents, folders or use. Release pages
// and download links from the API's answer are only used when they point
// into this repository's releases.

use std::path::{Path, PathBuf};
use std::time::Duration;

use semver::Version;
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use tauri::AppHandle;

const LATEST_URL: &str = "https://api.github.com/repos/cgaeking/rootmind/releases/latest";
/// Release pages and downloads must lie below this.
const RELEASES_PREFIX: &str = "https://github.com/cgaeking/rootmind/releases/";

/// Release asset names (release.yml).
const INSTALLER: &str = "RootMind-Setup-x64.exe";
const SUMS: &str = "SHA256SUMS.txt";
const DEB: &str = "RootMind-amd64.deb";
const RPM: &str = "RootMind-x86_64.rpm";
const APPIMAGE: &str = "RootMind-x86_64.AppImage";

const MAX_JSON: u64 = 1024 * 1024;
#[cfg(windows)]
const MAX_SUMS: u64 = 64 * 1024;
#[cfg(windows)]
const MAX_INSTALLER: u64 = 1024 * 1024 * 1024;

/// The whole check; it runs in the background and fails quietly.
const CHECK_TIMEOUT: Duration = Duration::from_secs(20);

#[derive(Debug, Deserialize)]
pub struct Release {
    tag_name: String,
    #[serde(default)]
    html_url: String,
    #[serde(default)]
    prerelease: bool,
    #[serde(default)]
    draft: bool,
    #[serde(default)]
    assets: Vec<Asset>,
}

#[derive(Debug, Deserialize)]
struct Asset {
    name: String,
    browser_download_url: String,
}

/// How this copy of RootMind gets an update.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum Install {
    /// Windows: the app downloads, checks and starts the installer.
    Installer,
    /// Linux packages and the AppImage: the notice offers the download.
    Deb,
    Rpm,
    Appimage,
    /// Only the release page.
    Link,
}

/// A newer release, over IPC.
#[derive(Debug, PartialEq, Eq, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Update {
    pub version: String,
    /// The release page (release notes).
    pub notes_url: String,
    pub install: Install,
    /// The download for `install` (not for Link).
    pub download_url: Option<String>,
}

/// What update_install did, over IPC. Only Windows installs, so elsewhere
/// only Unsupported is ever built.
#[cfg_attr(not(windows), allow(dead_code))]
#[derive(Debug, PartialEq, Eq, Serialize)]
#[serde(tag = "result", rename_all = "snake_case")]
pub enum InstallResult {
    /// The installer runs; the app quits.
    Started,
    /// The user declined the UAC prompt.
    Cancelled,
    /// The download does not match SHA256SUMS.txt (or is not listed there):
    /// deleted, nothing started.
    Mismatch,
    /// Download or start failed, or the latest release is no longer the one offered.
    Failed,
    /// Not on this platform (Linux installs through the notice).
    #[cfg_attr(windows, allow(dead_code))]
    Unsupported,
}

pub fn parse_release(json: &str) -> Result<Release, String> {
    serde_json::from_str(json).map_err(|e| e.to_string())
}

/// The release's version when it is a final release newer than `current`.
pub fn newer(current: &str, release: &Release) -> Option<Version> {
    if release.prerelease || release.draft {
        return None;
    }
    let tag = release
        .tag_name
        .strip_prefix('v')
        .unwrap_or(&release.tag_name);
    let version = Version::parse(tag).ok()?;
    if !version.pre.is_empty() {
        return None;
    }
    let current = Version::parse(current).ok()?;
    (version > current).then_some(version)
}

/// The download URL of the asset `name`, if it lies in this repository's releases.
fn asset_url<'a>(release: &'a Release, name: &str) -> Option<&'a str> {
    release
        .assets
        .iter()
        .find(|a| a.name == name)
        .map(|a| a.browser_download_url.as_str())
        .filter(|url| url.starts_with(RELEASES_PREFIX))
}

/// The update `release` offers to this app, if it is newer.
pub fn update_for(current: &str, release: &Release, install: Install) -> Option<Update> {
    let version = newer(current, release)?;
    let notes_url = if release.html_url.starts_with(RELEASES_PREFIX) {
        release.html_url.clone()
    } else {
        format!("{RELEASES_PREFIX}tag/{}", release.tag_name)
    };
    let asset = match install {
        Install::Installer => {
            // Without the checksums the installer cannot be checked.
            asset_url(release, SUMS).and_then(|_| asset_url(release, INSTALLER))
        }
        Install::Deb => asset_url(release, DEB),
        Install::Rpm => asset_url(release, RPM),
        Install::Appimage => asset_url(release, APPIMAGE),
        Install::Link => None,
    };
    let (install, download_url) = match asset {
        Some(url) => (install, Some(url.to_string())),
        None => (Install::Link, None),
    };
    Some(Update {
        version: version.to_string(),
        notes_url,
        install,
        download_url,
    })
}

fn parse_hex32(hex: &str) -> Option<[u8; 32]> {
    if hex.len() != 64 || !hex.is_ascii() {
        return None;
    }
    let mut out = [0u8; 32];
    for (i, byte) in out.iter_mut().enumerate() {
        *byte = u8::from_str_radix(&hex[2 * i..2 * i + 2], 16).ok()?;
    }
    Some(out)
}

/// The SHA-256 that `sums` (sha256sum output: "<hex>  <name>", or
/// "<hex> *<name>" in binary mode) lists for `file`.
#[cfg_attr(not(windows), allow(dead_code))]
pub fn listed_sha256(sums: &str, file: &str) -> Option<[u8; 32]> {
    sums.lines().find_map(|line| {
        let mut parts = line.split_whitespace();
        let (Some(hex), Some(name), None) = (parts.next(), parts.next(), parts.next()) else {
            return None;
        };
        (name.strip_prefix('*').unwrap_or(name) == file).then(|| parse_hex32(hex))?
    })
}

/// How this copy was installed. Windows always has the installer; on Linux
/// the AppImage sets APPIMAGE, and otherwise the package manager decides.
fn install_kind() -> Install {
    if cfg!(windows) {
        Install::Installer
    } else if cfg!(target_os = "linux") {
        if std::env::var_os("APPIMAGE").is_some() {
            Install::Appimage
        } else if Path::new("/usr/bin/dpkg").exists() {
            Install::Deb
        } else if Path::new("/usr/bin/rpm").exists() {
            Install::Rpm
        } else {
            Install::Link
        }
    } else {
        Install::Link
    }
}

/// HTTPS only (rustls, bundled Mozilla roots).
fn agent(global_timeout: Option<Duration>) -> ureq::Agent {
    ureq::Agent::config_builder()
        .https_only(true)
        .user_agent(format!("RootMind/{}", env!("CARGO_PKG_VERSION")))
        .timeout_global(global_timeout)
        .timeout_connect(Some(Duration::from_secs(10)))
        .timeout_per_read(Some(Duration::from_secs(30)))
        .build()
        .new_agent()
}

fn get_text(agent: &ureq::Agent, url: &str, limit: u64) -> Result<String, String> {
    let mut response = agent
        .get(url)
        .header("Accept", "application/vnd.github+json")
        .call()
        .map_err(|e| e.to_string())?;
    response
        .body_mut()
        .with_config()
        .limit(limit)
        .read_to_string()
        .map_err(|e| e.to_string())
}

fn latest(agent: &ureq::Agent) -> Result<Release, String> {
    parse_release(&get_text(agent, LATEST_URL, MAX_JSON)?)
}

async fn blocking<T: Send + 'static>(f: impl FnOnce() -> T + Send + 'static) -> Result<T, String> {
    tauri::async_runtime::spawn_blocking(f)
        .await
        .map_err(|e| e.to_string())
}

/// A newer release, or null. Errors (offline, GitHub not reachable) reject;
/// the UI ignores them.
#[tauri::command]
pub async fn update_check() -> Result<Option<Update>, String> {
    blocking(|| {
        // The installer that brought this version is no longer needed.
        if let Ok(current) = Version::parse(env!("CARGO_PKG_VERSION")) {
            let _ = std::fs::remove_dir_all(download_dir(&current));
        }
        let release = latest(&agent(Some(CHECK_TIMEOUT)))?;
        Ok(update_for(
            env!("CARGO_PKG_VERSION"),
            &release,
            install_kind(),
        ))
    })
    .await?
}

/// Download, check and start the installer of `version` (Windows). On
/// Started the app quits.
#[tauri::command]
pub async fn update_install(app: AppHandle, version: String) -> Result<InstallResult, String> {
    #[cfg(windows)]
    {
        let hwnd = main_hwnd(&app);
        let result = blocking(move || windows::install(&version, hwnd)).await?;
        if result == InstallResult::Started {
            app.exit(0);
        }
        Ok(result)
    }
    #[cfg(not(windows))]
    {
        let _ = (app, version);
        Ok(InstallResult::Unsupported)
    }
}

/// The window that owns the UAC prompt.
#[cfg(windows)]
fn main_hwnd(app: &AppHandle) -> isize {
    use tauri::Manager;
    app.get_webview_window("main")
        .and_then(|window| window.hwnd().ok())
        .map(|hwnd| hwnd.0 as isize)
        .unwrap_or(0)
}

/// SHA-256 of everything `reader` yields.
#[cfg_attr(not(windows), allow(dead_code))]
fn sha256_of(mut reader: impl std::io::Read) -> std::io::Result<[u8; 32]> {
    let mut hasher = Sha256::new();
    let mut buf = vec![0u8; 64 * 1024];
    loop {
        let n = reader.read(&mut buf)?;
        if n == 0 {
            break;
        }
        hasher.update(&buf[..n]);
    }
    Ok(hasher.finalize().into())
}

/// The folder for the download of `version` (a semver string: digits,
/// letters, '.', '-', '+').
fn download_dir(version: &Version) -> PathBuf {
    std::env::temp_dir().join(format!("RootMind-update-{version}"))
}

#[cfg(windows)]
mod windows {
    use std::fs::{self, File, OpenOptions};
    use std::io::{self, BufWriter, Write};
    use std::os::windows::fs::OpenOptionsExt;
    use std::path::{Path, PathBuf};

    use super::*;
    use crate::win::elevate::{launch, Launch};

    /// Others may read the file while we hold it, but not write or delete it.
    const FILE_SHARE_READ: u32 = 0x1;

    enum Fail {
        Mismatch,
        Other(String),
    }

    impl From<String> for Fail {
        fn from(e: String) -> Self {
            Fail::Other(e)
        }
    }

    impl From<io::Error> for Fail {
        fn from(e: io::Error) -> Self {
            Fail::Other(e.to_string())
        }
    }

    pub fn install(version: &str, hwnd: isize) -> InstallResult {
        let (path, held) = match download_checked(version) {
            Ok(verified) => verified,
            Err(Fail::Mismatch) => return InstallResult::Mismatch,
            Err(Fail::Other(e)) => {
                eprintln!("update download failed: {e}");
                return InstallResult::Failed;
            }
        };
        let result = match launch(&path, hwnd) {
            Ok(Launch::Started) => InstallResult::Started,
            Ok(Launch::Cancelled) => InstallResult::Cancelled,
            Err(e) => {
                eprintln!("could not start the installer: {e}");
                InstallResult::Failed
            }
        };
        drop(held);
        result
    }

    /// The installer of `version`, downloaded and matched against
    /// SHA256SUMS.txt, and a handle that keeps it from being changed.
    fn download_checked(version: &str) -> Result<(PathBuf, File), Fail> {
        let agent = agent(None);
        let release = latest(&agent)?;
        let offered = newer(env!("CARGO_PKG_VERSION"), &release)
            .filter(|v| v.to_string() == version)
            .ok_or_else(|| Fail::Other(format!("{version} is no longer the latest release")))?;
        fetch_verified(&agent, &release, &download_dir(&offered))
    }

    /// Download the installer of `release` into `dir` (emptied first) and
    /// match it against the release's SHA256SUMS.txt.
    fn fetch_verified(
        agent: &ureq::Agent,
        release: &Release,
        dir: &Path,
    ) -> Result<(PathBuf, File), Fail> {
        let installer_url = asset_url(release, INSTALLER)
            .ok_or_else(|| Fail::Other("the release has no installer".into()))?;
        let sums_url = asset_url(release, SUMS)
            .ok_or_else(|| Fail::Other("the release has no SHA256SUMS.txt".into()))?;

        let sums = get_text(agent, sums_url, MAX_SUMS)?;
        let expected = listed_sha256(&sums, INSTALLER).ok_or(Fail::Mismatch)?;

        let _ = fs::remove_dir_all(dir);
        fs::create_dir_all(dir)?;
        let path = dir.join(INSTALLER);
        download(agent, installer_url, &path)?;

        let held = OpenOptions::new()
            .read(true)
            .share_mode(FILE_SHARE_READ)
            .open(&path)?;
        if sha256_of(&held)? != expected {
            drop(held);
            let _ = fs::remove_dir_all(dir);
            return Err(Fail::Mismatch);
        }
        Ok((path, held))
    }

    fn download(agent: &ureq::Agent, url: &str, path: &Path) -> Result<(), Fail> {
        let mut response = agent.get(url).call().map_err(|e| e.to_string())?;
        let mut reader = response
            .body_mut()
            .with_config()
            .limit(MAX_INSTALLER)
            .reader();
        let mut out = BufWriter::new(File::create(path)?);
        io::copy(&mut reader, &mut out)?;
        out.flush()?;
        out.into_inner().map_err(|e| e.into_error())?.sync_all()?;
        Ok(())
    }

    #[cfg(test)]
    mod tests {
        use super::*;

        /// Downloads the latest installer and checks it for real:
        /// `cargo test -- --ignored live`.
        #[test]
        #[ignore = "needs the network"]
        fn live_installer_matches_its_checksum() {
            let agent = agent(None);
            let release = latest(&agent).unwrap();
            let dir = std::env::temp_dir().join("RootMind-update-test");
            let result = fetch_verified(&agent, &release, &dir);
            assert!(result.is_ok(), "download or checksum failed");
            let (path, held) = result.ok().unwrap();
            // The held file cannot be replaced or deleted.
            assert!(fs::remove_file(&path).is_err());
            assert!(OpenOptions::new().write(true).open(&path).is_err());
            drop(held);
            fs::remove_dir_all(&dir).unwrap();
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const HEX: &str = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"; // pragma: allowlist secret (test pattern)

    fn release(tag: &str, prerelease: bool, assets: &[&str]) -> Release {
        let assets: Vec<String> = assets
            .iter()
            .map(|name| {
                format!(
                    r#"{{"name":"{name}","browser_download_url":"https://github.com/cgaeking/rootmind/releases/download/{tag}/{name}"}}"#
                )
            })
            .collect();
        parse_release(&format!(
            r#"{{"tag_name":"{tag}","html_url":"https://github.com/cgaeking/rootmind/releases/tag/{tag}","prerelease":{prerelease},"draft":false,"assets":[{}]}}"#,
            assets.join(",")
        ))
        .unwrap()
    }

    #[test]
    fn only_a_newer_final_release_counts() {
        assert_eq!(
            newer("2.10.1", &release("v2.11.0", false, &[]))
                .unwrap()
                .to_string(),
            "2.11.0"
        );
        assert!(newer("2.10.1", &release("v2.10.1", false, &[])).is_none());
        assert!(newer("2.10.1", &release("v2.9.9", false, &[])).is_none());
        assert!(newer("2.10.1", &release("v2.11.0", true, &[])).is_none());
        assert!(newer("2.10.1", &release("v2.11.0-rc.1", false, &[])).is_none());
        assert!(newer("2.10.1", &release("nightly", false, &[])).is_none());
        // Semantic, not textual: 2.10 is newer than 2.9.
        assert!(newer("2.9.0", &release("v2.10.0", false, &[])).is_some());
    }

    #[test]
    fn the_installer_needs_the_checksums() {
        let both = release("v3.0.0", false, &[INSTALLER, SUMS]);
        let update = update_for("2.10.1", &both, Install::Installer).unwrap();
        assert_eq!(update.install, Install::Installer);
        assert_eq!(
            update.download_url.as_deref(),
            Some("https://github.com/cgaeking/rootmind/releases/download/v3.0.0/RootMind-Setup-x64.exe")
        );
        assert_eq!(
            update.notes_url,
            "https://github.com/cgaeking/rootmind/releases/tag/v3.0.0"
        );

        let no_sums = release("v3.0.0", false, &[INSTALLER]);
        let update = update_for("2.10.1", &no_sums, Install::Installer).unwrap();
        assert_eq!(update.install, Install::Link);
        assert_eq!(update.download_url, None);
    }

    #[test]
    fn linux_gets_its_package() {
        let r = release("v3.0.0", false, &[DEB, RPM, APPIMAGE]);
        let deb = update_for("2.10.1", &r, Install::Deb).unwrap();
        assert!(deb.download_url.unwrap().ends_with("/RootMind-amd64.deb"));
        let rpm = update_for("2.10.1", &r, Install::Rpm).unwrap();
        assert!(rpm.download_url.unwrap().ends_with("/RootMind-x86_64.rpm"));
        let appimage = update_for("2.10.1", &r, Install::Appimage).unwrap();
        assert!(appimage
            .download_url
            .unwrap()
            .ends_with("/RootMind-x86_64.AppImage"));
    }

    #[test]
    fn links_outside_the_repository_are_not_used() {
        let r = parse_release(&format!(
            r#"{{"tag_name":"v3.0.0","html_url":"https://example.com/x","assets":[
                {{"name":"{INSTALLER}","browser_download_url":"https://example.com/{INSTALLER}"}},
                {{"name":"{SUMS}","browser_download_url":"https://example.com/{SUMS}"}}]}}"#
        ))
        .unwrap();
        let update = update_for("2.10.1", &r, Install::Installer).unwrap();
        assert_eq!(update.install, Install::Link);
        assert_eq!(
            update.notes_url,
            "https://github.com/cgaeking/rootmind/releases/tag/v3.0.0"
        );
    }

    #[test]
    fn reads_sha256sum_lines() {
        let sums = format!(
            "{HEX}  RootMind-amd64.deb\n{}  {INSTALLER}\n",
            HEX.replace('0', "f")
        );
        let expected = parse_hex32(&HEX.replace('0', "f")).unwrap();
        assert_eq!(listed_sha256(&sums, INSTALLER), Some(expected));
        assert_eq!(
            listed_sha256(&format!("{HEX} *{INSTALLER}"), INSTALLER),
            parse_hex32(HEX)
        );
        assert_eq!(listed_sha256(&sums, "other.exe"), None);
        assert_eq!(listed_sha256(&format!("xyz  {INSTALLER}"), INSTALLER), None);
        assert_eq!(
            listed_sha256(&format!("{}  {INSTALLER}", &HEX[..62]), INSTALLER),
            None
        );
    }

    #[test]
    fn hashes_a_reader() {
        // SHA-256 of "abc" (FIPS 180-2).
        let digest = sha256_of(&b"abc"[..]).unwrap();
        assert_eq!(
            digest,
            parse_hex32("ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad") // pragma: allowlist secret (SHA-256 of "abc")
                .unwrap()
        );
    }

    #[test]
    fn ipc_shapes() {
        let update = Update {
            version: "3.0.0".into(),
            notes_url: "u".into(),
            install: Install::Appimage,
            download_url: None,
        };
        assert_eq!(
            serde_json::to_value(&update).unwrap(),
            serde_json::json!({"version": "3.0.0", "notesUrl": "u", "install": "appimage", "downloadUrl": null})
        );
        assert_eq!(
            serde_json::to_value(InstallResult::Mismatch).unwrap(),
            serde_json::json!({"result": "mismatch"})
        );
    }

    /// Asks GitHub for real: `cargo test -- --ignored live`.
    #[test]
    #[ignore = "needs the network"]
    fn live_latest_release() {
        let release = latest(&agent(Some(CHECK_TIMEOUT))).unwrap();
        assert!(!release.prerelease);
        assert!(newer("0.0.1", &release).is_some());
        let update = update_for("0.0.1", &release, Install::Installer).unwrap();
        assert_eq!(update.install, Install::Installer);
    }

    #[test]
    fn the_download_folder_is_named_after_the_version() {
        let dir = download_dir(&Version::parse("3.0.0").unwrap());
        assert!(dir.ends_with("RootMind-update-3.0.0"));
    }
}
