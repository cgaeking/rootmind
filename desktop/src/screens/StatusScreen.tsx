import { useCallback, useEffect, useRef, useState } from "react";
import { labels, useLanguage } from "../i18n/labels";
import { useLiveBackend } from "../hooks/useLiveBackend";
import { useStore } from "../state/store";
import {
  getOcrStatus,
  getProgress,
  getRecentIndexed,
  getStatus,
  pauseOcr,
  refreshIndex,
  resumeOcr,
} from "../api/rlm";
import { ApiError } from "../api/client";
import { isMailLimit } from "../api/mail";
import { lastStatus, loadStatistics, rememberStatus } from "../state/statusCache";
import type { OcrStatus, ProgressResponse, RecentDoc, Statistics, StatusResponse } from "../types/api";
import { Badge, Banner, Button, Row, Section } from "../components/ui";
import { displayPath } from "../utils/paths";
import { ConnBanner } from "../components/ConnBanner";

/** True while `url` is the backend in use and reachable; older results are dropped. */
function isLive(url: string): boolean {
  const s = useStore.getState();
  return s.conn === "online" && s.baseUrl === url;
}

function fmtNum(n: number): string {
  return n.toLocaleString(labels.locale);
}

// Compact form for very large counts so they fit the stat tile, e.g.
// 3.013.235.096 -> "3.013 M". Smaller values stay readable (plain / "K").
function fmtCompact(n: number): string {
  if (n < 1_000) return fmtNum(n);
  if (n < 1_000_000) return `${Math.round(n / 1_000)} K`;
  return `${fmtNum(Math.round(n / 1_000_000))} M`;
}

function fmtBytes(n: number): string {
  if (!n) return "0 B";
  const units = ["B", "KB", "MB", "GB", "TB"];
  const i = Math.floor(Math.log(n) / Math.log(1024));
  return `${(n / Math.pow(1024, i)).toFixed(i === 0 ? 0 : 1)} ${units[i]}`;
}

function fmtDate(iso: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "—" : d.toLocaleString(labels.locale);
}

