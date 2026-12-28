import { useState } from "react";
import { labels } from "../i18n/labels";
import type { Evaluation, EvaluationDocument, EvaluationValue, QuerySource } from "../types/api";
import { copyText } from "../utils/clipboard";
import { formatLocations, pdfPages } from "../utils/sourceLocations";
import { Button } from "./ui";
import styles from "./EvaluationTable.module.css";

// A longer table starts closed.
const OPEN_ROWS = 20;

function showValue(value: EvaluationValue): string {
  if (value === null) return "";
  if (typeof value === "string") {
    const day = value.match(/^(\d{4})-(\d{2})-(\d{2})$/);
    return day ? labels.chat.evaluation.date(day[1], day[2], day[3]) : value;
  }
  return `${labels.chat.evaluation.amount(Number(value.value))} ${value.currency}`.trim();
}

/** A text from a document as one spreadsheet cell; never as a formula. */
function textCell(text: string): string {
  const line = text.replace(/\s+/g, " ");
  return /^[=+\-@]/.test(line) ? `'${line}` : line;
}

/** The table with tabs between the cells, as spreadsheets take it from the clipboard. */
export function toTsv(evaluation: Evaluation): string {
  const t = labels.chat.evaluation;
  const head = evaluation.columns.flatMap((c) =>
    c.type === "amount" ? [c.name, t.currency] : [c.name],
  );
  const rows = evaluation.rows.map((row) => [
    ...row.values.flatMap((value, i) => {
      if (evaluation.columns[i].type !== "amount") {
        return [typeof value === "string" ? textCell(showValue(value)) : ""];
      }
      return value !== null && typeof value !== "string"
        ? [t.plainAmount(value.value), textCell(value.currency)]
        : ["", ""];
    }),
    textCell(row.file_name),
    row.page ? formatLocations([row.page], labels.chat.locations) : "",
    [row.check ? t.check : "", row.duplicate ? t.duplicate : ""].filter(Boolean).join(", "),
  ]);
  return [[...head.map(textCell), t.file, t.location, t.note], ...rows]
    .map((cells) => cells.join("\t"))
    .join("\n");
}

function Documents({
  title,
  documents,
  missing,
  onOpen,
}: {
  title: string;
  documents: (EvaluationDocument & { pages?: number[] })[];
  /** These are missing from the result. */
  missing?: boolean;
  onOpen: (s: QuerySource, page?: number) => void;
}) {
  if (documents.length === 0) return null;
  return (
    <details className={styles.details}>
      <summary className={missing ? styles.warn : undefined}>{title}</summary>
      <ul>
        {documents.map((d) => (
          <li key={d.doc_id}>
            <button type="button" className={styles.link} onClick={() => onOpen(toSource(d), d.pages?.[0])}>
              {d.file_name}
            </button>
            {d.pages && (
              <span className={styles.muted}>
                {" "}
                {formatLocations(d.pages.map((n) => `Page ${n}`), labels.chat.locations)}
              </span>
            )}
          </li>
        ))}
      </ul>
    </details>
  );
}

function toSource(d: EvaluationDocument): QuerySource {
  return { id: d.doc_id, file_name: d.file_name, file_path: "", mail: d.mail ?? undefined };
}

/**
 * The result of "Evaluate all": the totals, what was read and what was not,
 * and the table of all entries. The numbers come from the program, not from
 * the model's answer above it.
 */
export function EvaluationTable({
  evaluation: e,
  onOpen,
}: {
  evaluation: Evaluation;
  onOpen: (s: QuerySource, page?: number) => void;
}) {
  const t = labels.chat.evaluation;
  const [copied, setCopied] = useState(false);
  const toCheck = e.rows.filter((r) => r.check).length;
  const duplicates = e.rows.filter((r) => r.duplicate).length;

  return (
    <div className={styles.evaluation}>
      {e.totals.map((total) => (
        <div key={`${total.column} ${total.currency}`} className={styles.total}>
          {t.total(total.column)}: {`${t.amount(Number(total.sum))} ${total.currency}`.trim()}
          <span className={styles.muted}> ({t.entries(total.rows)})</span>
        </div>
      ))}
      <div>{t.coverage(e.matched, e.read, e.copies)}</div>
      {toCheck > 0 && <div className={styles.warn}>{t.toCheck(toCheck)}</div>}
      {duplicates > 0 && <div className={styles.warn}>{t.duplicates(duplicates)}</div>}
      {e.without_text > 0 && <div className={styles.warn}>{t.withoutText(e.without_text)}</div>}
      <Documents title={t.failed(e.failed.length)} documents={e.failed} missing onOpen={onOpen} />
      <Documents
        title={t.unreadablePages(e.unreadable_pages.reduce((n, d) => n + d.pages.length, 0))}
        documents={e.unreadable_pages}
        missing
        onOpen={onOpen}
      />
      <Documents title={t.noEntry(e.no_entry.length)} documents={e.no_entry} onOpen={onOpen} />
      {e.rows.length > 0 && (
        <details className={styles.details} open={e.rows.length <= OPEN_ROWS}>
          <summary>{t.table(e.rows.length)}</summary>
          <div className={styles.scroll}>
            <table>
              <thead>
                <tr>
                  {e.columns.map((c) => (
                    <th key={c.name} className={c.type === "amount" ? styles.amount : undefined}>
                      {c.name}
                    </th>
                  ))}
                  <th>{t.file}</th>
                </tr>
              </thead>
              <tbody>
                {e.rows.map((row, i) => {
                  const source = toSource(row);
                  const page = row.page ? pdfPages(source, [row.page])[0] : undefined;
                  const marks = [row.check ? t.check : "", row.duplicate ? t.duplicate : ""];
                  return (
                    <tr key={i}>
                      {row.values.map((value, j) => (
                        <td
                          key={j}
                          className={e.columns[j].type === "amount" ? styles.amount : undefined}
                        >
                          {showValue(value)}
                        </td>
                      ))}
                      <td>
                        <button
                          type="button"
                          className={styles.link}
                          onClick={() => onOpen(source, page)}
                        >
                          {row.file_name}
                        </button>
                        {row.page && (
                          <span className={styles.muted}>
                            {" "}
                            {formatLocations([row.page], labels.chat.locations)}
                          </span>
                        )}
                        {marks.filter(Boolean).map((mark) => (
                          <span key={mark} className={styles.mark}>
                            {mark}
                          </span>
                        ))}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <Button onClick={() => void copyText(toTsv(e)).then(setCopied)}>
            {copied ? t.copied : t.copy}
          </Button>
        </details>
      )}
    </div>
  );
}
