import { useEffect, useState } from "react";
import { getMail, mailError, openAttachment, openable } from "../api/mail";
import { AbortedError } from "../api/client";
import { labels } from "../i18n/labels";
import type { MailMessage } from "../types/api";
import { Dialog } from "./Dialog";
import { Banner, Button } from "./ui";
import styles from "./MailDialog.module.css";

/** The e-mail of a hit as plain text, read live from the mail server. */
export function MailDialog({ docId, onClose }: { docId: string; onClose: () => void }) {
  const [mail, setMail] = useState<MailMessage | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [opening, setOpening] = useState<number | null>(null);

  useEffect(() => {
    const abort = new AbortController();
    setMail(null);
    setError(null);
    getMail(docId, abort.signal)
      .then(setMail)
      .catch((e) => {
        if (!(e instanceof AbortedError)) setError(mailError(e));
      });
    return () => abort.abort();
  }, [docId]);

  async function open(index: number, name: string) {
    setError(null);
    setOpening(index);
    try {
      await openAttachment(docId, name, index);
    } catch (e) {
      setError(mailError(e));
    } finally {
      setOpening(null);
    }
  }

  const t = labels.mail;
  const rows: [string, string][] = mail
    ? [
        [t.from, mail.from],
        [t.to, mail.to],
        [t.cc, mail.cc],
        [t.date, mail.date ? new Date(mail.date).toLocaleString(labels.locale) : ""],
        [t.folder, mail.folder],
      ]
    : [];

  return (
    <Dialog
      title={mail ? mail.subject || t.noSubject : t.show}
      wide
      onClose={onClose}
      actions={<Button onClick={onClose}>{labels.common.close}</Button>}
    >
      {!mail && !error && <p className="muted">{labels.common.loading}</p>}
      {mail && (
        <>
          <dl className={styles.head}>
            {rows.map(
              ([name, value]) =>
                value && (
                  <div key={name}>
                    <dt>{name}</dt>
                    <dd>{value}</dd>
                  </div>
                ),
            )}
          </dl>
          {mail.text && <div className={styles.text}>{mail.text}</div>}
          {mail.attachments.length > 0 && (
            <div className={styles.attachments}>
              <strong>{t.attachments}</strong>
              {mail.attachments.map((a) =>
                openable(a.name) ? (
                  <button
                    key={a.index}
                    type="button"
                    className={styles.open}
                    disabled={opening !== null}
                    onClick={() => void open(a.index, a.name)}
                  >
                    📄 {a.name}
                  </button>
                ) : (
                  <span key={a.index}>📄 {a.name}</span>
                ),
              )}
            </div>
          )}
        </>
      )}
      {error && <Banner tone="err">{error}</Banner>}
    </Dialog>
  );
}
