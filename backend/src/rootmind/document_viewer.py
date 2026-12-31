"""The MCP tools that open an original document, and the view that shows it in the chat.

``show_document`` is for the model. Its result opens :data:`VIEWER_HTML`, an MCP
App (``ui://`` resource) in clients that support them. The view then loads the
pages and, to save the file, its parts through two tools of its own
(``visibility: ["app"]``). Clients without MCP Apps only see a line of text.

These tools exist only in MCP over HTTP and only while
``mcp_http.open_documents`` is on; see :mod:`rootmind.document_files`.
"""

from __future__ import annotations

import base64
from typing import Any

from . import tools
from .database.repository import DocumentRepository
from .document_files import DocumentFileError, FileCache, part, render

VIEWER_URI = "ui://rootmind/document"
VIEWER_MIME_TYPE = "text/html;profile=mcp-app"

SHOW = "show_document"
PAGE = "document_page"
PART = "document_part"
NAMES = frozenset({SHOW, PAGE, PART})

INSTRUCTIONS = (
    " When the user wants to see, open, show or save a document or e-mail attachment itself, "
    "call show_document with its doc_id: it shows the original in the chat."
)

_DOC_ID = {
    "type": "string",
    "description": "Document ID exactly as returned by a search or list result.",
}


def _tool(
    name: str, title: str, description: str, extra: dict[str, Any], meta: dict[str, Any]
) -> dict[str, Any]:
    return {
        "name": name,
        "title": title,
        "description": description,
        "inputSchema": {
            "type": "object",
            "properties": {"doc_id": _DOC_ID, **extra},
            "required": ["doc_id", *extra],
            "additionalProperties": False,
        },
        "annotations": {"title": title, **tools.READ_ONLY_ANNOTATIONS},
        "_meta": meta,
    }


def mcp_tools() -> list[dict[str, Any]]:
    app_only = {"ui": {"visibility": ["app"]}}
    return [
        _tool(
            SHOW,
            "Show document",
            "Show the original document or e-mail attachment to the user, page by page, with a "
            "button to save it. Use it when the user wants to see, open or save the file itself; "
            "to read its text, use read_document. Read-only.",
            {},
            {"ui": {"resourceUri": VIEWER_URI}, "ui/resourceUri": VIEWER_URI},
        ),
        _tool(
            PAGE,
            "Document page",
            "Used by the document view to load one page as an image.",
            {"page": {"type": "integer", "minimum": 1}},
            app_only,
        ),
        _tool(
            PART,
            "Document part",
            "Used by the document view to save the file.",
            {"offset": {"type": "integer", "minimum": 0}},
            app_only,
        ),
    ]


def resources() -> list[dict[str, Any]]:
    return [{"uri": VIEWER_URI, "name": "Document view", "mimeType": VIEWER_MIME_TYPE}]


def read_resource() -> dict[str, Any]:
    return {"contents": [{"uri": VIEWER_URI, "mimeType": VIEWER_MIME_TYPE, "text": VIEWER_HTML}]}


def _result(text: str, structured: dict[str, Any]) -> dict[str, Any]:
    return {
        "content": [{"type": "text", "text": text}],
        "structuredContent": structured,
        "isError": False,
    }


def _error(text: str) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": f"Error: {text}"}], "isError": True}


def _integer(arguments: dict[str, Any], name: str) -> int:
    value = arguments.get(name)
    if isinstance(value, bool) or not isinstance(value, int):
        raise DocumentFileError(f"'{name}' must be an integer.")
    return value


def call(
    name: str,
    raw_arguments: Any,
    repo: DocumentRepository,
    allowed: frozenset[str] | None,
    cache: FileCache,
    port: int | None,
    token: str,
) -> dict[str, Any]:
    """Run one of the tools as an MCP ``tools/call`` result.

    ``allowed`` are the folders the caller's token may see, checked on every call.
    """
    try:
        arguments = tools.parse_arguments(raw_arguments)
    except ValueError as e:
        return _error(str(e))
    doc_id = arguments.get("doc_id")
    meta = repo.get_document_meta(doc_id) if isinstance(doc_id, str) else None
    if meta is None or (allowed is not None and meta["connector_name"] not in allowed):
        return _error("Document not found. Use a doc_id from a search or list result.")
    if port is None:
        return _error("Turn on opening documents again in RootMind under Settings, MCP.")
    file_type = str(meta["file_type"] or "")
    try:
        opened = cache.get(meta["doc_id"], file_type, port, token)
        if name == PAGE:
            number = _integer(arguments, "page")
            jpeg = render(opened.data, file_type, number)
            return _result(
                f"Page {number}",
                {"mimeType": "image/jpeg", "data": base64.b64encode(jpeg).decode("ascii")},
            )
        if name == PART:
            return _result("File part", part(opened.data, _integer(arguments, "offset")))
    except DocumentFileError as e:
        return _error(str(e))
    file_name = str(meta["file_name"])
    if file_type == "eml" and not file_name.lower().endswith(".eml"):
        file_name += ".eml"
    shown = tools.safe_name(file_name)
    text = (
        f"The document view shows {shown} ({opened.pages} page(s)) to the user."
        if opened.pages
        else f"{shown} has no preview; the document view offers to save it."
    )
    return _result(
        text,
        {
            "doc_id": meta["doc_id"],
            "name": file_name,
            "pages": opened.pages,
            "size": len(opened.data),
        },
    )


