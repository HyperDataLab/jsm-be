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
        creds_path = Path(settings.FIREBASE_CREDENTIALS_PATH)
        if not creds_path.is_absolute():
            # Resolve relative to project root
            project_root = Path(__file__).resolve().parents[2]
            creds_path = project_root / settings.FIREBASE_CREDENTIALS_PATH

        if not creds_path.exists():
            raise FileNotFoundError(
                f"Firebase credentials file not found at '{creds_path}'. "
                "Please go to Firebase Console -> Project Settings -> Service accounts -> "
                f"'Generate new private key' and save the JSON file to '{creds_path}'."
            )

        logger.info("Initializing Firebase Admin SDK with credentials: %s", creds_path)
        cred = credentials.Certificate(str(creds_path))
        firebase_admin.initialize_app(
            cred,
            options={"projectId": settings.FIREBASE_PROJECT_ID},
        )

    _firestore_client = firestore.client()
    return _firestore_client
