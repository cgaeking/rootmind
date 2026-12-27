import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useLanguageStore } from "../i18n/labels";
import { forgetStatus } from "../state/statusCache";
import { useStore } from "../state/store";
import { resetStore } from "../test/helpers";
import type { Statistics, StatusResponse } from "../types/api";

vi.mock("../api/rlm", () => ({
  getOcrStatus: vi.fn(async () => Promise.reject(new Error("none"))),
  getProgress: vi.fn(),
  getRecentIndexed: vi.fn(async () => ({ documents: [] })),
  getStatistics: vi.fn(),
  getStatus: vi.fn(async () => ({ is_running: false, connectors: {} }) as unknown as StatusResponse),
}));

const api = await import("../api/rlm");
const { StatusScreen } = await import("./StatusScreen");

const stats = (documents: number): Statistics => ({
  total_documents: documents,
  indexed_documents: 5,
  error_documents: 0,
  total_size_bytes: 2048,
  total_content_chars: 10,
  file_types: { pdf: 3 },
});

/** Each statistics request waits until the test answers it. */
let requests: { resolve: (s: Statistics) => void; reject: (e: Error) => void }[];
const answer = (n: number, s: Statistics) => act(async () => requests[n].resolve(s));
const placeholders = (root: HTMLElement) => root.querySelectorAll(".skeleton").length;
const open = async () => {
  const view = render(<StatusScreen />);
  await act(async () => {});
  return view;
};

beforeEach(() => {
  resetStore();
  forgetStatus();
  useLanguageStore.getState().setPref("en");
  useStore.setState({ kind: "custom", baseUrl: "http://127.0.0.1:18001", conn: "online" });
  requests = [];
  vi.mocked(api.getStatistics)
    .mockReset()
    .mockImplementation(() => new Promise((resolve, reject) => requests.push({ resolve, reject })));
});

afterEach(() => cleanup());

describe("StatusScreen", () => {
  it("shows placeholders until the numbers arrive, without waiting for the status", async () => {
    const { container } = render(<StatusScreen />);
    for (const label of ["Documents", "Indexed", "File size", "Characters (text)"]) {
      expect(screen.getByText(label)).toBeTruthy();
    }
    expect(screen.getByText("File types")).toBeTruthy();
    expect(placeholders(container)).toBe(4 + 8);

    await answer(0, stats(1234));
    expect(screen.getByText("1,234")).toBeTruthy();
    expect(screen.getByText("pdf")).toBeTruthy();
    expect(placeholders(container)).toBe(0);
  });

  it("starts one request while the user switches quickly, then keeps the numbers", async () => {
    for (let i = 0; i < 3; i++) (await open()).unmount();
    expect(requests).toHaveLength(1);
    await answer(0, stats(1234));

    const { container } = render(<StatusScreen />);
    expect(screen.getByText("1,234")).toBeTruthy();
    expect(placeholders(container)).toBe(0);
    await act(async () => {});
    expect(requests).toHaveLength(2);
    await answer(1, stats(1300));
    expect(screen.getByText("1,300")).toBeTruthy();
  });

  it("never shows the numbers of another backend", async () => {
    const { container } = await open();
    await answer(0, stats(1234));
    await act(async () => useStore.setState({ baseUrl: "http://127.0.0.1:18002" }));
    expect(screen.queryByText("1,234")).toBeNull();
    expect(placeholders(container)).toBe(4 + 8);
  });

  it("says that Gmail's daily limit is reached, without an error", async () => {
    const connector = {
      connector_name: "mail-anna",
      folder_name: "anna@gmail.com",
      documents_total: 9000,
      documents_indexed: 4000,
      is_syncing: false,
      error_message: "The daily limit of Gmail is reached. Not all e-mails are …",
    };
    vi.mocked(api.getStatus).mockResolvedValueOnce({
      is_running: false,
      connectors: { "mail-anna": connector },
    } as unknown as StatusResponse);
    await open();
    expect(screen.getByText(/Not all e-mails of anna@gmail.com are indexed yet/)).toBeTruthy();
    expect(screen.getByText("incomplete")).toBeTruthy();
    expect(screen.queryByText(/Not all e-mails are …/)).toBeNull();
  });

  it("ends the placeholders when loading fails", async () => {
    const { container } = await open();
    await act(async () => requests[0].reject(new Error("timeout")));
    expect(placeholders(container)).toBe(0);
    expect(screen.getAllByText("—")).toHaveLength(4);
    expect(screen.queryByText("File types")).toBeNull();
  });
});
