"""Pydantic schemas for Rhetorical Move Classification API."""

from typing import Dict, List, Optional
from pydantic import BaseModel, Field


class SinglePredictionRequest(BaseModel):
    """Request schema for predicting a single sentence."""
    text: str = Field(
        ...,
        min_length=1,
        description="The scientific sentence to classify.",
        examples=["We propose a novel deep learning framework to evaluate journal publication trends."]
    )


class BatchPredictionRequest(BaseModel):
    """Request schema for batch predicting multiple sentences."""
    sentences: List[str] = Field(
        ...,
        min_length=1,
        description="List of academic sentences to classify.",
        examples=[
            [
                "Deep neural networks have achieved remarkable success in various domains.",
                "However, understanding their internal decision-making process remains challenging.",
                "In this paper, we introduce an explainable attribution method.",
                "The experimental results demonstrate a 15% increase in interpretability."
            ]
        ]
    )


class MoveCandidate(BaseModel):
    """Candidate move with probability."""
    move: str = Field(..., description="Rhetorical move label name.")
    probability: float = Field(..., description="Estimated probability (0.0 to 1.0).")


class MovePredictionResult(BaseModel):
    """Prediction result for an individual sentence."""
    text: str = Field(..., description="Original sentence text.")
    predicted_move: str = Field(..., description="Top predicted rhetorical move.")
    confidence: float = Field(..., description="Prediction probability of top predicted move.")
    is_low_confidence: bool = Field(
        ...,
        description="True if confidence is below safety threshold (< 0.40), suggesting manual review."
    )
    top_candidates: List[MoveCandidate] = Field(
        ...,
        description="Top-3 candidate rhetorical moves ordered by probability."
    )
    all_probabilities: Dict[str, float] = Field(
        ...,
        description="Full probability distribution across all 11 rhetorical move classes."
    )


class BatchPredictionResult(BaseModel):
    """Prediction result for batch requests."""
    total: int = Field(..., description="Total sentences processed.")
    predictions: List[MovePredictionResult] = Field(..., description="Prediction details for each sentence.")


class ModelInfoResponse(BaseModel):
    """Metadata and capabilities of the loaded rhetorical move model."""
    model_version: str
    model_type: str
    feature_type: str
    classes: List[str]
    vocabulary_size: int
    training_samples: int
    training_timestamp: str
    status: str