function fmtTime(iso: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? "—"
    : d.toLocaleTimeString(labels.locale, { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

/** A tile. Without a value it is a placeholder of the same size, without a label too. */
function Stat({ value, label, title }: { value?: string; label?: string; title?: string }) {
  return (
    <div className="stat">
      <div className="stat-value" title={title}>
        {value ?? <span className="skeleton" aria-hidden="true">0000</span>}
      </div>
      <div className="stat-label">{label ?? <span className="skeleton" aria-hidden="true">0000</span>}</div>
    </div>
  );
}

export function StatusScreen() {
  useLanguage();
  // The backend the shown numbers belong to (null while unreachable).
  const live = useLiveBackend();

  const [status, setStatus] = useState<StatusResponse | null>(
    () => lastStatus(live).status ?? null,
  );
  const [stats, setStats] = useState<Statistics | null>(() => lastStatus(live).stats ?? null);
  // Loading failed: show no number instead of a placeholder that never ends.
  const [statsFailed, setStatsFailed] = useState(false);
  const [progress, setProgress] = useState<ProgressResponse | null>(null);
  const [recent, setRecent] = useState<RecentDoc[]>(() => lastStatus(live).recent ?? []);
  const [error, setError] = useState<string | null>(null);
  const [actionMsg, setActionMsg] = useState<string | null>(null);
  const [ocr, setOcr] = useState<OcrStatus | null>(null);

  const prevRunning = useRef(false);

  // Statistics are heavier (full DB scan) -> only on mount and after a sync finishes.
  const loadStats = useCallback(async (url: string) => {
    try {
      const st = await loadStatistics(url);
      if (!isLive(url)) return;
      setStats(st);
      setStatsFailed(false);
    } catch {
      /* keep last value */
      if (isLive(url)) setStatsFailed(true);
    }
  }, []);

  // Status is the light poll; progress only while a sync runs.
  const loadStatus = useCallback(
    async (url: string) => {
      try {
        const s = await getStatus();
        if (!isLive(url)) return;
        setStatus(s);
        rememberStatus(url, { status: s });
        setError(null);
        if (s.is_running) {
          try {
            const p = await getProgress();
            if (isLive(url)) setProgress(p);
          } catch {
            /* progress is best-effort */
          }
        } else {
          setProgress(null);
        }
        try {
          const o = await getOcrStatus();
          if (isLive(url)) setOcr(o);
        } catch {
          /* an older backend has no OCR */
          if (isLive(url)) setOcr(null);
        }
        try {
          const docs = (await getRecentIndexed(15)).documents;
          if (isLive(url)) {
            setRecent(docs);
            rememberStatus(url, { recent: docs });
          }
        } catch {
          /* recent list is best-effort */
        }
        if (prevRunning.current && !s.is_running) void loadStats(url);
        prevRunning.current = s.is_running;
      } catch (e) {
        if (isLive(url)) setError(e instanceof ApiError ? e.message : String(e));
      }
    },
    [loadStats],
  );

  // Poll while the screen is open and the backend is reachable. Another
  // backend (or a lost connection) first replaces what was shown with the
  // last numbers of that backend, if there are any.
  useEffect(() => {
    const last = lastStatus(live);
    setStatus(last.status ?? null);
    setStats(last.stats ?? null);
    setStatsFailed(false);
    setProgress(null);
    setRecent(last.recent ?? []);
    setError(null);
    setActionMsg(null);
    setOcr(null);
    prevRunning.current = false;
    if (!live) return;
    void loadStats(live);
    void loadStatus(live);
    const id = setInterval(() => void loadStatus(live), 3500);
    return () => clearInterval(id);
  }, [live, loadStatus, loadStats]);

  async function startSync() {
    if (!live) return;
    const url = live;
    setActionMsg(null);
    try {
      await refreshIndex();
      if (!isLive(url)) return;
      setActionMsg(labels.status.incSyncStarted);
      void loadStatus(url);
    } catch (e) {
      if (!isLive(url)) return;
      if (e instanceof ApiError && e.status === 409) {
        setActionMsg(labels.status.syncAlreadyRunning);
      } else {
        setActionMsg(e instanceof ApiError ? e.message : String(e));
      }
    }
  }

  async function toggleOcr() {
    if (!live || !ocr) return;
    const url = live;
    try {
      const o = ocr.paused ? await resumeOcr() : await pauseOcr();
      if (isLive(url)) setOcr(o);
    } catch (e) {
      if (isLive(url)) setActionMsg(e instanceof ApiError ? e.message : String(e));
    }
  }

  const syncing = status?.is_running ?? false;
  const pct =
    progress && progress.total > 0
      ? Math.min(100, Math.round((progress.processed / progress.total) * 100))
      : 0;
  const number = (format: (s: Statistics) => string) =>
    stats ? format(stats) : statsFailed ? "—" : undefined;
  // Accounts whose last run ended at Gmail's daily limit.
  const limited = Object.values(status?.connectors ?? {}).filter(
    (c) => !c.is_syncing && isMailLimit(c.error_message),
  );
  const fileTypes = stats && Object.entries(stats.file_types).sort((a, b) => b[1] - a[1]);

  return (
    <div className="screen">
      <h1>{labels.nav.status}</h1>
      <p className="subtitle">{labels.status.subtitle}</p>

      <ConnBanner />
      {error && live && (
        <Banner tone="err">{labels.status.loadError(error)}</Banner>
      )}

      {live && (
        <>
          <Section
            title={labels.status.overviewTitle}
            description={labels.status.overviewDesc}
            actions={
              !status ? null : syncing ? (
                <Badge tone="ok">{labels.status.syncing}</Badge>
              ) : (
                <Badge tone="muted">{labels.status.ready}</Badge>
              )
            }
          >
            <div className="stat-grid" aria-busy={!stats && !statsFailed}>
              <Stat value={number((s) => fmtNum(s.total_documents))} label={labels.status.statDocuments} />
              <Stat value={number((s) => fmtNum(s.indexed_documents))} label={labels.status.statIndexed} />
              <Stat value={number((s) => fmtBytes(s.total_size_bytes))} label={labels.status.statFileSize} />
              <Stat
                value={number((s) => fmtCompact(s.total_content_chars))}
                label={labels.status.statChars}
                title={stats ? labels.status.statCharsTitle(fmtNum(stats.total_content_chars)) : undefined}
              />
            </div>

            {syncing && progress && progress.total > 0 && (
              <div style={{ marginTop: 4 }}>
                <div className="progress">
                  <div className="progress-bar" style={{ width: `${pct}%` }} />
                </div>
                <p className="muted" style={{ marginTop: 6 }}>
                  {fmtNum(progress.processed)} / {fmtNum(progress.total)} ({pct}%)
                  {progress.current_file ? ` · ${displayPath(progress.current_file)}` : ""}
                </p>
              </div>
            )}

            {syncing && (!progress || progress.total === 0) && (
              <p className="muted" style={{ marginTop: 4 }}>
                {labels.status.scanning}
              </p>
            )}

            {limited.map((c) => (
              <Banner key={c.connector_name}>
                {labels.status.mailLimit(c.folder_name ?? c.connector_name)}
              </Banner>
            ))}

            <Row>
              <Button onClick={() => void startSync()} disabled={!status || syncing}>
                {syncing ? labels.status.indexingRunning : labels.status.updateIndex}
              </Button>
              {actionMsg && <span className="muted">{actionMsg}</span>}
            </Row>
            <p className="muted" style={{ marginTop: 8, fontSize: 12 }}>
              {labels.status.updateHint}
            </p>
          </Section>

          {ocr && ocr.folders.length > 0 && (
            <Section
              title={labels.status.ocrTitle}
              description={labels.status.ocrDesc}
              actions={
                ocr.paused ? (
                  <Badge tone="muted">{labels.status.ocrPaused}</Badge>
                ) : ocr.current ? (
                  <Badge tone="ok">{labels.status.ocrRunning}</Badge>
                ) : null
              }
            >
              {!ocr.available && <Banner tone="err">{labels.status.ocrUnavailable}</Banner>}
              <p className="muted">
                {ocr.pending.documents > 0
                  ? labels.status.ocrPending(fmtNum(ocr.pending.pages), fmtNum(ocr.pending.documents))
                  : labels.status.ocrIdle}
              </p>
              {ocr.current && (
                <p
                  className="muted"
                  style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}
                  title={displayPath(ocr.current.file_path)}
                >
                  {labels.status.ocrCurrent(
                    displayPath(ocr.current.file_path),
                    ocr.current.page,
                    ocr.current.pages,
                  )}
                </p>
              )}
              {(ocr.paused || ocr.pending.documents > 0) && (
                <Row>
                  <Button onClick={() => void toggleOcr()}>
                    {ocr.paused ? labels.status.ocrResume : labels.status.ocrPause}
                  </Button>
                </Row>
              )}
            </Section>
          )}

          {status && (
            <Section title={labels.status.recentTitle} actions={<Badge tone="muted">{recent.length}</Badge>}>
              {recent.length === 0 && <p className="muted">{labels.status.noDocuments}</p>}
              {recent.map((d) => (
                <Row key={d.doc_id}>
                  <span
                    style={{
                      flex: 1,
                      overflow: "hidden",
                      textOverflow: "ellipsis",
                      whiteSpace: "nowrap",
                    }}
                    title={displayPath(d.file_path)}
                  >
                    📄 {d.file_name}
                  </span>
                  <Badge tone="muted">{d.file_type}</Badge>
                  <span className="muted">{fmtTime(d.indexed_at)}</span>
                </Row>
              ))}
            </Section>
          )}

          {status && (
            <Section title={labels.status.foldersTitle} actions={<Badge tone="muted">{Object.keys(status.connectors).length}</Badge>}>
              {Object.keys(status.connectors).length === 0 && (
                <p className="muted">{labels.status.noFolders}</p>
              )}
              {Object.values(status.connectors).map((c) => (
                <div key={c.connector_name} className="screen-card">
                  <Row>
                    <strong>{c.folder_name ?? c.connector_name}</strong>
                    {/* Files that could not be read (encrypted, damaged, unknown
                        format) are not counted here: the user cannot act on
                        the number. Only a problem with the folder itself shows. */}
                    {c.is_syncing ? (
                      <Badge tone="ok">{labels.status.running}</Badge>
                    ) : isMailLimit(c.error_message) ? (
                      <Badge tone="muted">{labels.status.incomplete}</Badge>
                    ) : c.error_message ? null : (
                      <Badge tone="muted">{labels.status.ok}</Badge>
                    )}
                  </Row>
                  <span className="muted">
                    {labels.status.syncSummary(fmtNum(c.documents_indexed), fmtNum(c.documents_total), fmtDate(c.last_sync_at))}
                  </span>
                  {c.error_message && !isMailLimit(c.error_message) && <Banner tone="err">{c.error_message}</Banner>}
                </div>
              ))}
            </Section>
          )}

          {(fileTypes ? fileTypes.length > 0 : !statsFailed) && (
            <Section title={labels.status.fileTypesTitle}>
              <div className="stat-grid" aria-busy={!fileTypes}>
                {fileTypes
                  ? fileTypes.map(([type, count]) => (
                      <Stat key={type} value={fmtNum(count)} label={type} />
                    ))
                  : [1, 2, 3, 4].map((n) => <Stat key={n} />)}
              </div>
            </Section>
          )}
        </>
      )}
    </div>
  );
}
