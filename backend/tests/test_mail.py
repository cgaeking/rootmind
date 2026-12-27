"""E-mail accounts: reading the mailbox, following changes, the REST routes and MCP."""

from __future__ import annotations

import logging
import ssl

import pytest
import yaml
from imap_server import PASSWORD, USER, ImapServer, mail
from sqlalchemy import text
from test_ocr import _drain, _scanned_pdf

from rootmind import ocr, tools
from rootmind.api.app import create_connectors
from rootmind.config import AppConfig, ConnectorConfig, MailAccountConfig, app_home
from rootmind.database.repository import DocumentRepository
from rootmind.indexer import Indexer, SyncManager
from rootmind.mail import MailError, MailLoginError, client, message, secret
from rootmind.mail.connector import content_hash
from scripts import corpus_writers as w

needs_tesseract = pytest.mark.skipif(ocr.tesseract() is None, reason="Tesseract is not installed")


@pytest.fixture
def server(tmp_path, monkeypatch):
    imap = ImapServer(tmp_path)
    monkeypatch.setattr(
        client, "_tls_context", lambda: ssl.create_default_context(cafile=str(imap.certificate))
    )
    yield imap
    imap.stop()


@pytest.fixture
def account(server, tmp_path):
    """Build a sync manager for the account; again after a change of its settings."""
    repos = []

    def build(with_ocr: bool = False) -> SyncManager:
        cfg = AppConfig(
            connectors=[
                ConnectorConfig(
                    name="mail",
                    type="imap",
                    ocr=with_ocr,
                    mail=MailAccountConfig(
                        host="127.0.0.1",
                        port=server.port,
                        username=USER,
                        password=secret.encrypt(app_home(), PASSWORD),
                    ),
                )
            ]
        )
        cfg.database.path = str(tmp_path / "db" / "index.db")
        repo = DocumentRepository(cfg.database.path)
        repos.append(repo)
        connectors = create_connectors(cfg)
        return SyncManager(repo, connectors, cfg, Indexer(repo, connectors, cfg))

    yield build
    for repo in repos:
        repo.engine.dispose()


def _find(manager: SyncManager, words: str) -> list[str]:
    return [r["file_name"] for r in manager.db.search_fulltext(words, limit=20)]


def _paths(manager: SyncManager) -> set[str]:
    return {d["file_path"] for d in manager.db.list_documents()}


# --- the mailbox -----------------------------------------------------------------------


def test_indexes_every_folder_with_attachments(server, account):
    server.add("INBOX", mail("Offer", "The brass lantern costs 20 euros."))
    server.add(
        "Entw&APw-rfe",
        mail(
            "Contract", "See below", attachments={"terms.pdf": w.pdf_bytes([["Notice: 60 days"]])}
        ),
    )
    manager = account()
    result = manager.incremental_sync()["results"]["mail"]

    assert result == {"total": 2, "indexed": 2, "skipped": 0, "errors": 0, "removed": 0}
    assert _find(manager, "lantern") == ["Offer"]
    assert _find(manager, "bernd@example.org") != []
    assert _find(manager, "notice days") == ["terms.pdf"]
    assert _paths(manager) == {
        "INBOX/Offer",
        "Entwürfe/Contract",
        "Entwürfe/Contract/terms.pdf",
    }


def test_only_new_messages_are_downloaded_and_nothing_is_changed(server, account):
    server.add("INBOX", mail("First", "one"))
    manager = account()
    manager.incremental_sync()
    server.downloads.clear()

    server.add("INBOX", mail("Second", "two"))
    result = manager.incremental_sync()["results"]["mail"]
    assert server.downloads == [("INBOX", 2)]
    assert (result["indexed"], result["skipped"]) == (1, 1)

    server.downloads.clear()
    manager.incremental_sync()
    assert server.downloads == []
    commands = {line.split(" ", 1)[0] for line in server.log}
    assert commands <= {"CAPABILITY", "AUTHENTICATE", "LIST", "EXAMINE", "UID", "LOGOUT"}
    assert all("BODY.PEEK[" in line for line in server.log if "FETCH" in line)


