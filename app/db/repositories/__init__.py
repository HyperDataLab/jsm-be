"""Data repositories for the JSM PostgreSQL backend."""

from app.db.repositories.evaluation_repo import evaluation_repo
from app.db.repositories.job_article_repo import job_article_repo
from app.db.repositories.job_repo import job_repo
from app.db.repositories.journal_config_repo import journal_config_repo
from app.db.repositories.journal_repo import journal_repo
from app.db.repositories.user_repo import user_repo

__all__ = [
    "evaluation_repo",
    "job_article_repo",
    "job_repo",
    "journal_config_repo",
    "journal_repo",
    "user_repo",
]
