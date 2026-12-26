import { Banner, Button } from "../components/ui";
import { labels } from "../i18n/labels";
import { useUpdateStore } from "../state/updateStore";
import { openExternal } from "../utils/openExternal";
import type { Update } from "../api/update";
import styles from "./UpdateBanner.module.css";

/** The command that installs a downloaded Linux package. */
function installCommand(update: Update): string | null {
  switch (update.install) {
    case "deb":
      return "sudo apt install ./RootMind-amd64.deb";
    case "rpm":
      return "sudo dnf install ./RootMind-x86_64.rpm";
    default:
      return null;
  }
}

/** The notice of a newer release: Update (Windows) or Download (Linux), Later, What's new. */
export function UpdateBanner() {
  const available = useUpdateStore((s) => s.available);
  const dismissed = useUpdateStore((s) => s.dismissed);
  const installing = useUpdateStore((s) => s.installing);
  const note = useUpdateStore((s) => s.note);
  const install = useUpdateStore((s) => s.install);
  const dismiss = useUpdateStore((s) => s.dismiss);

  if (!available || available.version === dismissed) return null;

  const command = installCommand(available);
  // After a failed or unverified download, the release page is what is left.
  const canInstall = available.install === "installer" && note === null;
  const downloadUrl = available.install !== "installer" ? available.downloadUrl : null;

  return (
    <div className={styles.wrap} role="status">
      <Banner tone="info">
        <div className={styles.row}>
          <span className={styles.text}>{labels.update.available(available.version)}</span>
          <div className={styles.actions}>
            {canInstall && (
              <Button variant="primary" disabled={installing} onClick={() => void install()}>
                {installing ? labels.update.downloading : labels.update.update}
              </Button>
            )}
            {downloadUrl && (
              <Button variant="primary" onClick={() => void openExternal(downloadUrl)}>
                {labels.update.download}
              </Button>
            )}
            <Button onClick={() => void openExternal(available.notesUrl)}>
              {labels.update.whatsNew}
            </Button>
            <Button disabled={installing} onClick={dismiss}>
              {labels.update.later}
            </Button>
          </div>
        </div>
        {command && (
          <div className={styles.detail}>
            {labels.update.installWith} <code>{command}</code>
          </div>
        )}
        {note && <div className={styles.detail}>{labels.update[note]}</div>}
      </Banner>
    </div>
  );
}
