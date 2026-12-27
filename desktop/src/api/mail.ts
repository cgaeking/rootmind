import { labels } from "../i18n/labels";
import type { MailAccount, MailMessage } from "../types/api";
import { api, ApiError, apiResponse } from "./client";

// The backend talks to the mail server during these requests (it gives up
// after 60 s itself).
const MAIL_TIMEOUT_MS = 90_000;

export const getMailAccounts = () => api<{ accounts: MailAccount[] }>("/mail/accounts");

/** Add an account, or change the password of an existing one (same user name and server). */
export const saveMailAccount = (account: {
  username: string;
  password: string;
  host: string;
  port?: number;
  ignore_spam_trash?: boolean;
}) =>
  api<MailAccount>(
    "/mail/accounts",
    { method: "POST", body: JSON.stringify(account) },
    { timeoutMs: MAIL_TIMEOUT_MS },
  );

export const updateMailAccount = (
  name: string,
  change: Partial<Pick<MailAccount, "ocr" | "ignore_spam_trash">>,
) =>
  api<MailAccount>(`/mail/accounts/${encodeURIComponent(name)}`, {
    method: "PATCH",
    body: JSON.stringify(change),
  });

export const removeMailAccount = (name: string) =>
  api<unknown>(`/mail/accounts/${encodeURIComponent(name)}`, { method: "DELETE" });

export const getMail = (docId: string, signal?: AbortSignal) =>
  api<MailMessage>(
    `/documents/${encodeURIComponent(docId)}/mail`,
    { signal },
    { timeoutMs: MAIL_TIMEOUT_MS },
  );

/** Whether an attachment can be opened (src-tauri/src/mailfile.rs has the same list). */
export function openable(name: string): boolean {
  return /\.(txt|md|csv|pdf|docx?|xlsx?|pptx|png|jpe?g|tiff?|bmp|webp)$/i.test(name);
}

/**
 * Fetch an attachment from the mail server and open it in the default program:
 * the one at `index` in the hit's e-mail, or without it the hit itself.
 */
export async function openAttachment(
  docId: string,
  name: string,
  index?: number,
  page = 0,
): Promise<void> {
  const base = `/documents/${encodeURIComponent(docId)}/mail`;
  const res = await apiResponse(
    index === undefined ? `${base}/attachment` : `${base}/attachments/${index}`,
    undefined,
    { timeoutMs: MAIL_TIMEOUT_MS },
  );
  const data = new Uint8Array(await res.arrayBuffer());
  const { invoke } = await import("@tauri-apps/api/core");
  await invoke("open_mail_attachment", data, {
    headers: { "x-name": encodeURIComponent(name), "x-page": String(page) },
  });
}

/** Whether the system has a program for e-mail files (.eml). */
export async function hasMailProgram(): Promise<boolean> {
  const { invoke } = await import("@tauri-apps/api/core");
  return invoke<boolean>("has_mail_program");
}

/** Fetch the e-mail of a hit and open it, as a copy, in the default mail program. */
export async function openInMailProgram(docId: string, subject: string): Promise<void> {
  const res = await apiResponse(`/documents/${encodeURIComponent(docId)}/mail/message`, undefined, {
    timeoutMs: MAIL_TIMEOUT_MS,
  });
  const data = new Uint8Array(await res.arrayBuffer());
  const { invoke } = await import("@tauri-apps/api/core");
  await invoke("open_mail_message", data, { headers: { "x-name": encodeURIComponent(subject) } });
}

/** Whether a message of the backend says that Gmail's daily limit is reached. */
export const isMailLimit = (message: string | null) =>
  message?.startsWith("The daily limit of Gmail is reached") ?? false;

/** What to tell the user when a request to the mail server failed. */
export function mailError(e: unknown): string {
  if (!(e instanceof ApiError)) return String(e);
  if (e.message.startsWith("The mail server refused the user name")) return labels.mail.loginRefused;
  if (e.message.startsWith("No connection to the mail server")) return labels.mail.noConnection;
  if (isMailLimit(e.message)) return labels.mail.limit;
  if (e.message.startsWith("The e-mail is no longer")) return labels.mail.gone;
  return e.message;
}
