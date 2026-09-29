from app.core.config import settings
from app.core.database import get_session_factory
from app.pipeline.sqlite_queue import SQLitePipelineQueue


def get_redis_connection():
    import redis

    return redis.from_url(settings.REDIS_URL)


def get_pipeline_queue():
    profile = getattr(settings, "RUNTIME_PROFILE", "server")
    profile = getattr(profile, "value", profile)
    if str(profile).lower() == "desktop":
        return SQLitePipelineQueue(get_session_factory())
    from rq import Queue

    conn = get_redis_connection()
    return Queue("analysis_pipeline", connection=conn)


def get_local_pipeline_queue() -> SQLitePipelineQueue:
    return SQLitePipelineQueue(get_session_factory())
