import redis
from rq import Queue

from app.core.config import settings


def get_redis_connection():
    return redis.from_url(settings.REDIS_URL)


def get_pipeline_queue() -> Queue:
    conn = get_redis_connection()
    return Queue("analysis_pipeline", connection=conn)
