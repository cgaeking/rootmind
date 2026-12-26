"""Document indexer: reads files from connectors and stores their text (no LLM involved)."""

import enum
import logging
import re
import threading
from collections.abc import Callable
from datetime import datetime
from pathlib import PurePath
from typing import Any

from sqlalchemy.exc import DBAPIError

from .. import ocr
from ..config import AppConfig
from ..connectors.base import BaseConnector
from ..database.repository import DocumentRepository
from ..mail.connector import MailConnector
from .parser import DocumentParser

logger = logging.getLogger(__name__)

# Location markers written by the parsers (see parser.py). The highest number
# is the page or slide count; pages and slides without text have no marker.
_PAGE_COUNT_MARKERS = {
    "pdf": re.compile(r"^\[Page (\d+)\]$", re.MULTILINE),
    "pptx": re.compile(r"^=== Slide (\d+) ===$", re.MULTILINE),
}


class IndexOutcome(enum.Enum):
    """What happened to one file during a sync."""

    INDEXED = "indexed"
    #: Unchanged since the last sync, too large, of an unsupported type, or gone.
    SKIPPED = "skipped"
    #: Could not be read or parsed; stored with status "error" and a message.
    ERROR = "error"


class SyncCancelledError(Exception):
    """The sync was cancelled, e.g. because a config reload replaced its settings."""


def page_count(content: str, file_type: str) -> int | None:
    """Number of pages (PDF) or slides (PPTX), taken from the parser's markers.

    Other formats have no pages and return None.
    """
    pattern = _PAGE_COUNT_MARKERS.get(file_type)
    if pattern is None:
        return None
    numbers = [int(n) for n in pattern.findall(content)]
    return max(numbers) if numbers else None


