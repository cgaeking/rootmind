import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import {
  getMailAccounts,
  mailError,
  removeMailAccount,
  saveMailAccount,
  updateMailAccount,
} from "../api/mail";
import { ConnBanner } from "../components/ConnBanner";
import { ExternalLink } from "../components/ExternalLink";
import { Banner, Button, Field, Row, Section, TextInput } from "../components/ui";
import { isCurrentBackend, useLiveBackend } from "../hooks/useLiveBackend";
import { labels, useLanguage } from "../i18n/labels";
import type { MailAccount } from "../types/api";
import styles from "./FoldersScreen.module.css";

const GMAIL_HOST = "imap.gmail.com";

/** The usual IMAP server of an address, until the user types another one. */
function usualHost(username: string): string {
  const domain = username.split("@")[1]?.trim() ?? "";
  if (/^(gmail|googlemail)\.com$/i.test(domain)) return GMAIL_HOST;
  return domain.includes(".") ? `imap.${domain}` : "";
}

/** "mail.example.org:143" as host and port; the port is optional. */
function hostAndPort(text: string): { host: string; port?: number } {
  const m = text.trim().match(/^([^:]+):(\d+)$/);
  return m ? { host: m[1], port: Number(m[2]) } : { host: text.trim() };
}

/** Gmail only accepts app passwords, also for company addresses with a domain of their own. */
function isGmail(host: string): boolean {
  return /^imap\.(gmail|googlemail)\.com$/i.test(host);
}

/** Google shows an app password in groups of four; the spaces are not part of it. */
function passwordFor(host: string, password: string): string {
  return isGmail(host) ? password.replace(/\s/g, "") : password;
}

/** Where the app password for Gmail comes from. */
function GmailSteps() {
  const t = labels.mail.gmail;
  return (
    <div className={styles.steps}>
      {t.intro}
      <ol>
        <li>
          {t.twoStep}{" "}
          <ExternalLink href="https://myaccount.google.com/signinoptions/two-step-verification">
            {t.twoStepLink}
          </ExternalLink>
        </li>
        <li>
          {t.create}{" "}
          <ExternalLink href="https://myaccount.google.com/apppasswords">{t.createLink}</ExternalLink>
        </li>
        <li>{t.enter}</li>
      </ol>
    </div>
  );
}

const NEW = "";