def test_a_moved_message_is_found_once_in_its_new_folder(server, account):
    uid = server.add(
        "INBOX", mail("Invoice", "April rent", attachments={"rent.txt": b"Rent for April"})
    )
    manager = account()
    manager.incremental_sync()
    before = {d["doc_id"] for d in manager.db.list_documents()}
    server.downloads.clear()

    server.move("INBOX", uid, "Archive")
    result = manager.incremental_sync()["results"]["mail"]
    assert server.downloads == []
    assert result["removed"] == 0
    assert _paths(manager) == {"Archive/Invoice", "Archive/Invoice/rent.txt"}
    assert {d["doc_id"] for d in manager.db.list_documents()} == before


def test_ignored_spam_and_trash_leave_the_index(server, account):
    copy = mail("Copy", "wool", number=9)
    server.add("INBOX", copy)
    server.add("Trash", copy)
    server.add("Junk", mail("Prize", "wool", attachments={"invoice.txt": b"Pay now"}))
    server.add("Trash/2025", mail("Old", "wool"))
    manager = account()
    manager.incremental_sync()
    assert _find(manager, "pay") == ["invoice.txt"]
    assert len(_paths(manager)) == 4

    settings = manager.config.connectors[0].mail
    settings.ignore_spam_trash = True
    assert manager.incremental_sync()["results"]["mail"]["removed"] == 3
    assert _paths(manager) == {"INBOX/Copy"}
    assert _find(manager, "pay") == []

    server.downloads.clear()
    server.add("Junk", mail("Another", "wool"))
    manager.incremental_sync()
    assert server.downloads == []

    settings.ignore_spam_trash = False
    manager.incremental_sync()
    assert len(_paths(manager)) == 5


def test_nothing_of_ignored_spam_stays_in_the_database(server, account):
    shared = b"The same scan"
    server.add("INBOX", mail("Stays", "wool", attachments={"shared.txt": shared}))
    server.add("Junk", mail("Prize", "zebra", attachments={"a.txt": b"zebra", "b.txt": shared}))
    manager = account()
    manager.incremental_sync()
    for data in (b"zebra", shared):  # as if OCR had read them
        manager.db.ocr_store(content_hash(data), 0, "recognized")

    manager.config.connectors[0].mail.ignore_spam_trash = True
    manager.incremental_sync()
    kept = {d["doc_id"] for d in manager.db.list_documents()}
    assert _paths(manager) == {"INBOX/Stays", "INBOX/Stays/shared.txt"}
    with manager.db.engine.connect() as conn:

        def column(query: str) -> set:
            return {row[0] for row in conn.execute(text(query))}

        for table in ("documents_fts", "document_trigrams", "mail_documents"):
            assert column(f"SELECT doc_id FROM {table}") == kept  # noqa: S608
        assert column("SELECT folder FROM mail_places") == {"INBOX"}
        assert column("SELECT content_hash FROM ocr_cache") == {content_hash(shared)}


@pytest.mark.parametrize("special_use", ["always", "request"])
def test_marked_spam_and_trash_are_found_in_any_language(server, account, special_use):
    server.special_use = special_use
    for name, flag in {"Skr&AOQ-p": "\\Junk", "Corbeille": "\\Trash", "Spam": ""}.items():
        server.add(name, b"")
        server.folders[name].flag = flag
    # "Spam" is the user's own folder here: the server marks another one.
    assert _unwanted(account()) == {"Skr&AOQ-p", "Corbeille"}


@pytest.mark.parametrize(
    "names",
    [
        {"Junk Email", "Deleted Items"},
        {"Junk-E-Mail", "Gel&APY-schte Elemente", "Gel&APY-schte Elemente/2025"},
        {"INBOX/spam", "INBOX/Papierkorb"},
        {"[Gmail]/Spam", "[Gmail]/Trash"},
    ],
)
def test_unmarked_spam_and_trash_are_found_by_name(server, account, names):
    server.special_use = "refused"
    for name in names | {"Work/Spam", "Spam filter project"}:
        server.add(name, b"")
    assert _unwanted(account()) == names


def _unwanted(manager: SyncManager) -> set[str]:
    with manager.connectors["mail"].mailbox() as box:
        return {f.name for f in box.folders() if f.unwanted}


