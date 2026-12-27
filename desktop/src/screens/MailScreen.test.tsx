import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../api/client";
import { useLanguageStore } from "../i18n/labels";
import { useStore } from "../state/store";
import { resetStore } from "../test/helpers";
import type { MailAccount } from "../types/api";

vi.mock("../api/mail", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../api/mail")>()),
  getMailAccounts: vi.fn(),
  saveMailAccount: vi.fn(),
  updateMailAccount: vi.fn(),
  removeMailAccount: vi.fn(),
}));

vi.mock("../utils/openExternal", () => ({ openExternal: vi.fn(async () => {}) }));

const api = await import("../api/mail");
const { openExternal } = await import("../utils/openExternal");
const { MailScreen } = await import("./MailScreen");

const ANNA: MailAccount = {
  name: "mail-anna",
  username: "anna@example.org",
  host: "imap.example.org",
  port: 993,
  ocr: false,
  ignore_spam_trash: false,
};
let stored: MailAccount[];

beforeEach(() => {
  resetStore();
  useLanguageStore.getState().setPref("en");
  useStore.setState({ kind: "custom", baseUrl: "http://127.0.0.1:18001", conn: "online" });
  stored = [];
  vi.clearAllMocks();
  vi.mocked(api.getMailAccounts).mockImplementation(async () => ({ accounts: [...stored] }));
  vi.mocked(api.saveMailAccount).mockImplementation(async () => {
    stored = [ANNA];
    return ANNA;
  });
});

afterEach(() => cleanup());

const type = (label: string, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } });

describe("MailScreen", () => {
  it("suggests the server, hides the password and adds the account", async () => {
    render(<MailScreen />);
    await screen.findByText("No e-mail accounts yet.");
    const add = screen.getByRole("button", { name: "Add" }) as HTMLButtonElement;
    expect(add.disabled).toBe(true);

    type("E-mail address or user name", "anna@example.org");
    expect((screen.getByLabelText("IMAP server") as HTMLInputElement).value).toBe("imap.example.org");
    type("Password", "pw");
    expect((screen.getByLabelText("Password") as HTMLInputElement).type).toBe("password");
    fireEvent.click(add);

    await screen.findByText("Added. The e-mails are being indexed.");
    expect(api.saveMailAccount).toHaveBeenCalledWith({
      username: "anna@example.org",
      password: "pw", // pragma: allowlist secret
      host: "imap.example.org",
      ignore_spam_trash: true,
    });
    expect(screen.getByText("anna@example.org")).toBeTruthy();
    expect((screen.getByLabelText("Password") as HTMLInputElement).value).toBe("");
  });

  it("explains the app password for Gmail and removes its spaces", async () => {
    render(<MailScreen />);
    await screen.findByText("No e-mail accounts yet.");
    type("E-mail address or user name", "anna@example.org");
    expect(screen.queryByText("Open app passwords")).toBeNull();

    type("E-mail address or user name", "anna@googlemail.com");
    expect((screen.getByLabelText("IMAP server") as HTMLInputElement).value).toBe("imap.gmail.com");
    fireEvent.click(screen.getByText("Open app passwords"));
    expect(openExternal).toHaveBeenCalledWith("https://myaccount.google.com/apppasswords");
    type("Password", "abcd efgh\u00a0ijkl mnop");
    fireEvent.click(screen.getByRole("button", { name: "Add" }));
    await screen.findByText("Added. The e-mails are being indexed.");
    expect(vi.mocked(api.saveMailAccount).mock.calls[0][0]).toMatchObject({
      password: "abcdefghijklmnop", // pragma: allowlist secret
      host: "imap.gmail.com",
    });
  });

  it("explains it for a company address on Gmail and for a new password too", async () => {
    stored = [{ ...ANNA, host: "imap.gmail.com" }];
    render(<MailScreen />);
    fireEvent.click(await screen.findByRole("button", { name: "New password" }));
    expect(screen.getAllByText("Open app passwords")).toHaveLength(1);
    type("IMAP server", "imap.gmail.com:993");
    expect(screen.getAllByText("Open app passwords")).toHaveLength(2);
  });

  it("keeps the entries and says what to do when the login is refused", async () => {
    vi.mocked(api.saveMailAccount).mockRejectedValue(
      new ApiError(400, "The mail server refused the user name or password. Some …"),
    );
    render(<MailScreen />);
    await screen.findByText("No e-mail accounts yet.");
    type("E-mail address or user name", "anna");
    type("Password", "pw");
    type("IMAP server", "mail.example.org:143");
    fireEvent.click(screen.getByRole("button", { name: "Add" }));
    await screen.findByText(/did not accept the user name or password/);
    expect(vi.mocked(api.saveMailAccount).mock.calls[0][0]).toMatchObject({
      host: "mail.example.org",
      port: 143,
    });
    expect((screen.getByLabelText("E-mail address or user name") as HTMLInputElement).value).toBe("anna");
  });

  it("changes the password, OCR, spam and trash, and removes an account", async () => {
    stored = [ANNA];
    vi.mocked(api.updateMailAccount).mockImplementation(async (_name, change) => {
      stored = [{ ...stored[0], ...change }];
      return stored[0];
    });
    vi.mocked(api.removeMailAccount).mockImplementation(async () => {
      stored = [];
    });
    render(<MailScreen />);
    fireEvent.click(await screen.findByRole("button", { name: "New password" }));
    const field = screen.getByLabelText("New password", { selector: "input" }) as HTMLInputElement;
    expect(field.type).toBe("password");
    fireEvent.change(field, { target: { value: "new" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await screen.findByText("Password saved.");
    expect(vi.mocked(api.saveMailAccount).mock.calls[0][0]).toEqual({
      username: ANNA.username,
      password: "new", // pragma: allowlist secret
      host: ANNA.host,
      port: 993,
    });

    const box = (label: string) => screen.getAllByLabelText(label)[0] as HTMLInputElement;
    for (const label of ["Turn on text recognition (OCR)", "Ignore spam and trash"]) {
      expect(box(label).checked).toBe(false);
      fireEvent.click(box(label));
      await waitFor(() => expect(box(label).checked).toBe(true));
    }
    expect(vi.mocked(api.updateMailAccount).mock.calls).toEqual([
      ["mail-anna", { ocr: true }],
      ["mail-anna", { ignore_spam_trash: true }],
    ]);
    fireEvent.click(screen.getByRole("button", { name: "Remove anna@example.org" }));
    await screen.findByText("No e-mail accounts yet.");
    expect(api.removeMailAccount).toHaveBeenCalledWith("mail-anna");
  });
});
