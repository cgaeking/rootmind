// Response shapes of the RootMind backend REST API.

export interface HealthResponse {
  status: string; // "healthy"
}

export interface RootInfo {
  name: string;
  version: string;
  status: string;
  features: string[];
  /** Whether requests need a bearer token. */
  auth: "bearer" | "none";
}

/** One entry of GET /connectors. */
export interface ConnectorInfo {
  name: string;
  type: string;
  root_path: string | null;
  exists?: boolean;
  /** false for a folder the backend could not use (see `error`). */
  available?: boolean;
  /** Why the folder could not be used, e.g. refused by the RootMind service. */
  error?: string;
}

export interface ConnectorsResponse {
  connectors: ConnectorInfo[];
}

export interface ConnectorStatus {
  connector_name: string;
  /** The folder's name for display (last part of its path); older servers omit it. */
  folder_name?: string;
  last_sync_at: string | null;
  last_full_sync_at: string | null;
  documents_total: number;
  documents_indexed: number;
  documents_error: number;
  is_syncing: boolean;
  error_message: string | null;
}

export interface StatusResponse {
  is_running: boolean;
  total_documents: number;
  indexed_documents: number;
  error_documents: number;
  connectors: Record<string, ConnectorStatus>;
}

export interface Statistics {
  total_documents: number;
  indexed_documents: number;
  error_documents: number;
  total_size_bytes: number;
  total_content_chars: number;
  file_types: Record<string, number>;
}

/** What a hit from an e-mail account is; missing for a file on disk. */
export type MailKind = "message" | "attachment" | null;

/** An e-mail account (GET /mail/accounts); the backend never returns the password. */
export interface MailAccount {
  name: string;
  username: string;
  host: string;
  port: number;
  ocr: boolean;
  ignore_spam_trash: boolean;
}

/** An e-mail, read live from the mail server (GET /documents/{id}/mail). */
export interface MailMessage {
  doc_id: string;
  folder: string;
  subject: string;
  from: string;
  to: string;
  cc: string;
  date: string | null;
  text: string;
  /** The hit's own position when it is an attachment. */
  attachment: number | null;
  attachments: { index: number; name: string; size_bytes: number }[];
}

export interface SearchResult {
  doc_id: string;
  file_name: string;
  file_path: string;
  file_type: string;
  snippet: string;
  score: number;
  content_length?: number;
  page_count?: number;
  /** Where the hit is, such as "Page 2"; only with snippets. */
  page?: string | null;
  mail?: MailKind;
}

export interface SearchResponse {
  query: string;
  results: SearchResult[];
  count: number;
}

export interface QuerySource {
  id?: string;
  file_name: string;
  file_path: string;
  /** Location such as "Page 2", "Slide 3" or "Sheet: Costs", when known. */
  page?: string | null;
  mail?: MailKind;
  /** Search-only results: the text around the hit, when loaded. */
  snippet?: string;
}

/** One tool call of the agent loop; `input` is a string when it was not valid JSON. */
export interface ToolCall {
  tool: string;
  input: Record<string, unknown> | string;
}

export interface DocPathResponse {
  doc_id: string;
  abs_path: string;
}

/** A cell of an evaluation: a text or date (YYYY-MM-DD), an amount, or nothing found. */
export type EvaluationValue = string | { value: string; currency: string } | null;

export interface EvaluationDocument {
  doc_id: string;
  file_name: string;
  mail?: MailKind | null;
}

export interface EvaluationRow extends EvaluationDocument {
  page: string | null;
  /** One per column. */
  values: EvaluationValue[];
  /** A value is missing or not in the text as written. */
  check: boolean;
  /** An earlier row says the same. */
  duplicate: boolean;
}

/** The model's offer to evaluate every matching document; nothing was evaluated yet. */
export interface EvaluationOffer {
  documents: number;
  /** A rough estimate. */
  tokens: number;
  /** Sent back unchanged to run it. */
  plan: Record<string, unknown>;
}

