import { useCallback, useEffect, useRef, useState } from "react";
import { labels, useLanguage, useLanguageStore } from "../i18n/labels";
import type { LanguagePref } from "../i18n/labels";
import { useStore } from "../state/store";
import { useBackend } from "../hooks/useBackend";
import { isCurrentBackend, useLiveBackend } from "../hooks/useLiveBackend";
import { checkLlmModel, getConfig, listLlmModels, saveConfig } from "../api/rlm";
import { ApiError } from "../api/client";
import type { ThemePref } from "../state/store";
import type { AppConfigDto, LlmProvider } from "../types/config";
import { Banner, Button, Field, Row, Section, Select, TextInput, Toggle } from "../components/ui";
import { useUpdateStore } from "../state/updateStore";
import { ConnBanner } from "../components/ConnBanner";
import { ServiceSection } from "./ServiceSection";
import { PROVIDERS, PROVIDER_NAMES, detectProvider, maskKey } from "../state/llmKey";

function errMsg(e: unknown): string {
  return e instanceof ApiError ? e.message : String(e);
}

function csvToArr(text: string): string[] {
  return text
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
}

// The budget of one question offered here; config.yaml allows other values too.
const ROUNDS = [10, 20, 30, 50];
const READING_CHARS = [200_000, 400_000, 800_000];
const CHARS_PER_PAGE = 2_500;

/** The choices, with a value set in config.yaml that is not among them. */
function withCurrent(choices: number[], current: number): number[] {
  return choices.includes(current) ? choices : [...choices, current].sort((a, b) => a - b);
}

/** Prefer a sensible default model over just the first in the list. */
function pickDefaultModel(models: string[]): string {
  return (
    models.find((m) => /sonnet/i.test(m)) ??
    models.find((m) => /gpt-4o/i.test(m)) ??
    models.find((m) => /gpt-4/i.test(m)) ??
    models.find((m) => /^grok-4(?!-fast)/i.test(m)) ??
    models[0]
  );
}

