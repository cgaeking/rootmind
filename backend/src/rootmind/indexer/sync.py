"""Sync manager for scheduled and manual index synchronization."""

import asyncio
import logging
import os
import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from ..config import AppConfig
from ..connectors.base import BaseConnector
from ..database.repository import DocumentRepository
from .indexer import Indexer, SyncCancelledError
from .ocr_worker import OcrWorker

logger = logging.getLogger(__name__)


class _SyncGuard:
    """The "a sync is running" flag of one database file, shared within the process.

    A config reload replaces the SyncManager while a sync of the old one may
    still run in its worker thread. Keeping the flag per database (not per
    manager) means the new manager sees that sync: ``/status`` reports it,
    and a second sync on the same file is refused instead of running
    concurrently.
    """

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.running = False
        self.indexer: Indexer | None = None  # the indexer of the running sync


_GUARDS: dict[str, _SyncGuard] = {}
_GUARDS_LOCK = threading.Lock()


def _guard_for(db: DocumentRepository) -> _SyncGuard:
    db_path = getattr(db, "db_path", None)
    key = os.path.normcase(str(Path(db_path).resolve())) if db_path else f"object:{id(db)}"
    with _GUARDS_LOCK:
        return _GUARDS.setdefault(key, _SyncGuard())


# How long a deferred scheduled sync waits before it tries again (with re-scans).
SCHEDULED_RETRY_SECONDS = 60


