from datetime import datetime
from typing import Any, Literal
from pydantic import BaseModel, Field, HttpUrl


ResearchArea = Literal["demand", "competitors", "problems"]


class ResearchRequest(BaseModel):
    research_id: str = Field(min_length=1)
    thread_id: str = Field(min_length=1)
    market: str = Field(min_length=2, max_length=200)
    target_segment: str = Field(min_length=2, max_length=200)
    objective: str = Field(min_length=5, max_length=1000)
    geography: str | None = Field(default=None, max_length=120)
    language: str = "es"
    max_results_per_query: int = Field(default=5, ge=1, le=10)



class ResearchEvidence(BaseModel):
    area: ResearchArea
    source: str
    url: str
    title: str
    observation: str
    collected_at: datetime
    confidence: Literal["low", "medium", "high"] = "low"

    # Metadatos de búsqueda
    search_query: str | None = None
    search_score: float | None = None
    published_date: str | None = None
    favicon: str | None = None

    # Clasificación de evidencia
    geo_relevance: str | None = None
    source_type: str | None = None
    evidence_type: str | None = None
    relevance_score: float | None = None



class ResearchScore(BaseModel):
    criterion: str
    score: float = Field(ge=0, le=10)
    rationale: str
    evidence_count: int = Field(ge=0)


class ResearchReport(BaseModel):
    research_id: str
    market: str
    target_segment: str
    objective: str
    status: Literal["completed", "completed_with_warnings", "insufficient_evidence"]
    executive_summary: str
    evidence_count: int
    scores: list[ResearchScore]
    findings: list[str]
    limitations: list[str]
    evidence: list[ResearchEvidence]


class ResearchResponse(BaseModel):
    research_id: str
    thread_id: str
    status: str
    report: ResearchReport | None = None
    errors: list[str] = Field(default_factory=list)