export function SettingsScreen() {
  useLanguage();
  const languagePref = useLanguageStore((s) => s.pref);
  const setLanguagePref = useLanguageStore((s) => s.setPref);
  const theme = useStore((s) => s.theme);
  // The update check runs only in the app (it asks GitHub from Rust).
  const inApp = useStore((s) => s.appMode !== null);
  const updateCheckOn = useUpdateStore((s) => s.enabled);
  const setUpdateCheck = useUpdateStore((s) => s.setEnabled);
  const setTheme = useStore((s) => s.setTheme);
  const { conn } = useBackend();
  // The backend the loaded settings belong to (null while unreachable).
  const live = useLiveBackend();

  const [config, setConfig] = useState<AppConfigDto | null>(null);
  const [configUrl, setConfigUrl] = useState<string | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveMsg, setSaveMsg] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);

  const [models, setModels] = useState<string[] | null>(null);
  const [loadingModels, setLoadingModels] = useState(false);
  const [modelsError, setModelsError] = useState<string | null>(null);
  const [replacedFrom, setReplacedFrom] = useState<string | null>(null);
  // The result of checking a model (POST /llm/check), for the model it was run on.
  const [modelCheck, setModelCheck] = useState<{
    model: string;
    status: "checking" | "ok" | "refused" | "unchecked";
    reason?: string;
    /** Reasoning effort levels the model supports, cheapest first (null: not known). */
    efforts?: string[] | null;
    /** The check made a request (a new model), rather than knowing the model. */
    checkedNow?: boolean;
  } | null>(null);
  // A chosen model that cannot be used, and the one chosen instead.
  const [dropped, setDropped] = useState<{ from: string; to: string } | null>(null);
  // The model selected before the current one (to go back to if it cannot be used).
  const previousModel = useRef<string | null>(null);

  // The API key field: null shows the saved (masked) key of the provider,
  // a string is a key typed but not saved yet. `config.llm.api_keys` holds
  // only saved keys, as masks.
  const [keyDraft, setKeyDraft] = useState<string | null>(null);
  // The provider preselected from the typed key's format, until overridden.
  const [detected, setDetected] = useState<LlmProvider | null>(null);
  const [savingKey, setSavingKey] = useState(false);
  const [keyMsg, setKeyMsg] = useState<string | null>(null);
  const [keyError, setKeyError] = useState<string | null>(null);
  // The Ollama server address: null shows the saved one.
  const [urlDraft, setUrlDraft] = useState<string | null>(null);

  // Results for a backend that is no longer in use are dropped.
  const loadModels = useCallback(async (provider: string, apiKey: string, baseUrl?: string) => {
    // Ollama needs no key; every other provider does.
    if (!apiKey && provider !== "ollama") return;
    const from = useStore.getState().baseUrl;
    const stillCurrent = () => useStore.getState().baseUrl === from;
    setLoadingModels(true);
    setModelsError(null);
    try {
      const res = await listLlmModels(
        provider === "ollama"
          ? { provider, base_url: baseUrl }
          : { provider, api_key: apiKey },
      );
      if (stillCurrent()) setModels(res.models);
    } catch (e) {
      if (stillCurrent()) {
        setModels([]);
        setModelsError(errMsg(e));
      }
    } finally {
      if (stillCurrent()) setLoadingModels(false);
    }
  }, []);

  /**
   * Check a model with the provider's saved key when it is chosen. The
   * backend knows most models already and answers at once; a new one gets
   * one small request. The result also says which reasoning effort levels
   * the model supports. Results for another backend are dropped.
   */
  const checkModel = useCallback(async (provider: string, model: string) => {
    if (!model) return;
    const from = useStore.getState().baseUrl;
    setModelCheck({ model, status: "checking" });
    try {
      const res = await checkLlmModel({ provider, model });
      if (useStore.getState().baseUrl !== from) return;
      setModelCheck((c) =>
        c?.model !== model
          ? c
          : {
              model,
              status: res.ok ? "ok" : res.ok === false ? "refused" : "unchecked",
              reason: res.reason ?? undefined,
              efforts: res.efforts ?? null,
              checkedNow: res.checked_now ?? false,
            },
      );
    } catch (e) {
      if (useStore.getState().baseUrl !== from) return;
      setModelCheck((c) =>
        c?.model !== model ? c : { model, status: "unchecked", reason: errMsg(e) },
      );
    }
  }, []);

  // Load the editable config from the live backend, then fetch models for the
  // active provider if a key is present. Another backend (or a lost
  // connection) first clears everything loaded from the previous one.
  useEffect(() => {
    setConfig(null);
    setConfigUrl(null);
    setLoadError(null);
    setSaveMsg(null);
    setSaveError(null);
    setModels(null);
    setModelsError(null);
    setLoadingModels(false);
    setReplacedFrom(null);
    setModelCheck(null);
    setDropped(null);
    previousModel.current = null;
    setKeyDraft(null);
    setDetected(null);
    setSavingKey(false);
    setKeyMsg(null);
    setKeyError(null);
    setUrlDraft(null);
    if (!live) return;
    let cancelled = false;
    getConfig()
      .then((c) => {
        if (cancelled) return;
        setConfig(c);
        setConfigUrl(live);
        const key = (c.llm.api_keys ?? {})[c.llm.provider];
        if (c.llm.provider === "ollama") {
          void loadModels("ollama", "", c.llm.base_url);
        } else if (key) {
          void loadModels(c.llm.provider, key);
        }
        if (c.llm.provider === "ollama" || key) void checkModel(c.llm.provider, c.llm.model);
      })
      .catch((e) => {
        if (!cancelled) setLoadError(errMsg(e));
      });
    return () => {
      cancelled = true;
    };
  }, [live, loadModels, checkModel]);

  // If the saved model is not among the available ones (e.g. deprecated), switch to a valid one.
  useEffect(() => {
    if (!config) return;
    if (!models || models.length === 0) return;
    if (!models.includes(config.llm.model)) {
      setReplacedFrom(config.llm.model);
      const model = pickDefaultModel(models);
      updateLlm({ model });
      void checkModel(config.llm.provider, model);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [models]);

  // A model the check refused leaves the list; the previous model (or a
  // default) takes its place. Updating the model before the list keeps the
  // effect above from replacing it again.
  useEffect(() => {
    if (!config || modelCheck?.status !== "refused") return;
    const refused = modelCheck.model;
    if (refused !== config.llm.model) return;
    const remaining = (models ?? []).filter((m) => m !== refused);
    if (remaining.length === 0) return;
    const prev = previousModel.current;
    const next = prev && prev !== refused && remaining.includes(prev) ? prev : pickDefaultModel(remaining);
    previousModel.current = null;
    setDropped({ from: refused, to: next });
    updateLlm({ model: next });
    setModels(remaining);
    void checkModel(config.llm.provider, next);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [modelCheck]);

  function updateLlm(patch: Partial<AppConfigDto["llm"]>) {
    setConfig((c) => (c ? { ...c, llm: { ...c.llm, ...patch } } : c));
    setSaveMsg(null);
  }

  function updateIndexer(patch: Partial<AppConfigDto["indexer"]>) {
    setConfig((c) => (c ? { ...c, indexer: { ...c.indexer, ...patch } } : c));
    setSaveMsg(null);
  }

  /** Switch the provider and load its models if a key is saved for it. */
  function selectProvider(provider: LlmProvider) {
    if (!config) return;
    updateLlm({ provider });
    setModels(null);
    setModelsError(null);
    setReplacedFrom(null);
    const key = (config.llm.api_keys ?? {})[provider];
    if (provider === "ollama") {
      void loadModels("ollama", "", urlDraft ?? config.llm.base_url);
    } else if (key) {
      void loadModels(provider, key);
    }
  }

  /** The user picked a provider: this also overrides a detected one. */
  function changeProvider(provider: LlmProvider) {
    selectProvider(provider);
    setDetected(null);
    setKeyMsg(null);
    setKeyError(null);
  }

  /** A key was typed or pasted: preselect the provider its format names. */
  function changeKey(value: string) {
    if (!config) return;
    setKeyDraft(value);
    setKeyMsg(null);
    setKeyError(null);
    const provider = detectProvider(value);
    if (provider && provider !== config.llm.provider) {
      selectProvider(provider);
      setDetected(provider);
    } else if (provider !== detected) {
      setDetected(null);
    }
  }

  /**
   * Save the typed key for the selected provider. A key is first checked by
   * loading the provider's models with it, so an invalid key shows the
   * provider's error and changes nothing. A valid one is saved together with
   * the selected provider and a model from the returned list (the selected
   * one if listed, else the first), so no further Save is needed, and fills
   * the model list. An emptied field removes only the saved key.
   */
  async function saveKey() {
    if (!config || keyDraft === null) return;
    const provider = config.llm.provider;
    const key = keyDraft.trim();
    setKeyMsg(null);
    setKeyError(null);
    // Never send a key to a backend other than the one the settings came from.
    if (!isCurrentBackend(configUrl)) {
      setKeyError(labels.settings.staleConfig);
      return;
    }
    setSavingKey(true);
    try {
      const listed = key ? (await listLlmModels({ provider, api_key: key })).models : null;
      // The masks keep the other providers' keys. A new key also makes its
      // provider and a listed model the active ones; removing a key changes
      // only the keys. Everything else keeps its stored value.
      const apiKeys = { ...(config.llm.api_keys ?? {}), [provider]: key };
      const model =
        listed && !listed.includes(config.llm.model) && listed.length > 0
          ? listed[0]
          : config.llm.model;
      await saveConfig({
        llm: listed ? { provider, model, api_keys: apiKeys } : { api_keys: apiKeys },
      });
      if (!isCurrentBackend(configUrl)) return;
      // The backend's masks for the saved keys (a local mask if it does not answer).
      let saved: Record<string, string>;
      try {
        saved = (await getConfig()).llm.api_keys ?? {};
      } catch {
        saved = Object.fromEntries(
          Object.entries(apiKeys)
            .filter(([, v]) => v)
            .map(([p, v]) => [p, p === provider ? maskKey(v) : v]),
        );
      }
      if (!isCurrentBackend(configUrl)) return;
      setConfig((c) =>
        c ? { ...c, llm: { ...c.llm, api_keys: saved, ...(listed ? { model } : {}) } } : c,
      );
      setReplacedFrom(null);
      setKeyDraft(null);
      setDetected(null);
      setModels(listed);
      setModelsError(null);
      setKeyMsg(key ? labels.settings.keySaved : labels.settings.keyRemoved);
      if (listed) void checkModel(provider, model);
    } catch (e) {
      if (isCurrentBackend(configUrl)) setKeyError(labels.settings.keyRejected(errMsg(e)));
    } finally {
      setSavingKey(false);
    }
  }

  /**
   * Check the typed Ollama address by listing its models, then save it with
   * Ollama as the provider and a model from the list (the selected one if
   * listed, else the first). A server without models is not saved.
   */
  async function saveServer() {
    if (!config || urlDraft === null) return;
    const url = urlDraft.trim();
    setKeyMsg(null);
    setKeyError(null);
    if (!isCurrentBackend(configUrl)) {
      setKeyError(labels.settings.staleConfig);
      return;
    }
    setSavingKey(true);
    try {
      const listed = (await listLlmModels({ provider: "ollama", base_url: url })).models;
      if (listed.length === 0) {
        setKeyError(labels.settings.ollamaNoModels);
        return;
      }
      const model = listed.includes(config.llm.model) ? config.llm.model : listed[0];
      await saveConfig({ llm: { provider: "ollama", model, base_url: url } });
      if (!isCurrentBackend(configUrl)) return;
      setConfig((c) =>
        c ? { ...c, llm: { ...c.llm, provider: "ollama", model, base_url: url } } : c,
      );
      setReplacedFrom(null);
      setUrlDraft(null);
      setModels(listed);
      setModelsError(null);
      setKeyMsg(labels.settings.ollamaSaved(listed.length));
      void checkModel("ollama", model);
    } catch (e) {
      if (isCurrentBackend(configUrl)) setKeyError(labels.settings.ollamaRejected(errMsg(e)));
    } finally {
      setSavingKey(false);
    }
  }

  async function save() {
    if (!config) return;
    setSaveError(null);
    setSaveMsg(null);
    // Never send one backend's settings to another one.
    if (!isCurrentBackend(configUrl)) {
      setSaveError(labels.settings.staleConfig);
      return;
    }
    setSaving(true);
    try {
      const res = await saveConfig(config);
      setReplacedFrom(null);
      setSaveMsg(res.restart_required ? labels.settings.savedRestart : labels.settings.saved);
    } catch (e) {
      setSaveError(labels.settings.saveFailed(errMsg(e)));
    } finally {
      setSaving(false);
    }
  }

  // The saved key (masked) of the selected provider, and what the field shows.
  const savedKey = config ? ((config.llm.api_keys ?? {})[config.llm.provider] ?? "") : "";
  const keyValue = keyDraft ?? savedKey;
  const keyChanged =
    keyDraft !== null && keyDraft.trim() !== savedKey && (keyDraft.trim() !== "" || savedKey !== "");
  const isOllama = config?.llm.provider === "ollama";
  const serverValue = urlDraft ?? config?.llm.base_url ?? "http://localhost:11434";
  const serverChanged = urlDraft !== null && urlDraft.trim() !== (config?.llm.base_url ?? "");
  // Whether the models can be listed: a saved key, or no key at all for Ollama.
  const canListModels = isOllama || !!savedKey;
  // A model with one reasoning effort level has nothing to choose.
  const fixedEffort =
    modelCheck?.model === config?.llm.model && modelCheck?.efforts?.length === 1
      ? modelCheck.efforts[0]
      : null;
  const modelOptions = models ?? (config?.llm.model ? [config.llm.model] : []);

  return (
    <div className="screen">
      <h1>{labels.nav.settings}</h1>
      <p className="subtitle">{labels.settings.subtitle}</p>

      <ConnBanner />

      <Section title={labels.settings.appearanceTitle} description={labels.settings.appearanceDesc}>
        <Field label={labels.settings.designLabel} hint={labels.settings.designHint}>

          <Select value={theme} onChange={(e) => setTheme(e.currentTarget.value as ThemePref)}>
            <option value="system">{labels.settings.themeSystem}</option>
            <option value="light">{labels.settings.themeLight}</option>
            <option value="dark">{labels.settings.themeDark}</option>
          </Select>
        </Field>
        <Field label={labels.settings.languageLabel} hint={labels.settings.languageHint}>
          <Select
            value={languagePref}
            onChange={(e) => setLanguagePref(e.currentTarget.value as LanguagePref)}
          >
            <option value="system">{labels.settings.languageSystem}</option>
            <option value="en">{labels.settings.languageEn}</option>
            <option value="de">{labels.settings.languageDe}</option>
          </Select>
        </Field>
        {inApp && (
          <Toggle
            label={labels.update.settingLabel}
            hint={labels.update.settingHint}
            checked={updateCheckOn}
            onChange={setUpdateCheck}
          />
        )}
      </Section>

      <ServiceSection />

      <Section title={labels.settings.llmTitle} description={labels.settings.llmDesc}>
        {conn !== "online" && (
          <p className="muted">{labels.settings.connectPrompt}</p>
        )}
        {loadError && (
          <Banner tone="err">{labels.settings.loadConfigError(loadError)}</Banner>
        )}
        {live && !config && !loadError && (
          <p className="muted">{labels.common.loading}</p>
        )}

        {config && (
          <>
            <Field
              label={labels.settings.providerLabel}
              hint={
                detected && detected === config.llm.provider
                  ? labels.settings.providerDetected(PROVIDER_NAMES[detected])
                  : undefined
              }
            >
              <Select
                value={config.llm.provider}
                onChange={(e) => changeProvider(e.currentTarget.value as LlmProvider)}
                disabled={savingKey}
              >
                {PROVIDERS.map((p) => (
                  <option key={p} value={p}>
                    {PROVIDER_NAMES[p]}
                  </option>
                ))}
              </Select>
            </Field>

            {isOllama ? (
              <Field label={labels.settings.ollamaUrlLabel} hint={labels.settings.ollamaUrlHint}>
                <Row>
                  <TextInput
                    value={serverValue}
                    onChange={(e) => {
                      setUrlDraft(e.currentTarget.value);
                      setKeyMsg(null);
                      setKeyError(null);
                    }}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" && serverChanged && !savingKey) void saveServer();
                    }}
                    placeholder="http://localhost:11434"
                    disabled={savingKey}
                    spellCheck={false}
                    autoComplete="off"
                  />
                  <Button
                    onClick={() => void saveServer()}
                    disabled={savingKey || !serverChanged}
                    aria-label={labels.settings.ollamaSaveAria}
                  >
                    {savingKey ? labels.settings.saving : labels.common.save}
                  </Button>
                </Row>
              </Field>
            ) : (
              <Field
                label={labels.settings.apiKeyLabel}
                hint={
                  savedKey
                    ? labels.settings.apiKeyHintSaved(savedKey)
                    : labels.settings.apiKeyHintUnsaved
                }
              >
                <Row>
                  <TextInput
                    type="password"
                    value={keyValue}
                    onChange={(e) => changeKey(e.currentTarget.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" && keyChanged && !savingKey) void saveKey();
                    }}
                    // The field shows the masked stored key. Selecting it on focus
                    // makes a paste replace the mask instead of appending to it.
                    onFocus={(e) => e.currentTarget.select()}
                    placeholder="sk-…"
                    disabled={savingKey}
                    spellCheck={false}
                    autoComplete="off"
                  />
                  <Button
                    onClick={() => void saveKey()}
                    disabled={savingKey || !keyChanged}
                    aria-label={labels.settings.saveKeyAria}
                  >
                    {savingKey ? labels.settings.saving : labels.common.save}
                  </Button>
                </Row>
              </Field>
            )}
            {keyMsg && <span className="muted">{keyMsg}</span>}
            {keyError && <Banner tone="err">{keyError}</Banner>}

            <Field
              label={labels.settings.modelLabel}
              hint={
                !canListModels
                  ? labels.settings.modelHintNoKey
                  : modelsError
                    ? undefined
                    : models
                      ? labels.settings.modelHintCount(models.length)
                      : labels.settings.modelHintLoading
              }
            >
              <Select
                value={config.llm.model}
                onChange={(e) => {
                  const model = e.currentTarget.value;
                  previousModel.current = config.llm.model;
                  setDropped(null);
                  updateLlm({ model });
                  void checkModel(config.llm.provider, model);
                }}
                disabled={!canListModels || !models || loadingModels || savingKey}
              >
                {modelOptions.map((m) => (
                  <option key={m} value={m}>
                    {m}
                  </option>
                ))}
              </Select>
            </Field>

            {modelCheck?.model === config.llm.model &&
              (modelCheck.status === "checking" ? (
                <span className="muted">{labels.settings.modelChecking}</span>
              ) : modelCheck.status === "ok" && modelCheck.checkedNow ? (
                <span className="muted">{labels.settings.modelOk}</span>
              ) : modelCheck.status === "unchecked" ? (
                <span className="muted">
                  {labels.settings.modelUnchecked(modelCheck.reason ?? "")}
                </span>
              ) : null)}
            {dropped && dropped.to === config.llm.model && (
              <span className="muted">{labels.settings.modelDropped(dropped.from, dropped.to)}</span>
            )}

            {modelCheck?.model === config.llm.model &&
              modelCheck.efforts &&
              modelCheck.efforts.length > 0 && (
                <Field label={labels.settings.effortLabel}>
                  <Select
                    value={
                      fixedEffort ??
                      (modelCheck.efforts.includes(config.llm.reasoning_effort ?? "auto")
                        ? (config.llm.reasoning_effort ?? "auto")
                        : "auto")
                    }
                    onChange={(e) => updateLlm({ reasoning_effort: e.currentTarget.value })}
                    disabled={savingKey || !!fixedEffort}
                  >
                    {!fixedEffort && <option value="auto">{labels.settings.effortAuto}</option>}
                    {modelCheck.efforts.map((effort) => (
                      <option key={effort} value={effort}>
                        {labels.settings.effortLevels[
                          effort as keyof typeof labels.settings.effortLevels
                        ] ?? effort}
                      </option>
                    ))}
                  </Select>
                </Field>
              )}

            {config.llm.max_iterations !== undefined && (
              <Field label={labels.settings.roundsLabel} hint={labels.settings.roundsHint}>
                <Select
                  value={config.llm.max_iterations}
                  onChange={(e) => updateLlm({ max_iterations: Number(e.currentTarget.value) })}
                >
                  {withCurrent(ROUNDS, config.llm.max_iterations).map((n) => (
                    <option key={n} value={n}>
                      {n}
                    </option>
                  ))}
                </Select>
              </Field>
            )}
            {config.llm.max_tool_result_chars !== undefined && (
              <Field label={labels.settings.readingLabel}>
                <Select
                  value={config.llm.max_tool_result_chars}
                  onChange={(e) =>
                    updateLlm({ max_tool_result_chars: Number(e.currentTarget.value) })
                  }
                >
                  {withCurrent(READING_CHARS, config.llm.max_tool_result_chars).map((n) => (
                    <option key={n} value={n}>
                      {labels.settings.readingAmount(n, Math.round(n / CHARS_PER_PAGE))}
                    </option>
                  ))}
                </Select>
              </Field>
            )}

            {modelsError && (
              <Banner tone="err">
                {isOllama
                  ? labels.settings.modelsErrorOllama(modelsError)
                  : labels.settings.modelsError(modelsError)}
              </Banner>
            )}
            {replacedFrom && replacedFrom !== config.llm.model && (
              <Banner tone="info">
                {labels.settings.modelReplaced(replacedFrom, config.llm.model)}
              </Banner>
            )}
          </>
        )}
      </Section>

      {config && (
        <Section
          title={labels.settings.indexerTitle}
          description={labels.settings.indexerDesc}
        >
          <Field
            label={labels.settings.intervalLabel}
            hint={labels.settings.intervalHint}
          >
            <TextInput
              type="number"
              min={1}
              value={config.indexer.sync_interval_hours}
              onChange={(e) => {
                const n = parseInt(e.currentTarget.value, 10);
                if (!Number.isNaN(n) && n > 0) updateIndexer({ sync_interval_hours: n });
              }}
            />
          </Field>
          <Field label={labels.settings.includeLabel} hint={labels.settings.includeHint}>
            <TextInput
              value={(config.indexer.include ?? []).join(", ")}
              onChange={(e) => updateIndexer({ include: csvToArr(e.currentTarget.value) })}
            />
          </Field>
          <Field label={labels.settings.excludeLabel} hint={labels.settings.excludeHint}>
            <TextInput
              value={(config.indexer.exclude ?? []).join(", ")}
              onChange={(e) => updateIndexer({ exclude: csvToArr(e.currentTarget.value) })}
            />
          </Field>
        </Section>
      )}

      {config && (
        <Row>
          <Button variant="primary" onClick={() => void save()} disabled={saving}>
            {saving ? labels.settings.saving : labels.common.save}
          </Button>
          {saveMsg && <span className="muted">{saveMsg}</span>}
        </Row>
      )}
      {saveError && <Banner tone="err">{saveError}</Banner>}

    </div>
  );
}
