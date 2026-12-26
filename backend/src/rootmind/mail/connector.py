"""A configured e-mail account as a document source."""

from __future__ import annotations

import hashlib
import threading
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path, PurePath
from typing import TYPE_CHECKING

from ..connectors.base import BaseConnector, FileInfo, FileMetadata
from . import message
from .client import Mailbox
from .secret import decrypt

if TYPE_CHECKING:
    from ..config import MailAccountConfig
    from ..database.repository import DocumentRepository


class MailConnector(BaseConnector):
    """An IMAP account. Its documents are kept up to date by :mod:`rootmind.mail.sync`.

    ``read_file`` and ``get_metadata`` serve attachments to the OCR worker,
    under the paths of :func:`attachment_path`. They fetch the message again:
    RootMind stores no copy of an e-mail or attachment.
    """

    def __init__(self, name: str, account: MailAccountConfig, home: Path) -> None:
        super().__init__(name)
        self.account = account
        self.home = home
        # Set by the indexer: where the messages of the account are looked up.
        self.db: DocumentRepository | None = None
        # The message read last: its attachments are usually read one after another.
        self._last: tuple[str, bytes] | None = None
        self._lock = threading.Lock()

    def mailbox(self) -> Mailbox:
        """A new connection (not opened yet).

        Raises:
            PasswordUnreadableError: the password must be entered again.
        """
        a = self.account
        return Mailbox(a.host, a.port, a.username, decrypt(self.home, a.password))

    def fetch(self, key: str) -> tuple[str, bytes]:
        """``(folder, raw message)`` of an indexed e-mail, live from the server.

        Raises:
            FileNotFoundError: it is no longer where the last sync found it.
            MailError: the server cannot be reached or refuses the login.
        """
        places = self.db.mail_places(self.name, key) if self.db is not None else []
        if not places:
            raise FileNotFoundError("The e-mail is no longer in the mailbox.")
        with self.mailbox() as box:
            for place in places:
                if box.open(place.folder) != place.uidvalidity:
                    continue
                raw = box.message(place.uid)
                if raw is not None:
                    return place.folder, raw
        raise FileNotFoundError("The e-mail is no longer in the mailbox.")

    # --- attachments for the OCR worker -----------------------------------------------

    def _attachment(self, path: str) -> message.Attachment:
        key, index, _name = path.split("/", 2)
        with self._lock:
            if self._last is None or self._last[0] != key:
                self._last = (key, self.fetch(key)[1])
            attachments = message.parse(self._last[1]).attachments
        if int(index) >= len(attachments):
            raise FileNotFoundError(path)
        return attachments[int(index)]

    def read_file(self, path: str) -> bytes:
        return self._attachment(path).data

    def get_metadata(self, path: str) -> FileMetadata:
        attachment = self._attachment(path)
        return FileMetadata(
            path=path,
            name=attachment.name,
            extension=PurePath(attachment.name).suffix,
            size_bytes=len(attachment.data),
            created_at=None,
            modified_at=datetime.now(),
            content_hash=content_hash(attachment.data),
        )

    def list_files_recursive(self, path: str = "") -> Iterator[FileInfo]:
        raise NotImplementedError("e-mail accounts are read by rootmind.mail.sync")

    def file_exists(self, path: str) -> bool:
        raise NotImplementedError("e-mail accounts are read by rootmind.mail.sync")

    def status(self) -> dict:
        return {
            "name": self.name,
            "type": self.__class__.__name__,
            "root_path": self.account.username,
            "exists": True,
        }


def attachment_path(key: str, attachment: message.Attachment) -> str:
    return f"{key}/{attachment.index}/{attachment.name}"


def content_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