export function MailScreen() {
  useLanguage();
  const live = useLiveBackend();
  const [accounts, setAccounts] = useState<MailAccount[] | null>(null);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [host, setHost] = useState<string | null>(null);
  const [ignoreSpamTrash, setIgnoreSpamTrash] = useState(true);
  // The account whose password is being entered again.
  const [renew, setRenew] = useState<{ name: string; password: string } | null>(null);
  // The account a request runs for (NEW: the one being added), and what came of the last one.
  const [busy, setBusy] = useState<string | null>(null);
  const [result, setResult] = useState<{ name: string; error?: string; done?: string } | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  useEffect(() => {
    setAccounts(null);
    setPassword("");
    setRenew(null);
    setResult(null);
    setLoadError(null);
    if (!live) return;
    let cancelled = false;
    getMailAccounts()
      .then((r) => {
        if (!cancelled) setAccounts(r.accounts);
      })
      .catch((e) => {
        if (!cancelled) setLoadError(mailError(e));
      });
    return () => {
      cancelled = true;
    };
  }, [live]);

  /** Run a change for the account `name`, then show the accounts as they are now. */
  async function change(name: string, request: () => Promise<unknown>, done?: () => string) {
    setBusy(name);
    setResult(null);
    try {
      await request();
      const now = (await getMailAccounts()).accounts;
      if (!isCurrentBackend(live)) return;
      setAccounts(now);
      if (done) setResult({ name, done: done() });
    } catch (e) {
      if (isCurrentBackend(live)) setResult({ name, error: mailError(e) });
    } finally {
      setBusy(null);
    }
  }

  const server = host ?? usualHost(username);
  const address = hostAndPort(server);

  function add(e: FormEvent) {
    e.preventDefault();
    const account = {
      username: username.trim(),
      password: passwordFor(address.host, password),
      ...address,
      ignore_spam_trash: ignoreSpamTrash,
    };
    void change(
      NEW,
      () => saveMailAccount(account),
      () => {
        setUsername("");
        setPassword("");
        setHost(null);
        setIgnoreSpamTrash(true);
        return labels.mail.added;
      },
    );
  }

  function savePassword(e: FormEvent, a: MailAccount) {
    e.preventDefault();
    const entered = passwordFor(a.host, renew?.password ?? "");
    void change(
      a.name,
      () =>
        saveMailAccount({ username: a.username, password: entered, host: a.host, port: a.port }),
      () => {
        setRenew(null);
        return labels.mail.passwordSaved;
      },
    );
  }

  const outcome = (name: string) =>
    result?.name === name &&
    (result.error ? (
      <Banner tone="err">{result.error}</Banner>
    ) : (
      <span className="muted">{result.done}</span>
    ));

  return (
    <div className="screen">
      <h1>{labels.mail.title}</h1>
      <ConnBanner />
      {loadError && <Banner tone="err">{labels.mail.loadError(loadError)}</Banner>}
      {accounts && (
        <>
          <Section title={labels.mail.title}>
            {accounts.length === 0 && <p className="muted">{labels.mail.none}</p>}
            {accounts.map((a) => (
              <div key={a.name} className={styles.account}>
                <Row>
                  <span className={styles.accountName}>
                    <strong>{a.username}</strong> <span className="muted">{a.host}</span>
                  </span>
                  <Button
                    onClick={() => setRenew({ name: a.name, password: "" })}
                    disabled={busy !== null || renew?.name === a.name}
                  >
                    {labels.mail.newPassword}
                  </Button>
                  <Button
                    onClick={() => void change(a.name, () => removeMailAccount(a.name))}
                    aria-label={labels.mail.remove(a.username)}
                    title={labels.common.remove}
                    disabled={busy !== null}
                  >
                    ✕
                  </Button>
                </Row>
                {renew?.name === a.name && (
                  <form className={styles.account} onSubmit={(e) => savePassword(e, a)}>
                    {isGmail(a.host) && <GmailSteps />}
                    <Row>
                      <TextInput
                        type="password"
                        autoComplete="off"
                        autoFocus
                        aria-label={labels.mail.newPassword}
                        value={renew.password}
                        disabled={busy !== null}
                        onChange={(e) => setRenew({ name: a.name, password: e.currentTarget.value })}
                      />
                      <Button type="submit" disabled={busy !== null || !renew.password}>
                        {busy === a.name ? labels.mail.adding : labels.common.save}
                      </Button>
                      <Button type="button" disabled={busy !== null} onClick={() => setRenew(null)}>
                        {labels.common.cancel}
                      </Button>
                    </Row>
                  </form>
                )}
                <label className={styles.ocr} title={labels.folders.ocrHint}>
                  <input
                    type="checkbox"
                    checked={a.ocr}
                    disabled={busy !== null}
                    onChange={(e) => {
                      const ocr = e.currentTarget.checked;
                      void change(a.name, () => updateMailAccount(a.name, { ocr }));
                    }}
                  />
                  {labels.folders.ocr}
                </label>
                <label className={styles.ocr} title={labels.mail.ignoreSpamTrashHint}>
                  <input
                    type="checkbox"
                    checked={a.ignore_spam_trash}
                    disabled={busy !== null}
                    onChange={(e) => {
                      const ignore_spam_trash = e.currentTarget.checked;
                      void change(a.name, () => updateMailAccount(a.name, { ignore_spam_trash }));
                    }}
                  />
                  {labels.mail.ignoreSpamTrash}
                </label>
                {outcome(a.name)}
              </div>
            ))}
          </Section>
          <Section title={labels.mail.addTitle}>
            <form className={styles.account} onSubmit={add}>
              <Field label={labels.mail.username}>
                <TextInput
                  value={username}
                  autoComplete="off"
                  spellCheck={false}
                  disabled={busy !== null}
                  onChange={(e) => setUsername(e.currentTarget.value)}
                />
              </Field>
              {isGmail(address.host) && <GmailSteps />}
              <Field label={labels.mail.password}>
                <TextInput
                  type="password"
                  autoComplete="off"
                  value={password}
                  disabled={busy !== null}
                  onChange={(e) => setPassword(e.currentTarget.value)}
                />
              </Field>
              <Field label={labels.mail.host}>
                <TextInput
                  value={server}
                  spellCheck={false}
                  disabled={busy !== null}
                  onChange={(e) => setHost(e.currentTarget.value)}
                />
              </Field>
              <label className={styles.ocr}>
                <input
                  type="checkbox"
                  checked={ignoreSpamTrash}
                  disabled={busy !== null}
                  onChange={(e) => setIgnoreSpamTrash(e.currentTarget.checked)}
                />
                {labels.mail.ignoreSpamTrash}
              </label>
              <Row>
                <Button
                  type="submit"
                  variant="primary"
                  disabled={busy !== null || !username.trim() || !password || !server.trim()}
                >
                  {busy === NEW ? labels.mail.adding : labels.mail.add}
                </Button>
              </Row>
              {outcome(NEW)}
            </form>
          </Section>
        </>
      )}
    </div>
  );
}
