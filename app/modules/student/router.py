import json
from typing import Any

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import StreamingResponse

from app.common.responses.response import SuccessResponse
from app.core.dependencies import get_current_user, get_optional_current_user
from app.core.offline import ensure_openalex_available
from app.db.repositories.base import FirestoreDocument
from app.db.repositories.journal_config_repo import journal_config_repo
from app.db.repositories.journal_repo import journal_repo
from app.modules.student.schemas import (
    EvaluationDetailSchema,
    EvaluationHistoryResponseSchema,
    JournalRecommendationResponseSchema,
    ManuscriptCheckResultResponse,
)
from app.modules.student.service import StudentManuscriptService

router = APIRouter(prefix="/student", tags=["Student Manuscript Checker"])


@router.get("/available-journals", response_model=SuccessResponse[list[dict]])
def get_available_journals():
    """
    Get list of journals that have been configured.
    Used by the student manuscript checker to populate the target journal dropdown.
    """
    all_configs = [
        c for c in journal_config_repo.collection.stream() if c.to_dict().get("is_active")
    ]

    result = []
    seen_ids = set()
    for cfg in all_configs:
        cfg_dict = cfg.to_dict()
        j_id = str(cfg_dict.get("journal_id"))
        if j_id in seen_ids:
            continue

        j = journal_repo.get_by_id(j_id)
        if not j:
            continue

        seen_ids.add(j_id)
        result.append(
            {
                "id": j_id,
                "title": j.title,
                "openalex_id": j.openalex_id,
                "domain": j.field or cfg_dict.get("domain"),
                "issn_l": j.issn_l,
            }
        )

    return SuccessResponse(data=result, message="Retrieved available configured journals.")


@router.post("/manuscript/check", response_model=SuccessResponse[ManuscriptCheckResultResponse])
async def check_student_manuscript(
    file: UploadFile = File(...),
    target_journal_id: str = Form(...),
    include_exemplars: str = Form(default="true"),
    current_user: FirestoreDocument | None = Depends(get_optional_current_user),
):
    """
    Check student manuscript against target journal style profile.
    Saves a persistent evaluation result snapshot if user is authenticated.
    """
    ensure_openalex_available()
    file_bytes = await file.read()
    is_include_exemplars = str(include_exemplars).strip().lower() in ("true", "1", "yes")

    result = StudentManuscriptService.check_manuscript(
        file_bytes=file_bytes,
        filename=file.filename or "manuscript.txt",
        target_journal_id=target_journal_id,
        include_exemplars=is_include_exemplars,
        user_id=str(current_user.id) if current_user else None,
    )

    return SuccessResponse(data=result, message="Manuscript checked successfully.")


@router.post("/manuscript/check-stream")
async def check_student_manuscript_stream(
    file: UploadFile = File(...),
    target_journal_id: str = Form(...),
    include_exemplars: str = Form(default="true"),
    current_user: FirestoreDocument | None = Depends(get_optional_current_user),
):
    """
    Check student manuscript and yield Server-Sent Events (SSE) for pipeline progress.
    Saves a persistent evaluation result snapshot if user is authenticated.
    """
    ensure_openalex_available()
    file_bytes = await file.read()
    is_include_exemplars = str(include_exemplars).strip().lower() in ("true", "1", "yes")
    user_id = str(current_user.id) if current_user else None

    def event_generator():
        for event in StudentManuscriptService.check_manuscript_stream(
            file_bytes=file_bytes,
            filename=file.filename or "manuscript.txt",
            target_journal_id=target_journal_id,
            include_exemplars=is_include_exemplars,
            user_id=user_id,
        ):
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post(
    "/manuscript/recommend", response_model=SuccessResponse[JournalRecommendationResponseSchema]
)
async def recommend_journals_for_manuscript(
    file: UploadFile | None = File(None),
    evaluation_id: str | None = Form(None),
    current_user: FirestoreDocument | None = Depends(get_optional_current_user),
):
    """
    Recommend target journals based on a manuscript's style profile.
    Accepts EITHER a new manuscript file OR an existing evaluation_id to reuse its parsed profile.
    """
    file_bytes = await file.read() if file else None
    filename = file.filename if file else None
    user_id = str(current_user.id) if current_user else None

    result = StudentManuscriptService.recommend_journals(
        file_bytes=file_bytes,
        filename=filename,
        evaluation_id=evaluation_id,
        user_id=user_id,
    )

    return SuccessResponse(data=result, message="Journal recommendations generated.")


