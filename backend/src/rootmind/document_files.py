"""Original files for MCP clients: signed hand-over from the backend, page images, file parts.

The MCP server's account can read neither the indexed folders nor the key of the
e-mail passwords (see :mod:`rootmind.service.layout`). When opening documents is
turned on (``mcp_http.open_documents``), it asks the backend on 127.0.0.1 for one
file at a time (``GET /mcp/files/{doc_id}``). The backend reads it the way the
app does: through the folder access policy, or live from the mail server.

The request carries no token, only an HMAC over the document ID and the time,
made with the MCP token that both services can read (:func:`sign`). It is good
for that one file, for a minute, and for nothing else in the REST API.

Rendering happens here, in the MCP server's account, which has fewer rights than
the backend. Fetched files stay in memory for a few minutes and are never
written to disk.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import http.client
import io
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass

from .ocr import IMAGE_TYPES

FILES_PATH = "/mcp/files/"
TIME_HEADER = "X-RootMind-Time"
SIGNATURE_HEADER = "X-RootMind-Signature"
SIGNATURE_SECONDS = 60
_LABEL = b"rootmind-document-file\x00"

MAX_FILE_BYTES = 25 * 1024 * 1024
CACHE_BYTES = 60 * 1024 * 1024
CACHE_SECONDS = 300.0
# An e-mail attachment is fetched live from the mail server.
FETCH_TIMEOUT_SECONDS = 90.0

# Claude passes on tool results of up to about 150,000 characters; base64 adds a third.
MAX_PART_BYTES = 96 * 1024
_SIZES = ((1400, 80), (1400, 65), (1100, 65), (850, 60), (600, 50), (400, 40))
_MAX_ASPECT = 3


class DocumentFileError(Exception):
    """The file cannot be opened. ``str(e)`` is a short, user-facing reason."""


# --- the signed request -----------------------------------------------------------------


def sign(token: str, doc_id: str, timestamp: str) -> str:
    message = _LABEL + f"{timestamp}\n{doc_id}".encode()
    return hmac.new(token.encode("utf-8"), message, hashlib.sha256).hexdigest()


def signature_valid(
    token: str, doc_id: str, timestamp: str | None, signature: str | None, now: float | None = None
) -> bool:
    if not token or not timestamp or not signature:
        return False
    if not (timestamp.isascii() and timestamp.isdigit() and len(timestamp) <= 12):
        return False
    if abs((time.time() if now is None else now) - int(timestamp)) > SIGNATURE_SECONDS:
        return False
    return hmac.compare_digest(
        sign(token, doc_id, timestamp).encode("ascii"), signature.encode("utf-8")
    )


def fetch(port: int, token: str, doc_id: str) -> bytes:
    """The document's original file, from the backend on this computer.

    Raises:
        DocumentFileError: the backend cannot be reached or refuses the file.
    """
    timestamp = str(int(time.time()))
    headers = {TIME_HEADER: timestamp, SIGNATURE_HEADER: sign(token, doc_id, timestamp)}
    # http.client: no proxy and no redirects.
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=FETCH_TIMEOUT_SECONDS)
    try:
        connection.request("GET", FILES_PATH + doc_id, headers=headers)
        response = connection.getresponse()
        data = response.read(MAX_FILE_BYTES + 1)
    except (OSError, http.client.HTTPException):
        raise DocumentFileError("The RootMind service does not answer.") from None
    finally:
        connection.close()
    if response.status == 404:
        raise DocumentFileError("The original file no longer exists.")
    if response.status == 413 or len(data) > MAX_FILE_BYTES:
        raise DocumentFileError(f"The file is larger than {MAX_FILE_BYTES // 1024 // 1024} MB.")
    if response.status == 502:
        raise DocumentFileError("The mail server cannot be reached.")
    if response.status != 200:
        raise DocumentFileError("The original file cannot be read.")
    return data


# --- pages ------------------------------------------------------------------------------

# PDFium must not be used from two threads at once.
_pdfium_lock = threading.Lock()


def page_count(data: bytes, file_type: str) -> int:
    """How many pages can be shown; 0 for a file that can only be saved."""
    kind = file_type.lower().lstrip(".")
    try:
        if kind == "pdf":
            import pypdfium2 as pdfium

            with _pdfium_lock:
                document = pdfium.PdfDocument(data)
                try:
                    return len(document)
                finally:
                    document.close()
        if f".{kind}" in IMAGE_TYPES:
            from PIL import Image

            with Image.open(io.BytesIO(data)) as image:
                image.verify()
            return 1
    except Exception:  # damaged or password protected: saving it still works
        return 0
    return 0


def render(data: bytes, file_type: str, page_number: int) -> bytes:
    """Page ``page_number`` (from 1) as a JPEG of at most :data:`MAX_PART_BYTES`.

    Raises:
        DocumentFileError: there is no such page, or it cannot be shown.
    """
    from PIL import Image, ImageOps

    try:
        if file_type.lower().lstrip(".") == "pdf":
            image = _pdf_page(data, page_number)
        elif page_number == 1:
            with Image.open(io.BytesIO(data)) as opened:
                opened.draft("RGB", (_SIZES[0][0], _SIZES[0][0] * _MAX_ASPECT))
                image = ImageOps.exif_transpose(opened)
                if image.mode in ("RGBA", "LA", "P"):
                    rgba = image.convert("RGBA")
                    image = Image.new("RGB", rgba.size, "white")
                    image.paste(rgba, mask=rgba.getchannel("A"))
                else:
                    image = image.convert("RGB")
        else:
            raise IndexError(page_number)
        jpeg = b""
        for width, quality in _SIZES:
            sized = image.copy()
            sized.thumbnail((width, width * _MAX_ASPECT))
            out = io.BytesIO()
            sized.save(out, format="JPEG", quality=quality, optimize=True)
            jpeg = out.getvalue()
            if len(jpeg) <= MAX_PART_BYTES:
                return jpeg
    except IndexError:
        raise DocumentFileError("There is no such page.") from None
    except Exception:
        raise DocumentFileError("This page cannot be shown.") from None
    raise DocumentFileError("This page cannot be shown.")


def _pdf_page(data: bytes, page_number: int):
    import pypdfium2 as pdfium

    with _pdfium_lock:
        document = pdfium.PdfDocument(data)
        try:
            if not 1 <= page_number <= len(document):
                raise IndexError(page_number)
            page = document[page_number - 1]
            try:
                width, height = page.get_size()
                target = _SIZES[0][0]
                scale = min(target / width, target * _MAX_ASPECT / height)
                return page.render(scale=scale).to_pil().convert("RGB")
            finally:
                page.close()
        finally:
            document.close()


# --- files in memory --------------------------------------------------------------------


@dataclass
class OpenFile:
    data: bytes
    pages: int
    expires: float


class FileCache:
    """The files opened last, so that paging and saving do not fetch them again.

    Holds bytes only. Whether a request may see a document is checked by the
    caller on every request, before it asks here.
    """

    def __init__(self) -> None:
        self._files: OrderedDict[str, OpenFile] = OrderedDict()
        self._lock = threading.Lock()

    def clear(self) -> None:
        with self._lock:
            self._files.clear()

    def get(self, doc_id: str, file_type: str, port: int, token: str) -> OpenFile:
        now = time.monotonic()
        with self._lock:
            for key in [k for k, f in self._files.items() if f.expires <= now]:
                del self._files[key]
            found = self._files.get(doc_id)
            if found is not None:
                self._files.move_to_end(doc_id)
                return found
        data = fetch(port, token, doc_id)
        opened = OpenFile(data, page_count(data, file_type), time.monotonic() + CACHE_SECONDS)
        with self._lock:
            self._files[doc_id] = opened
            self._files.move_to_end(doc_id)
            while len(self._files) > 1 and (
                sum(len(f.data) for f in self._files.values()) > CACHE_BYTES
            ):
                self._files.popitem(last=False)
        return opened


def part(data: bytes, offset: int) -> dict[str, object]:
    """Up to :data:`MAX_PART_BYTES` of the file from ``offset``, in base64.

    The size is a multiple of three, so the parts can be joined as text.
    """
    if not 0 <= offset < max(len(data), 1):
        raise DocumentFileError("There is no such part.")
    chunk = data[offset : offset + MAX_PART_BYTES]
    end = offset + len(chunk)
    return {
        "data": base64.b64encode(chunk).decode("ascii"),
        "next": end if end < len(data) else None,
        "size": len(data),
    }
