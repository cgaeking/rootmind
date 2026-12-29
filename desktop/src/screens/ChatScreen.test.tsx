import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../api/rlm", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../api/rlm")>()),
  askQuestionStream: vi.fn(),
  generateChatTitle: vi.fn(),
  getDocumentPath: vi.fn(),
}));
vi.mock("../api/mail", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../api/mail")>()),
  getMail: vi.fn(),
  openAttachment: vi.fn(async () => {}),
  hasMailProgram: vi.fn(async () => false),
  openInMailProgram: vi.fn(async () => {}),
}));
vi.mock("../api/pdfPage", () => ({ openPdfPage: vi.fn() }));
vi.mock("@tauri-apps/plugin-opener", () => ({ openPath: vi.fn(async () => {}) }));

import { openPath } from "@tauri-apps/plugin-opener";
import * as mail from "../api/mail";
import { openPdfPage } from "../api/pdfPage";
import * as rlm from "../api/rlm";
import type { AskStreamOptions } from "../api/rlm";
import { AbortedError } from "../api/client";
import { useLanguageStore } from "../i18n/labels";
import { useChatStore } from "../state/chatStore";
import { runRequest, useRuns } from "../state/runs";
import { useStore } from "../state/store";
import { resetStore } from "../test/helpers";
import type { QueryResponse } from "../types/api";
import { ChatScreen } from "./ChatScreen";

let pending: { opts: AskStreamOptions; answer: (text: string) => void } | null = null;

beforeEach(() => {
  resetStore();
  useStore.setState({ kind: "service", conn: "online" });
  useLanguageStore.getState().setPref("en");
  useChatStore.setState({ list: [], active: null });
  useRuns.setState({ runs: {}, unread: {} });
  pending = null;
  vi.mocked(rlm.generateChatTitle).mockResolvedValue({ title: "" });
  vi.mocked(rlm.askQuestionStream).mockImplementation(
    (_question, opts = {}) =>
      new Promise<QueryResponse>((resolve, reject) => {
        opts.signal?.addEventListener("abort", () => reject(new AbortedError()));
        pending = {
          opts,
          answer: (answer) =>
            resolve({ answer, sources: [], tokens_used: 1, tool_calls: [], stop_reasons: ["end_turn"] }),
        };
      }),
  );
});

afterEach(() => cleanup());

function renderChat() {
  return render(
    <MemoryRouter>
      <ChatScreen />
    </MemoryRouter>,
  );
}

