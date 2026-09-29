from __future__ import annotations

import logging
from pathlib import Path

import firebase_admin
from firebase_admin import credentials, firestore
from google.cloud.firestore import Client as FirestoreClient

from app.core.config import settings

logger = logging.getLogger("app.core.firebase")

_firestore_client: FirestoreClient | None = None


def get_firestore_client() -> FirestoreClient:
    """Initialize Firebase Admin SDK and return singleton Firestore Client."""
    global _firestore_client
    if _firestore_client is not None:
        return _firestore_client

    # Check if Firebase is already initialized
    if not firebase_admin._apps:
        cred = None
        if settings.FIREBASE_CREDENTIALS_JSON:
            import json

            try:
                cred_dict = json.loads(settings.FIREBASE_CREDENTIALS_JSON)
                cred = credentials.Certificate(cred_dict)
                logger.info(
                    "Initializing Firebase Admin SDK with credentials from FIREBASE_CREDENTIALS_JSON"
                )
            except Exception as e:
                logger.error("Failed to parse FIREBASE_CREDENTIALS_JSON: %s", e)

        if not cred:
            creds_path = Path(settings.FIREBASE_CREDENTIALS_PATH)
            if not creds_path.is_absolute():
                # Resolve relative to project root
                project_root = Path(__file__).resolve().parents[2]
                creds_path = project_root / settings.FIREBASE_CREDENTIALS_PATH

            if not creds_path.exists():
                raise FileNotFoundError(
                    f"Firebase credentials not found. Either provide FIREBASE_CREDENTIALS_JSON in .env "
                    f"or place '{settings.FIREBASE_CREDENTIALS_PATH}' at '{creds_path}'."
                )

            logger.info("Initializing Firebase Admin SDK with credentials file: %s", creds_path)
            cred = credentials.Certificate(str(creds_path))

        firebase_admin.initialize_app(
            cred,
            options={"projectId": settings.FIREBASE_PROJECT_ID},
        )

    _firestore_client = firestore.client()
    return _firestore_client