def test_a_copy_is_indexed_once(server, account):
    raw = mail("Twice", "same text")
    server.add("INBOX", raw)
    uid = server.add("All", raw)
    manager = account()
    manager.incremental_sync()
    assert _find(manager, "same") == ["Twice"]
    # One of the two is deleted: the message stays.
    del server.folders["All"].messages[uid]
    manager.incremental_sync()
    assert _paths(manager) == {"INBOX/Twice"}


def test_deleted_messages_leave_the_index(server, account):
    uid = server.add("INBOX", mail("Gone", "secret plan", attachments={"plan.txt": b"plan B"}))
    server.add("INBOX", mail("Stays", "hello"))
    manager = account()
    manager.incremental_sync()
    del server.folders["INBOX"].messages[uid]
    assert manager.incremental_sync()["results"]["mail"]["removed"] == 2
    assert _paths(manager) == {"INBOX/Stays"}


def test_an_unreachable_server_removes_nothing(server, account):
    server.add("INBOX", mail("Kept", "hello"))
    manager = account()
    manager.incremental_sync()
    server.stop()
    result = manager.incremental_sync()["results"]["mail"]
    assert "No connection to the mail server" in result["error"]
    assert _paths(manager) == {"INBOX/Kept"}


def test_renumbered_folder_is_compared_without_downloads(server, account):
    server.add("INBOX", mail("Same", "hello"))
    manager = account()
    manager.incremental_sync()
    server.downloads.clear()
    box = server.folders["INBOX"]
    box.validity, box.messages = 2, {77: box.messages[1]}
    manager.incremental_sync()
    assert server.downloads == []
    assert _paths(manager) == {"INBOX/Same"}
    assert manager.db.mail_uids("mail") == {("INBOX", 2): {77}}


def test_a_dropped_connection_is_opened_again(server, account):
    for n in range(4):
        server.add("INBOX", mail(f"Mail {n}", "text", number=n))
    server.drop_at = 2
    manager = account()

    # The server hangs up once; after that it answers again.
    original = client.Mailbox._connect

    def connect(self):
        if self._folder is not None:
            server.drop_at = None
        original(self)

    client.Mailbox._connect = connect
    try:
        result = manager.incremental_sync()["results"]["mail"]
    finally:
        client.Mailbox._connect = original
    assert result["indexed"] == 4


def test_an_interrupted_first_run_continues(server, account):
    for n in range(4):
        server.add("INBOX", mail(f"Mail {n}", "text", number=n))
    server.drop_at = 2
    manager = account()
    assert "error" in manager.incremental_sync()["results"]["mail"]
    assert len(_paths(manager)) == 2
    server.drop_at = None
    server.downloads.clear()
    manager.incremental_sync()
    assert len(_paths(manager)) == 4
    assert len(server.downloads) == 2


def test_the_daily_limit_ends_the_run_and_the_next_one_continues(server, account):
    for n in range(4):
        server.add("INBOX", mail(f"Mail {n}", "text", number=n))
    server.limit_at = 2
    manager = account()
    for _ in range(2):  # refused while reading, then at the login
        result = manager.incremental_sync()["results"]["mail"]
        assert result["error"].startswith("The daily limit of Gmail is reached.")
        assert len(_paths(manager)) == 2
        assert len([c for c in server.log if "BODY.PEEK[]" in c]) == 3
    status = manager.get_status()["connectors"]["mail"]
    assert status["error_message"].startswith("The daily limit of Gmail is reached.")
    assert (status["documents_indexed"], status["documents_total"]) == (2, 4)

    server.limit_at = None
    manager.incremental_sync()
    assert len(_paths(manager)) == 4
    assert manager.get_status()["connectors"]["mail"]["error_message"] is None