/** What "Evaluate all" found: every entry, the totals, and what was (not) read. */
export interface Evaluation {
  columns: { name: string; type: "text" | "date" | "amount" }[];
  rows: EvaluationRow[];
  totals: { column: string; currency: string; sum: string; rows: number }[];
  matched: number;
  read: number;
  copies: number;
  /** Documents without readable text in the searched folders. */
  without_text: number;
  failed: EvaluationDocument[];
  no_entry: EvaluationDocument[];
  /** Pages without readable text: blank, or not recognized. */
  unreadable_pages: (EvaluationDocument & { pages: number[] })[];
}

export interface QueryResponse {
  answer: string;
  sources: QuerySource[];
  tokens_used: number;
  tool_calls: ToolCall[];
  /** Why each LLM call stopped, in order (e.g. "tool_use", "end_turn", "max_tokens"). */
  stop_reasons: string[];
  /** The table of an accepted offer (missing: an older backend). */
  evaluations?: Evaluation[];
  evaluation_offer?: EvaluationOffer | null;
}

/** The `start` event of POST /query/stream. */
export interface QueryStreamStart {
  max_iterations: number;
  provider: string;
  model: string;
}

/** A document window a read_document call returned. */
export interface StepRead {
  file_name: string | null;
  location: string | null;
  start: number | null;
  end: number | null;
}

/** A `step` event of POST /query/stream: a model or tool call starting or ending. */
export type QueryStepEvent =
  | { type: "model_start"; step: number; purpose: string | null; iteration: number | null }
  | {
      type: "model_end";
      step: number;
      duration_ms: number;
      stop_reason: string | null;
      tokens: number;
      tool_requests: number;
      error?: string;
    }
  | {
      type: "tool_start";
      step: number;
      iteration: number | null;
      name: string;
      arguments: Record<string, unknown> | string;
    }
  | {
      type: "tool_end";
      step: number;
      duration_ms: number;
      is_error: boolean;
      hits: number;
      files: string[];
      reads: StepRead[];
      result_chars: number;
      skipped?: string;
      error?: string;
    }
  | { type: "tool_progress"; step: number; done: number; total: number }
  | { type: "note"; kind: string };

export interface RecentDoc {
  doc_id: string;
  file_name: string;
  file_path: string;
  file_type: string;
  size_bytes: number;
  connector_name: string;
  indexed_at: string | null;
}

export interface RecentResponse {
  documents: RecentDoc[];
}

/** GET /ocr/status: text recognition in the background. */
export interface OcrStatus {
  /** false: no Tesseract found, the work waits. */
  available: boolean;
  version: string | null;
  languages: string[];
  paused: boolean;
  /** Folders with OCR on. */
  folders: string[];
  pending: { documents: number; pages: number };
  /** The document being recognized: page `page` of `pages`. */
  current: { file_path: string; page: number; pages: number } | null;
}

export interface ProgressResponse {
  total: number;
  processed: number;
  indexed: number;
  skipped: number;
  errors: number;
  current_file: string;
}

export interface RefreshResponse {
  status: string;
  connector: string;
}

export interface SaveConfigResponse {
  ok: boolean;
  reloaded?: boolean;
  restart_required: boolean;
}

/**
 * State of remote access (GET /remote-access `status.state`): off, connecting
 * (also while the MCP service picks up a change or reconnects), connected
 * (with `url`), error (with `error`), or unavailable (the MCP over HTTP
 * service does not report, for example because it is stopped).
 */
export type RemoteAccessState = "off" | "connecting" | "connected" | "error" | "unavailable";

/** GET/POST /remote-access. The ngrok authtoken is never returned. */
export interface RemoteAccessInfo {
  enabled: boolean;
  /** Reserved ngrok domain (host name), or null for one ngrok assigns. */
  domain: string | null;
  authtoken_saved: boolean;
  sdk: { available: boolean; version: string | null };
  status: {
    state: RemoteAccessState;
    /** The public address (https://…), only while connected. */
    url: string | null;
    error: string | null;
    updated: string | null;
  };
}

/**
 * POST /remote-access: omitted fields stay. `authtoken`: a value saves it,
 * "" removes it (which turns remote access off). `domain`: "" removes it.
 */
export interface RemoteAccessChange {
  enabled?: boolean;
  domain?: string;
  authtoken?: string;
}
