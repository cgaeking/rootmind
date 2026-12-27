"""A read-only IMAP connection.

Folders are opened with ``EXAMINE`` and messages are read with ``BODY.PEEK``,
so nothing in the mailbox changes, not even the "read" mark. The connection
is always encrypted: TLS from the start, or STARTTLS on port 143.
"""

from __future__ import annotations

import base64
import hashlib
import imaplib
import logging
import re
import ssl
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, TypeVar

logger = logging.getLogger(__name__)

IMAPS_PORT = 993
IMAP_PORT = 143
TIMEOUT_SECONDS = 60
#: How many messages one header request asks for.
HEADER_BATCH = 200

# imaplib refuses longer lines; the UID list of a large folder is one line.
imaplib._MAXLINE = max(imaplib._MAXLINE, 20_000_000)  # type: ignore[attr-defined]

_LIST = re.compile(
    rb'\((?P<flags>[^)]*)\) (?P<delimiter>"(?:[^"\\]|\\.)*"|NIL) (?P<name>.+)', re.DOTALL
)
# How spam and trash folders are usually called, for servers that do not mark them.
_USUAL_NAMES = {
    b"\\junk": {
        "spam",
        "spam-verdacht",
        "spamverdacht",
        "junk",
        "junk email",
        "junk e-mail",
        "junk-e-mail",
        "junk mail",
        "bulk mail",
        "unerwünscht",
        "unerwünschte werbung",
    },
    b"\\trash": {
        "trash",
        "bin",
        "deleted",
        "deleted items",
        "deleted messages",
        "papierkorb",
        "gelöscht",
        "gelöschte elemente",
        "gelöschte objekte",
    },
}
_UID = re.compile(rb"\bUID (\d+)")
_SIZE = re.compile(rb"\bRFC822\.SIZE (\d+)")
_KEY_FIELDS = "MESSAGE-ID DATE FROM SUBJECT"

# Gmail's answer, to the login or any command, once the day's traffic is used up:
# "Account exceeded command or bandwidth limits. (Failure)".
_LIMIT = re.compile(r"exceeded\b.*\bbandwidth", re.IGNORECASE | re.DOTALL)

T = TypeVar("T")


class MailError(OSError):
    """The mailbox cannot be read right now; the message is meant for the user."""


class MailLoginError(MailError):
    """The server refused the user name or password."""


class MailLimitError(MailError):
    """The provider's daily limit is used up (Gmail); a later run continues."""

    def __init__(self) -> None:
        # The desktop app recognizes the first sentence.
        super().__init__(
            "The daily limit of Gmail is reached. Not all e-mails are indexed yet; "
            "the next run continues."
        )


@dataclass(frozen=True)
class MailFolder:
    #: As the server writes it; needed to open the folder.
    name: str
    #: Spam or trash, or a folder inside one of them.
    unwanted: bool


@dataclass(frozen=True)
class _Listed:
    name: str
    delimiter: str
    flags: frozenset[bytes]

    def usual_name(self) -> str:
        """The name to compare with the usual ones; "" for a folder the user filed deeper.

        Some servers keep every folder below INBOX, Gmail its own below "[Gmail]".
        """
        parent, found, name = (
            self.name.rpartition(self.delimiter) if self.delimiter else ("", "", self.name)
        )
        if found and parent.upper() != "INBOX" and not re.fullmatch(r"\[[^\]]*\]", parent):
            return ""
        return folder_label(name).strip().casefold()


def _unwanted(listed: list[_Listed]) -> list[_Listed]:
    """The spam and trash folders: those the server marks, else those with a usual name."""
    found = []
    for mark, names in _USUAL_NAMES.items():
        found += [f for f in listed if mark in f.flags] or [
            f for f in listed if f.usual_name() in names
        ]
    return [f for f in found if f.name.upper() != "INBOX"]


@dataclass(frozen=True)
class Header:
    """What identifies a message, read without its content."""

    uid: int
    size: int
    #: The same for every copy of the message, in whichever folder it lies.
    key: str


def _tls_context() -> ssl.SSLContext:
    return ssl.create_default_context()


