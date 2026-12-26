"""Text and attachments of a raw e-mail.

E-mails come from strangers: nothing here loads remote content, runs scripts
or trusts a name or a character set the message gives.
"""

from __future__ import annotations

import io
import logging
import mimetypes
import re
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from email import message_from_bytes, policy
from email.message import EmailMessage
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser

logger = logging.getLogger(__name__)

MAX_NAME_CHARS = 200
#: Nested parts below this depth are ignored.
MAX_DEPTH = 20
#: An Office file that unpacks to more than this is not opened.
MAX_UNPACKED_BYTES = 500 * 1024 * 1024

_CONTROL = re.compile(r"[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]+")
_BLOCK_TAGS = frozenset(
    "address article blockquote br div dd dt footer h1 h2 h3 h4 h5 h6 header hr li ol p pre "
    "section table tr ul".split()
)
_HIDDEN_TAGS = frozenset({"head", "script", "style", "template", "title"})


@dataclass(frozen=True)
class Attachment:
    #: Position in the message, the same every time the message is read.
    index: int
    name: str
    content_type: str
    data: bytes


@dataclass
class Mail:
    subject: str = ""
    sender: str = ""
    to: str = ""
    cc: str = ""
    #: Local time without a zone, like the times of files in the index.
    date: datetime | None = None
    text: str = ""
    attachments: list[Attachment] = field(default_factory=list)

    def index_text(self) -> str:
        """What is stored in the index for the e-mail itself."""
        head = [
            ("From", self.sender),
            ("To", self.to),
            ("Cc", self.cc),
            ("Date", self.date.strftime("%Y-%m-%d %H:%M") if self.date else ""),
            ("Subject", self.subject),
            ("Attachments", ", ".join(a.name for a in self.attachments)),
        ]
        return "\n".join(f"{k}: {v}" for k, v in head if v) + f"\n\n{self.text}"


class _HtmlText(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._hidden = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _HIDDEN_TAGS:
            self._hidden += 1
        elif tag in _BLOCK_TAGS:
            self.parts.append("\n")
        elif tag in ("td", "th"):
            self.parts.append(" ")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in _HIDDEN_TAGS:
            self._hidden = max(0, self._hidden - 1)
        elif tag == "body":
            self._hidden = 0
        elif tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._hidden:
            self.parts.append(re.sub(r"\s+", " ", data))


def as_received(raw: bytes) -> bytes:
    """The message without the header that makes Outlook open it as a draft, ready to send."""
    head, blank, body = raw.partition(b"\r\n\r\n")
    return re.sub(rb"(?im)^X-Unsent[ \t]*:.*(?:\n[ \t].*)*\n?", b"", head) + blank + body


def html_to_text(source: str) -> str:
    """The visible text of an HTML e-mail."""
    parser = _HtmlText()
    # A <body> ends an unclosed <head>.
    parser.feed(re.sub(r"(?i)<body\b", "</head></title></style><body", source, count=1))
    parser.close()
    return "".join(parser.parts)


def _tidy(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    text = re.sub(r"[ \t\u00a0\u200b\u200c\ufeff\u034f\u00ad]+", " ", text)
    text = re.sub(r" ?\n ?", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _header(message: EmailMessage, name: str) -> str:
    try:
        value = str(message.get(name) or "")
    except Exception:  # the parser fails on some malformed headers
        value = next((str(v) for k, v in message.raw_items() if k.lower() == name.lower()), "")
    return " ".join(_CONTROL.sub(" ", value).split())


def _date(message: EmailMessage) -> datetime | None:
    try:
        value = parsedate_to_datetime(_header(message, "Date"))
        return value.astimezone().replace(tzinfo=None) if value.tzinfo else value
    except (ValueError, TypeError, OverflowError, OSError):
        return None


def _payload(part: EmailMessage) -> bytes:
    try:
        data = part.get_payload(decode=True)
    except Exception:
        return b""
    return data if isinstance(data, bytes) else b""


def _part_text(part: EmailMessage) -> str:
    data = _payload(part)
    charset = part.get_content_charset() or "utf-8"
    try:
        text = data.decode(charset)
    except (LookupError, ValueError):
        text = data.decode("cp1252" if charset == "utf-8" else "utf-8", "replace")
    return html_to_text(text) if part.get_content_subtype() == "html" else text


def _file_name(part: EmailMessage) -> str:
    """The attachment's name without folders, or "" when the message gives none."""
    try:
        name = part.get_filename() or ""
    except Exception:
        name = ""
    name = _CONTROL.sub(" ", name).replace("\\", "/").rsplit("/", 1)[-1].strip(" .")
    if len(name) > MAX_NAME_CHARS:
        stem, dot, extension = name.rpartition(".")
        keep = f"{dot}{extension}" if dot and len(extension) <= 10 else ""
        name = (stem if keep else name)[: MAX_NAME_CHARS - len(keep)] + keep
    return name


def _is_decoration(part: EmailMessage) -> bool:
    """A picture shown inside the text, such as the logo in a signature."""
    return (
        part.get_content_maintype() == "image"
        and part.get("Content-ID") is not None
        and part.get_content_disposition() != "attachment"
    )


def _collect(part: EmailMessage, mail: Mail, depth: int = 0) -> str:
    """The text of ``part``; its attachments are added to ``mail``."""
    if depth > MAX_DEPTH:
        return ""
    if part.is_multipart():
        children = [p for p in part.get_payload() if isinstance(p, EmailMessage)]
        texts = [(child, _collect(child, mail, depth + 1)) for child in children]
        if part.get_content_subtype() == "alternative":
            # The same text in several forms: the plain one, if it says anything.
            texts.sort(key=lambda t: t[0].get_content_type() != "text/plain")
            return next((text for _child, text in texts if text.strip()), "")
        joined = "\n\n".join(text for _child, text in texts if text.strip())
        if part.get_content_type() == "message/rfc822" and children:
            # A forwarded e-mail: its sender and subject belong to the text.
            head = (f"{n}: {_header(children[0], n)}" for n in ("From", "Date", "Subject"))
            joined = "\n".join(head) + "\n\n" + joined
        return joined
    name = _file_name(part)
    if part.get_content_maintype() == "text" and not name:
        if part.get_content_disposition() != "attachment":
            return _part_text(part)
    if _is_decoration(part):
        return ""
    index = len(mail.attachments)
    if not name:
        extension = mimetypes.guess_extension(part.get_content_type()) or ".bin"
        name = f"attachment-{index + 1}{extension}"
    mail.attachments.append(Attachment(index, name, part.get_content_type(), _payload(part)))
    return ""


def parse(raw: bytes) -> Mail:
    """Read a raw message. Damaged parts are left out instead of failing."""
    message = message_from_bytes(raw, _class=EmailMessage, policy=policy.default)
    mail = Mail(
        subject=_header(message, "Subject"),
        sender=_header(message, "From"),
        to=_header(message, "To"),
        cc=_header(message, "Cc"),
        date=_date(message),
    )
    mail.text = _tidy(_collect(message, mail))
    return mail


def unpacks_too_large(data: bytes) -> bool:
    """Whether an Office file is a "zip bomb": small, but huge when opened."""
    if not data.startswith(b"PK"):
        return False
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            return sum(entry.file_size for entry in archive.infolist()) > MAX_UNPACKED_BYTES
    except (zipfile.BadZipFile, ValueError, OSError):
        return False  # not an archive; its parser reports the problem
