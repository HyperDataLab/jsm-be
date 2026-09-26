from fastapi import APIRouter, Depends, File, Form, UploadFile
from sqlalchemy.orm import Session

from app.common.responses.response import SuccessResponse
from app.core.database import get_db
from app.modules.student.schemas import ManuscriptCheckResultResponse
from app.modules.student.service import StudentManuscriptService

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
        .filter(JournalConfiguration.is_active == True)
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
    db: Session = Depends(get_db),
):
    """
    Check student manuscript against target journal style profile.
    """
    file_bytes = await file.read()
    
    # Parse string boolean robustly
    is_include_exemplars = str(include_exemplars).strip().lower() in ("true", "1", "yes")

    result = StudentManuscriptService.check_manuscript(
        file_bytes=file_bytes,
        filename=file.filename or "manuscript.txt",
        target_journal_id=target_journal_id,
        include_exemplars=is_include_exemplars,
        db=db,
    )
    
    return SuccessResponse(data=result, message="Manuscript checked successfully.")