class SyncManager:
    """Runs full and incremental syncs, one at a time per database, and the schedule.

    The sync methods block (file and database I/O); the API runs them in a
    worker thread through :meth:`start_background`.
    """

    def __init__(
        self,
        db: DocumentRepository,
        connectors: dict[str, BaseConnector],
        config: AppConfig,
        indexer: Indexer | None = None,
    ):
        """Initialize the sync manager.

        Args:
            db: Document repository.
            connectors: Dictionary of connectors.
            config: Application configuration.
            indexer: Optional indexer instance (created if not provided).
        """
        self.db = db
        self.connectors = connectors
        self.config = config
        self.indexer = indexer or Indexer(db, connectors, config)
        self._guard = _guard_for(db)
        self._scheduler = None
        # Text recognition in the background; runs while the scheduler runs.
        self.ocr_worker = OcrWorker(db, connectors, config)
        self.indexer.on_ocr_planned = self.ocr_worker.wake
        # The scheduled sync of every folder found another sync running and
        # waits for its retry; re-scans of single folders hold back meanwhile.
        self._scheduled_pending = False

    @property
    def is_running(self) -> bool:
        """True while any sync runs on this database in this process."""
        return self._guard.running

    @property
    def progress(self) -> dict[str, Any]:
        """Progress of the running sync, also when another manager started it."""
        active = self._guard.indexer
        return (active or self.indexer).progress

    @property
    def scheduler(self):
        """The running APScheduler instance, or None."""
        return self._scheduler

    def _try_start(self) -> bool:
        """Atomically check-and-set the running flag. Returns False if already running."""
        with self._guard.lock:
            if self._guard.running:
                return False
            self._guard.running = True
            self._guard.indexer = self.indexer
            self.indexer.cancel_event.clear()
            return True

    def _finish(self) -> None:
        with self._guard.lock:
            self._guard.running = False
            self._guard.indexer = None

    def cancel_running(self) -> None:
        """Ask the sync running on this database to stop before its next file."""
        with self._guard.lock:
            if self._guard.indexer is not None:
                self._guard.indexer.cancel_event.set()

    def _prune_removed_connectors(self) -> None:
        """Drop index data of connectors that are no longer in the config."""
        try:
            self.db.prune_connectors({c.name for c in self.config.connectors})
        except Exception as e:
            logger.error(f"Error pruning removed connectors: {e}")

    def full_sync(self, connector_name: str | None = None) -> dict:
        """Re-index every file (claims the running flag itself).

        Args:
            connector_name: Optional specific connector to sync.

        Returns:
            Sync results dictionary.

        Raises:
            RuntimeError: a sync is already running.
        """
        return self._claim_and_run(full=True, connector_name=connector_name)

    def incremental_sync(self, connector_name: str | None = None) -> dict:
        """Index new and changed files only (claims the running flag itself).

        Files whose content hash is unchanged since the last sync are skipped.

        Args:
            connector_name: Optional specific connector to sync.

        Returns:
            Sync results dictionary.

        Raises:
            RuntimeError: a sync is already running.
        """
        return self._claim_and_run(full=False, connector_name=connector_name)

    def _claim_and_run(self, full: bool, connector_name: str | None) -> dict:
        if not self._try_start():
            raise RuntimeError("Sync already in progress")
        try:
            return self._run_locked(full, connector_name)
        finally:
            self._finish()

    def start_background(self, full: bool = False, connector_name: str | None = None) -> bool:
        """Start a sync in a worker thread and return at once.

        Returns:
            False when a sync is already running on this database.
        """
        if not self._try_start():
            return False

        def work() -> None:
            try:
                self._run_locked(full, connector_name)
            except SyncCancelledError:
                logger.info("Sync cancelled")
            except Exception:
                logger.exception("Background sync failed")
            finally:
                self._finish()

        try:
            threading.Thread(target=work, name="rootmind-sync").start()
        except BaseException:
            self._finish()
            raise
        return True

    def _run_locked(self, full: bool, connector_name: str | None = None) -> dict:
        """Sync body; the caller holds the running flag."""
        start_time = datetime.now()
        self._prune_removed_connectors()
        try:
            self.db.ensure_statistics_index()
        except Exception as e:  # only the statistics stay slow; the next sync tries again
            logger.warning(f"Could not build the statistics index: {e}")

        if connector_name:
            results = {connector_name: self.indexer.index_connector(connector_name, force=full)}
        else:
            results = self.indexer.index_all(force=full)

        for name, counts in results.items():
            if "error" in counts:
                # The folder could not be listed. Keep its index: removing
                # "deleted" files now would remove every file of the folder.
                continue
            try:
                counts["removed"] = self.indexer.cleanup_deleted_files(name)
            except Exception as e:
                logger.error(f"Error cleaning up {name}: {e}")
            if full:
                self.db.update_sync_status(name, last_full_sync_at=datetime.now())

        duration = (datetime.now() - start_time).total_seconds()
        kind = "full" if full else "incremental"
        logger.info(f"{kind.capitalize()} sync completed in {duration:.2f}s")

        return {"type": kind, "duration_seconds": duration, "results": results}

    def get_status(self) -> dict:
        """Get current sync status for all connectors.

        Returns:
            Status dictionary with connector info and counts.
        """
        # A removed folder keeps its row until its index is deleted (in the background).
        configured = {c.name for c in self.config.connectors} | set(self.connectors)
        connector_statuses = {
            status.connector_name: status.to_dict()
            for status in self.db.get_all_sync_statuses()
            if status.connector_name in configured
        }

        # Add connectors without status
        for name in self.connectors:
            if name not in connector_statuses:
                connector_statuses[name] = {
                    "connector_name": name,
                    "last_sync_at": None,
                    "last_full_sync_at": None,
                    "documents_total": 0,
                    "documents_indexed": 0,
                    "documents_error": 0,
                    "is_syncing": False,
                    "error_message": None,
                }

        # The folder's name (the last part of its path) for display; the
        # connector name is an internal key such as "c_users_me_documents".
        from ..tools import folder_names

        names = folder_names(self.config.connectors)
        for name, entry in connector_statuses.items():
            entry["folder_name"] = names.get(name, name)

        return {
            "is_running": self.is_running,
            "connectors": connector_statuses,
            "total_documents": self.db.count_documents(),
            "indexed_documents": self.db.count_documents(status="indexed"),
            "error_documents": self.db.count_documents(status="error"),
        }

    def setup_scheduler(self, loop: asyncio.AbstractEventLoop | None = None) -> None:
        """Set up APScheduler for automatic sync.

        Prefers a fixed interval (config.indexer.sync_interval_hours); falls back
        to the cron schedule (config.indexer.sync_schedule) if no interval is set.
        Runs an initial sync shortly after startup. A folder with
        ``rescan_minutes`` also gets its own job that syncs only that folder
        every so many minutes (network shares, where no change event arrives
        for edits made on other machines).

        Args:
            loop: The event loop the scheduler runs on. Pass the server's main
                loop when calling from a worker thread (e.g. a config reload
                triggered by a sync route); without it, APScheduler looks for
                a running loop in the current thread and fails there.
        """
        self.ocr_worker.start()
        interval_hours = getattr(self.config.indexer, "sync_interval_hours", None)
        schedule = self.config.indexer.sync_schedule

        try:
            from apscheduler.schedulers.asyncio import AsyncIOScheduler
            from apscheduler.triggers.interval import IntervalTrigger

            scheduler = AsyncIOScheduler(event_loop=loop) if loop else AsyncIOScheduler()

            trigger: Any = None
            desc = "no regular sync"
            if interval_hours and interval_hours > 0:
                trigger = IntervalTrigger(hours=interval_hours)
                desc = f"every {interval_hours}h"
            elif schedule and len(schedule.split()) == 5:
                from apscheduler.triggers.cron import CronTrigger

                parts = schedule.split()
                trigger = CronTrigger(
                    minute=parts[0],
                    hour=parts[1],
                    day=parts[2],
                    month=parts[3],
                    day_of_week=parts[4],
                )
                desc = f"cron {schedule}"

            rescans = self.rescan_intervals()
            if trigger is None and not rescans:
                logger.info("No sync interval/schedule configured, skipping scheduler setup")
                return

            if trigger is not None:
                scheduler.add_job(
                    self._scheduled_sync,
                    trigger,
                    id="scheduled_sync",
                    name="Scheduled Index Sync",
                    # Run a first sync ~30s after start so new folders get indexed soon.
                    next_run_time=datetime.now() + timedelta(seconds=30),
                    replace_existing=True,
                )
            for name, minutes in rescans.items():
                scheduler.add_job(
                    self._rescan,
                    IntervalTrigger(minutes=minutes),
                    args=[name],
                    id=f"rescan:{name}",
                    name=f"Re-scan {name}",
                    replace_existing=True,
                )
            scheduler.start()
            self._scheduler = scheduler
            if rescans:
                desc += "; re-scan " + ", ".join(f"{n} every {m} min" for n, m in rescans.items())
            logger.info(
                "Scheduler started: %s%s",
                desc,
                " (initial sync in ~30s)" if trigger is not None else "",
            )

        except ImportError:
            logger.warning("APScheduler not installed, scheduled sync disabled")
        except Exception as e:
            logger.error(f"Error setting up scheduler: {e}")

    def rescan_intervals(self) -> dict[str, int]:
        """``{folder: minutes}`` of the configured folders that set ``rescan_minutes``."""
        intervals = {}
        for connector in self.config.connectors:
            minutes = getattr(connector, "rescan_minutes", None)
            if minutes and connector.name in self.connectors:
                intervals[connector.name] = int(minutes)
        return intervals

    async def _rescan(self, connector_name: str) -> None:
        """Start an incremental sync of one folder, unless a sync is running or due."""
        if self._scheduled_pending:
            logger.info("Re-scan of %s skipped: the scheduled sync goes first", connector_name)
            return
        if self.start_background(connector_name=connector_name):
            logger.info("Re-scan of %s started", connector_name)
        else:
            logger.info("Re-scan of %s skipped: another sync is still running", connector_name)

    async def _scheduled_sync(self) -> None:
        """Start an incremental sync in a worker thread, unless one is running.

        With re-scans configured, a sync that finds another one running is
        retried every :data:`SCHEDULED_RETRY_SECONDS` (and the re-scans wait
        for it): frequent re-scans of one folder must not make the other
        folders miss their scheduled sync again and again.
        """
        logger.info("Starting scheduled sync")
        if self.start_background():
            self._scheduled_pending = False
            return
        if not self.rescan_intervals() or self._scheduler is None:
            logger.info("Scheduled sync skipped: another sync is still running")
            return
        self._scheduled_pending = True
        logger.info(
            "Scheduled sync deferred: another sync is still running; retrying in %d s",
            SCHEDULED_RETRY_SECONDS,
        )
        self._scheduler.add_job(
            self._scheduled_sync,
            "date",
            run_date=datetime.now() + timedelta(seconds=SCHEDULED_RETRY_SECONDS),
            id="scheduled_sync_retry",
            name="Scheduled Index Sync (retry)",
            replace_existing=True,
        )

    def shutdown_scheduler(self) -> None:
        """Shut down the scheduler if running, and the OCR worker."""
        self.ocr_worker.stop()
        if self._scheduler:
            self._scheduler.shutdown()
            self._scheduler = None
            logger.info("Scheduler shutdown")