# Plain JavaScript without the MCP Apps SDK (over 300 KB): the view needs only a few of its
# messages. Nothing is loaded from the network. Texts from documents (the file name) are set
# with textContent.
VIEWER_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>RootMind</title>
<style>
  :root { color-scheme: light dark; }
  * { box-sizing: border-box; }
  [hidden] { display: none !important; }
  body { margin: 0; padding: 12px; font: 14px/1.4 var(--font-sans, system-ui, sans-serif);
    color: var(--color-text-primary, CanvasText); background: transparent; }
  header { display: flex; align-items: center; gap: 8px; margin-bottom: 8px; }
  #name { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
    font-weight: 600; }
  button { min-width: 44px; min-height: 44px; padding: 0 12px; font: inherit; cursor: pointer;
    color: inherit; background: var(--color-background-secondary, transparent);
    border: 1px solid var(--color-border-secondary, GrayText);
    border-radius: var(--border-radius-md, 8px); }
  button:disabled { opacity: .45; cursor: default; }
  #sheet { display: grid; place-items: center; min-height: 160px; }
  #page { display: block; width: 100%; max-width: 900px; background: #fff;
    border: 1px solid var(--color-border-tertiary, GrayText); }
  #sheet.loading #page { opacity: .4; }
  nav { display: flex; align-items: center; justify-content: center; gap: 12px; margin-top: 8px; }
  #status { margin: 8px 0 0; color: var(--color-text-secondary, inherit); }