@router.get("/evaluations", response_model=SuccessResponse[EvaluationHistoryResponseSchema])
@router.get("/evaluations/history", response_model=SuccessResponse[EvaluationHistoryResponseSchema])
def list_evaluations_history(
    page: int = Query(1, ge=1),
    limit: int = Query(10, ge=1, le=100),
    sort: str = Query("newest", description="newest, oldest, score_desc, score_asc"),
    journal: str | None = Query(None, description="Filter by journal name"),
    compatibility: str | None = Query(None, description="Filter by compatibility level"),
    search: str | None = Query(None, description="Search in file name or journal name"),
    current_user: FirestoreDocument = Depends(get_current_user),
):
    """
    List manuscript evaluation history for the current authenticated user.
    """
    data = StudentManuscriptService.list_evaluations(
        user_id=str(current_user.id),
        page=page,
        limit=limit,
        sort=sort,
        journal=journal,
        compatibility=compatibility,
        search=search,
    )
    return SuccessResponse(data=data, message="Retrieved evaluation history.")


@router.get("/evaluations/stats", response_model=SuccessResponse[dict[str, Any]])
def get_evaluations_stats(
    current_user: FirestoreDocument = Depends(get_current_user),
):
    """
    Get aggregated statistics for the current user's evaluations.
    """
    stats = StudentManuscriptService.get_evaluation_stats(user_id=str(current_user.id))
    return SuccessResponse(data=stats, message="Retrieved evaluation stats.")


@router.get("/evaluations/{evaluation_id}", response_model=SuccessResponse[EvaluationDetailSchema])
def get_evaluation_detail(
    evaluation_id: str,
    current_user: FirestoreDocument = Depends(get_current_user),
):
    """
    Retrieve full details of a specific evaluation snapshot.
    """
    eval_doc = StudentManuscriptService.get_evaluation_detail(
        evaluation_id=evaluation_id,
        user_id=str(current_user.id),
    )
    return SuccessResponse(data=eval_doc.to_dict(), message="Retrieved evaluation details.")


@router.delete("/evaluations/{evaluation_id}", response_model=SuccessResponse[None])
def delete_evaluation(
    evaluation_id: str,
    current_user: FirestoreDocument = Depends(get_current_user),
):
    """
    Delete a specific evaluation from history.
    """
    StudentManuscriptService.delete_evaluation(
        evaluation_id=evaluation_id,
        user_id=str(current_user.id),
    )
    return SuccessResponse(data=None, message="Xóa bản đánh giá thành công.")


@router.post(
    "/recommendations", response_model=SuccessResponse[JournalRecommendationResponseSchema]
)
async def get_journal_recommendations(
    file: UploadFile | None = File(None),
    evaluation_id: str | None = Form(None),
    current_user: FirestoreDocument | None = Depends(get_optional_current_user),
):
    """
    Generate ranked journal recommendations strictly against journals available in our database.
    Can either parse a new uploaded manuscript file or reuse features from a previous evaluation.
    """
    ensure_openalex_available()
    file_bytes = None
    filename = None
    if file:
        file_bytes = await file.read()
        filename = file.filename

    result = StudentManuscriptService.recommend_journals(
        file_bytes=file_bytes,
        filename=filename,
        evaluation_id=evaluation_id,
        user_id=str(current_user.id) if current_user else None,
    )

    return SuccessResponse(data=result, message="Gợi ý tạp chí phù hợp đã được tạo thành công.")
