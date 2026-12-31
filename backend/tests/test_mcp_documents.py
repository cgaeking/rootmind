"""Opening original documents over MCP: the switch, the signed hand-over, pages and parts."""

from __future__ import annotations

import base64
import io
import ssl
import time

import pytest
from fastapi.testclient import TestClient
from helpers import TEST_TOKEN, rest_client, sync_app_state
from imap_server import PASSWORD, USER, ImapServer, mail
from PIL import Image

from rootmind import config as config_module
from rootmind import document_files, document_viewer, mcp_http
from rootmind.api.app import create_app as create_rest_app
from rootmind.config import ConnectorConfig, McpTokenConfig, load_config, save_mcp_tokens
from rootmind.mail import client

REST_TOKEN = "rest-token-for-tests"  # pragma: allowlist secret
ALICE = "alice-token-for-tests-0001"  # pragma: allowlist secret


@pytest.fixture
def servers(tmp_path, app_config, monkeypatch):
    """The backend and the MCP server on one ``config.yaml``; fetches go to the backend's client."""
    home = tmp_path / "home"
    (home / "data").mkdir(parents=True)
    (home / "data" / mcp_http.TOKEN_FILE_NAME).write_text(TEST_TOKEN, encoding="utf-8")
    monkeypatch.setenv("RLM_HOME", str(home))
    other = tmp_path / "other"
    other.mkdir()
    (other / "secret.txt").write_text("The silver lantern is in the attic.", encoding="utf-8")
    app_config.connectors.append(ConnectorConfig(name="other", type="local", path=str(other)))
    import yaml

    path = home / "config.yaml"
    path.write_text(yaml.safe_dump(app_config.model_dump(mode="json")), encoding="utf-8")
    config_module.reset_config()
    with rest_client(create_rest_app(api_token=REST_TOKEN), REST_TOKEN) as rest:
        sync_app_state()
        calls: list[str] = []

        class Connection:
            def __init__(self, host, port, timeout):
                assert (host, port) == ("127.0.0.1", 8000)

            def request(self, method, url, headers):
                calls.append(url)
                assert "Authorization" not in headers
                del rest.headers["Authorization"]
                self.answer = rest.request(method, url, headers=headers)
                rest.headers["Authorization"] = f"Bearer {REST_TOKEN}"

            def getresponse(self):
                answer = self.answer

                class Response:
                    status = answer.status_code

                    def read(self, limit):
                        return answer.content[:limit]

                return Response()

            def close(self):
                pass

        monkeypatch.setattr(document_files.http.client, "HTTPConnection", Connection)
        app = mcp_http.create_app(TEST_TOKEN, load_config(path))
        with TestClient(app, base_url="http://127.0.0.1:3000") as mcp:
            yield rest, mcp, calls


def rpc(mcp, method, params=None, token=TEST_TOKEN):
    answer = mcp.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert answer.status_code == 200, answer.text
    return answer.json()


def call(mcp, name, token=TEST_TOKEN, **arguments):
    return rpc(mcp, "tools/call", {"name": name, "arguments": arguments}, token)["result"]


def find(rest, name):
    documents = rest.get("/documents", params={"search_filename": name}).json()["documents"]
    return documents[0]["doc_id"]


def turn_on(rest):
    assert rest.post("/mcp/documents", json={"enabled": True}).json() == {"enabled": True}


