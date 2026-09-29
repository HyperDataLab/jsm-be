"""Small transactional queue implementation for the desktop profile."""

import socket
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.pipeline.queue_models import PipelineQueueItem, QueueItemStatus


class SQLitePipelineQueue:
    """Persisted queue with a lease/fencing generation for one local worker."""

    def __init__(self, session_factory, lease_seconds: int = 120, owner: str | None = None):
        self.session_factory = session_factory
        self.lease_seconds = lease_seconds
        self.owner = owner or f"{socket.gethostname()}:{uuid.uuid4()}"

    def enqueue_in_session(self, db: Session, job_id: str) -> PipelineQueueItem:
        """Insert queue intent in the caller's transaction, idempotently."""
        item = db.scalar(select(PipelineQueueItem).where(PipelineQueueItem.job_id == job_id))
        if item is None:
            item = PipelineQueueItem(job_id=job_id)
            db.add(item)
            db.flush()
        elif item.status in (QueueItemStatus.FAILED, QueueItemStatus.COMPLETED):
            item.status = QueueItemStatus.PENDING
            item.last_error = None
            item.available_at = datetime.now(UTC)
            item.lease_owner = None
            item.lease_until = None
            item.lease_generation += 1
        return item

    def reconcile(self, db: Session) -> int:
        """Make committed PENDING jobs claimable after an API/worker crash."""
        now = datetime.now(UTC)
        stale = db.scalars(
            select(PipelineQueueItem).where(
                PipelineQueueItem.status == QueueItemStatus.RUNNING,
                PipelineQueueItem.lease_until.is_not(None),
                PipelineQueueItem.lease_until < now,
            )
        ).all()
        for item in stale:
            item.status = QueueItemStatus.PENDING
            item.lease_owner = None
            item.lease_until = None
            item.available_at = now
        db.commit()
        return len(stale)

    def claim(self) -> tuple[str, int] | None:
        """Atomically claim one available item and return job id + fence."""
        db = self.session_factory()
        try:
            now = datetime.now(UTC)
            item = db.scalar(
                select(PipelineQueueItem)
                .where(
                    PipelineQueueItem.status == QueueItemStatus.PENDING,
                    PipelineQueueItem.available_at <= now,
                )
                .order_by(PipelineQueueItem.created_at.asc())
            )
            if item is None:
                db.rollback()
                return None
            next_generation = item.lease_generation + 1
            result = db.execute(
                update(PipelineQueueItem)
                .where(
                    PipelineQueueItem.id == item.id,
                    PipelineQueueItem.status == QueueItemStatus.PENDING,
                )
                .values(
                    status=QueueItemStatus.RUNNING,
                    attempts=PipelineQueueItem.attempts + 1,
                    lease_owner=self.owner,
                    lease_generation=next_generation,
                    lease_until=now + timedelta(seconds=self.lease_seconds),
                )
            )
            if result.rowcount != 1:
                db.rollback()
                return None
            db.commit()
            return item.job_id, next_generation
        finally:
            db.close()

    def heartbeat(self, job_id: str, generation: int) -> bool:
        db = self.session_factory()
        try:
            deadline = datetime.now(UTC) + timedelta(seconds=self.lease_seconds)
            result = db.execute(
                update(PipelineQueueItem)
                .where(
                    PipelineQueueItem.job_id == job_id,
                    PipelineQueueItem.status == QueueItemStatus.RUNNING,
                    PipelineQueueItem.lease_owner == self.owner,
                    PipelineQueueItem.lease_generation == generation,
                )
                .values(lease_until=deadline)
            )
            db.commit()
            return result.rowcount == 1
        finally:
            db.close()

    def complete(self, job_id: str, generation: int) -> bool:
        return self._finish(job_id, generation, QueueItemStatus.COMPLETED, None)

    def fail(self, job_id: str, generation: int, error: str) -> bool:
        return self._finish(job_id, generation, QueueItemStatus.FAILED, error)

    def _finish(self, job_id: str, generation: int, status: str, error: str | None) -> bool:
        db = self.session_factory()
        try:
            result = db.execute(
                update(PipelineQueueItem)
                .where(
                    PipelineQueueItem.job_id == job_id,
                    PipelineQueueItem.status == QueueItemStatus.RUNNING,
                    PipelineQueueItem.lease_owner == self.owner,
                    PipelineQueueItem.lease_generation == generation,
                )
                .values(
                    status=status,
                    lease_owner=None,
                    lease_until=None,
                    last_error=error,
                )
            )
            db.commit()
            return result.rowcount == 1
        finally:
            db.close()
