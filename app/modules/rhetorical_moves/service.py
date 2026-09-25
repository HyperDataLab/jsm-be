"""Service layer for loading and inferencing the Rhetorical Move AI Model."""

import json
import logging
from pathlib import Path
from threading import Lock
from typing import Any, Optional

import joblib

from app.modules.rhetorical_moves.schemas import (
    BatchPredictionResult,
    ModelInfoResponse,
    MoveCandidate,
    MovePredictionResult,
)

logger = logging.getLogger("rhetorical_move_service")

# Low confidence threshold: below 0.40 flag as is_low_confidence
LOW_CONFIDENCE_THRESHOLD = 0.40


class RhetoricalMoveService:
    """Singleton service to load, cache, and perform inference using the trained Rhetorical Move Model."""

    _instance: Optional["RhetoricalMoveService"] = None
    _lock: Lock = Lock()

    def __init__(self, model_dir: Path | None = None):
        if model_dir is None:
            # Default location inside the project: app/core/ai_models/rhetorical_model
            model_dir = (
                Path(__file__).resolve().parent.parent.parent
                / "core"
                / "ai_models"
                / "rhetorical_model"
            )

        self.model_dir = Path(model_dir)
        self.classifier: Any = None
        self.vectorizer: Any = None
        self.label_encoder: Any = None
        self.metadata: dict[str, Any] = {}
        self.classes: list[str] = []
        self._is_loaded = False

    @classmethod
    def get_instance(cls, model_dir: Path | None = None) -> "RhetoricalMoveService":
        """Thread-safe singleton getter."""
        with cls._lock:
            if cls._instance is None:
                cls._instance = cls(model_dir=model_dir)
                cls._instance.load_model()
            return cls._instance

    def load_model(self) -> None:
        """Loads model artifacts from disk into RAM."""
        if self._is_loaded:
            return

        clf_path = self.model_dir / "classifier_final.joblib"
        vec_path = self.model_dir / "tfidf_vectorizer_final.joblib"
        le_path = self.model_dir / "label_encoder_final.joblib"
        meta_path = self.model_dir / "model_metadata_final.json"

        if not clf_path.exists() or not vec_path.exists() or not le_path.exists():
            raise FileNotFoundError(
                f"Missing model artifact(s) in {self.model_dir}. Ensure classifier_final.joblib, "
                "tfidf_vectorizer_final.joblib, and label_encoder_final.joblib are present."
            )

        logger.info(f"Loading Rhetorical Move model artifacts from: {self.model_dir}")
        self.classifier = joblib.load(clf_path)
        self.vectorizer = joblib.load(vec_path)
        self.label_encoder = joblib.load(le_path)

        if meta_path.exists():
            with open(meta_path, encoding="utf-8") as f:
                self.metadata = json.load(f)
        else:
            self.metadata = {}

        if self.label_encoder is not None and hasattr(self.label_encoder, "classes_"):
            self.classes = list(self.label_encoder.classes_)
        else:
            self.classes = []
        self._is_loaded = True
        logger.info(f"Rhetorical Move model loaded successfully with {len(self.classes)} classes.")

    def predict_single(self, text: str) -> MovePredictionResult:
        """Predicts the rhetorical move for a single sentence."""
        results = self.predict_batch([text])
        return results.predictions[0]

    def predict_batch(self, sentences: list[str]) -> BatchPredictionResult:
        """Batch predicts rhetorical moves for a list of sentences efficiently."""
        if not self._is_loaded:
            self.load_model()

        if not sentences:
            return BatchPredictionResult(total=0, predictions=[])

        if self.vectorizer is None or self.classifier is None:
            raise RuntimeError("Rhetorical model is not properly initialized.")

        # Pre-clean inputs: strip whitespace, fallback for empty inputs
        cleaned_sentences = [s.strip() if isinstance(s, str) else "" for s in sentences]
        fallback_texts = [s if s else "empty sentence" for s in cleaned_sentences]

        # Vectorize
        features = self.vectorizer.transform(fallback_texts)

        # Predict probabilities
        probabilities_matrix = self.classifier.predict_proba(features)

        predictions: list[MovePredictionResult] = []

        for original_text, probs in zip(cleaned_sentences, probabilities_matrix, strict=False):
            prob_dict = {
                cls_name: round(float(prob), 4)
                for cls_name, prob in zip(self.classes, probs, strict=False)
            }

            # Sort candidate classes by probability descending
            sorted_candidates = sorted(prob_dict.items(), key=lambda item: item[1], reverse=True)

            top_move, top_conf = sorted_candidates[0]
            is_low_conf = top_conf < LOW_CONFIDENCE_THRESHOLD

            top_3 = [
                MoveCandidate(move=move, probability=conf) for move, conf in sorted_candidates[:3]
            ]

            predictions.append(
                MovePredictionResult(
                    text=original_text,
                    predicted_move=top_move,
                    confidence=top_conf,
                    is_low_confidence=is_low_conf,
                    top_candidates=top_3,
                    all_probabilities=prob_dict,
                )
            )

        return BatchPredictionResult(
            total=len(predictions),
            predictions=predictions,
        )

    def get_model_info(self) -> ModelInfoResponse:
        """Returns details about the model architecture and configuration."""
        if not self._is_loaded:
            self.load_model()

        vocab = getattr(self.vectorizer, "vocabulary_", None)
        vocab_size = len(vocab) if vocab is not None else self.metadata.get("vocabulary_size", 0)

        return ModelInfoResponse(
            model_version=self.metadata.get("model_version", "final_candidate_v2"),
            model_type=self.metadata.get("model_type", "LogisticRegression"),
            feature_type=self.metadata.get("feature_type", "Word+Char N-gram TF-IDF"),
            classes=self.classes,
            vocabulary_size=vocab_size,
            training_samples=self.metadata.get("training_samples", 6723),
            training_timestamp=self.metadata.get("training_timestamp", "2026-09-25"),
            status="READY",
        )