def test_off_by_default_and_switched_without_a_restart(servers):
    rest, mcp, calls = servers
    doc_id = find(rest, "invoice.pdf")

    def tool_names():
        return {t["name"] for t in rpc(mcp, "tools/list")["result"]["tools"]}

    def refused():
        assert not tool_names() & document_viewer.NAMES
        assert "error" in rpc(mcp, "resources/read", {"uri": document_viewer.VIEWER_URI})
        assert "unknown tool" in call(mcp, "show_document", doc_id=doc_id)["content"][0]["text"]
        now = str(int(time.time()))
        signed = {
            document_files.TIME_HEADER: now,
            document_files.SIGNATURE_HEADER: document_files.sign(TEST_TOKEN, doc_id, now),
        }
        assert rest.get(f"/mcp/files/{doc_id}", headers=signed).status_code == 403

    assert rest.get("/mcp/documents").json() == {"enabled": False}
    refused()
    turn_on(rest)
    assert tool_names() >= document_viewer.NAMES
    start = rpc(mcp, "initialize")["result"]
    assert "resources" in start["capabilities"] and "show_document" in start["instructions"]
    assert call(mcp, "show_document", doc_id=doc_id)["isError"] is False
    # Files still in memory are not served either once it is off.
    rest.post("/mcp/documents", json={"enabled": False})
    refused()
    assert len(calls) == 1


def test_a_pdf_is_shown_by_page_and_saved_whole(servers, tiny_corpus):
    rest, mcp, calls = servers
    turn_on(rest)
    tool = next(
        t for t in rpc(mcp, "tools/list")["result"]["tools"] if t["name"] == "show_document"
    )
    view = rpc(mcp, "resources/read", {"uri": tool["_meta"]["ui"]["resourceUri"]})["result"]
    assert view["contents"][0]["mimeType"] == "text/html;profile=mcp-app"

    doc_id = find(rest, "invoice.pdf")
    original = (tiny_corpus / "invoice.pdf").read_bytes()
    shown = call(mcp, "show_document", doc_id=doc_id)["structuredContent"]
    assert shown == {"doc_id": doc_id, "name": "invoice.pdf", "pages": 2, "size": len(original)}
    page = call(mcp, "document_page", doc_id=doc_id, page=2)["structuredContent"]
    assert Image.open(io.BytesIO(base64.b64decode(page["data"]))).format == "JPEG"
    for number in (0, 3, "2", None):
        assert call(mcp, "document_page", doc_id=doc_id, page=number)["isError"]
    assert call(mcp, "document_part", doc_id=doc_id, offset=len(original))["isError"]
    saved = call(mcp, "document_part", doc_id=doc_id, offset=0)["structuredContent"]
    assert (base64.b64decode(saved["data"]), saved["next"]) == (original, None)
    assert len(calls) == 1  # fetched once

    # Other types have no preview but can be saved.
    assert (
        call(mcp, "show_document", doc_id=find(rest, "prices.xlsx"))["structuredContent"]["pages"]
        == 0
    )
    (tiny_corpus / "handbook.txt").unlink()
    gone = call(mcp, "show_document", doc_id=find(rest, "handbook.txt"))
    assert "no longer exists" in gone["content"][0]["text"]


def test_a_token_opens_only_documents_of_its_folders(servers):
    rest, mcp, calls = servers
    save_mcp_tokens(
        [
            McpTokenConfig(
                name="alice", sha256=mcp_http.token_sha256(ALICE), folders=["other"]
            ).model_dump()
        ]
    )
    turn_on(rest)
    pdf = find(rest, "invoice.pdf")
    assert not call(mcp, "show_document", doc_id=find(rest, "secret.txt"), token=ALICE)["isError"]
    call(mcp, "show_document", doc_id=pdf)  # now in memory
    for name, extra in (
        ("show_document", {}),
        ("document_page", {"page": 1}),
        ("document_part", {"offset": 0}),
    ):
        answer = call(mcp, name, token=ALICE, doc_id=pdf, **extra)
        assert answer["isError"] and "not found" in answer["content"][0]["text"]
        assert "structuredContent" not in answer