class Indexer:
    """Indexes documents from connectors into the database.

    The full text of each document is stored without LLM processing. The query
    engine reads it on demand through FTS5 search and windowed reads. Files are
    processed one after another; callers run a whole sync in a worker thread.
    """

    def __init__(
        self,
        db: DocumentRepository,
        connectors: dict[str, BaseConnector],
        config: AppConfig,
    ):
        """Initialize the indexer.

        Args:
            db: Document repository for storing index data.
            connectors: Dictionary of connector name to connector instance.
            config: Application configuration.
        """
        self.db = db
        self.connectors = connectors
        self.config = config
        for connector in connectors.values():
            if isinstance(connector, MailConnector):
                connector.db = db
        # Set from another thread to stop a running sync before its next file.
        self.cancel_event = threading.Event()
        # Called when a file gets OCR work (wakes the OCR worker).
        self.on_ocr_planned: Callable[[], None] | None = None

        # Progress tracking
        self._current_progress = self._empty_progress()

    @staticmethod
    def _empty_progress() -> dict[str, Any]:
        return {
            "total": 0,
            "processed": 0,
            "indexed": 0,
            "skipped": 0,
            "errors": 0,
            "current_file": "",
        }

    @property
    def progress(self) -> dict[str, Any]:
        """Get current indexing progress."""
        return self._current_progress.copy()

    def set_total(self, total: int) -> None:
        self._current_progress["total"] = total

    def show_current(self, name: str) -> None:
        self._current_progress["current_file"] = name

    def add_progress(self, what: str, number: int = 1) -> None:
        """Count ``number`` files as ``indexed``, ``skipped`` or ``errors``."""
        self._current_progress[what] += number
        self._current_progress["processed"] += number

    def index_file(
        self,
        connector: BaseConnector,
        file_path: str,
        force: bool = False,
    ) -> IndexOutcome:
        """Index a single file.

        Args:
            connector: The connector to read the file from.
            file_path: Path to the file within the connector.
            force: If True, re-index even if hash matches.

        Returns:
            Whether the file was indexed, skipped or recorded as an error.
        """
        try:
            self._current_progress["current_file"] = file_path

            # Get metadata
            metadata = connector.get_metadata(file_path)

            use_ocr = self.ocr_enabled(connector.name) and ocr.ocr_candidate(file_path)

            # Check if update is needed
            if not force:
                existing = self.db.get_document_by_path(connector.name, file_path)
                if existing and existing.content_hash == metadata.content_hash:
                    if use_ocr:
                        # OCR was turned on after the file was indexed.
                        self._plan_ocr_if_new(
                            connector, file_path, existing.id, metadata.content_hash
                        )
                    logger.debug(f"Skipping unchanged file: {file_path}")
                    return IndexOutcome.SKIPPED

            # Check file size limit
            max_size = self.config.indexer.max_file_size_mb * 1024 * 1024
            if metadata.size_bytes > max_size:
                logger.warning(
                    f"File too large, skipping: {file_path} ({metadata.size_bytes} bytes)"
                )
                self.db.upsert_document(
                    connector_name=connector.name,
                    file_path=file_path,
                    file_name=metadata.name,
                    file_type=metadata.file_type,
                    size_bytes=metadata.size_bytes,
                    created_at=metadata.created_at,
                    modified_at=metadata.modified_at,
                    content_hash=metadata.content_hash,
                    status="skipped",
                    error_message=f"File too large: {metadata.size_bytes} bytes (max: {max_size})",
                )
                return IndexOutcome.SKIPPED

            if use_ocr and ocr.is_image(file_path):
                return self._index_image(connector, file_path, metadata)

            # Check if file type is supported
            if not DocumentParser.is_supported(file_path):
                logger.debug(f"Unsupported file type, skipping: {file_path}")
                return IndexOutcome.SKIPPED

            # Read and parse content
            content_bytes = connector.read_file(file_path)
            content_text = DocumentParser.parse(content_bytes, file_path)
            # Scanned pages get their text from OCR later, in the background.
            scans = ocr.scanned_pages(content_bytes) if use_ocr else []

            if not content_text and not scans:
                logger.warning(f"Could not extract text from: {file_path}")
                self.db.upsert_document(
                    connector_name=connector.name,
                    file_path=file_path,
                    file_name=metadata.name,
                    file_type=metadata.file_type,
                    size_bytes=metadata.size_bytes,
                    created_at=metadata.created_at,
                    modified_at=metadata.modified_at,
                    content_hash=metadata.content_hash,
                    status="error",
                    error_message="Could not extract text content",
                )
                return IndexOutcome.ERROR

            # Store in database (full text, no LLM processing)
            self.db.upsert_document(
                connector_name=connector.name,
                file_path=file_path,
                file_name=metadata.name,
                file_type=metadata.file_type,
                size_bytes=metadata.size_bytes,
                created_at=metadata.created_at,
                modified_at=metadata.modified_at,
                content_hash=metadata.content_hash,
                content_text=content_text,
                page_count=page_count(content_text, metadata.file_type),
                status="indexed",
            )
            if use_ocr:
                self._plan_ocr(connector, file_path, metadata.content_hash, scans)

            logger.info(f"Indexed: {file_path} ({len(content_text)} chars)")
            return IndexOutcome.INDEXED

        except FileNotFoundError:
            # Deleted between listing and reading; the cleanup pass removes it.
            logger.warning(f"File not found: {file_path}")
            return IndexOutcome.SKIPPED
        except Exception as e:
            logger.error(f"Error indexing {file_path}: {e}")
            name = PurePath(file_path.replace("\\", "/")).name
            try:
                self.db.upsert_document(
                    connector_name=connector.name,
                    file_path=file_path,
                    file_name=name,
                    file_type=PurePath(name).suffix.lower().lstrip(".") or "unknown",
                    status="error",
                    error_message=str(e),
                )
            except Exception as db_error:
                logger.error(f"Could not record the error for {file_path}: {db_error}")
            return IndexOutcome.ERROR

    # --- OCR planning (the work runs in ocr_worker.OcrWorker) --------------------------

    def ocr_enabled(self, connector_name: str) -> bool:
        """Whether the folder ``connector_name`` has text recognition (OCR) on."""
        return any(c.name == connector_name and c.ocr for c in self.config.connectors)

    def _plan_ocr(
        self, connector: BaseConnector, file_path: str, content_hash: str, pages: list[int]
    ) -> None:
        doc_id = self.db.generate_doc_id(connector.name, file_path)
        self.db.ocr_plan(doc_id, connector.name, file_path, content_hash, pages)
        if pages and self.on_ocr_planned is not None:
            self.on_ocr_planned()

    def _plan_ocr_if_new(
        self, connector: BaseConnector, file_path: str, doc_id: str, content_hash: str
    ) -> None:
        """Plan OCR for an unchanged file that was never checked with this content."""
        state = self.db.ocr_state(doc_id)
        if state is not None and state.content_hash == content_hash:
            return
        if ocr.is_image(file_path):
            pages = [0] if ocr.large_enough(connector.read_file(file_path)) else []
        else:
            pages = ocr.scanned_pages(connector.read_file(file_path))
        self._plan_ocr(connector, file_path, content_hash, pages)

    def _index_image(self, connector: BaseConnector, file_path: str, metadata: Any) -> IndexOutcome:
        """Store an image in a folder with OCR on; its text comes from OCR later.

        Icons and thumbnails (too small to hold readable text) are skipped.
        """
        content = connector.read_file(file_path)
        if not ocr.large_enough(content):
            # Stored as skipped, so the next sync skips it by its hash
            # instead of reading it again.
            logger.debug(f"Image too small for OCR, skipping: {file_path}")
            self.db.upsert_document(
                connector_name=connector.name,
                file_path=file_path,
                file_name=metadata.name,
                file_type=metadata.file_type,
                size_bytes=metadata.size_bytes,
                created_at=metadata.created_at,
                modified_at=metadata.modified_at,
                content_hash=metadata.content_hash,
                status="skipped",
                error_message="Image too small for text recognition",
            )
            self._plan_ocr(connector, file_path, metadata.content_hash, [])
            return IndexOutcome.SKIPPED
        self.db.upsert_document(
            connector_name=connector.name,
            file_path=file_path,
            file_name=metadata.name,
            file_type=metadata.file_type,
            size_bytes=metadata.size_bytes,
            created_at=metadata.created_at,
            modified_at=metadata.modified_at,
            content_hash=metadata.content_hash,
            content_text="",
            status="indexed",
        )
        self._plan_ocr(connector, file_path, metadata.content_hash, [0])
        return IndexOutcome.INDEXED

    def index_connector(
        self,
        connector_name: str,
        force: bool = False,
        progress_callback: Callable[[dict[str, Any]], None] | None = None,
    ) -> dict[str, int]:
        """Index all files from a connector.

        Args:
            connector_name: Name of the connector to index.
            force: If True, re-index all files.
            progress_callback: Optional callback for progress updates.

        Returns:
            Counts for this run: total, indexed, skipped, errors.

        Raises:
            ValueError: unknown connector.
            SyncCancelledError: ``cancel_event`` was set.
            OSError: the connector's folder cannot be listed. The error is
                recorded in the folder's sync status.
        """
        connector = self.connectors.get(connector_name)
        if not connector:
            raise ValueError(f"Unknown connector: {connector_name}")

        self.db.update_sync_status(connector_name, is_syncing=True)
        self._current_progress = self._empty_progress()
        counts = {"total": 0, "indexed": 0, "skipped": 0, "errors": 0}
        count_key = {
            IndexOutcome.INDEXED: "indexed",
            IndexOutcome.SKIPPED: "skipped",
            IndexOutcome.ERROR: "errors",
        }

        try:
            logger.info(f"Scanning files in connector: {connector_name}")
            files = []
            if isinstance(connector, MailConnector):
                from ..mail.sync import AccountSync

                counts = AccountSync(self, connector, force=force).run()
            else:
                files = list(connector.list_files_recursive())
                counts["total"] = self._current_progress["total"] = len(files)
            logger.info(f"Found {counts['total']} files in connector: {connector_name}")

            for file_info in files:
                if self.cancel_event.is_set():
                    raise SyncCancelledError(f"Sync of {connector_name} cancelled")
                outcome = self.index_file(connector, file_info.path, force=force)
                key = count_key[outcome]
                counts[key] += 1
                self.add_progress(key)
                if progress_callback:
                    progress_callback(self._current_progress)

        except SyncCancelledError:
            self.db.update_sync_status(connector_name, is_syncing=False)
            raise
        except Exception as e:
            logger.error(f"Error indexing connector {connector_name}: {e}")
            # Of a database error only its cause ("database or disk is full"), not the SQL.
            problem = str(e.orig) if isinstance(e, DBAPIError) else str(e)
            # What an interrupted run got done; without a listing the old numbers stay.
            total = self._current_progress["total"]
            self.db.update_sync_status(
                connector_name,
                documents_total=total or None,
                documents_indexed=self.db.count_documents(connector_name, status="indexed")
                if total
                else None,
                is_syncing=False,
                error_message=problem,
            )
            raise

        # The folder totals describe the index, not only this run: an
        # unchanged file that failed to parse before is skipped by hash now,
        # but it is still an error document.
        self.db.update_sync_status(
            connector_name,
            last_sync_at=datetime.now(),
            documents_total=counts["total"],
            documents_indexed=self.db.count_documents(connector_name, status="indexed"),
            documents_error=self.db.count_documents(connector_name, status="error"),
            is_syncing=False,
            error_message="",  # clears an error from an earlier run
        )

        logger.info(
            f"Indexed connector {connector_name}: "
            f"{counts['indexed']} indexed, {counts['skipped']} skipped, "
            f"{counts['errors']} errors"
        )
        return counts

    def index_all(self, force: bool = False) -> dict[str, dict[str, Any]]:
        """Index all files from all connectors.

        A connector that fails (for example, its folder is unreachable) gets
        ``{"error": message}`` and the others still run.

        Args:
            force: If True, re-index all files.

        Returns:
            Dictionary mapping connector names to their counts.
        """
        results: dict[str, dict[str, Any]] = {}

        for connector_name in self.connectors:
            try:
                results[connector_name] = self.index_connector(connector_name, force=force)
            except SyncCancelledError:
                raise
            except Exception as e:
                logger.error(f"Error indexing connector {connector_name}: {e}")
                results[connector_name] = {"error": str(e)}

        return results

    def cleanup_deleted_files(self, connector_name: str) -> int:
        """Remove index entries for files that no longer exist.

        Args:
            connector_name: Name of the connector to check.

        Returns:
            Number of documents removed.

        Raises:
            FileNotFoundError: the connector's folder is not reachable. Every
                file would look deleted then, so nothing is removed.
        """
        connector = self.connectors.get(connector_name)
        if not connector:
            raise ValueError(f"Unknown connector: {connector_name}")
        if isinstance(connector, MailConnector):
            from ..mail.client import folder_label

            return self.db.mail_settle(connector_name, folder_label)
        if not connector.is_available():
            raise FileNotFoundError(f"Folder of connector {connector_name} is not reachable")

        # Only ids and paths are needed; loading full rows would pull in the
        # extracted text of every document of the connector.
        indexed = self.db.list_document_paths(connector_name)

        # Images are indexed only for their recognized text: with OCR turned
        # off for the folder, they leave the index.
        drop_images = not self.ocr_enabled(connector_name)
        stale_ids = [
            doc_id
            for doc_id, path in indexed
            if (drop_images and ocr.is_image(path)) or not connector.file_exists(path)
        ]
        if not stale_ids:
            return 0

        removed = self.db.delete_documents(stale_ids)
        logger.info(f"Removed {removed} deleted files from index for connector {connector_name}")
        return removed
