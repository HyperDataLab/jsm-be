from enum import StrEnum


class JobStatus(StrEnum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class ArticleStatus(StrEnum):
    HARVESTED = "HARVESTED"
    FETCHED = "FETCHED"
    PARSED = "PARSED"
    NORMALIZED = "NORMALIZED"
    FAILED = "FAILED"