describe("ChatScreen", () => {
  it("shows a question that keeps running after leaving the screen and coming back", async () => {
    const conv = await useChatStore.getState().startConversation([{ id: 1, role: "user", text: "Q?" }]);
    let done!: Promise<void>;
    act(() => {
      done = runRequest(conv, "Q?", true);
    });
    await vi.waitFor(() => expect(pending).not.toBeNull());
    act(() =>
      pending!.opts.onStep?.({
        type: "tool_start",
        step: 1,
        iteration: 1,
        name: "search_documents",
        arguments: { query: "x" },
      }),
    );

    // Open the screen, leave it (Settings or another chat), come back.
    renderChat().unmount();
    renderChat();
    expect(screen.getByRole("button", { name: "Stop" })).toBeTruthy();
    expect(document.body.textContent).toContain("Working: 1 step");
    expect(document.body.textContent).toContain("Searching “x”");

    await act(async () => {
      pending!.answer("The answer.");
      await done;
    });
    expect(screen.getByText("The answer.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Stop" })).toBeNull();
  });

  it("can ask in another conversation while one runs", async () => {
    const first = await useChatStore.getState().startConversation([{ id: 1, role: "user", text: "Q1?" }]);
    act(() => void runRequest(first, "Q1?", true));
    await vi.waitFor(() => expect(pending).not.toBeNull());

    act(() => useChatStore.getState().newChat());
    renderChat();
    const input = screen.getByRole("textbox");
    fireEvent.change(input, { target: { value: "Q2?" } });
    const send = screen.getByRole("button", { name: "Send" });
    expect(send.hasAttribute("disabled")).toBe(false);
    await act(async () => {
      fireEvent.click(send);
    });
    await vi.waitFor(() => expect(Object.keys(useRuns.getState().runs)).toHaveLength(2));
    for (const run of Object.values(useRuns.getState().runs)) run.abort.abort();
  });

  describe("Evaluate all", () => {
    const plan = { contains: ["Miller"], task: "Invoices", columns: [] };

    async function showOffer() {
      await useChatStore.getState().startConversation([
        { id: 1, role: "user", text: "Sum?" },
        {
          id: 2,
          role: "assistant",
          text: "At least 10 EUR.",
          evaluationOffer: { documents: 312, tokens: 1_234_567, plan, question: "Sum?" },
        },
      ]);
      renderChat();
    }

    async function type(text: string) {
      fireEvent.change(screen.getByRole("textbox"), { target: { value: text } });
      await act(async () => {
        fireEvent.click(screen.getByRole("button", { name: "Send" }));
      });
      await vi.waitFor(() => expect(pending).not.toBeNull());
    }

    const asked = () => vi.mocked(rlm.askQuestionStream).mock.lastCall![0];

    it("shows the cost and starts only on a click", async () => {
      await showOffer();
      expect(document.body.textContent).toContain("all 312 documents");
      expect(document.body.textContent).toContain("about 1.2M tokens");
      expect(pending).toBeNull();

      await act(async () => {
        fireEvent.click(screen.getByRole("button", { name: "Evaluate all" }));
      });
      await vi.waitFor(() => expect(pending).not.toBeNull());
      expect(asked()).toBe("Sum?");
      expect(pending!.opts.evaluationPlan).toEqual(plan);
      expect(screen.getByText("Evaluate all 312 documents")).toBeTruthy();
      expect(screen.queryByRole("button", { name: "Evaluate all" })).toBeNull();

      // Stopped: it can be started again.
      await act(async () => {
        fireEvent.click(screen.getByRole("button", { name: "Stop" }));
      });
      expect(await screen.findByRole("button", { name: "Evaluate all" })).toBeTruthy();
    });

    it("takes a typed yes", async () => {
      await showOffer();
      await type("Ja, bitte!");
      expect(asked()).toBe("Sum?");
      expect(pending!.opts.evaluationPlan).toEqual(plan);
    });

    it("answers another question normally and withdraws the offer", async () => {
      await showOffer();
      await type("Ja, aber nur 2026?");
      expect(asked()).toBe("Ja, aber nur 2026?");
      expect(pending!.opts.evaluationPlan).toBeUndefined();
      await act(async () => pending!.answer("5 EUR."));
      expect(await screen.findByText("5 EUR.")).toBeTruthy();
      expect(screen.queryByRole("button", { name: "Evaluate all" })).toBeNull();
    });
  });

  describe("source pages", () => {
    const ABS = "C:/docs/report.pdf";

    async function showSources() {
      await useChatStore.getState().startConversation([
        { id: 1, role: "user", text: "Q?" },
        {
          id: 2,
          role: "assistant",
          text: "A.",
          sources: [
            { id: "d1", file_name: "report.pdf", file_path: "report.pdf", page: "Page 12" },
            { id: "d1", file_name: "report.pdf", file_path: "report.pdf", page: "Page 3" },
            { id: "d2", file_name: "deck.pptx", file_path: "deck.pptx", page: "Slide 2" },
          ],
        },
      ]);
      renderChat();
    }

    async function click(name: string | RegExp) {
      await act(async () => {
        fireEvent.click(screen.getByRole("button", { name }));
      });
    }

    beforeEach(() => {
      vi.mocked(openPath).mockClear();
      vi.mocked(openPdfPage).mockReset();
      vi.mocked(rlm.getDocumentPath).mockResolvedValue({ abs_path: ABS } as Awaited<
        ReturnType<typeof rlm.getDocumentPath>
      >);
    });

    it("opens a PDF at the page that was clicked", async () => {
      vi.mocked(openPdfPage).mockResolvedValue(true);
      await showSources();
      expect(document.body.textContent).toContain("Pages 3, 12");
      await click("Open page 12");
      expect(openPdfPage).toHaveBeenCalledWith(ABS, 12);
      expect(openPath).not.toHaveBeenCalled();
    });

    it("opens the file normally when the viewer takes no page", async () => {
      vi.mocked(openPdfPage).mockResolvedValue(false);
      await showSources();
      await click("Open page 3");
      expect(openPath).toHaveBeenCalledWith(ABS);
    });

    it("opens the file as before by its name, and shows slides as plain text", async () => {
      await showSources();
      await click(/report\.pdf/);
      expect(openPath).toHaveBeenCalledWith(ABS);
      expect(openPdfPage).not.toHaveBeenCalled();
      expect(screen.getByText("Slide 2").tagName).toBe("SPAN");
    });

    it("shows an e-mail hit, and opens attachments that are documents", async () => {
      vi.mocked(mail.getMail).mockResolvedValue({
        doc_id: "m1",
        folder: "INBOX",
        subject: "Offer",
        from: "bernd@example.org",
        to: "anna@example.org",
        cc: "",
        date: null,
        text: "<b>20 euros</b>",
        attachment: null,
        attachments: [
          { index: 0, name: "offer.pdf", size_bytes: 1 },
          { index: 1, name: "tool.exe", size_bytes: 1 },
        ],
      });
      await useChatStore.getState().startConversation([
        {
          id: 1,
          role: "assistant",
          text: "A.",
          sources: [
            { id: "m1", file_name: "Offer", file_path: "INBOX/Offer", mail: "message" },
            {
              id: "a1",
              file_name: "terms.pdf",
              file_path: "INBOX/Offer/terms.pdf",
              page: "Page 2",
              mail: "attachment",
            },
          ],
        },
      ]);
      renderChat();
      expect(await screen.findByText("INBOX")).toBeTruthy();
      expect(screen.getByText("INBOX/Offer")).toBeTruthy();
      await click("Open page 2");
      expect(mail.openAttachment).toHaveBeenLastCalledWith("a1", "terms.pdf", undefined, 2);

      await click("Offer");
      const dialog = await screen.findByRole("dialog", { name: "Offer" });
      expect(dialog.textContent).toContain("<b>20 euros</b>");
      expect(screen.queryByRole("button", { name: /tool\.exe/ })).toBeNull();
      await click(/offer\.pdf/);
      expect(mail.openAttachment).toHaveBeenLastCalledWith("m1", "offer.pdf", 0);
      // Without a program for .eml files there is no button for it.
      expect(screen.queryByText("Open in mail program")).toBeNull();
      await click("Close");

      vi.mocked(mail.hasMailProgram).mockResolvedValue(true);
      await click("Offer");
      await click("Open in mail program");
      expect(mail.openInMailProgram).toHaveBeenLastCalledWith("m1", "Offer");
      expect(openPath).not.toHaveBeenCalled();
    });
  });
});
