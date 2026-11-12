import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.offline import ensure_openalex_available
from app.modules.journals.models import AnalysisJob, JobStatus, Journal, JournalConfiguration
from app.modules.journals.schemas import (
    AnalysisStatus,
    OpenAlexJournalItem,
    OpenAlexSearchResponse,
)


class OpenAlexService:
    @staticmethod
    async def search_journals(
        db: Session,
        query: str | None = None,
        page: int = 1,
        per_page: int = 20,
    ) -> OpenAlexSearchResponse:
        ensure_openalex_available()
        url = f"{settings.OPENALEX_BASE_URL}/sources"
        params: dict[str, str | int] = {
            "filter": "type:journal",
            "page": page,
            "per-page": per_page,
            "mailto": settings.OPENALEX_EMAIL,
        }
        if settings.OPENALEX_API_KEY:
            params["api_key"] = settings.OPENALEX_API_KEY
        if query and query.strip():
            params["search"] = query.strip()
        else:
            params["sort"] = "works_count:desc"

        async with httpx.AsyncClient(timeout=settings.OPENALEX_TIMEOUT) as client:
            headers = {"User-Agent": f"JSM-Backend/1.0 (mailto:{settings.OPENALEX_EMAIL})"}
            resp = await client.get(url, params=params, headers=headers)
            resp.raise_for_status()
            data = resp.json()

        results = data.get("results", [])
        meta = data.get("meta", {})
        total_count = meta.get("count", 0)

        # Collect openalex_ids and issns
        openalex_ids = [r.get("id") for r in results if r.get("id")]
        issn_ls = [r.get("issn_l") for r in results if r.get("issn_l")]

        # Query local database
        local_journals = []
        if openalex_ids or issn_ls:
            conditions = []
            if openalex_ids:
                conditions.append(Journal.openalex_id.in_(openalex_ids))
            if issn_ls:
                conditions.append(Journal.issn_l.in_(issn_ls))

            from sqlalchemy import or_

            stmt = select(Journal).where(or_(*conditions))
            local_journals = list(db.scalars(stmt).all())

        local_by_openalex = {j.openalex_id: j for j in local_journals}
        local_by_issn = {j.issn_l: j for j in local_journals if j.issn_l}

        journal_ids = [j.id for j in local_journals]
        configs_by_journal = {}
        latest_job_by_journal = {}

        if journal_ids:
            configs = list(
                db.scalars(
                    select(JournalConfiguration).where(
                        JournalConfiguration.journal_id.in_(journal_ids)
                    )
                ).all()
            )
            for c in configs:
                configs_by_journal[c.journal_id] = c

            jobs = list(
                db.scalars(
                    select(AnalysisJob)
                    .where(AnalysisJob.journal_id.in_(journal_ids))
                    .order_by(AnalysisJob.created_at.desc())
                ).all()
            )
            for jb in jobs:
                if jb.journal_id not in latest_job_by_journal:
                    latest_job_by_journal[jb.journal_id] = jb

        items: list[OpenAlexJournalItem] = []
        for r in results:
            o_id = r.get("id", "")
            issn_l = r.get("issn_l")
            issns = r.get("issn") or []

            local_j = local_by_openalex.get(o_id) or (local_by_issn.get(issn_l) if issn_l else None)

            analysis_status = AnalysisStatus.NOT_ANALYZED
            is_imported = False
            local_id = None
            has_config = False
            config_id = None
            job_id = None
            job_status_str = None

            if local_j:
                is_imported = True
                local_id = local_j.id
                config = configs_by_journal.get(local_j.id)
                if config:
                    has_config = True
                    config_id = config.id

                latest_job = latest_job_by_journal.get(local_j.id)
                if latest_job:
                    job_id = latest_job.id
                    job_status_str = (
                        latest_job.status.value
                        if hasattr(latest_job.status, "value")
                        else str(latest_job.status)
                    )
                    if latest_job.status in (JobStatus.PENDING, JobStatus.RUNNING):
                        analysis_status = AnalysisStatus.ANALYZING
                    elif latest_job.status == JobStatus.COMPLETED:
                        analysis_status = AnalysisStatus.ANALYZED
                    elif latest_job.status == JobStatus.FAILED:
                        analysis_status = AnalysisStatus.FAILED

            primary_field = None
            if local_j and getattr(local_j, "field", None):
                primary_field = local_j.field
            else:
                topics = r.get("topics") or []
                if topics and isinstance(topics, list) and len(topics) > 0:
                    t0 = topics[0]
                    primary_field = (
                        t0.get("field", {}).get("display_name")
                        or t0.get("display_name")
                        or t0.get("subfield", {}).get("display_name")
                    )
                elif r.get("x_concepts"):
                    concepts = r.get("x_concepts") or []
                    if concepts:
                        primary_field = concepts[0].get("display_name")

            item = OpenAlexJournalItem(
                openalex_id=o_id,
                title=r.get("display_name") or "Untitled",
                issn_l=issn_l,
                issns=issns,
                publisher=r.get("host_organization_name"),
                homepage_url=r.get("homepage_url"),
                works_count=r.get("works_count") or 0,
                cited_by_count=r.get("cited_by_count") or 0,
                field=primary_field,
                analysis_status=analysis_status,
                is_imported=is_imported,
                journal_id=local_id,
                has_configuration=has_config,
                latest_configuration_id=config_id,
                latest_job_id=job_id,
                latest_job_status=job_status_str,
            )
            items.append(item)

        return OpenAlexSearchResponse(
            items=items,
            total_count=total_count,
            page=page,
            per_page=per_page,
        )
