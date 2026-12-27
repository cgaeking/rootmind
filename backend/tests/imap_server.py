"""A small IMAP server for tests: TLS on 127.0.0.1, mailbox in memory, read-only.

It knows just what :mod:`rootmind.mail.client` uses and answers BAD to
anything else, so a command that would change a mailbox fails the test. It
records every command (``log``) and the UIDs of the messages downloaded
whole (``downloads``).
"""

from __future__ import annotations

import base64
import re
import socketserver
import ssl
import threading
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from pathlib import Path

USER, PASSWORD = "anna@example.org", 'p"ass\\wörd'  # pragma: allowlist secret

LIMIT = "NO [ALERT] Account exceeded command or bandwidth limits. (Failure)"


@dataclass
class Folder:
    validity: int = 1
    next_uid: int = 1
    messages: dict[int, bytes] = field(default_factory=dict)
    #: What the server marks it as, e.g. "\\Junk".
    flag: str = ""


class ImapServer:
    def __init__(self, folder: Path) -> None:
        self.folders: dict[str, Folder] = {"INBOX": Folder()}
        self.password = PASSWORD
        #: Marks folders: "always", on "request", "refused" (offers it, but answers BAD).
        self.special_use = "request"
        self.log: list[str] = []
        self.downloads: list[tuple[str, int]] = []
        #: Close the connection instead of answering the n-th download from now.
        self.drop_at: int | None = None
        #: Refuse everything from the n-th download from now, as Gmail does at its daily limit.
        self.limit_at: int | None = None
        self.certificate = _certificate(folder)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(self.certificate)

        outer = self

        class Handler(socketserver.StreamRequestHandler):
            def setup(self) -> None:
                self.request = context.wrap_socket(self.request, server_side=True)
                super().setup()

            def handle(self) -> None:
                _Session(outer, self).run()

        class Server(socketserver.ThreadingTCPServer):
            daemon_threads = True

            def handle_error(self, request, client_address) -> None:
                pass  # clients that refuse the certificate or hang up

        self._server = Server(("127.0.0.1", 0), Handler)
        self.port = self._server.server_address[1]
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()

    def add(self, folder: str, raw: bytes) -> int:
        box = self.folders.setdefault(folder, Folder())
        uid = box.next_uid
        box.next_uid += 1
        box.messages[uid] = raw
        return uid

    def move(self, source: str, uid: int, target: str) -> int:
        return self.add(target, self.folders[source].messages.pop(uid))