def folder_label(raw: str) -> str:
    """The readable form of a folder name (IMAP sends "Entwürfe" as ``Entw&APw-rfe``)."""

    def decode(match: re.Match[str]) -> str:
        code = match.group(1)
        if not code:
            return "&"
        data = code.replace(",", "/")
        return base64.b64decode(data + "=" * (-len(data) % 4)).decode("utf-16-be")

    try:
        return re.sub(r"&([A-Za-z0-9+,]*)-", decode, raw)
    except ValueError:
        return raw


def _unquoted(text: str) -> str:
    if text.startswith('"') and text.endswith('"') and len(text) > 1:
        return re.sub(r"\\(.)", r"\1", text[1:-1])
    return text


def message_key(header: bytes) -> str:
    """The key of a message, from its Message-ID, date, sender and subject.

    The Message-ID alone is chosen by the sender: a message that reuses
    another one's would never be indexed.
    """
    lines = re.sub(rb"\r?\n[ \t]+", b" ", header).splitlines()
    fields = sorted(b" ".join(line.split()) for line in lines if line.strip())
    return hashlib.sha256(b"\n".join(fields)).hexdigest()[:32]


class Mailbox:
    """One signed-in connection. Use it as a context manager."""

    def __init__(self, host: str, port: int, username: str, password: str) -> None:
        self.host = host
        self.port = port
        self.username = username
        self._password = password
        self._conn: imaplib.IMAP4 | None = None
        self._folder: str | None = None

    def __enter__(self) -> Mailbox:
        self._connect()
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        conn, self._conn = self._conn, None
        if conn is not None:
            try:
                conn.logout()
            except (OSError, imaplib.IMAP4.error):
                pass

    @property
    def connected(self) -> bool:
        """False after the connection was lost and could not be opened again."""
        return self._conn is not None

    # --- connection -----------------------------------------------------------------

    def _connect(self) -> None:
        try:
            context = _tls_context()
            if self.port == IMAP_PORT:
                conn = imaplib.IMAP4(self.host, self.port, timeout=TIMEOUT_SECONDS)
                try:
                    conn.starttls(context)
                except BaseException:
                    conn.shutdown()
                    raise
            else:
                conn = imaplib.IMAP4_SSL(
                    self.host, self.port, ssl_context=context, timeout=TIMEOUT_SECONDS
                )
        except (OSError, imaplib.IMAP4.error) as e:
            raise self._unreachable(e) from None
        try:
            self._login(conn)
        except BaseException:
            conn.shutdown()
            raise
        self._conn = conn

    def _login(self, conn: imaplib.IMAP4) -> None:
        try:
            if (self.username + self._password).isascii():
                conn.login(self.username, self._password)
            else:
                # LOGIN only carries ASCII.
                plain = f"\0{self.username}\0{self._password}".encode()
                conn.authenticate("PLAIN", lambda _challenge: plain)
        except imaplib.IMAP4.abort as e:
            raise self._unreachable(e) from None
        except imaplib.IMAP4.error as e:
            logger.warning("Mail server %s refused the login: %s", self.host, self._clean(e))
            if _LIMIT.search(str(e)):
                raise MailLimitError from None
            raise MailLoginError(
                "The mail server refused the user name or password. Some providers need an "
                "app password for IMAP."
            ) from None
        except OSError as e:
            raise self._unreachable(e) from None

    def _clean(self, error: BaseException) -> str:
        """An error's text without the password, should a server repeat it."""
        text = str(error)
        return text.replace(self._password, "[password]") if self._password else text

    def _unreachable(self, error: BaseException) -> MailError:
        logger.warning("Mail server %s:%s: %s", self.host, self.port, self._clean(error))
        if _LIMIT.search(str(error)):
            return MailLimitError()
        if isinstance(error, ssl.SSLCertVerificationError):
            return MailError(f"The certificate of {self.host} is not valid for this server.")
        return MailError(f"No connection to the mail server {self.host}:{self.port}.")

    def _run(self, name: str, *args: Any) -> list[Any]:
        """One command on the open connection; reconnects once when it was dropped."""
        for attempt in range(2):
            if self._conn is None:
                self._connect()
                if self._folder is not None:
                    self._examine(self._folder)
            assert self._conn is not None  # noqa: S101 (for the type checker)
            try:
                status, data = getattr(self._conn, name)(*args)
            except (imaplib.IMAP4.abort, OSError) as e:
                self._conn.shutdown()
                self._conn = None
                if attempt:
                    raise self._unreachable(e) from None
                continue
            except imaplib.IMAP4.error as e:
                raise self._refused(self._clean(e)) from None
            if status != "OK":
                raise self._refused(repr(data))
            return data
        raise AssertionError("unreachable")

    def _refused(self, answer: str) -> MailError:
        if not _LIMIT.search(answer):
            return MailError(f"The mail server refused a request: {answer}"[:300])
        logger.warning("Mail server %s: %s", self.host, answer[:300])
        # Every further request would be refused too: end the connection, and the run with it.
        self.close()
        return MailLimitError()

    # --- reading --------------------------------------------------------------------

    def _list(self) -> list[Any]:
        if b"SPECIAL-USE" in b" ".join(self._run("capability")).upper().split():
            # Some servers mark spam and trash only when asked (RFC 6154).
            try:
                return self._run("list", '""', '"*" RETURN (SPECIAL-USE)')
            except MailError:
                if not self.connected:
                    raise
        return self._run("list")

    def folders(self) -> list[MailFolder]:
        """Every folder that can hold messages."""
        listed = []
        for item in self._list():
            # A name with special characters arrives as a literal: (head, name).
            line = item[0].rsplit(b"{", 1)[0] + item[1] if isinstance(item, tuple) else item
            match = _LIST.match(line or b"")
            if not match:
                continue
            delimiter = match["delimiter"].decode("utf-8", "surrogateescape")
            listed.append(
                _Listed(
                    _unquoted(match["name"].decode("utf-8", "surrogateescape")),
                    "" if delimiter == "NIL" else _unquoted(delimiter),
                    frozenset(match["flags"].lower().split()),
                )
            )
        unwanted = _unwanted(listed)
        folders = [
            MailFolder(
                f.name,
                any(
                    f.name == u.name or (u.delimiter and f.name.startswith(u.name + u.delimiter))
                    for u in unwanted
                ),
            )
            for f in listed
            if b"\\noselect" not in f.flags
        ]
        if not folders:
            raise MailError("The mail server lists no folders.")
        return folders

    def _examine(self, folder: str) -> None:
        quoted = '"' + folder.replace("\\", "\\\\").replace('"', '\\"') + '"'
        self._run("select", quoted, True)

    def open(self, folder: str) -> int:
        """Open a folder read-only and return its UIDVALIDITY.

        The UIDs of a folder stay valid only as long as this number does.
        """
        self._folder = None
        self._examine(folder)
        self._folder = folder
        assert self._conn is not None  # noqa: S101 (for the type checker)
        value = self._conn.response("UIDVALIDITY")[1][0]
        return int(value) if value else 0

    def uids(self) -> list[int]:
        """The UIDs of every message in the open folder."""
        data = self._run("uid", "SEARCH", "ALL")
        return [int(uid) for part in data if part for uid in part.split()]

    def headers(self, uids: list[int]) -> Iterator[Header]:
        """Identify messages without reading their content (gone ones are left out)."""
        for start in range(0, len(uids), HEADER_BATCH):
            batch = ",".join(str(uid) for uid in uids[start : start + HEADER_BATCH])
            data = self._run(
                "uid", "FETCH", batch, f"(UID RFC822.SIZE BODY.PEEK[HEADER.FIELDS ({_KEY_FIELDS})])"
            )
            for attributes, content in _fetched(data):
                uid, size = _UID.search(attributes), _SIZE.search(attributes)
                if uid and size:
                    yield Header(int(uid[1]), int(size[1]), message_key(content))

    def message(self, uid: int) -> bytes | None:
        """A whole message, or None when it is gone."""
        data = self._run("uid", "FETCH", str(uid), "(UID BODY.PEEK[])")
        for attributes, content in _fetched(data):
            match = _UID.search(attributes)
            if match and int(match[1]) == uid:
                return content
        return None


def _fetched(data: list[Any]) -> Iterator[tuple[bytes, bytes]]:
    """``(attributes, literal)`` per message; servers may send attributes after the literal."""
    for i, item in enumerate(data):
        if isinstance(item, tuple):
            after = data[i + 1] if i + 1 < len(data) else b""
            yield item[0] + b" " + (after if isinstance(after, bytes) else b""), item[1]
