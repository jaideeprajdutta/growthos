"""Research API schemas."""

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field

from app.models import ResearchPage, ResearchRun
from app.research.agents import AGENTS

ResearchStatus = Literal["pending", "running", "paused", "completed", "partially_completed", "failed"]
ResearchPageStatus = Literal["pending", "scanned", "failed"]
ResearchAgentStatus = Literal[
    "pending", "running", "completed", "partially_completed", "failed", "skipped"
]


class ResearchRunStart(BaseModel):
    source_url: str = Field(min_length=1, max_length=512)


class ResearchAgentOut(BaseModel):
    """One of the five research responsibilities and its persisted state."""

    key: str
    label: str
    status: ResearchAgentStatus
    pages: int = 0
    external: int = 0
    images: int = 0
    detail: Optional[str] = None
    visionDetail: Optional[str] = None
    durationMs: Optional[int] = None
    startedAt: Optional[str] = None
    completedAt: Optional[str] = None


class ResearchDiscoveryProviderOut(BaseModel):
    provider: str
    role: Optional[str] = None
    status: str
    hits: int = 0
    detail: Optional[str] = None
    durationMs: Optional[int] = None


class ResearchDiscoveryOut(BaseModel):
    providers: list[ResearchDiscoveryProviderOut] = Field(default_factory=list)
    discoveredUrls: int = 0


class ResearchReportOut(BaseModel):
    status: str
    reportId: Optional[str] = None
    detail: Optional[str] = None
    # Why generation failed (validation / generation / ai_provider / internal).
    reason: Optional[str] = None
    # Sanitized claim classes/scopes for the rejected content, never raw text.
    claimFingerprints: list[dict] = Field(default_factory=list)


class ResearchProgressOut(BaseModel):
    agentsCompleted: int
    agentsTotal: int
    paused: bool
    resumable: bool


class ResearchRunOut(BaseModel):
    id: str
    companyId: str
    sourceUrl: str
    status: ResearchStatus
    pageCount: int
    pagesScanned: int
    errorMessage: Optional[str]
    startedAt: Optional[datetime]
    finishedAt: Optional[datetime]
    createdAt: datetime
    updatedAt: datetime
    # Additive lifecycle detail for the research panel. Older clients that
    # ignore these fields keep working unchanged.
    agents: list[ResearchAgentOut] = Field(default_factory=list)
    discovery: Optional[ResearchDiscoveryOut] = None
    report: Optional[ResearchReportOut] = None
    progress: ResearchProgressOut


class ResearchPageOut(BaseModel):
    id: str
    runId: str
    url: str
    status: ResearchPageStatus
    statusDetail: Optional[str]
    title: Optional[str]
    extractedText: Optional[str]
    wordCount: int
    extractedAt: Optional[datetime]
    durationMs: Optional[int]
    createdAt: datetime
    updatedAt: datetime


_AGENT_STATUS = {
    "completed": "completed",
    "partial": "partially_completed",
    "failed": "failed",
    "skipped": "skipped",
    "running": "running",
    "pending": "pending",
}

_ACTIVE_RUN_STATUSES = {"pending", "running", "paused"}
_TERMINAL_RUN_STATUSES = {"completed", "partially_completed", "failed"}


def _agent_out(spec, entry: dict | None, run_status: str) -> ResearchAgentOut:
    if entry is None:
        # Nothing was persisted for this agent. While the run is active it may
        # still run; once terminal it will not. Never guess "running".
        status = "pending" if run_status in _ACTIVE_RUN_STATUSES else "skipped"
        return ResearchAgentOut(key=spec.key, label=spec.label, status=status)
    raw_status = str(entry.get("status") or "pending")
    detail = entry.get("detail")
    if raw_status == "running" and run_status in _TERMINAL_RUN_STATUSES:
        # Defence in depth: a terminal run can never display a live agent.
        raw_status = "failed"
        detail = detail or "The worker ended before this agent reported completion."
    return ResearchAgentOut(
        key=spec.key,
        label=spec.label,
        status=_AGENT_STATUS.get(raw_status, "pending"),
        pages=int(entry.get("pages") or 0),
        external=int(entry.get("external") or 0),
        images=int(entry.get("images") or 0),
        detail=detail,
        visionDetail=entry.get("visionDetail"),
        durationMs=entry.get("durationMs"),
        startedAt=entry.get("startedAt"),
        completedAt=entry.get("completedAt"),
    )


def research_run_out(run: ResearchRun) -> ResearchRunOut:
    config = run.config_json or {}
    persisted = {
        entry.get("key"): entry
        for entry in config.get("agents", [])
        if isinstance(entry, dict) and entry.get("key")
    }
    agents = [_agent_out(spec, persisted.get(spec.key), run.status) for spec in AGENTS]

    discovery_raw = config.get("discovery")
    discovery = None
    if isinstance(discovery_raw, dict):
        discovery = ResearchDiscoveryOut(
            providers=[
                ResearchDiscoveryProviderOut(
                    provider=str(item.get("provider") or "unknown"),
                    role=item.get("role"),
                    status=str(item.get("status") or "unknown"),
                    hits=int(item.get("hits") or 0),
                    detail=item.get("detail"),
                    durationMs=item.get("durationMs"),
                )
                for item in discovery_raw.get("providers", [])
                if isinstance(item, dict)
            ],
            discoveredUrls=len(discovery_raw.get("urls") or []),
        )

    report_raw = config.get("report")
    report = None
    if isinstance(report_raw, dict) and report_raw.get("status"):
        report = ResearchReportOut(
            status=str(report_raw.get("status")),
            reportId=report_raw.get("reportId"),
            detail=report_raw.get("detail"),
            reason=report_raw.get("reason"),
            claimFingerprints=[
                item for item in (report_raw.get("claimFingerprints") or []) if isinstance(item, dict)
            ][:10],
        )

    completed = sum(1 for agent in agents if agent.status == "completed")
    return ResearchRunOut(
        id=run.id,
        companyId=run.company_id,
        sourceUrl=run.source_url,
        status=run.status,
        pageCount=run.pages_scanned,
        pagesScanned=run.pages_scanned,
        errorMessage=run.error_message,
        startedAt=run.started_at,
        finishedAt=run.finished_at,
        createdAt=run.created_at,
        updatedAt=run.updated_at,
        agents=agents,
        discovery=discovery,
        report=report,
        progress=ResearchProgressOut(
            agentsCompleted=completed,
            agentsTotal=len(AGENTS),
            paused=run.status == "paused",
            resumable=bool(persisted) and run.status == "paused",
        ),
    )


def research_page_out(page: ResearchPage) -> ResearchPageOut:
    return ResearchPageOut(
        id=page.id,
        runId=page.run_id,
        url=page.url,
        status=page.status,
        statusDetail=page.status_detail,
        title=page.title,
        extractedText=page.extracted_text,
        wordCount=page.word_count,
        extractedAt=page.extracted_at,
        durationMs=page.duration_ms,
        createdAt=page.created_at,
        updatedAt=page.updated_at,
    )