def test_a_database_error_shows_its_cause_and_what_is_indexed(server, account, monkeypatch):
    from sqlalchemy import text

    for n in range(3):
        server.add("INBOX", mail(f"Mail {n}", f"text {n}"))
    manager = account()
    link, calls = manager.db.mail_set_document, []

    def fail_on_the_third(document):
        calls.append(document)
        if len(calls) == 3:
            with manager.db.engine.connect() as conn:
                conn.execute(text("INSERT INTO no_such_table VALUES ('secret')"))
        link(document)

    monkeypatch.setattr(manager.db, "mail_set_document", fail_on_the_third)
    manager.incremental_sync()
    [status] = manager.get_status()["connectors"].values()
    assert status["error_message"] == "no such table: no_such_table"
    assert (status["documents_indexed"], status["documents_total"]) == (3, 3)
    assert status["last_sync_at"] is None

    # The next run goes on where this one stopped.
    monkeypatch.setattr(manager.db, "mail_set_document", link)
    result = manager.incremental_sync()["results"]
    [status] = manager.get_status()["connectors"].values()
    assert (status["error_message"], status["documents_indexed"]) == (None, 3)
    assert [counts["indexed"] for counts in result.values()] == [1]


def test_full_sync_reads_everything_again(server, account):
    server.add("INBOX", mail("Again", "text"))
    manager = account()
    manager.incremental_sync()
    server.downloads.clear()
    manager.full_sync()
    assert server.downloads == [("INBOX", 1)]
    assert _paths(manager) == {"INBOX/Again"}


def test_too_large_messages_are_not_downloaded(server, account):
    server.add("INBOX", mail("Huge", "x" * 2_000_000))
    manager = account()
    manager.config.indexer.max_file_size_mb = 1
    manager.incremental_sync()
    assert server.downloads == []
    assert _paths(manager) == set()


@needs_tesseract
def test_scanned_attachment_is_found_after_ocr_is_turned_on(server, account):
    scan = _scanned_pdf("Kaufvertrag Musterhaus")
    server.add("INBOX", mail("Scan", "attached", attachments={"scan.pdf": scan}))
    server.add("INBOX", mail("Plain", "no attachment"))
    account().incremental_sync()
    server.downloads.clear()

    manager = account(with_ocr=True)
    manager.incremental_sync()
    assert server.downloads == [("INBOX", 1)]  # only the message with the scan
    assert _drain(manager) == 1
    assert _find(manager, "Musterhaus") == ["scan.pdf"]
    server.downloads.clear()
    manager.incremental_sync()
    assert server.downloads == []


@needs_tesseract
def test_ocr_waits_for_an_unreachable_server(server, account):
    scan = _scanned_pdf("Kaufvertrag Musterhaus")
    server.add("INBOX", mail("Scan", "attached", attachments={"scan.pdf": scan}))
    manager = account(with_ocr=True)
    manager.incremental_sync()
    server.stop()
    worker = manager.ocr_worker
    worker.process(manager.db.ocr_next(["mail"]), ocr.tesseract())
    assert manager.db.ocr_pending(["mail"])["documents"] == 1
    assert "mail" in worker._retry_at


# --- login -----------------------------------------------------------------------------


@pytest.mark.parametrize("password", ["wrong", "wröng", 'q"uo\\te'])
def test_refused_login_never_shows_the_password(server, caplog, password):
    with caplog.at_level(logging.DEBUG), pytest.raises(MailLoginError) as error:
        client.Mailbox("127.0.0.1", server.port, USER, password).__enter__()
    assert password not in str(error.value) + caplog.text


def test_ascii_password_with_special_characters(server):
    server.password = 'q"uo\\te'
    with client.Mailbox("127.0.0.1", server.port, USER, server.password) as box:
        assert [f.name for f in box.folders()] == ["INBOX"]


def test_an_untrusted_certificate_is_refused(server, monkeypatch):
    monkeypatch.setattr(client, "_tls_context", ssl.create_default_context)
    with pytest.raises(MailError, match="certificate"):
        client.Mailbox("127.0.0.1", server.port, USER, PASSWORD).__enter__()


# --- messages --------------------------------------------------------------------------


def test_html_only_message():
    raw = (
        b"Subject: =?utf-8?q?Gr=C3=BC=C3=9Fe?=\r\nContent-Type: text/html; charset=utf-8\r\n\r\n"
        b"<html><head><style>p{color:red}</style></head><body><p>Hello&nbsp;<b>Anna</b></p>"
        b"<script>alert(1)</script><p>Bye</p></body></html>"
    )
    parsed = message.parse(raw)
    assert parsed.subject == "Grüße"
    assert parsed.text == "Hello Anna\n\nBye"


