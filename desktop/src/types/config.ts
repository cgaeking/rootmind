// Editable subset of the backend config, exchanged via GET/POST /config.

export type LlmProvider = "anthropic" | "openai" | "xai" | "ollama";

export interface LlmConfigDto {
  provider: LlmProvider;
  model: string;
  /** Active provider's key (mirror; the engine reads this). */
  api_key?: string | null;
  /** Per-provider API keys (canonical). */
  api_keys: Record<string, string>;
  /** Ollama only: the server's address. */
  base_url?: string;
  /** Reasoning effort: "auto" (the cheapest the model supports) or a level. */
  reasoning_effort?: string;
  /** Model calls per question that may use tools (missing: an older backend). */
  max_iterations?: number;
  /** Characters of tool output per question (missing: an older backend). */
  max_tool_result_chars?: number;
}

export interface ConnectorDto {
  name: string;
  type: string; // "local"
  path: string | null;
  // null/undefined -> inherits the global indexer patterns.
  include?: string[] | null;
  exclude?: string[] | null;
  /** Text recognition (OCR) for scanned PDF pages and images; omitted keeps the stored value. */
  ocr?: boolean | null;
}

export interface IndexerConfigDto {
  sync_schedule: string | null;
  /** Auto re-index interval in hours (default 24). */
  sync_interval_hours: number;
  /** Global file patterns applied to every folder. */
  include: string[];
  exclude: string[];
}

export interface AppConfigDto {
  llm: LlmConfigDto;
  connectors: ConnectorDto[];
  indexer: IndexerConfigDto;
}


/**
 * A partial POST /config: sections (and LLM fields) that are left out keep
 * their stored values. `llm` is required by the backend; `{}` changes nothing
 * there. `api_keys` replaces the stored set: send every provider's key (the
 * masked value from GET /config keeps a stored key, "" removes it).
 */
export interface ConfigPatch {
  llm: Partial<LlmConfigDto>;
  connectors?: ConnectorDto[];
  indexer?: IndexerConfigDto;
}
