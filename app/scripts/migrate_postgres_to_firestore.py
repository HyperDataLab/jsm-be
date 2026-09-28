from __future__ import annotations

import logging
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from typing import Any

from sqlalchemy import select

from app.core.database import get_session_factory
from app.core.firebase import get_firestore_client
from app.modules.journals.models import (
    AnalysisJob,
    JobArticle,
    Journal,
    JournalConfiguration,
)
from app.modules.student.models import ManuscriptEvaluation
from app.modules.users.models import User

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("migration")


def serialize_val(val: Any) -> Any:
    """Format dates, UUIDs, or Enums for Firestore."""
    if val is None:
        return None
    if isinstance(val, datetime):
        return val.isoformat()
    if hasattr(val, "value"):  # Enum
        return val.value
    if hasattr(val, "hex"):  # UUID
        return str(val)
    return val


def migrate_simple_collection(
    db_session,
    firestore_db,
    model_class,
    collection_name: str,
    id_field: str = "id",
) -> int:
    logger.info(
        "Migrating table %s to Firestore collection '%s'...",
        model_class.__tablename__,
        collection_name,
    )
    stmt = select(model_class)
    records = list(db_session.scalars(stmt).all())
    total = len(records)
    logger.info("Found %d records to migrate for %s", total, collection_name)

    if not records:
        return 0

    batch = firestore_db.batch()
    for obj in records:
        doc_id = str(getattr(obj, id_field))
        data = {col.name: serialize_val(getattr(obj, col.name)) for col in obj.__table__.columns}
        doc_ref = firestore_db.collection(collection_name).document(doc_id)
        batch.set(doc_ref, data)

    batch.commit()
    logger.info("Committed %d records to '%s'", total, collection_name)
    return total


def migrate_articles_concurrently(db_session, firestore_db, max_workers: int = 12) -> int:
    logger.info("Migrating table job_articles to Firestore collection 'job_articles'...")
    stmt = select(JobArticle)
    records = list(db_session.scalars(stmt).all())
    total = len(records)
    logger.info("Found %d records for job_articles", total)

    if not records:
        return 0

    # Extract payloads to release DB connection memory
    payloads = []
    for obj in records:
        doc_id = str(obj.id)
        data = {col.name: serialize_val(getattr(obj, col.name)) for col in obj.__table__.columns}
        payloads.append((doc_id, data))

    del records

    counter_lock = threading.Lock()
    completed_count = 0

    def write_single_article(doc_id: str, data: dict):
        nonlocal completed_count
        import json

        fitted_data = dict(data)
        data_str = json.dumps(fitted_data)
        if len(data_str) > 850_000:
            if "parsed_data" in fitted_data and isinstance(fitted_data["parsed_data"], dict):
                p_sections = fitted_data["parsed_data"].get("sections", [])
                if isinstance(p_sections, list) and len(p_sections) > 25:
                    fitted_data["parsed_data"] = {
                        "sections": p_sections[:25],
                        "_truncated": True,
                        "_total_sections": len(p_sections),
                    }
            data_str = json.dumps(fitted_data)
            if (
                len(data_str) > 850_000
                and "normalized_data" in fitted_data
                and isinstance(fitted_data["normalized_data"], dict)
            ):
                n_sections = fitted_data["normalized_data"].get("sections", [])
                if isinstance(n_sections, list) and len(n_sections) > 25:
                    fitted_data["normalized_data"] = {
                        "sections": n_sections[:25],
                        "_truncated": True,
                        "_total_sections": len(n_sections),
                    }

        ref = firestore_db.collection("job_articles").document(doc_id)
        for attempt in range(3):
            try:
                ref.set(fitted_data)
                break
            except Exception:
                if attempt == 2:
                    raise
                import time

                time.sleep(1)

        with counter_lock:
            completed_count += 1
            if completed_count % 250 == 0 or completed_count == total:
                logger.info("Wrote %d/%d articles to Firestore", completed_count, total)

    logger.info("Uploading %d articles with %d concurrent threads...", total, max_workers)
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = [executor.submit(write_single_article, doc_id, data) for doc_id, data in payloads]
        for f in as_completed(futures):
            f.result()

    logger.info("Successfully finished uploading all %d articles to Firestore!", total)
    return total


def run_full_migration():
    logger.info("=== STARTING POSTGRESQL TO FIRESTORE MIGRATION ===")
    firestore_db = get_firestore_client()
    logger.info("Connected to Firestore project: %s", firestore_db.project)

    session_factory = get_session_factory()
    with session_factory() as db:
        u_count = migrate_simple_collection(db, firestore_db, User, "users")
        j_count = migrate_simple_collection(db, firestore_db, Journal, "journals")
        c_count = migrate_simple_collection(
            db, firestore_db, JournalConfiguration, "journal_configurations"
        )
        job_count = migrate_simple_collection(db, firestore_db, AnalysisJob, "analysis_jobs")
        e_count = migrate_simple_collection(
            db, firestore_db, ManuscriptEvaluation, "manuscript_evaluations"
        )
        a_count = migrate_articles_concurrently(db, firestore_db, max_workers=12)

    logger.info("=== MIGRATION SUMMARY ===")
    logger.info("users:                  %d", u_count)
    logger.info("journals:               %d", j_count)
    logger.info("journal_configurations: %d", c_count)
    logger.info("analysis_jobs:          %d", job_count)
    logger.info("manuscript_evaluations: %d", e_count)
    logger.info("job_articles:           %d", a_count)
    logger.info("=== MIGRATION COMPLETE! ALL DATA IS LIVE IN FIRESTORE! ===")


if __name__ == "__main__":
    run_full_migration()