def test_plain_text_wins_over_html():
    parsed = message.parse(mail("Both", "plain words", html="<p>html words</p>"))
    assert parsed.text == "plain words"


def test_attachment_names_have_no_folders_or_control_characters():
    parsed = message.parse(mail("x", attachments={"../../a\\b\u202efdp.exe": b"1"}))
    assert [a.name for a in parsed.attachments] == ["b fdp.exe"]


def test_forwarded_message_belongs_to_the_text():
    from email import message_from_bytes, policy
    from email.message import EmailMessage

    outer = EmailMessage()
    outer["Subject"] = "Fwd"
    outer.set_content("see below")
    outer.add_attachment(
        message_from_bytes(
            mail("Inner", "inner text", attachments={"a.txt": b"A"}), policy=policy.default
        )
    )
    parsed = message.parse(outer.as_bytes())
    assert "Subject: Inner" in parsed.text and "inner text" in parsed.text
    assert [a.name for a in parsed.attachments] == ["a.txt"]


@pytest.mark.parametrize(
    "raw",
    [
        b"",
        b"\xff\xfe\x00garbage",
        b"Content-Type: multipart/mixed\r\n\r\nno boundary",
        b"Content-Type: text/plain; charset=nonsense\r\n\r\nstill readable",
        b"Date: yesterday\r\nFrom: <<>>\r\nSubject: =?x?q?broken\r\n\r\ntext",
        b"Content-Transfer-Encoding: base64\r\n\r\n%%%",
    ],
)
def test_damaged_messages_do_not_fail(raw):
    message.parse(raw)


def test_zip_bomb_is_recognized(monkeypatch):
    import io
    import zipfile

    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("a", b"0" * 100_000)
    assert not message.unpacks_too_large(out.getvalue())
    monkeypatch.setattr(message, "MAX_UNPACKED_BYTES", 50_000)
    assert message.unpacks_too_large(out.getvalue())


# --- the REST API and MCP --------------------------------------------------------------


def _account_body(server, **changes):
    return {
        "host": "127.0.0.1",
        "port": server.port,
        "username": USER,
        "password": PASSWORD,
        **changes,
    }


def _sync():
    from helpers import sync_app_state

    return sync_app_state()


def test_account_lifecycle(server, api, rlm_home, caplog):
    server.add("INBOX", mail("Offer", "The copper kettle"))
    file = rlm_home / "config.yaml"
    with caplog.at_level(logging.DEBUG):
        answers = [api.post("/mail/accounts", json=_account_body(server, ocr=False))]
        name = answers[0].json()["name"]
        _sync()
        hits = api.get("/search", params={"q": "kettle"}).json()["results"]
        assert [h["file_name"] for h in hits] == ["Offer"]
        for path in ("/mail/accounts", "/config", "/connectors", "/connectors/" + name):
            answers.append(api.get(path))
        # Saving the folders leaves the account alone; the folder list does not show it.
        config = api.get("/config").json()
        assert [c["name"] for c in config["connectors"]] == ["docs"]
        answers.append(api.post("/config", json=config))
        answers.append(api.patch(f"/mail/accounts/{name}", json={"ocr": True}))
    assert all(a.status_code == 200 for a in answers)
    assert api.get("/mail/accounts").json()["accounts"] == [
        {
            "name": name,
            "username": USER,
            "host": "127.0.0.1",
            "port": server.port,
            "ocr": True,
            "ignore_spam_trash": True,
        }
    ]

    stored = yaml.safe_load(file.read_text(encoding="utf-8"))["connectors"][1]["mail"]["password"]
    everything = "".join(a.text for a in answers) + caplog.text
    assert PASSWORD not in everything + file.read_text(encoding="utf-8")
    assert stored not in everything
    assert secret.decrypt(rlm_home, stored) == PASSWORD

    assert api.delete(f"/mail/accounts/{name}").status_code == 200
    assert api.get("/search", params={"q": "kettle"}).json()["results"] == []
    for saved in rlm_home.glob("config.yaml*"):
        assert stored not in saved.read_text(encoding="utf-8")
    assert api.delete(f"/mail/accounts/{name}").status_code == 404