def test_the_backend_gives_files_only_to_a_fresh_signature_for_that_file(servers):
    rest, _mcp, _calls = servers
    turn_on(rest)
    doc_id, another = find(rest, "invoice.pdf"), find(rest, "handbook.txt")
    now = int(time.time())

    def status(signed_id=doc_id, key=TEST_TOKEN, at=now, path=f"/mcp/files/{doc_id}"):
        headers = {
            "Authorization": "",
            document_files.TIME_HEADER: str(at),
            document_files.SIGNATURE_HEADER: document_files.sign(key, signed_id, str(at)),
        }
        return rest.get(path, headers=headers).status_code

    assert status() == 200
    assert status(signed_id=another) == 401
    assert status(key="other") == 401
    assert status(at=now - 120) == 401
    assert status(at=now + 120) == 401
    # The signature opens nothing else, and neither does the REST token open this route.
    assert status(path="/mcp/documents") == 401
    assert status(path=f"/documents/{doc_id}/content") == 401
    assert status(path="/mcp/files/../../documents") in (401, 404)
    assert rest.get(f"/mcp/files/{doc_id}").status_code == 401


def test_too_large_files_are_refused(servers, monkeypatch):
    rest, mcp, _calls = servers
    turn_on(rest)
    from rootmind.api import mcp_files

    monkeypatch.setattr(mcp_files, "MAX_FILE_BYTES", 10)
    answer = call(mcp, "show_document", doc_id=find(rest, "invoice.pdf"))
    assert "larger than" in answer["content"][0]["text"]


def test_an_attachment_and_its_email_come_from_the_mail_server(
    servers, tiny_corpus, tmp_path, monkeypatch
):
    rest, mcp, _calls = servers
    turn_on(rest)
    pdf = (tiny_corpus / "invoice.pdf").read_bytes()
    server = ImapServer(tmp_path)
    monkeypatch.setattr(
        client, "_tls_context", lambda: ssl.create_default_context(cafile=str(server.certificate))
    )
    try:
        uid = server.add("INBOX", mail("Lease", "See the file", attachments={"signed.pdf": pdf}))
        body = {"host": "127.0.0.1", "port": server.port, "username": USER, "password": PASSWORD}
        assert rest.post("/mail/accounts", json=body).status_code == 200
        sync_app_state()
        doc_id = find(rest, "signed.pdf")
        shown = call(mcp, "show_document", doc_id=doc_id)["structuredContent"]
        assert (shown["name"], shown["pages"], shown["size"]) == ("signed.pdf", 2, len(pdf))
        message_id = find(rest, "Lease")
        assert call(mcp, "show_document", doc_id=message_id)["structuredContent"]["name"] == (
            "Lease.eml"
        )
        del server.folders["INBOX"].messages[uid]
        mcp.app.state.mcp.files.clear()
        gone = call(mcp, "show_document", doc_id=doc_id)
        assert "no longer exists" in gone["content"][0]["text"]
    finally:
        server.stop()


def test_pages_and_parts_stay_below_the_limit_of_a_tool_result():
    noise = Image.effect_noise((2400, 3300), 120).convert("RGB")
    out = io.BytesIO()
    noise.save(out, format="PDF")
    assert document_files.page_count(out.getvalue(), "pdf") == 1
    jpeg = document_files.render(out.getvalue(), "pdf", 1)
    assert len(jpeg) <= document_files.MAX_PART_BYTES
    data = bytes(range(256)) * 1000
    joined, offset = "", 0
    while offset is not None:
        piece = document_files.part(data, offset)
        assert len(piece["data"]) < 140_000
        joined, offset = joined + piece["data"], piece["next"]
    assert base64.b64decode(joined, validate=True) == data
    assert document_files.page_count(b"%PDF-broken", "pdf") == 0


def test_the_cache_forgets(monkeypatch):
    fetched: list[str] = []
    monkeypatch.setattr(
        document_files, "fetch", lambda port, token, doc_id: fetched.append(doc_id) or b"x" * 40
    )
    monkeypatch.setattr(document_files, "CACHE_BYTES", 100)
    cache = document_files.FileCache()
    for doc_id in ("a", "a", "b", "c", "a"):  # c pushes a out
        cache.get(doc_id, "txt", 1, "t")
    assert fetched == ["a", "b", "c", "a"]
    monkeypatch.setattr(document_files, "CACHE_SECONDS", -1)
    cache.clear()
    cache.get("a", "txt", 1, "t")
    cache.get("a", "txt", 1, "t")
    assert fetched[4:] == ["a", "a"]
