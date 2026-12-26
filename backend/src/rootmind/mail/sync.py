"""Bring the index of an e-mail account up to date with its mailbox.

Every folder's list of UIDs is compared with the known ones. A new UID is
first identified by a few header fields: a message that is indexed already
(moved, copied, or in a folder the server renumbered) only gets its new
place. Only really new messages are downloaded. Messages whose UID is gone
from every folder leave the index, but only after every folder was compared,
so a lost connection never removes anything. When the account ignores spam and
trash, these folders count as if they were not there.

A message is recorded as soon as its own text is stored, before its
attachments are parsed: an interrupted first run continues where it stopped,
and an attachment that crashes a parser is not opened again and again.
"""

from __future__ import annotations

import logging
from pathlib import PurePath
from typing import TYPE_CHECKING

from .. import ocr
from ..config import MAIL_FILE_TYPE
from ..database.models import MailDocument, MailPlace
from ..indexer.parser import DocumentParser
from . import message
from .client import Header, Mailbox, MailError, folder_label
from .connector import MailConnector, attachment_path, content_hash

if TYPE_CHECKING:
    from ..indexer.indexer import Indexer

logger = logging.getLogger(__name__)

NO_SUBJECT = "(no subject)"


class AccountSync:
    """One sync run of one account."""

    def __init__(self, indexer: Indexer, connector: MailConnector, force: bool = False) -> None:
        self.indexer = indexer
        self.db = indexer.db
        self.connector = connector
        self.name = connector.name
        self.force = force
        self.use_ocr = indexer.ocr_enabled(connector.name)
        self.max_bytes = indexer.config.indexer.max_file_size_mb * 1024 * 1024
        self.counts = {"total": 0, "indexed": 0, "skipped": 0, "errors": 0}
        self._indexed = self.db.mail_keys(self.name)
        # Indexed before OCR was turned on: read them once more.
        self._again = self.db.mail_keys(self.name, needs_ocr=True) if self.use_ocr else set()
        self._read: set[str] = set()

    def run(self) -> dict[str, int]:
        """Compare every folder and index what is new.

        Raises:
            MailError: the server cannot be reached; what was read so far is kept.
            SyncCancelledError: the indexer's ``cancel_event`` was set.
        """
        with self.connector.mailbox() as box:
            known = self.db.mail_uids(self.name)
            todo: list[tuple[str, int, list[int]]] = []
            current: set[tuple[str, int]] = set()
            unreadable: set[str] = set()
            ignore = self.connector.account.ignore_spam_trash
            folders = [f.name for f in box.folders() if not (ignore and f.unwanted)]
            for folder in folders:
                self._check_cancelled()
                try:
                    validity = box.open(folder)
                    uids = box.uids()
                except MailError as e:
                    if box.connected:
                        # This folder only (no permission): keep what is known of it.
                        logger.warning("Folder %s of %s: %s", folder_label(folder), self.name, e)
                        unreadable.add(folder)
                        continue
                    raise
                current.add((folder, validity))
                have = known.get((folder, validity), set())
                self.db.mail_remove_places(self.name, folder, validity, have - set(uids))
                new = [u for u in uids if self.force or self._again or u not in have]
                self.counts["total"] += len(uids)
                self._count("skipped", len(uids) - len(new))
                if new:
                    # Newest first, so a first run soon finds recent e-mails.
                    todo.append((folder, validity, sorted(new, reverse=True)))
            self.indexer.set_total(self.counts["total"])
            for (folder, validity), uids in known.items():
                if (folder, validity) not in current and folder not in unreadable:
                    self.db.mail_remove_places(self.name, folder, validity, uids)
            for folder, validity, uids in todo:
                try:
                    if box.open(folder) == validity:
                        self._folder(box, folder, validity, uids)
                except MailError as e:
                    if not box.connected:
                        raise
                    logger.warning("Folder %s of %s: %s", folder_label(folder), self.name, e)
        return self.counts

    def _check_cancelled(self) -> None:
        from ..indexer.indexer import SyncCancelledError

        if self.indexer.cancel_event.is_set():
            raise SyncCancelledError(f"Sync of {self.name} cancelled")

    def _count(self, what: str, number: int = 1) -> None:
        if number:
            self.counts[what] += number
            self.indexer.add_progress(what, number)

    def _folder(self, box: Mailbox, folder: str, validity: int, uids: list[int]) -> None:
        places: list[MailPlace] = []
        # Read the headers first: the connection handles one request at a time.
        for header in sorted(box.headers(uids), key=lambda h: -h.uid):
            self._check_cancelled()
            place = MailPlace(
                connector_name=self.name,
                folder=folder,
                uidvalidity=validity,
                uid=header.uid,
                message_key=header.key,
            )
            if not self._must_read(header.key):
                places.append(place)
                self._count("skipped")
                continue
            self._message(box, folder, header, place)
        self.db.mail_add_places(places)

    def _must_read(self, key: str) -> bool:
        if key in self._read:
            return False
        return self.force or key in self._again or key not in self._indexed

    def _message(self, box: Mailbox, folder: str, header: Header, place: MailPlace) -> None:
        self._read.add(header.key)
        self.indexer.show_current(folder_label(folder))
        too_large = header.size > self.max_bytes
        try:
            raw = b"" if too_large else box.message(header.uid)
        except MailError as e:
            if not box.connected:
                raise
            # The server cannot deliver this one; the next sync asks again.
            logger.warning("An e-mail in %s of %s: %s", folder_label(folder), self.name, e)
            self._count("errors")
            return
        if raw is None:  # deleted since the folder was listed
            self._read.discard(header.key)
            self._count("skipped")
            return
        mail = message.parse(raw)
        wanted = [a for a in mail.attachments if self._supported(a)]
        # Kept for a later run with OCR on.
        needs_ocr = not self.use_ocr and any(ocr.ocr_candidate(a.name) for a in mail.attachments)
        subject = mail.subject[: message.MAX_NAME_CHARS] or NO_SUBJECT
        path = f"{folder_label(folder)}/{subject}"
        old = self.db.mail_document_ids(self.name, header.key)

        doc_id = self.db.generate_doc_id(self.name, header.key)
        self.db.upsert_document(
            connector_name=self.name,
            doc_id=doc_id,
            file_path=path,
            file_name=subject,
            file_type=MAIL_FILE_TYPE,
            size_bytes=header.size,
            modified_at=mail.date,
            content_hash=header.key,
            content_text=None if too_large else mail.index_text(),
            status="skipped" if too_large else "indexed",
            error_message=f"E-mail too large: {header.size} bytes" if too_large else None,
        )
        self._link(doc_id, header.key, None, folder, needs_ocr)
        self.db.mail_add_places([place])
        self._count("skipped" if too_large else "indexed")

        keep = {doc_id}
        for attachment in wanted:
            keep.add(self._attachment(header.key, folder, path, mail, attachment))
        self.db.delete_documents([d for d in old.values() if d not in keep])

    def _link(
        self, doc_id: str, key: str, attachment: int | None, folder: str, needs_ocr: bool = False
    ) -> None:
        self.db.mail_set_document(
            MailDocument(
                doc_id=doc_id,
                connector_name=self.name,
                message_key=key,
                attachment=attachment,
                folder=folder,
                needs_ocr=needs_ocr,
            )
        )

    def _supported(self, attachment: message.Attachment) -> bool:
        return DocumentParser.is_supported(attachment.name) or (
            self.use_ocr and ocr.is_image(attachment.name)
        )

    def _attachment(
        self, key: str, folder: str, mail_path: str, mail: message.Mail, item: message.Attachment
    ) -> str:
        """Index one attachment as a document of its own; returns the document's id."""
        source = attachment_path(key, item)
        doc_id = self.db.generate_doc_id(self.name, source)
        # Linked first: should a parser end the process, the document that an
        # earlier run stored still belongs to its e-mail.
        self._link(doc_id, key, item.index, folder)
        digest = content_hash(item.data)
        text, pages, problem, status = "", [], None, "indexed"
        try:
            if len(item.data) > self.max_bytes or message.unpacks_too_large(item.data):
                status, problem = "skipped", "Attachment too large"
            elif ocr.is_image(item.name):
                pages = [0] if ocr.large_enough(item.data) else []
                if not pages:
                    status, problem = "skipped", "Image too small for text recognition"
            else:
                text = DocumentParser.parse(item.data, item.name)
                if self.use_ocr and ocr.ocr_candidate(item.name):
                    pages = ocr.scanned_pages(item.data)
                if not text and not pages:
                    status, problem = "error", "Could not extract text content"
        except Exception as e:
            logger.error("Attachment %s: %s", item.name, e)
            status, problem = "error", str(e) or type(e).__name__
        from ..indexer.indexer import page_count

        file_type = PurePath(item.name).suffix.lower().lstrip(".")
        self.db.upsert_document(
            connector_name=self.name,
            doc_id=doc_id,
            file_path=f"{mail_path}/{item.name}",
            file_name=item.name,
            file_type=file_type,
            size_bytes=len(item.data),
            modified_at=mail.date,
            content_hash=digest,
            content_text=text,
            page_count=page_count(text, file_type),
            status=status,
            error_message=problem,
        )
        if self.use_ocr and ocr.ocr_candidate(item.name):
            self.db.ocr_plan(doc_id, self.name, source, digest, pages)
            if pages and self.indexer.on_ocr_planned is not None:
                self.indexer.on_ocr_planned()
        return doc_id