def test_ignoring_spam_and_trash_is_on_for_new_accounts_only(server, api, rlm_home):
    def ignored() -> bool:
        return api.get("/mail/accounts").json()["accounts"][0]["ignore_spam_trash"]

    name = api.post("/mail/accounts", json=_account_body(server)).json()["name"]
    assert ignored()
    api.patch(f"/mail/accounts/{name}", json={"ocr": True})
    assert ignored()
    api.patch(f"/mail/accounts/{name}", json={"ignore_spam_trash": False})
    api.post("/mail/accounts", json=_account_body(server))  # a new password changes nothing else
    account = api.get("/mail/accounts").json()["accounts"][0]
    assert (account["ocr"], account["ignore_spam_trash"]) == (True, False)

    # Saved like an account from before the setting existed: without it.
    saved = yaml.safe_load((rlm_home / "config.yaml").read_text(encoding="utf-8"))
    assert "ignore_spam_trash" not in saved["connectors"][-1]["mail"]


def test_several_accounts_and_a_new_password(server, api):
    first = api.post("/mail/accounts", json=_account_body(server)).json()["name"]
    again = api.post("/mail/accounts", json=_account_body(server)).json()["name"]
    other = api.post("/mail/accounts", json=_account_body(server, host="localhost"))
    assert first == again
    # "localhost" is not in the test certificate.
    assert other.status_code == 502 and "certificate" in other.json()["detail"]
    assert len(api.get("/mail/accounts").json()["accounts"]) == 1


@pytest.mark.parametrize(
    ("changes", "status"),
    [
        ({"password": "wrong-secret"}, 400),  # pragma: allowlist secret
        ({"host": "bad host"}, 400),
        ({"host": "http://x"}, 400),
        ({"password": "a\r\nb"}, 400),  # pragma: allowlist secret
        ({"port": 1}, 502),
    ],
)
def test_an_account_that_does_not_work_is_not_saved(server, api, changes, status):
    body = _account_body(server, **changes)
    answer = api.post("/mail/accounts", json=body)
    assert answer.status_code == status
    assert body["password"] not in answer.text
    assert api.get("/mail/accounts").json()["accounts"] == []


def test_a_missing_value_does_not_repeat_the_password(server, api):
    body = _account_body(server)
    del body["username"]
    answer = api.post("/mail/accounts", json=body)
    assert answer.status_code == 400
    assert "wörd" not in answer.text


def test_open_a_hit(server, api):
    uid = server.add(
        "INBOX",
        mail(
            "Lease",
            "See the file",
            attachments={"löse.txt": b"The lease ends in May", "x.zip": b"PK"},
        ),
    )
    api.post("/mail/accounts", json=_account_body(server))
    _sync()
    hit = api.get("/search", params={"q": "lease ends"}).json()["results"][0]
    doc_id = hit["doc_id"]
    assert (hit["file_name"], hit["mail"]) == ("löse.txt", "attachment")
    assert api.get("/search", params={"q": "file Lease"}).json()["results"][0]["mail"] == "message"
    assert "mail" not in api.get("/search", params={"q": "lantern"}).json()["results"][0]

    opened = api.get(f"/documents/{doc_id}/mail").json()
    assert (opened["subject"], opened["folder"], opened["text"]) == (
        "Lease",
        "INBOX",
        "See the file",
    )
    assert opened["from"] == "Bernd Beispiel <bernd@example.org>"
    assert opened["attachment"] == 0
    assert [a["name"] for a in opened["attachments"]] == ["löse.txt", "x.zip"]
    file = api.get(f"/documents/{doc_id}/mail/attachments/0")
    assert file.content == b"The lease ends in May"
    assert api.get(f"/documents/{doc_id}/mail/attachment").content == file.content
    assert file.headers["content-type"] == "application/octet-stream"
    assert api.get(f"/documents/{doc_id}/mail/attachments/2").status_code == 404
    # The whole e-mail, for the user's own mail program (#149).
    whole = api.get(f"/documents/{doc_id}/mail/message")
    assert whole.headers["content-type"] == "application/octet-stream"
    received = message.parse(whole.content)
    assert (received.subject, received.text) == ("Lease", "See the file")
    assert [a.name for a in received.attachments] == ["löse.txt", "x.zip"]

    del server.folders["INBOX"].messages[uid]
    assert api.get(f"/documents/{doc_id}/mail").status_code == 404
    server.stop()
    assert api.get(f"/documents/{doc_id}/mail").status_code == 502
    # A file is not an e-mail.
    file_id = api.get("/search", params={"q": "lantern"}).json()["results"][0]["doc_id"]
    assert api.get(f"/documents/{file_id}/mail").status_code == 404


