"""FastAPI Router for Rhetorical Move Classification API."""

from fastapi import APIRouter, HTTPException, status

from app.common.responses.response import SuccessResponse
from app.core.offline import ensure_openalex_available
from app.modules.rhetorical_moves.schemas import (
    BatchPredictionRequest,
    BatchPredictionResult,
    ModelInfoResponse,
    MovePredictionResult,
    SinglePredictionRequest,
)
from app.modules.rhetorical_moves.service import RhetoricalMoveService

router = APIRouter(prefix="/rhetorical-moves", tags=["Rhetorical Move AI Classifier"])


@router.post(
    "/predict",
    response_model=SuccessResponse[MovePredictionResult],
    summary="Predict Rhetorical Move for a single sentence",
    description="Classifies an individual academic sentence into one of 11 rhetorical move taxonomy categories.",
)
def predict_single_sentence(
    request: SinglePredictionRequest,
) -> SuccessResponse[MovePredictionResult]:
    ensure_openalex_available()
    try:
        service = RhetoricalMoveService.get_instance()
        result = service.predict_single(request.text)
        return SuccessResponse(data=result, message="Successfully predicted rhetorical move.")
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Prediction error: {str(exc)}",
        ) from exc


@router.post(
    "/predict-batch",
    response_model=SuccessResponse[BatchPredictionResult],
    summary="Batch predict Rhetorical Moves for multiple sentences",
    description="Vectorizes and classifies a batch of sentences simultaneously for high throughput.",
)
def predict_batch_sentences(
    request: BatchPredictionRequest,
) -> SuccessResponse[BatchPredictionResult]:
    ensure_openalex_available()
    if not request.sentences:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The 'sentences' list must not be empty.",
        )
    try:
        service = RhetoricalMoveService.get_instance()
        result = service.predict_batch(request.sentences)
        return SuccessResponse(
            data=result, message=f"Successfully predicted {result.total} sentences."
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Batch prediction error: {str(exc)}",
        ) from exc


@router.get(
    "/info",
    response_model=SuccessResponse[ModelInfoResponse],
    summary="Get Rhetorical Move Model Info and Taxonomy Classes",
    description="Returns metadata about the active ML model, including supported categories, vocabulary, and training specifications.",
)
def get_model_info() -> SuccessResponse[ModelInfoResponse]:
    try:
        service = RhetoricalMoveService.get_instance()
        info = service.get_model_info()
        return SuccessResponse(data=info, message="Model metadata retrieved successfully.")
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to retrieve model info: {str(exc)}",
        ) from exc