class _Session:
    def __init__(self, server: ImapServer, handler: socketserver.StreamRequestHandler) -> None:
        self.server, self.rfile, self.wfile = server, handler.rfile, handler.wfile
        self.folder: Folder | None = None
        self.name = ""

    def send(self, data: str | bytes) -> None:
        self.wfile.write((data if isinstance(data, bytes) else data.encode()) + b"\r\n")

    def run(self) -> None:
        self.send("* OK ready")
        while line := self.rfile.readline():
            tag, _, rest = line.decode().strip().partition(" ")
            command, _, args = rest.partition(" ")
            command = command.upper()
            self.server.log.append(command if command in ("LOGIN", "AUTHENTICATE") else rest)
            if command == "LOGOUT":
                self.send("* BYE now")
                self.send(f"{tag} OK bye")
                return
            if (answer := self.answer(command, args)) is None:
                return
            self.send(f"{tag} {answer} done")

    def answer(self, command: str, args: str) -> str | None:
        limit = self.server.limit_at
        if command != "CAPABILITY" and limit is not None and limit < 0:
            return LIMIT
        if command == "CAPABILITY":
            offered = "" if self.server.special_use == "always" else " SPECIAL-USE"
            self.send("* CAPABILITY IMAP4REV1 AUTH=PLAIN" + offered)
            return "OK"
        if command == "AUTHENTICATE":
            self.send("+ ")
            _, user, password = base64.b64decode(self.rfile.readline()).decode().split("\0")
            return "OK" if (user, password) == (USER, self.server.password) else "NO wrong"
        if command == "LOGIN":
            user, password = re.findall(r'"((?:[^"\\]|\\.)*)"', args.replace(USER, f'"{USER}"'))[
                -2:
            ]
            password = re.sub(r"\\(.)", r"\1", password)
            return (
                "OK" if (user, password) == (USER, self.server.password) else f"NO bad {password}"
            )
        if command == "LIST":
            self.send('* LIST (\\Noselect \\HasChildren) "/" "[Provider]"')
            asked = "RETURN" in args
            if asked and self.server.special_use != "request":
                return "BAD unknown option"
            for name, folder in self.server.folders.items():
                marked = folder.flag and (asked or self.server.special_use == "always")
                flag = f" {folder.flag}" if marked else ""
                self.send(f'* LIST (\\HasNoChildren{flag}) "/" "{name}"')
            return "OK"
        if command == "EXAMINE":
            self.name = re.sub(r"\\(.)", r"\1", args.strip('"'))
            self.folder = self.server.folders.get(self.name)
            if self.folder is None:
                return "NO no such folder"
            self.send(f"* {len(self.folder.messages)} EXISTS")
            self.send(f"* OK [UIDVALIDITY {self.folder.validity}] ok")
            return "OK [READ-ONLY]"
        if command == "UID" and self.folder is not None:
            what, _, rest = args.partition(" ")
            if (what, rest) == ("SEARCH", "ALL"):
                self.send("* SEARCH " + " ".join(map(str, self.folder.messages)))
                return "OK"
            if what == "FETCH" and "BODY.PEEK[" in rest:
                return self.fetch(rest)
        return "BAD unknown"

    def fetch(self, rest: str) -> str | None:
        uids, _, items = rest.partition(" ")
        for number, uid in enumerate(map(int, uids.split(",")), 1):
            raw = self.folder.messages.get(uid)
            if raw is None:
                continue
            if "HEADER.FIELDS" in items:
                head = raw.split(b"\r\n\r\n", 1)[0]
                fields = re.findall(
                    rb"(?im)^(?:message-id|date|from|subject):.*(?:\r\n[ \t].*)*", head
                )
                data = b"\r\n".join(f.strip() for f in fields) + b"\r\n\r\n"
                name = "BODY[HEADER.FIELDS (MESSAGE-ID DATE FROM SUBJECT)]"
            else:
                if self.server.drop_at is not None:
                    self.server.drop_at -= 1
                    if self.server.drop_at < 0:
                        return None
                if self.server.limit_at is not None:
                    self.server.limit_at -= 1
                    if self.server.limit_at < 0:
                        return LIMIT
                self.server.downloads.append((self.name, uid))
                data, name = raw, "BODY[]"
            # Attributes after the literal, as some servers send them.
            self.send(f"* {number} FETCH ({name} {{{len(data)}}}".encode())
            self.wfile.write(data)
            self.send(f" UID {uid} RFC822.SIZE {len(raw)})")
        return "OK"


def _certificate(folder: Path) -> Path:
    import ipaddress

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "127.0.0.1")])
    now = datetime.now(UTC)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(1)
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=1))
        .add_extension(
            x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), False
        )
        .sign(key, hashes.SHA256())
    )
    path = folder / "imap.pem"
    path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
        + certificate.public_bytes(serialization.Encoding.PEM)
    )
    return path


def mail(
    subject: str,
    text: str = "",
    *,
    html: str | None = None,
    attachments: dict[str, bytes] | None = None,
    number: int = 1,
) -> bytes:
    """A raw message; ``number`` makes otherwise equal messages different."""
    message = EmailMessage()
    message["Message-ID"] = f"<{number}.{abs(hash(subject))}@example.org>"
    message["From"] = "Bernd Beispiel <bernd@example.org>"
    message["To"] = USER
    message["Date"] = "Tue, 01 Dec 2026 10:00:00 +0100"
    message["Subject"] = subject
    message.set_content(text)
    if html is not None:
        message.add_alternative(html, subtype="html")
    for name, data in (attachments or {}).items():
        message.add_attachment(data, maintype="application", subtype="octet-stream", filename=name)
    return message.as_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
