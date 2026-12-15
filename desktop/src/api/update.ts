// The update check and install (src-tauri/src/update.rs).

/** How this copy of RootMind gets an update. */
export type UpdateInstall = "installer" | "deb" | "rpm" | "appimage" | "link";

export interface Update {
  version: string;
  /** The release page (release notes). */
  notesUrl: string;
  install: UpdateInstall;
  /** The download for `install` (null for "link"). */
  downloadUrl: string | null;
}

export type InstallResult =
  | { result: "started" }
  | { result: "cancelled" }
  | { result: "mismatch" }
  | { result: "failed" }
  | { result: "unsupported" };

async function call<T>(cmd: string, args?: Record<string, unknown>): Promise<T> {
  const { invoke } = await import("@tauri-apps/api/core");
  return invoke<T>(cmd, args);
}

/** A newer release, or null. Rejects when GitHub cannot be reached. */
export const updateCheck = () => call<Update | null>("update_check");

/** Download, check and start the installer of `version` (Windows). */
export const updateInstall = (version: string) =>
  call<InstallResult>("update_install", { version });
