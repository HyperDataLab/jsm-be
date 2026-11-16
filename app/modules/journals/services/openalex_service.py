import httpx

from app.core.config import settings
from app.core.offline import ensure_openalex_available
from app.db.repositories.job_repo import job_repo
from app.db.repositories.journal_config_repo import journal_config_repo
from app.db.repositories.journal_repo import journal_repo
from app.modules.journals.models import JobStatus
from app.modules.journals.schemas import (
    AnalysisStatus,
    OpenAlexJournalItem,
    OpenAlexSearchResponse,
)


class OpenAlexService:
    @staticmethod
    async def search_journals(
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

        # Query local database (In-memory filtering for Firestore)
        all_local, _ = journal_repo.list_journals(per_page=1000)
        local_by_openalex = {j.openalex_id: j for j in all_local if j.openalex_id}
        local_by_issn = {j.issn_l: j for j in all_local if j.issn_l}

        configs_by_journal = {}
        all_configs = [d for d in journal_config_repo.collection.stream()]
        for c in all_configs:
            c_dict = c.to_dict()
            configs_by_journal[c_dict.get("journal_id")] = c_dict

        latest_job_by_journal = {}
        all_jobs, _ = job_repo.list_jobs(per_page=2000)
        for jb in all_jobs:
            jid = jb.journal_id
            if jid not in latest_job_by_journal:
                latest_job_by_journal[jid] = jb.to_dict()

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
                local_id = str(local_j.id)

                config = configs_by_journal.get(local_id)
                if config:
                    has_config = True
                    config_id = str(config.get("id"))

                latest_job = latest_job_by_journal.get(local_id)
                if latest_job:
                    job_id = str(latest_job.get("id"))
                    job_status_str = latest_job.get("status")

                    if job_status_str == JobStatus.COMPLETED:
                        analysis_status = AnalysisStatus.ANALYZED
                    elif job_status_str in (JobStatus.PENDING, JobStatus.RUNNING):
                        analysis_status = AnalysisStatus.ANALYZING
                    elif job_status_str == JobStatus.FAILED:
                        analysis_status = AnalysisStatus.FAILED

            item = OpenAlexJournalItem(
                openalex_id=o_id,
                title=r.get("display_name") or "",
                issn_l=issn_l,
                issns=issns,
                publisher=r.get("host_organization_name"),
                homepage_url=r.get("homepage_url"),
                works_count=r.get("works_count") or 0,
                cited_by_count=r.get("cited_by_count") or 0,
                field=OpenAlexService._extract_field(r),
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

    @staticmethod
    def _extract_field(source_data: dict) -> str | None:
        x_concepts = source_data.get("x_concepts", [])
        if not x_concepts:
            return None
        x_concepts.sort(key=lambda c: c.get("score", 0), reverse=True)
        return x_concepts[0].get("display_name")
