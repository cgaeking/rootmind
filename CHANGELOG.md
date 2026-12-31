# Changelog

All notable changes to RootMind are documented in this file. The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html). The backend and the desktop app share one version number.

## [Unreleased]

### Added

- MCP (prototype): Claude can show the original document or e-mail attachment in the chat, page by page, with a button to save it. Off until you tick **Open documents in the chat** under Settings → MCP, because anyone with the MCP token then gets the files, not only their text ([#209](https://github.com/cgaeking/rootmind/issues/209)).

## [2.17.1] - 2026-12-30

### Fixed

- Status: the numbers appear at once, however many documents are indexed. Until now, every visit read the text of all documents again. After the update, the first indexing run prepares this once ([#210](https://github.com/cgaeking/rootmind/issues/210)).

## [2.17.0] - 2026-12-29

### Changed

- Chat: **Evaluate all** is no longer a checkbox. Every question is searched normally first. Only when the answer needs every matching document, such as a sum or a complete list, and more match than the search could read, the chat offers to read them all, with the number of documents and roughly how many tokens that takes. It starts only when you agree ([#205](https://github.com/cgaeking/rootmind/issues/205)).
- Settings: one slider, **Search effort**, replaces **Search rounds per question** and **Reading per question**. **Standard** is 10 rounds and 200,000 characters, **Ultra** 30 rounds and 600,000 characters, and **Max** searches until the model can take in no more ([#207](https://github.com/cgaeking/rootmind/issues/207)).

## [2.16.0] - 2026-12-29

### Added

- Chat: **Evaluate all** next to the question field reads every matching document one by one, for one question. Below the answer you get a table of all entries sorted by date, the totals calculated by the program, and what was not read or needs a check. Click an entry to open its document, or copy the table into a spreadsheet. It costs at least one model call per document ([#200](https://github.com/cgaeking/rootmind/issues/200)).
- MCP and chat: `list_documents` lists every document that contains given words (`contains`), says how many there are and continues a long list with `offset`. `search_documents` says when more documents contain the words than it shows. Questions that need every document, such as the sum of all invoices of a customer, no longer stop at the first hits without saying so ([#198](https://github.com/cgaeking/rootmind/issues/198)).
- Settings: **Search rounds per question** and **Reading per question** set how long a question in the chat may search. The defaults stay at 10 rounds and 200,000 characters ([#196](https://github.com/cgaeking/rootmind/issues/196)).

### Changed

- Chat: when the passages found no longer fit the model's context, it answers from the ones that did instead of ending with an error ([#196](https://github.com/cgaeking/rootmind/issues/196)).

### Fixed

- Settings: the chosen reasoning effort is saved. Until now it silently stayed at the previous value ([#203](https://github.com/cgaeking/rootmind/issues/203)).

## [2.15.0] - 2026-12-27

### Added

- E-mail accounts: for a Gmail address or server, the form shows how to get the app password that Gmail needs, with links to the pages in the Google Account. It fills in `imap.gmail.com` and accepts the app password with the spaces Google shows ([#160](https://github.com/cgaeking/rootmind/issues/160)).
- E-mail accounts: when Gmail's daily limit is reached, the run ends at once instead of trying every remaining e-mail, and Status says next to the indexing that not all e-mails are indexed yet. The next run continues where it stopped ([#160](https://github.com/cgaeking/rootmind/issues/160)).

## [2.14.0] - 2026-12-26

### Added

- MCP and chat: `search_documents`, `search_fuzzy` and `list_documents` filter e-mails and their attachments by `sender` and `recipient` (To or Cc), by any part of the name or address.
- MCP and chat: `read_document` and `get_document_info` name the attachments of an e-mail and the e-mail of an attachment with their document ids. No new indexing is needed for either.
- E-mail accounts: **Ignore spam and trash** keeps both folders and their subfolders out of the index; if they are indexed already, they leave it at the next run. Text recognized in their attachments (OCR) is deleted too, as for every e-mail that leaves the index. It is on for new accounts and off for existing ones ([#157](https://github.com/cgaeking/rootmind/issues/157)).

## [2.13.0] - 2026-12-26

### Added

- Desktop › Chat: the preview of an e-mail has **Open in mail program**, which opens a copy of the e-mail in the default program for `.eml` files, for example Outlook or Thunderbird. It is only shown when such a program is set ([#149](https://github.com/cgaeking/rootmind/issues/149)).

### Fixed

- Chat: answers name an e-mail by its subject and date and a file by its name, no longer by an internal document id ([#148](https://github.com/cgaeking/rootmind/issues/148)).
- Indexing no longer stops with "database is locked" when text recognition (OCR) writes to a large index at the same time: each waits for the other for up to a minute.
- Status: after an interrupted run, a folder or e-mail account shows how much of it is indexed instead of "0 / 0", and a database error is shown by its cause, without the SQL.

## [2.12.0] - 2026-12-26

### Added

- E-mail accounts: **E-mail accounts** in the menu adds IMAP accounts, read-only. The text of every e-mail in every folder and its attachments is indexed, with text recognition (OCR) for scanned attachments as for folders. Later runs download only new e-mails; moved ones keep their text and deleted ones leave the index. Search, questions and MCP clients find and read them like files, with each account as a folder. A click on an e-mail hit shows the e-mail, read live from the mail server; a click on an attachment opens it in the default program. The password is entered once, stored encrypted and never shown. See [SECURITY.md](SECURITY.md#e-mail-accounts) for what indexing e-mails from strangers means.

### Changed

- Desktop › Status: the overview and the file types are there at once, with placeholders until the numbers have loaded, so nothing jumps any more. When you come back to the screen, the last numbers show immediately and are updated in the background.

## [2.11.0] - 2026-12-26

### Added

- Desktop: update notice. The app asks GitHub for the latest release at start and once a day and shows "RootMind X.Y.Z is available." with **Update**, **What's new** and **Later** (hides it until the next start). On Windows, **Update** downloads the installer, checks it against the release's `SHA256SUMS.txt` (on a mismatch it is deleted and nothing is started) and starts it; the installer updates app and service in place. On Linux the notice offers the .deb, .rpm or AppImage and the command to install it; the app installs no packages. The request carries only the app version and nothing about documents, folders or use. Settings › Appearance › **Check for updates** (on by default) turns it off; then no request goes to GitHub. Prereleases are never offered.
- Desktop › Chat: each page of a PDF source is a link that opens the file at that page. This works on Windows with Edge, Chrome, Firefox, Brave or Adobe Acrobat/Reader as the default PDF viewer; with any other viewer, and on Linux, the file opens at its start as before.
- Desktop › Chat, search only: the hits show their page, slide or sheet too, with the same links. The list appears as fast as before and the locations follow.

## [2.10.2] - 2026-12-06

### Changed

- Updated dependencies, without changes to what RootMind does. Backend: the Anthropic SDK 2.14, the OpenAI SDK 3.60, pypdf 7.2 (PDF text extraction), pypdfium2 5.15, FastAPI 0.165, SQLAlchemy 2.1.9, pydantic 2.14.4, httpx 0.29 and ngrok 1.8. Desktop app: Tauri CLI 2.12.6 (the Windows installer is built from its template), Tauri API 2.12.5, tauri-plugin-opener 2.7.3, React Router 7.18.7, zustand 5.1 and Vite 8.4.

## [2.10.1] - 2026-11-11

### Changed

- Desktop › Status: no more error counts. A folder showed "304 errors" for the files RootMind cannot read (encrypted or damaged PDFs, unknown formats), and the overview had an "Errors" tile. The number said nothing the user could act on, while the folder itself worked. A folder now shows "ok" or "running"; only a problem with the folder itself (for example, it cannot be reached) shows, with its reason.
- Desktop › Status: folders are shown by their name ("Documents", "Unterlagen") instead of an internal key such as `c_users_chris_documents`. `GET /status` returns it as `folder_name` per folder.
- Tool descriptions: each tool now says what it can see (the indexed folders this connection may access, as of the last indexing run), what its parameters do, and what to do when `limit` cuts the results. `get_document_info` names `read_document` for the text. The parameter descriptions are more precise (`doc_id` format, `file_type` as an extension, case-insensitive `folder` and `search_filename`).

### Security

- Pillow 13.0.0 (from 12.3.0), with fixes in TIFF handling, among them a heap buffer overflow. RootMind uses Pillow for text recognition (OCR) of images and scans.
- certifi 2026.10.18: current root certificates for HTTPS connections (e.g. to the LLM providers).
- setuptools 84.1.0 (build only).

## [2.10.0] - 2026-11-10

### Added

- Search and list by folder and date: `search_documents`, `search_fuzzy` and `list_documents` take the optional filters `folder` (the folder name, e.g. "Unterlagen") and `modified_after` / `modified_before` (YYYY-MM-DD, both days included). The model sets them from the question ("the offer in Unterlagen from October"), in the app's chat and over MCP. Results show the folder and the modification date. Nothing changes in the app's windows.
- New tool `get_document_info`: the details of one document without its text (folder, path, type, size, pages, created, modified and indexed time, OCR state).
- `get_statistics` lists the documents per folder, with the names the folder filter takes.
- MCP: every tool has a display title and is marked read-only (`readOnlyHint`, not destructive, idempotent, no outside services). Clients such as Claude can run read-only tools without asking each time.

### Changed

- Clearer tool descriptions: what each tool returns, when to use it and when another one, and what happens with an unknown document.

## [2.9.3] - 2026-11-10

### Fixed

- Removing a folder took long or failed with "Timed out after 15s", above all for a large folder or while indexing ran: the save deleted the folder's index before it answered. The folder is now removed at once, and its index is deleted in the background. Search, documents and statistics leave the folder out right away.

## [2.9.2] - 2026-11-10

### Fixed

- Settings › AI model: **Reasoning effort** was missing for Claude models RootMind does not know yet (for example Claude Fable 5.2), although the check passed. The effort levels from the Models API were not read. A model checked before gets its levels looked up the next time it is chosen, without another test question.

## [2.9.1] - 2026-11-09

### Fixed

- OpenAI models that take the search tools only without reasoning (for example gpt-6.1-sol: "Function tools with reasoning_effort are not supported … set reasoning_effort to 'none'") get `none`, also when another level was learned before. Settings shows **Reasoning effort: Off** as the only level, fixed.
- Settings no longer shows an error for a model that cannot be used: it leaves the model list, and the model chosen before (or a default) takes its place, with a short note.

## [2.9.0] - 2026-11-09

### Added

- RootMind checks a model when you choose it, so a model that cannot work shows up in Settings and not on the first question. Models RootMind already knows (the current Claude models) are not checked; for any other model a short test question runs once (in Settings, on choosing it, after saving a key, and when the app starts). Settings shows "Checking model…", "Model checked ✓" or why the model was refused.
- Settings › AI model: **Reasoning effort** (German: **Denkaufwand**) for models that support it: Automatic (the model's default, as before), or one of the levels the model accepts (low, medium, high, …). A level the model does not accept falls back to the next one below. Claude models get it as `output_config.effort`, OpenAI-compatible models as `reasoning_effort`.
- The model lists leave out models a check refused, so they cannot be chosen again by mistake.
- `rootmind check-models` (for maintainers): checks every model of the providers with a saved key and writes the results to a file in the form of `rlm_engine/known_models.py`, the list of models RootMind ships as known.

### Fixed

- Questions failed with "HTTP 400" on newer models, before any search:
  - Claude Opus 5.5 refuses a forced tool call (`tool_choice: any`), which RootMind sends on the first step so that the model searches before it answers. RootMind now calls such a model without it and asks once more if the first answer did not look at the documents.
  - OpenAI models that do not accept `reasoning_effort: none` now get the first value the model lists as supported (usually `low`) instead of an error. A model that refuses `tool_choice: required` is handled like Opus.
  - What a model refused is remembered for that model (in `data/model_quirks.json`), so later questions, also after a restart, do not fail first.
- An HTTP 400 or 422 from the provider shows the provider's reason, for example "The LLM provider (anthropic) returned HTTP 400: tool_choice: … are not supported for this model." Until now only "HTTP 400" was shown, and the app suggested checking the API key. It now suggests checking the API key and the model.
- The OpenAI model list leaves out models the question loop cannot use: image, speech and live models, and models that work only on the Responses API (`o3-pro` and other "-pro" models, codex, deep research, computer use).

## [2.8.3] - 2026-11-07

### Added

- Desktop: the About dialog shows the RootMind logo before its title and has a **Star us on GitHub** button (German: **Stern auf GitHub geben**) that opens the repository.

### Changed

- The README is shorter and aimed at users: a quickstart at the top (local: the Claude Desktop extension; remote: the ngrok connector for Claude on the web and on the phone), install, use with Claude and other tools. The details moved to `docs/INSTALL.md`, `docs/MCP.md` and `docs/DEVELOPMENT.md` (each also in German).

### Fixed

- Desktop: the sources under an answer show where the answer was found: "Lease.pdf  Pages 3, 4", "Slide 2", "Sheet: Costs" (in German "Seite", "Folie", "Blatt"). A file cited at several places is listed once with all of them. Until now the list showed only the file names, and a file cited on two pages appeared twice.

## [2.8.2] - 2026-11-07

### Changed

- Desktop settings, rearranged:
  - **MCP** holds MCP over HTTP with **Local** and **Remote / Public access with ngrok**. The domain field shows an example (`sample.ngrok-free.app`) instead of a paragraph; the notes under Remote and Connect are gone.
  - **RootMind Service** shows the service's state and chooses the server the app uses: **Local** (the service, with its address) or **Remote** (server address, optional token, **Apply**, **Check**). It replaces **Advanced**.
  - **About** moved from the settings to the menu, below Settings, and opens as a dialog.
- Desktop: **Local** always shows the endpoint with Copy and **Copy MCP token**, also while Remote is on. **Remote** is a checkbox; unticking it closes the public address ([#90](https://github.com/cgaeking/rootmind/issues/90)).
- The two secrets have clear names: **ngrok Authtoken** (as on ngrok's dashboard, in both languages) and **MCP token (for Claude Desktop, n8n, etc.)** ([#90](https://github.com/cgaeking/rootmind/issues/90)). The help dialog names the dashboard's pages in English, as ngrok shows them.
- ngrok errors read as one line with their code. The usual ones are one sentence in the app, for example "Another tunnel is already using this domain. (ERR_NGROK_334)".

### Fixed

- The MCP token is refused as the ngrok Authtoken: in the app before anything is saved, and in `POST /remote-access` ("This is the MCP token, not the ngrok Authtoken."). Until now, saving it broke a running tunnel (`ERR_NGROK_105`).
- MCP over HTTP logs refused requests with status, reason (`missing bearer token`, `no "Bearer" scheme`, `invalid token`, `origin not allowed`), client address (the first `X-Forwarded-For` entry behind the tunnel) and path, never the token. A retrying client is logged once a minute per reason, with a count. Until now, a client with a wrong token, such as a Claude connector, left no trace in `mcp-http.log`.

## [2.8.1] - 2026-11-06

### Changed

- Desktop: Settings › RootMind service has two clear options for MCP over HTTP ([#87](https://github.com/cgaeking/rootmind/issues/87)):
  - **Local** (the default) shows the endpoint with Copy and Copy token. "Reach MCP from Claude, n8n and other clients" opens a dialog for Claude Desktop (the `rootmind.mcpb` bundle), Claude Code (a ready `claude mcp add` command) and n8n, with copy buttons that fill in the token.
  - **Remote** sets up the ngrok tunnel step by step: authtoken, domain, **Connect**, with a help dialog on where to get both. Once connected, it shows the public endpoint, **Turn off**, and the values of a Claude custom connector ready to copy, so RootMind works in Claude on the web and in the Claude app on the phone.
  - The text under the section title and the service's address are gone.
  - Settings › **Advanced** is collapsed and holds only the backend address. The address of this computer's RootMind service is treated as the service, also when it was entered there. Until now, entering it hid Remote access and the service's settings ("The app uses the backend at another address").

## [2.8.0] - 2026-11-02

### Added

- Text recognition (OCR) with Tesseract, per folder ([#82](https://github.com/cgaeking/rootmind/issues/82)): "Turn on text recognition (OCR)" under each folder in the app (`ocr: true` on a connector in `config.yaml`), off by default. In such a folder, scanned PDF pages and images (PNG, JPEG, TIFF, BMP, WebP of at least 300 px) become searchable. Only pages without a text layer that are mostly image are recognized; the check reads the PDF structure and renders nothing, so PDFs with text cost no extra time. Recognition runs in the background, one page at a time, on one core at low priority; the status screen shows the pages still waiting and can pause it. Results are cached by file content, so renaming, moving or re-indexing a file does not recognize it again. Turning OCR off for a folder drops its waiting work and removes its images from the index. `GET /ocr/status`, `POST /ocr/pause` and `POST /ocr/resume` on the REST API. The Windows installer brings Tesseract 5.5.3 with the most accurate German and English models (tessdata_best); the .deb and .rpm recommend the distribution's Tesseract, and with the AppImage (or the command line) the backend uses `tesseract` on the PATH or `RLM_TESSERACT`. `rootmind ocr-check` recognizes a generated scanned page and says which Tesseract it used.

### Fixed

- A document the answer quotes from a search snippet is listed under the answer's sources also when the model read other documents. Until now, once it had read any document, only the documents it read were listed, so a file named in the answer could be missing from "Sources".

## [2.7.0] - 2026-11-01

### Changed

- Desktop: a question keeps running when you open Settings or another chat, and its steps and timer are there again when you come back ([#79](https://github.com/cgaeking/rootmind/issues/79)). Several chats can ask at the same time, one question per chat; Stop ends only that chat's question. The sidebar shows a spinner next to chats that are working and a dot next to chats whose answer came in while you were elsewhere. Deleting a chat stops its question.
- Updated dependencies: the Anthropic Python SDK 2.x ([#77](https://github.com/cgaeking/rootmind/pull/77)), FastAPI, the OpenAI SDK, pypdf and SQLAlchemy; Tauri 2.12 with its CLI 2.12.4 and the installer template of tauri-bundler 2.10.4 ([#76](https://github.com/cgaeking/rootmind/pull/76), [#78](https://github.com/cgaeking/rootmind/pull/78)); React, Vite and Vitest.

## [2.6.1] - 2026-10-31

### Added

- `GET /proof?nonce=<hex>` on the REST API and on MCP over HTTP (loopback only) ([#70](https://github.com/cgaeking/rootmind/issues/70)): answers, without a token, `HMAC-SHA256(token, "rootmind-token-proof\0" + nonce)`, so a client can check that the server on a port knows the token before it sends it.

### Changed

- Desktop: the agent's steps open and close with a click on their summary, also while the question runs ("Working: 7 steps, 0:42"). They start closed; while the question runs, the current step with its timer stays visible below the summary. Each step takes one line; a long search term or file list is cut off and shows in full on hover.

### Fixed

- Windows: `service install` (and so the installer, "error 7") and the app refused a running RootMind service with "Another program listens on 127.0.0.1:8000" on systems whose TCP listener table does not list the service's socket ([#70](https://github.com/cgaeking/rootmind/issues/70)). `service install`, the app and the `rootmind` command line now let the service prove that it knows its token (`GET /proof`) before they send it, instead of looking up the port's owner in that table; a program that took the port cannot give the proof and still never receives a token. A service from before this release is checked in the table as before.
- A service whose port another program already uses (for example a development server on port 3000) now logs "Port 3000 on 127.0.0.1 is already used by another program" instead of a `WinError 10013` traceback ([#70](https://github.com/cgaeking/rootmind/issues/70)); `rootmind api` says the same. The service manager still restarts the service, so it starts once the port is free.
- Desktop: the chat scrolls along while new steps of a question come in, as long as it is scrolled to the end; scrolled up to read, it stays where it is.

## [2.6.0] - 2026-10-30

### Added

- `POST /query/stream` ([#65](https://github.com/cgaeking/rootmind/issues/65)): the same question as `POST /query`, with the agent's steps as server-sent events while it works: a `start` event (iteration limit, provider, model), one `step` event when a model or tool call starts and when it ends (the tool and its arguments, hits and the names of the files found, the windows read, duration, tokens), then `result` (the `POST /query` body) or `error`. A comment line every 10 seconds while a step runs tells a long step from a lost connection. Closing the connection cancels the question: no further model or tool calls start (a model call already sent finishes in the background and its result is discarded). Steps carry no document text. `POST /query`, the command line and MCP are unchanged.
- Desktop: the chat shows the agent's steps while a question runs ([#65](https://github.com/cgaeking/rootmind/issues/65)): each model call (step n of the limit), search (terms, file type, hits and the first file names), listing and read (file and page), with a running timer on the current step, so a long step is visibly working and the bounded loop is visible. After the answer the steps stay with it, collapsed ("How it searched: 5 steps, 8.9 s"). Stop now ends the question in the service too, and the message says after how many steps; steps that were running are marked as stopped. Instead of the 15-minute limit for a whole question, the app gives up only after two minutes without any sign from the service. With a backend without `POST /query/stream` (older than this release) the app asks as before, without steps.

### Fixed

- A full-text search could take minutes on an index with very large documents ([#65](https://github.com/cgaeking/rootmind/issues/65)): highlighted snippets were computed for every row ranked above the deepest returned result, including large spreadsheet and CSV exports that a file type or folder filter dropped afterwards. On a real index (18,811 documents, 2.1 billion characters) one agent search for `"Sehr geehrte" Schulz` with a PDF filter took over nine minutes. Snippets are now computed only for the results that are returned; which documents are found, their order and their snippets are unchanged.

## [2.5.0] - 2026-10-25

### Added

- Command line for the running service ([#35](https://github.com/cgaeking/rootmind/issues/35)): `rootmind status`, `folders list|add|remove`, `index [--full] [--folder N] [--wait]`, `search`, `ask`, `config llm`, `mcp tokens list` and `remote-access on|off|status`, each with `--json`, in the `rootmind` command and in the backend executable (`rootmind-backend`). They find the service of the account like the app does (`service status`, then a check that the service's own process listens on the port), read the REST token from its protected file and say clearly when the account cannot read it. API keys and the ngrok authtoken come from a file or stdin, never from an argument, and no secret is printed, not even masked. `--url` and `--token-file` (or `RLM_URL` and `RLM_TOKEN_FILE`) point the commands at another REST API; plain `http://` only to loopback. The README has a new "Command line" section.
- Named MCP tokens with a folder scope ([#35](https://github.com/cgaeking/rootmind/issues/35)): `rootmind mcp tokens create <name> [--folders a,b] --out FILE`, `list` and `revoke` (and `GET`/`POST`/`DELETE /mcp/tokens`). The token is shown once (written to a new file, mode 0600 on Linux) and stored only as its SHA-256 in `config.yaml`; its folders limit what its searches, reads, listings and statistics see. A new or revoked token takes effect with the next request, without a restart. The existing `data/api_token.txt` is the token named `default`, so existing clients keep working.
- Serving MCP to other machines: `mcp_http.network` in `config.yaml` makes the service's MCP process also listen on another address, with TLS (`tls_cert`, `tls_key`), on a loopback port for a reverse proxy, or with plain HTTP only when `insecure_http: true`. It requires `mcp_http.allowed_hosts` (checked against the `Host` header) and accepts only named tokens unless `allow_default_token` is set; the loopback listener is unchanged. `mcp_http.allowed_origins` extends the Origin allowlist. New guide [docs/SERVER.md](docs/SERVER.md) ("Run RootMind on a server": a dedicated account with lingering, folders, tokens, TLS or Caddy/nginx, clients) and a threat model for server use in SECURITY.md.
- `rescan_minutes` per folder (`rootmind folders add --rescan-minutes N`) re-scans that folder every N minutes, for mounted network shares where changes made on other machines raise no event.
- Optional tracing of the question loop ([#48](https://github.com/cgaeking/rootmind/issues/48), part 1), off by default. One span per model call (purpose, tokens, stop reason, tool requests, duration) and per tool call (arguments, result size, the documents a search returned, the window a read returned). `scripts/run_evals.py --trace <folder>` writes a JSONL file and a readable Markdown summary per eval run, and each run in the results carries its `trace_id`. `tracing.local: true` in `config.yaml` writes the same files under `logs/traces/` in the data folder. `tracing.langfuse: true` (or `run_evals.py --langfuse`) exports to Langfuse with the new optional extra `rootmind-backend[tracing]` and the `LANGFUSE_*` environment variables. With tracing off, the loop makes no tracing calls and loads no tracing code. Traces contain questions and document text but never API keys; SECURITY.md lists what they hold and where they go.
- Each release now updates RootMind's entry in the official MCP Registry (`io.github.cgaeking/rootmind`, the `rootmind.mcpb` bundle) automatically ([#49](https://github.com/cgaeking/rootmind/issues/49)). A new job at the end of `release.yml` renders `server.json` from the template `packaging/mcpb/server.json` with the version, the release's download URL and the SHA-256 of the published `rootmind.mcpb` (`scripts/registry_server_json.py`, checked against `SHA256SUMS.txt`), validates it against the vendored schema and with `mcp-publisher validate`, and publishes it with a pinned, checksum-verified `mcp-publisher` through GitHub OIDC (no stored secret). Prereleases are not published; dry runs render and validate only. A registry failure leaves the GitHub release as it is and can be re-run. `scripts/check_versions.py` also checks the template's name, schema and placeholders.
- Evals: a LangGraph baseline ([#48](https://github.com/cgaeking/rootmind/issues/48), part 2). `scripts/run_evals.py --agent langgraph` runs the 16 cases with RootMind's tools (same executors, so identical tool results), the same system prompt, model endpoint and scoring in LangChain's stock agent (`langchain.agents.create_agent`, LangGraph). It lives in `backend/evals/baselines/langgraph/` with its own exactly pinned environment (langchain 1.4.7, langgraph 1.2.17, langchain-openai 1.7.2); the backend and its lock file do not depend on LangChain. `--compare A.json B.json` prints two live results side by side. Measured with `granite4.1:8b` through Ollama, 3 runs per case: both agents 98%, 15 of 16 cases every run, about the same tool calls, tokens and latency; table and caveats in `backend/evals/README.md`. Hosted models were not compared.
- `examples/langchain_mcp/`: RootMind's MCP server as tools in a LangChain agent through `langchain-mcp-adapters`, with an offline test against the real stdio server.

### Changed

- `rootmind mcp-http --host` with an address other than loopback now needs `--tls-cert` and `--tls-key`, or `--insecure-http` for plain HTTP.
- The `get_statistics` tool counts only the documents of the folders the request may see.
- `rootmind index` now asks the running service to index. It still indexes in its own process with the new `--local`, with a global `--config`, when `RLM_HOME` is set, or when the account has no RootMind service; `--connector` is now also spelled `--folder`, and `--json` prints the result.

### Fixed

- Sources of an answer that names a search hit by its document id instead of its file name: the answer now cites that document, not every document the search returned ([#47](https://github.com/cgaeking/rootmind/issues/47)).
- Evals: the live checks failed correct answers that used typographic characters, which `granite4.1:8b` does in most answers (a narrow no-break space in "1.1 kg", non-breaking hyphens in "2026-04-30"). Unicode spaces, hyphens, dashes, curly quotes and Markdown emphasis now count as their plain forms, and c14 accepts "not contain", "not available" and "cannot be determined" as "not found" ([#47](https://github.com/cgaeking/rootmind/issues/47)). Measured results for the local model in `backend/evals/README.md` and the README changed accordingly.
- When the model ended a turn with an empty reply (no text, no tool call), typically right after a successful search, that empty turn became the answer ("The model stopped without producing an answer"). Seen with granite4.1:8b through Ollama in the eval runs for [#47](https://github.com/cgaeking/rootmind/issues/47). The agent now asks once more for the final answer from the results so far, for every provider; the retry counts against the iteration limit, and in the last iteration the existing final call takes its place. If the second reply is empty too, the answer says so clearly. Empty replies with a refusal or content-filter stop reason are reported as before.
- Search hits got a page, slide or sheet (and a suggested read window) only when the whole query occurred word for word in the document ([#55](https://github.com/cgaeking/rootmind/issues/55)). Models search with several words ("Ultralight 1P tent target weight"), so most hits had no location, and answers cited none or a wrong one (in the [#47](https://github.com/cgaeking/rootmind/issues/47) eval traces "Page 1" for a fact on page 2). The position now comes from the full-text match itself: the place in the shown snippet where the most query terms occur together on one page, slide or sheet.
- A `read_document` call for a window that earlier reads of the same question already returned now carries a note that the text is already in the conversation, with a wider window to read instead. In the #47 traces a local model re-read 30–150-character windows of one invoice eight times until the iteration limit (48k tokens instead of about 5k). The text is still returned.

## [2.4.0] - 2026-10-22

### Added

- Ollama as a fourth LLM provider ([#37](https://github.com/cgaeking/rootmind/issues/37)): the question loop runs against a local Ollama server through its OpenAI-compatible API, with no API key. Choose **Ollama** in Settings → LLM (server address, model list from the server; the address is checked before it is saved) or set `provider: ollama` and `base_url` in `config.yaml`. The first call is not forced to use a tool, because not every model supports that; an answer that never searched is retried once with an explicit instruction. A missing model, a model without tool support and an unreachable server give readable errors. `scripts/run_evals.py --provider ollama` needs no key. The README documents what stays local and how to raise Ollama's context length.

## [2.3.4] - 2026-10-21

### Fixed

- Desktop: the waiting hint in the chat ("Thinking …") was always German ("Denkt nach …"), also with the English interface. It now follows the interface language.

## [2.3.3] - 2026-10-21

### Fixed

- The agent gave up after one search when the hits did not contain the answer, e.g. "Mitarbeiterzahl der Telekom Austria" against an English annual report that lists "T‑Mobile Austria Holding GmbH" with its "average number of employees". It now searches again in the documents' language and with other names for the same thing, tries at least three searches before saying something is not there, and says when the documents name it differently.

## [2.3.2] - 2026-10-21

### Added

- Linux: installing the .deb or .rpm now prints how to start the app (`rootmind-desktop`); the README and quickstart say it too, and the README explains how to run RootMind under WSL (systemd on).

### Fixed

- Linux: with the dark theme, drop-down fields (theme, language, model) showed light text on a light box, because WebKitGTK draws native selects in the GTK theme; they now follow the app's palette.
- Linux: when the systemd user manager cannot be reached, the message now also says how to turn systemd on under WSL.

## [2.3.1] - 2026-10-21

### Fixed

- The agent could answer a question without ever searching the user's documents, most
  visibly on questions that sound like they are about private information ("do you know my
  tax number?"): some models fall back to a trained "I don't have access to that" refusal
  instead of trying the `search_documents` tool that exists for exactly that, and a soft
  prompt instruction ("start with search_documents") did not reliably override it on every
  model. The first LLM call of every query now forces a tool call (Anthropic
  `tool_choice: {"type": "any"}`, OpenAI/xAI `tool_choice: "required"`); later iterations in
  the same query are unaffected and the model can still answer once it has enough.

## [2.3.0] - 2026-10-14

### Added

- **RootMind for Linux** (#21). Each release ships `RootMind-amd64.deb` (Ubuntu, Debian), `RootMind-x86_64.rpm` (Fedora, openSUSE Tumbleweed) and `RootMind-x86_64.AppImage` (other distributions), built with Tauri on Ubuntu 22.04 (glibc 2.35 or later, x86-64). The app, its window, chat, search, folders, settings, remote access and MCP over HTTP work as on Windows; the texts name systemd user services where Windows names a Windows service.
- **The background service on Linux runs as two systemd user services of your account**, `rootmind-backend.service` (REST API and indexing) and `rootmind-mcp-http.service` (MCP over HTTP, on by default), in `~/.config/systemd/user/`. No root, no system-wide daemon and no administrator prompt: the app sets them up on its first start and updates them when the app is newer than the service (after a package update), with **Set up** and **Repair** in Settings › RootMind service as the fallback and the error shown when that fails. The services start when you log in; `loginctl enable-linger` keeps them running without a login (for example for n8n).
- `rootmind-backend service install | uninstall | status [--json]` on Linux, with the same options (except `--user-sid`), the same `status --json` shape (plus `unit_dir` and `data_dir`) and the same exit codes where they apply; 11 means that the account's systemd user manager cannot be reached (for example under `su` or `sudo`), and 8 that it runs as root. The data folder is `$XDG_DATA_HOME/rootmind` (default `~/.local/share/rootmind`) with the same layout as on Windows: folders 0700 and token, authtoken and config files 0600, created with those modes; an existing folder is used only when it belongs to the account and nobody else can change it (else exit 6), and the service checks the folder and its secret files again when it starts. `service install` copies the program into `runtime/<version>-<id>/` of the data folder (an AppImage runs from a temporary mount), points the units there and deletes older copies once the new one runs; it refuses to copy from a folder another account can change (exit 10). It writes `service.json` (where the copy is; no secret) for the Claude Desktop bundle. `uninstall` removes the units and the program copies and keeps the data unless `--purge`.
- The service reports ready to systemd once it listens (`Type=notify`). A config, token or folder error ends it with exit code 2, which systemd does not restart; any other failure is restarted after 5 seconds. Like on Windows, `service install` and the app send a token only after checking that the unit's own process listens on the port (Linux: `/proc/net/tcp` and the process's sockets).
- `rootmind-backend-linux-x64.tar.gz`: the Linux backend on its own, for the command line and servers.
- The Claude Desktop bundle (`rootmind.mcpb`) also runs on Linux: it asks the program copy named in `~/.local/share/rootmind/service.json` (else `/usr/lib/RootMind/backend/rootmind-backend`) for `service status --json`, looks it up again for every connection, and words its hints for Linux.
- CI: the Linux backend build with its smoke test (PowerShell 7) and an end-to-end test that installs, checks, updates and removes the systemd user units on GitHub's Ubuntu runner (`backend-exe.yml`); a Linux build and test of the desktop app's Rust shell (`desktop.yml`); the Linux packages in the release, checked by installing the .deb and running both packaged backends, with checksums and attestations (`release.yml`).

### Changed

- The `service` commands say "runs on Windows and Linux only" elsewhere (exit code 2). The Windows service, its installer and their behavior are unchanged.
- Release notes list the Linux downloads.

## [2.2.0] - 2026-10-14

### Added

- **Remote access (ngrok)** for cloud assistants (Grok Bot, a cloud-hosted n8n, other web agents), off by default (#27). Settings → RootMind service → **Remote access (ngrok)** takes an ngrok authtoken (write-only: once saved only "Saved" is shown) and an optional reserved domain; one checkbox, after a confirmation that anyone with the MCP token can read every indexed document and that what a cloud assistant reads goes to its provider, gives MCP over HTTP a public HTTPS address. The status (off, connecting, connected with the public MCP endpoint and **Copy**, or ngrok's error) is shown in the same place. The tunnel runs inside the `RootMind-MCP-HTTP` service with ngrok's open-source Python SDK (no ngrok program is installed), forwards only to the MCP server, starts with the service, survives updates, reconnects with growing pauses, and closes within seconds when turned off. Requests through it still need the MCP token and pass the `Origin` check. Disabled while MCP over HTTP is off; turning MCP over HTTP off also turns remote access off. No administrator approval is needed.
- REST API: `GET /remote-access` and `POST /remote-access` (bearer token). The authtoken is stored in `%ProgramData%\RootMind\data\ngrok_authtoken.txt`, readable only by SYSTEM, Administrators and the MCP service account, never in `config.yaml`, never returned and never logged; `enabled` and `domain` go to `config.yaml` (`remote_access`). The MCP service reports the tunnel's state in `data\remote_access.json`, the one file in the data folder it may write.
- The smoke test checks that the packaged backend imports the ngrok SDK and that remote access is off by default; the service end-to-end test checks the new files' permissions.

### Changed

- Docs: "Reach RootMind from cloud assistants" now starts with the built-in remote access; your own tunnel (Tailscale Funnel, the ngrok agent) remains the alternative. SECURITY.md describes the threat model of the public address and how the authtoken is stored.

## [2.1.1] - 2026-10-14

### Added

- Docs: "Reach RootMind from cloud assistants" (Grok Bot, cloud-hosted n8n and similar) with tunnel steps for ngrok and Tailscale Funnel; the app's n8n hint mentions using the tunnel address when n8n runs elsewhere.

### Changed

- Docs: releases are described as not code-signed; the code signing policy no longer names a signing service, and winget is being submitted with unsigned binaries.
- The installer exits with 0 whenever it installed the app, also when `service install` failed (it used to exit with that command's code). RootMind shows the problem and **Repair**, and the installer's uninstall entry records the outcome: `RootMindServiceSetup` (`installed`, `skipped` or `failed`), `RootMindServiceSetupReason` and `RootMindServiceSetupCode`. Only another install folder still stops it (exit code 10).
- `service install` run as LocalSystem only updates an existing RootMind service, for the account that service belongs to; it never sets one up (exit code 8).

### Fixed

- **Silent and managed installs no longer fail** (winget's validation, Intune, Configuration Manager). An installer that runs as SYSTEM or another service account, or as another account than the one signed in to Windows, no longer stops with exit code 8: it installs the app, leaves the background service to the app and exits with 0. RootMind then says "The RootMind service is not set up yet" and offers **Set up**, which sets the service up for the signed-in account with one administrator approval. An update run as SYSTEM still updates an existing service. The removal of a RootMind 1.x installation runs only when the signed-in account runs the installer, never as SYSTEM. The Claude Desktop bundle points to **Set up** as well.

## [2.1.0] - 2026-10-14

### Added

- **RootMind for Claude Desktop.** Each release ships `rootmind.mcpb`, an MCP Bundle: double-click it and Claude Desktop installs RootMind's tools, with nothing to configure. A small bridge (Node.js standard library only, `packaging/mcpb`) asks `rootmind-backend.exe service status --json` for the MCP port and token file and forwards Claude Desktop's stdio messages to the service's MCP over HTTP on 127.0.0.1. When RootMind is not installed, MCP over HTTP is off, the service is stopped or belongs to another Windows account, its error says what to do; it follows the service to a new port. Needs RootMind with **Serve MCP over HTTP** on (the default). The bundle is in `SHA256SUMS.txt` and has an attestation like the other release files; `scripts/check_versions.py` also checks its manifest's version, and the workflow `mcpb.yml` tests, validates and packs it.

### Changed

- MCP: the server now tells clients that RootMind holds the user's own files on this computer and names the indexed folders (folder names only), so assistants such as Claude Desktop pick RootMind for questions about local documents instead of a cloud drive connector. The `search_documents` description and the bundle's manifest say the same.

## [2.0.0] - 2026-10-13

### Breaking

- **RootMind now always runs as a Windows service, and installing needs an administrator.** The installer is per machine and asks for administrator approval once; the account signed in to Windows must approve it itself. The desktop app no longer has a built-in backend of its own.
- **The 1.x built-in backend's data is not migrated.** Upgrading removes a 1.x installation of your account, but its folders, settings, API keys and index are not carried over: add your folders and API key again. A 1.x background service, if it was on, is updated and keeps its data. Chats stay.

### Added

- The installer sets up the services `RootMind-Backend` and `RootMind-MCP-HTTP` for the signed-in account (`service install --port auto --mcp-port auto`): REST on port 8000 or one from 18300–18399, MCP over HTTP on port 3000 or one from 18400–18499. If that step fails, the app stays installed and the installer names the cause and the log `%ProgramData%\RootMind\logs\install.log`.
- Settings → **RootMind service**: the state, address and version of the service, **Repair** when it is stopped or does not answer, **Serve MCP over HTTP**, and the MCP endpoint, the token and the values for n8n to copy. Repair and **Update service** run `service install --port auto --mcp-port auto` elevated with the backend installed with the app (`%ProgramFiles%\RootMind\backend`), so an older service is brought to the app's version; only when that backend is missing do they use the service's own copy under `%ProgramFiles%\RootMind Service\`. Switching MCP over HTTP runs that copy.
- `service install` exit code 10: it refuses to copy the program from a folder that accounts other than administrators can change, such as a download folder. Unzip the release build into a folder under `%ProgramFiles%` before running it on a server.
- Code signing policy ([CODE_SIGNING.md](CODE_SIGNING.md)) with team roles and a privacy policy, linked from the READMEs and the release notes, in preparation for signed releases.

### Changed

- The installer always installs to `%ProgramFiles%\RootMind`, with an uninstall entry for the whole computer (winget scope `machine`); another folder (`/D=`) is refused with exit code 10. It stops without changes when an administrator approves it for another signed-in account (exit code 8). A service set up for another account is not taken over: uninstall RootMind, then install it from the new account.
- MCP over HTTP is on by default: `service install` turns it on for a new install unless `--no-mcp-http` is given; an update keeps the current setting.
- Updates keep the service's ports, tokens, settings and data; the installer updates the service in place. Uninstalling removes the services and keeps `%ProgramData%\RootMind` unless **Delete the application data** is ticked; a silent uninstall never deletes data.
- The desktop app is a client of the RootMind service. When the service is missing, stopped or set up for another account, the app explains what to do; Settings → Advanced still connects to a backend at another address. Development builds ask for a backend address.
- For MCP clients, use MCP over HTTP of the service. `rootmind-backend.exe mcp` from the app's folder does not serve the service's index.

### Removed

- The built-in backend (a child process of the app) and the Settings switch between it and the background service.
- `rootmind api --exit-with-parent`, `rootmind api --import-config`, the startup line `ROOTMIND_LISTENING {"port":N}` and `service install --import-config`.

## [1.3.0] - 2026-10-13

### Added

- German README (`README.de.md`) with a language switch at the top of both READMEs, and a row of status badges: latest release, backend and desktop CI, license, platform and downloads ([#18](https://github.com/cgaeking/rootmind/issues/18)).
- Quickstart in English and German (`docs/QUICKSTART.md`, `docs/QUICKSTART.de.md`): from the installer to a first search, an API key for questions, and MCP for Claude Desktop, Claude Code and n8n. Both READMEs link to it at the top ([#19](https://github.com/cgaeking/rootmind/issues/19)).
- Desktop app: Settings → Appearance → **Language** with *System*, *English* and *Deutsch*. *System* follows the Windows display language (German for a German Windows, English otherwise). The choice is stored per user and switches every screen at once, without a restart ([#13](https://github.com/cgaeking/rootmind/issues/13)).
- Desktop app: Settings → **About** shows the app version and the version of the backend in use (they differ when the background service runs an older build), author, license and links to the repository, the releases and the issues, which open in the default browser ([#17](https://github.com/cgaeking/rootmind/issues/17)).

### Changed

- Desktop app: the UI language is no longer chosen at build time; `VITE_APP_LANG` has no effect any more ([#13](https://github.com/cgaeking/rootmind/issues/13)).
- Desktop app: the Folders screen has no **Save** button. A folder picked in the dialog, a removed folder and an edited path are saved right away. A folder the backend refuses (for example one the background service may not read) is taken back out, and the reason is shown ([#14](https://github.com/cgaeking/rootmind/issues/14)).
- Desktop app: paths are shown with backslashes on Windows (folder list, search results, chat sources, Status). Typed paths may use either separator; stored paths are unchanged ([#15](https://github.com/cgaeking/rootmind/issues/15)).
- Desktop app: Settings → LLM has **Save** next to the API key instead of **Load models**. The key is checked with the provider first: a valid key is saved together with the selected provider and a model (the selected one if the provider lists it, otherwise the first listed), and fills the model list, so no further Save is needed; an invalid one shows the provider's error and changes nothing. The model field stays disabled while the selected provider has no saved key. A pasted key preselects its provider by format (`sk-ant-` Anthropic, `xai-` xAI, other `sk-` OpenAI) with a hint, and another provider can still be chosen. Saved keys stay masked ([#16](https://github.com/cgaeking/rootmind/issues/16)).

## [1.2.0] - 2026-10-12

### Added

- **Windows installer with the backend included.** `RootMind-Setup-x64.exe` installs the app and its backend for the current account, without administrator rights or Python. The app starts its built-in backend on a free loopback port, with a new REST token for every start, restarts it after a crash and stops it when the app exits. Its data lives in `%LOCALAPPDATA%\io.github.cgaeking.rootmind\backend`.
- **Updates without questions.** Running the installer over an installed version (older, newer or the same) replaces it in place: no "already installed" page and no choice of folder. Settings, index, chats and shortcuts are kept, and no files of the replaced backend are left behind. The installer only asks to close RootMind while it is running.
- **Backend for the command line and servers.** `rootmind-backend-windows-x64.zip` holds the backend on its own, the same build that the installer puts in `%LOCALAPPDATA%\RootMind\backend\`: a PyInstaller onedir build, `rootmind-backend.exe` plus an `_internal\` folder of about 900 files, with both MCP servers included. It runs without the app and installs the background service.
- **Background service.** Settings → Background service runs RootMind as the Windows service `RootMind-Backend`, which keeps the index up to date while the app is closed and starts with Windows. It is optional, offered to administrator accounts and needs one administrator approval. The service runs as LocalSystem, but reads only folders and files that the installing account can read without elevation; network drives and shares are not available. Optionally, the separate service `RootMind-MCP-HTTP` serves MCP over HTTP as the virtual account `NT SERVICE\RootMind-MCP-HTTP`. Turning the service on or off carries the settings over; the service builds its own index.
- `rootmind-backend.exe service install | uninstall | status` does the same from the command line. `rootmind service status` and `rootmind service uninstall` also work from a uv or pip install; `install` needs the release build.
- REST API authentication with a bearer token: `RLM_API_TOKEN`, or `rootmind api --require-token`, which creates `data/rest_token.txt`. While a token is required, every route except `GET`/`HEAD` on `/` and `/health` answers 401 without it, and `/docs`, `/redoc` and `/openapi.json` are turned off. `GET /` reports `"auth": "bearer"` or `"none"`. `RLM_API_TOKEN` is removed from the process environment after it has been read.
- `rootmind api` options `--port 0` (a free port, announced on stdout as `ROOTMIND_LISTENING {"port":N}`), `--exit-with-parent` and `--import-config FILE`.
- `rootmind mcp` and `rootmind mcp-http` subcommands, so the packaged executable also runs both MCP servers.
- MCP over HTTP re-reads the folder list when `config.yaml` changes. Its tools follow an added or removed folder without a restart (the in-process indexer of `--index` still needs one).
- `GET /connectors` lists folders that cannot be used with `"available": false` and the reason. When the background service may not read a new folder, `POST /config` refuses it with 400; a folder that is already configured stays and is listed as unavailable.
- Desktop app: Settings → Advanced for a backend at another address (with an optional token); hints in an empty chat; a second launch focuses the running window.
- Release workflow: a version tag builds the backend and the installer, tests both, and publishes a GitHub Release with the installer, the backend zip, `SHA256SUMS.txt` and build provenance attestations. winget manifests are prepared in `packaging/winget/`, not yet submitted.
- This changelog.

### Changed

- **`rootmind api` now uses `api.host` and `api.port` from `config.yaml`.** The bind address is taken from `--host`/`--port`, then `RLM_HOST`/`RLM_PORT`, then `config.yaml`, then `127.0.0.1:8000`. Before, the command-line defaults always won, so a non-default `api` section was ignored. If your `config.yaml` sets `api.host` or `api.port`, `rootmind api` now binds there. `RLM_HOST` and `RLM_PORT` now apply to `rootmind api` as well.
- `MCP_API_TOKEN` is removed from the process environment after it has been read.

### Fixed

- Settings, Folders and Status kept showing the previous backend's data after the app switched to another backend, and saving the settings could send that data to the new backend.

### Security

- The built-in backend and the background service require a bearer token on the REST API. The service confines its reads to the installing account's unelevated rights and keeps its program in a folder that only administrators can change. [SECURITY.md](SECURITY.md) describes the model.

## [1.1.0] - 2026-10-11

First public version of the source code. No release binaries were published.
