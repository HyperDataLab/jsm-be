import uuid

from fastapi import APIRouter, Depends, File, Form, UploadFile
from sqlalchemy.orm import Session

from app.common.responses.response import SuccessResponse
from app.core.database import get_db

from .schemas import ManuscriptCheckResult
from .service import StudentManuscriptService

router = APIRouter(prefix="/student", tags=["Student Manuscript Checker"])


@router.post(
    "/manuscript/check",
    response_model=SuccessResponse[ManuscriptCheckResult],
    summary="Check a manuscript against a journal style profile",
)
async def check_manuscript(
    file: UploadFile = File(...),
    target_journal_id: uuid.UUID = Form(...),
    include_exemplars: bool = Form(False),
    db: Session = Depends(get_db),
):
    result = await StudentManuscriptService.check_manuscript(
        db=db,
        filename=file.filename,
        content=await file.read(),
        journal_id=target_journal_id,
        include_exemplars=include_exemplars,
    )
    return SuccessResponse(
        data=result,
        message="Manuscript suitability check completed.",
    )