def test_an_email_never_opens_as_a_draft_to_send():
    raw = (
        b"X-Unsent: 1\r\nSubject: Hi\r\nx-unsent:\r\n 1\r\nTo: a@example.org\r\n\r\nX-Unsent: 1\r\n"
    )
    assert message.as_received(raw) == (b"Subject: Hi\r\nTo: a@example.org\r\n\r\nX-Unsent: 1\r\n")


def test_mcp_tools_find_and_read_mail(server, account):
    long = "\n".join(f"line {n}" for n in range(2000)) + "\nthe final clause"
    server.add("INBOX", mail("Agreement", long, attachments={"annex.txt": b"Annex: 30 days"}))
    manager = account()
    manager.incremental_sync()
    server.stop()  # the MCP server reads the index and needs no password
    connectors = manager.config.connectors
    ctx = tools.ToolContext(
        allowed_connectors=frozenset({"mail"}), folders=tools.folder_names(connectors)
    )

    def call(name, **args):
        result = tools.execute(name, args, manager.db, ctx)
        assert not result.is_error, result.text
        return result.text

    found = call("search_documents", query="final clause", folder=USER, file_type="eml")
    assert "Agreement" in found and f"Folder: {USER}" in found
    doc_id = next(d["doc_id"] for d in manager.db.list_documents(file_type="eml"))
    text = call("read_document", doc_id=doc_id)
    assert "From: Bernd Beispiel" in text and "the final clause" in text
    annex = next(d["doc_id"] for d in manager.db.list_documents(file_type="txt"))
    assert "Annex: 30 days" in call("read_document", doc_id=annex)
    assert "INBOX/Agreement/annex.txt" in call("get_document_info", doc_id=annex)
    assert USER in tools.server_instructions(tools.folder_labels(connectors))
    # A token without the account sees nothing of it.
    other = tools.ToolContext(allowed_connectors=frozenset({"docs"}))
    assert tools.execute("read_document", {"doc_id": doc_id}, manager.db, other).is_error


def test_sources_of_an_answer_name_the_kind_of_mail(server, account):
    from rootmind.rlm_engine.engine import KnowledgeBaseEngine

    server.add("INBOX", mail("Agreement", "text", attachments={"annex.txt": b"Annex"}))
    manager = account()
    manager.incremental_sync()
    engine = KnowledgeBaseEngine(manager.db, manager.config, client=object())
    ctx = tools.ToolContext()
    ctx.referenced = [{"doc_id": d["doc_id"]} for d in manager.db.list_documents()]
    sources = {s["file_name"]: s["mail"] for s in engine._extract_sources(ctx)}
    assert sources == {"Agreement": "message", "annex.txt": "attachment"}
    # An id in the answer becomes the subject with the date (#148).
    message = next(d for d in manager.db.list_documents(file_type="eml"))
    answer = engine._name_ids(ctx, f"Datei: {message['doc_id'][:8]}…")
    assert answer == f"Datei: Agreement, {message['modified_at'][:10]}"


def test_password_of_another_key_must_be_entered_again(server, account):
    manager = account()
    secret.key_path(app_home()).unlink()
    result = manager.incremental_sync()["results"]["mail"]
    assert "Enter it again" in result["error"]


def _mail_tools(manager: SyncManager):
    ctx = tools.ToolContext(allowed_connectors=frozenset({"mail"}))

    def call(name, **args):
        result = tools.execute(name, args, manager.db, ctx)
        assert not result.is_error, result.text
        return result.text

    return call