</style>
</head>
<body>
<header><span id="name"></span><button id="full" hidden></button><button id="save" hidden></button></header>
<div id="sheet" class="loading"><img id="page" alt="" hidden></div>
<nav id="nav" hidden><button id="prev">&lsaquo;</button><span id="count"></span><button id="next">&rsaquo;</button></nav>
<p id="status" role="status"></p>
<script>
"use strict";
(() => {
  const TEXTS = {
    en: { save: "Save", full: "Full screen", loading: "Loading…", prev: "Previous page",
      next: "Next page", page: "Page", saving: "Preparing the file", failed: "This did not work. Try again.",
      none: "No preview for this file.", unsaved: "The file was not saved.", unavailable: "Saving is not available here." },
    de: { save: "Speichern", full: "Vollbild", loading: "Wird geladen…", prev: "Vorherige Seite",
      next: "Nächste Seite", page: "Seite", saving: "Datei wird vorbereitet", failed: "Das hat nicht geklappt. Versuche es noch einmal.",
      none: "Für diese Datei gibt es keine Vorschau.", unsaved: "Die Datei wurde nicht gespeichert.", unavailable: "Speichern ist hier nicht möglich." },
  };
  const $ = (id) => document.getElementById(id);
  let t = TEXTS.en, doc = null, current = 0, canSave = false, saving = false, wanted = 0;
  const pages = new Map();

  // --- messages to and from the chat (MCP Apps, JSON-RPC over postMessage)
  let lastId = 0;
  const waiting = new Map();
  const post = (message) => window.parent.postMessage({ jsonrpc: "2.0", ...message }, "*");
  const request = (method, params) => new Promise((resolve, reject) => {
    waiting.set(++lastId, { resolve, reject });
    post({ id: lastId, method, params });
  });
  const tool = async (name, args) => {
    const result = await request("tools/call", { name, arguments: { doc_id: doc.doc_id, ...args } });
    if (result.isError || !result.structuredContent) throw new Error(name);
    return result.structuredContent;
  };
  window.addEventListener("message", (event) => {
    if (event.source !== window.parent) return;
    const m = event.data;
    if (!m || m.jsonrpc !== "2.0") return;
    if (m.method === undefined) {
      const pending = waiting.get(m.id);
      waiting.delete(m.id);
      if (pending) m.error ? pending.reject(new Error(m.error.message)) : pending.resolve(m.result);
    } else if (m.method === "ui/notifications/tool-result") {
      open(m.params);
    } else if (m.method === "ui/notifications/host-context-changed") {
      context(m.params);
    } else if (m.id !== undefined) {
      if (m.method === "ping" || m.method === "ui/resource-teardown") post({ id: m.id, result: {} });
      else post({ id: m.id, error: { code: -32601, message: "Method not found" } });
    }
  });

  // --- the view
  const status = (text) => { $("status").textContent = text; };
  function context(c) {
    if (!c) return;
    if (c.locale) t = c.locale.toLowerCase().startsWith("de") ? TEXTS.de : TEXTS.en;
    if (c.theme) document.documentElement.style.colorScheme = c.theme;
    for (const [name, value] of Object.entries((c.styles && c.styles.variables) || {}))
      if (value) document.documentElement.style.setProperty(name, value);
    if (c.safeAreaInsets)
      for (const side of ["Top", "Right", "Bottom", "Left"])
        document.body.style["padding" + side] = 12 + (c.safeAreaInsets[side.toLowerCase()] || 0) + "px";
    if (c.availableDisplayModes) $("full").dataset.can = c.availableDisplayModes.includes("fullscreen") ? "1" : "";
    if (c.displayMode) $("full").dataset.mode = c.displayMode;
    $("full").hidden = !$("full").dataset.can || $("full").dataset.mode === "fullscreen";
    labels();
  }
  function labels() {
    $("save").textContent = t.save;
    $("full").textContent = t.full;
    $("prev").setAttribute("aria-label", t.prev);
    $("next").setAttribute("aria-label", t.next);
  }
  function open(result) {
    if (!result || result.isError || !result.structuredContent) {
      $("sheet").hidden = true;
      const first = result && result.content && result.content[0];
      status(first && first.text ? first.text.replace(/^Error: /, "") : t.failed);
      return;
    }
    doc = result.structuredContent;
    pages.clear();
    $("name").textContent = $("name").title = doc.name;
    $("save").hidden = !canSave;
    if (doc.pages) show(1);
    else { $("sheet").hidden = true; status(canSave ? t.none : t.none + " " + t.unavailable); }
  }
  const load = (number) => {
    if (!pages.has(number)) {
      const loading = tool("document_page", { page: number });
      loading.catch(() => pages.delete(number));
      pages.set(number, loading);
    }
    return pages.get(number);
  };
  async function show(number) {
    wanted = number;
    $("nav").hidden = doc.pages < 2;
    $("count").textContent = number + " / " + doc.pages;
    $("prev").disabled = number <= 1;
    $("next").disabled = number >= doc.pages;
    $("sheet").classList.add("loading");
    if (!saving) status(t.loading);
    try {
      const page = await load(number);
      if (wanted !== number) return;
      current = number;
      $("page").src = "data:" + page.mimeType + ";base64," + page.data;
      $("page").alt = t.page + " " + number;
      $("page").hidden = false;
      if (!saving) status("");
      if (number < doc.pages) load(number + 1).catch(() => {});
    } catch {
      if (wanted !== number) return;
      status(t.failed);
      if (current) { wanted = current; $("count").textContent = current + " / " + doc.pages;
        $("prev").disabled = current <= 1; $("next").disabled = current >= doc.pages; }
    }
    $("sheet").classList.remove("loading");
  }
  async function save() {
    if (saving || !doc) return;
    saving = true;
    $("save").disabled = true;
    let message = "";
    try {
      const parts = [];
      let offset = 0;
      while (offset !== null) {
        status(t.saving + " " + Math.round((100 * offset) / Math.max(doc.size, 1)) + " %");
        const piece = await tool("document_part", { offset });
        parts.push(piece.data);
        offset = piece.next;
      }
      const result = await request("ui/download-file", { contents: [{ type: "resource", resource: {
        uri: "file:///" + doc.name.replace(/[\\/\\\\]/g, "_"),
        mimeType: "application/octet-stream", blob: parts.join("") } }] });
      if (result && result.isError) message = t.unsaved;
    } catch { message = t.unsaved; }
    saving = false;
    $("save").disabled = false;
    status(message);
  }
  $("prev").onclick = () => wanted > 1 && show(wanted - 1);
  $("next").onclick = () => wanted < doc.pages && show(wanted + 1);
  $("save").onclick = save;
  $("full").onclick = async () => {
    try { context({ displayMode: (await request("ui/request-display-mode", { mode: "fullscreen" })).mode }); }
    catch { $("full").hidden = true; }
  };
  $("page").onload = () => size();
  let sent = 0;
  const size = () => {
    const height = Math.ceil(document.body.getBoundingClientRect().height);
    if (height && height !== sent) {
      sent = height;
      post({ method: "ui/notifications/size-changed", params: { height } });
    }
  };

  context({ locale: navigator.language });
  status(t.loading);
  request("ui/initialize", {
    protocolVersion: "2026-01-26",
    appInfo: { name: "RootMind document view", version: "1" },
    appCapabilities: { availableDisplayModes: ["inline", "fullscreen"] },
  }).then((host) => {
    canSave = Boolean(host.hostCapabilities && host.hostCapabilities.downloadFile);
    if (doc) $("save").hidden = !canSave;
    context(host.hostContext);
    post({ method: "ui/notifications/initialized" });
    new ResizeObserver(size).observe(document.body);
    size();
  }).catch(() => status(t.failed));
})();
</script>
</body>
</html>
"""
