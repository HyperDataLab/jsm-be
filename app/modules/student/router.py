import json
import uuid

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.common.responses.response import SuccessResponse
from app.core.database import get_db
from app.core.dependencies import get_current_user, get_optional_current_user
from app.core.offline import ensure_openalex_available
from app.modules.student.schemas import (
    EvaluationDetailSchema,
    EvaluationHistoryResponseSchema,
    JournalRecommendationResponseSchema,
    ManuscriptCheckResultResponse,
)
from app.modules.student.service import StudentManuscriptService
from app.modules.users.models import User

router = APIRouter(prefix="/student", tags=["Student Manuscript Checker"])


@router.get("/available-journals", response_model=SuccessResponse[list[dict]])
def get_available_journals(db: Session = Depends(get_db)):
    """
    Get list of journals that have been configured.
    Used by the student manuscript checker to populate the target journal dropdown.
    """
    from app.modules.journals.models import Journal, JournalConfiguration

    # Query journals that have an active configuration
    rows = (
        db.query(Journal, JournalConfiguration)
        .join(JournalConfiguration, Journal.id == JournalConfiguration.journal_id)
        .filter(JournalConfiguration.is_active.is_(True))
        .all()
    )

    result = []
    seen_ids = set()
    for j, cfg in rows:
        j_id = str(j.id)
        if j_id in seen_ids:
            continue
        seen_ids.add(j_id)
        result.append(
            {
                "id": j_id,
                "title": j.title,
                "openalex_id": j.openalex_id,
                "domain": j.field or cfg.domain,
                "issn_l": j.issn_l,
            }
        )

    return SuccessResponse(data=result, message="Retrieved available configured journals.")


@router.post("/manuscript/check", response_model=SuccessResponse[ManuscriptCheckResultResponse])
async def check_student_manuscript(
    file: UploadFile = File(...),
    target_journal_id: str = Form(...),
    include_exemplars: str = Form(default="true"),
    current_user: User | None = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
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
        db=db,
        user_id=current_user.id if current_user else None,
    )

    return SuccessResponse(data=result, message="Manuscript checked successfully.")


@router.post("/manuscript/check-stream")
async def check_student_manuscript_stream(
    file: UploadFile = File(...),
    target_journal_id: str = Form(...),
    include_exemplars: str = Form(default="true"),
    current_user: User | None = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
):
    """
    Check student manuscript and yield Server-Sent Events (SSE) for pipeline progress.
    Saves a persistent evaluation result snapshot if user is authenticated.
    """
    ensure_openalex_available()
    file_bytes = await file.read()
    is_include_exemplars = str(include_exemplars).strip().lower() in ("true", "1", "yes")
    user_id = current_user.id if current_user else None

    def event_generator():
        for event in StudentManuscriptService.check_manuscript_stream(
            file_bytes=file_bytes,
            filename=file.filename or "manuscript.txt",
            target_journal_id=target_journal_id,
            include_exemplars=is_include_exemplars,
            db=db,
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


@router.get("/evaluations", response_model=SuccessResponse[EvaluationHistoryResponseSchema])
def get_evaluation_history(
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=10, ge=1, le=100),
    sort: str = Query(default="newest"),
    journal: str | None = Query(default=None),
    compatibility: str | None = Query(default=None),
    search: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    List paginated manuscript evaluation history strictly scoped to the authenticated user.
    """
    data = StudentManuscriptService.list_evaluations(
        db=db,
        user_id=current_user.id,
        page=page,
        limit=limit,
        sort=sort,
        journal=journal,
        compatibility=compatibility,
        search=search,
    )
    return SuccessResponse(data=data, message="Retrieved evaluation history.")


@router.get("/evaluations/stats", response_model=SuccessResponse[dict])
def get_evaluation_stats(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Get summary statistics for the authenticated user's evaluations.
    """
    stats = StudentManuscriptService.get_evaluation_stats(
        db=db,
        user_id=current_user.id,
    )
    return SuccessResponse(data=stats, message="Retrieved evaluation statistics.")


@router.get("/evaluations/{evaluation_id}", response_model=SuccessResponse[EvaluationDetailSchema])
def get_evaluation_detail(
    evaluation_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Retrieve full snapshot of a specific manuscript evaluation.
    Verifies user ownership to prevent unauthorized access.
    """
    evaluation = StudentManuscriptService.get_evaluation_detail(
        db=db,
        evaluation_id=evaluation_id,
        user_id=current_user.id,
    )
    return SuccessResponse(data=evaluation, message="Retrieved evaluation details.")


@router.delete("/evaluations/{evaluation_id}", response_model=SuccessResponse[dict])
def delete_evaluation(
    evaluation_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Delete a specific evaluation belonging to the authenticated user.
    """
    StudentManuscriptService.delete_evaluation(
        db=db,
        evaluation_id=evaluation_id,
        user_id=current_user.id,
    )
    return SuccessResponse(
        data={"deleted": True, "id": str(evaluation_id)}, message="Đã xóa kết quả đánh giá."
    )


@router.post(
    "/recommendations", response_model=SuccessResponse[JournalRecommendationResponseSchema]
)
async def get_journal_recommendations(
    file: UploadFile | None = File(None),
    evaluation_id: uuid.UUID | None = Form(None),
    current_user: User | None = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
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
        db=db,
        file_bytes=file_bytes,
        filename=filename,
        evaluation_id=evaluation_id,
        user_id=current_user.id if current_user else None,
    )

    return SuccessResponse(data=result, message="Gợi ý tạp chí phù hợp đã được tạo thành công.")
