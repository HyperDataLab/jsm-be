from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.database import Base
from app.pipeline.queue_models import PipelineQueueItem, QueueItemStatus
from app.pipeline.sqlite_queue import SQLitePipelineQueue


def test_sqlite_queue_claim_is_fenced_and_idempotent():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine, tables=[PipelineQueueItem.__table__])
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)
    queue = SQLitePipelineQueue(session_factory, lease_seconds=30, owner="test-worker")

    with session_factory() as db:
        queue.enqueue_in_session(db, "job-1")
        queue.enqueue_in_session(db, "job-1")
        db.commit()

    claimed = queue.claim()
    assert claimed is not None
    job_id, generation = claimed
    assert job_id == "job-1"
    assert queue.claim() is None
    assert queue.heartbeat(job_id, generation) is True
    assert queue.complete(job_id, generation) is True
    assert queue.complete(job_id, generation) is False

    with session_factory() as db:
        item = db.query(PipelineQueueItem).one()
        assert item.status == QueueItemStatus.COMPLETED
        assert item.attempts == 1
