import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Evaluation } from "../types/api";
import { EvaluationTable, toTsv } from "./EvaluationTable";

afterEach(cleanup);

function evaluation(patch: Partial<Evaluation> = {}): Evaluation {
  return {
    columns: [
      { name: "Date", type: "date" },
      { name: "Kind", type: "text" },
      { name: "Amount", type: "amount" },
    ],
    rows: [
      {
        doc_id: "d1",
        file_name: "march.pdf",
        page: "Page 3",
        values: ["2026-03-01", "Invoice", { value: "1180.5", currency: "EUR" }],
        check: false,
        duplicate: false,
      },
      {
        doc_id: "d2",
        file_name: "april.txt",
        page: null,
        values: ["2026-04-01", "=HYPERLINK(1)", null],
        check: true,
        duplicate: true,
      },
    ],
    totals: [{ column: "Amount", currency: "EUR", sum: "1180.50", rows: 1 }],
    matched: 312,
    read: 309,
    copies: 1,
    without_text: 4,
    failed: [{ doc_id: "d9", file_name: "broken.pdf" }],
    no_entry: [],
    unreadable_pages: [{ doc_id: "d1", file_name: "folder.pdf", pages: [4, 7] }],
    ...patch,
  };
}

describe("EvaluationTable", () => {
  it("shows the total, what was read and what is missing or uncertain", () => {
    const { container } = render(<EvaluationTable evaluation={evaluation()} onOpen={vi.fn()} />);
    const text = container.textContent ?? "";
    expect(text).toContain("Total Amount: 1,180.50 EUR (1 entry)");
    expect(text).toContain("312 documents found, 309 read completely, exact copies skipped: 1");
    expect(text).toContain("Not read, or only partly: 1");
    expect(text).toContain("Pages without text, blank or not recognized: 2");
    expect(text).toMatch(/folder\.pdf.*4.*7/);
    expect(text).toContain("Value missing or uncertain, please check: 1");
    expect(text).toContain("Possible duplicates, included in the total: 1");
    expect(text).toContain("Documents without recognized text, not searchable: 4");
    expect(text).not.toContain("nothing matching in it"); // none: not mentioned
  });

  it("opens a document at the page of the entry", () => {
    const onOpen = vi.fn();
    render(<EvaluationTable evaluation={evaluation()} onOpen={onOpen} />);
    fireEvent.click(screen.getByRole("button", { name: "march.pdf" }));
    expect(onOpen).toHaveBeenCalledWith(expect.objectContaining({ id: "d1" }), 3);
  });

  it("copies cells for a spreadsheet, and text never as a formula", () => {
    const lines = toTsv(evaluation()).split("\n");
    expect(lines).toEqual([
      "Date\tKind\tAmount\tCurrency\tFile\tLocation\tNote",
      "2026-03-01\tInvoice\t1180.5\tEUR\tmarch.pdf\tPage 3\t",
      "2026-04-01\t'=HYPERLINK(1)\t\t\tapril.txt\t\tcheck, duplicate?",
    ]);
  });

  it("starts closed when it is long", () => {
    const row = evaluation().rows[0];
    const rows = Array.from({ length: 21 }, () => row);
    render(<EvaluationTable evaluation={evaluation({ rows, failed: [], unreadable_pages: [] })} onOpen={vi.fn()} />);
    expect(screen.getByRole("group").hasAttribute("open")).toBe(false);
  });
});