def test_mcp_tools_link_an_email_and_its_attachments(server, account):
    # Two e-mails with an attachment of the same name.
    server.add("INBOX", mail("May", attachments={"bill.txt": b"May: 10", "photo.xyz": b"?"}))
    server.add("INBOX", mail("June", attachments={"bill.txt": b"June: 20"}))
    server.add("INBOX", mail("Plain"))
    manager = account()
    manager.incremental_sync()
    call = _mail_tools(manager)
    mails = {d["file_name"]: d["doc_id"] for d in manager.db.list_documents(file_type="eml")}

    for subject, content in (("May", "May: 10"), ("June", "June: 20")):
        for tool in ("read_document", "get_document_info"):
            lines = call(tool, doc_id=mails[subject]).splitlines()
            linked = [line for line in lines if line.startswith("Attachment: ")]
            assert len(linked) == 1  # only what can be read
            bill = linked[0].split("[ID: ")[1].rstrip("]")
            assert content in call("read_document", doc_id=bill)
            back = f"Attached to e-mail: {subject} (eml) [ID: {mails[subject]}]"
            assert back in call(tool, doc_id=bill)
    assert "Attachment" not in call("read_document", doc_id=mails["Plain"])


def test_many_attachments_are_not_all_named(server, account, monkeypatch):
    monkeypatch.setattr(tools, "MAX_ATTACHMENTS_SHOWN", 2)
    server.add("INBOX", mail("Many", attachments={f"{n}.txt": b"text" for n in range(5)}))
    manager = account()
    manager.incremental_sync()
    doc_id = manager.db.list_documents(file_type="eml")[0]["doc_id"]
    text = _mail_tools(manager)("read_document", doc_id=doc_id)
    assert text.count("\nAttachment: ") == 2 and "More attachments: 3" in text


@pytest.fixture
def three_senders(server, account):
    """E-mails of three people; two only mention Jane in their text."""
    jane = mail("Offer", "bill for the lantern", attachments={"offer.txt": b"lantern bill"})
    server.add("INBOX", jane.replace(b"Bernd Beispiel <bernd@", b'"D\xc3\xb6e, Jane" <jane@'))
    to_jane = mail("Reply", "the lantern bill, From: jane@example.org")
    server.add("INBOX", to_jane.replace(b"\r\nTo: ", b"\r\nCc: Jane <jane@example.org>\r\nTo: "))
    server.add("INBOX", mail("From: jane@example.org", "To: jane@example.org\n\nlantern bill"))
    manager = account()
    manager.incremental_sync()
    return manager


@pytest.mark.parametrize("tool", ["search_documents", "search_fuzzy", "list_documents"])
@pytest.mark.parametrize(
    ("filters", "expected"),
    [
        ({"sender": "jane@example.org"}, {"Offer", "offer.txt"}),
        ({"sender": "Jane DÖE"}, {"Offer", "offer.txt"}),
        ({"sender": "jane", "file_type": "txt"}, {"offer.txt"}),
        ({"recipient": "jane"}, {"Reply"}),
        ({"sender": "bernd", "recipient": "jane"}, {"Reply"}),
        ({"sender": "@example.org"}, {"Offer", "offer.txt", "Reply", "From: jane@example.org"}),
        ({"sender": "nobody"}, set()),
    ],
)
def test_filters_by_sender_and_recipient(three_senders, tool, filters, expected):
    args = filters if tool == "list_documents" else {"query": "lantern", **filters}
    text = _mail_tools(three_senders)(tool, **args)
    names = {d["file_name"]: d["doc_id"] for d in three_senders.db.list_documents()}
    assert {name for name, doc_id in names.items() if doc_id in text} == expected
    if not expected:
        assert "sender=nobody" in text


def test_a_rare_sender_is_found_below_many_better_hits(three_senders, monkeypatch):
    monkeypatch.setattr("rootmind.database.repository._RANK_CANDIDATES", 1)
    text = _mail_tools(three_senders)(
        "search_documents", query="lantern", recipient="jane", limit=1
    )
    assert "Document: Reply" in text


def test_the_mail_filter_stays_within_the_allowed_folders(three_senders):
    assert three_senders.db.mail_matches("jane", connector_names={"mail"})
    assert three_senders.db.mail_matches("jane", connector_names={"docs"}) == set()
