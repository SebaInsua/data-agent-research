from datetime import datetime
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field, HttpUrl


ResearchType = Literal["market_validation", "niche_discovery"]

# Generalized area vocabulary (niche discovery): market_validation keeps the
# existing areas untouched; niche_discovery shares "demand" and adds
# "competition" and "commercial" so niche evidence flows through the
# evaluator/aggregator/report without renaming existing areas.
ResearchArea = Literal["demand", "competitors", "problems", "competition", "commercial"]

RESEARCH_AREAS = {
    "market_validation": ("demand", "competitors", "problems"),
    "niche_discovery": ("demand", "competition", "commercial"),
}


class ResearchRequest(BaseModel):
    research_id: str = Field(min_length=1)
    thread_id: str = Field(min_length=1)
    market: str = Field(min_length=2, max_length=200)
    target_segment: str = Field(min_length=2, max_length=200)
    objective: str = Field(min_length=5, max_length=1000)
    geography: str | None = Field(default=None, max_length=120)
    language: str = "es"
    max_results_per_query: int = Field(default=5, ge=1, le=10)
    use_data_connectors: bool = Field(default=True, description="Activar conectores de datos reales (Gumroad, etc.); ON por default")
    research_type: ResearchType = Field(
        default="market_validation",
        description="Tipo de investigación: validación de mercado (default) o descubrimiento de nichos",
    )



class ResearchEvidence(BaseModel):
    area: ResearchArea
    source: str
    url: str
    title: str
    observation: str
    collected_at: datetime
    confidence: Literal["low", "medium", "high"] = "low"

    # Campos extra para preservación de metadatos sintéticos (PYDANTIC V2)
    data_mode: str | None = Field(default=None, description="Modo de origen: 'mock' para datos sintéticos")
    evidence_type: str | None = Field(default=None, description="Tipo de evidencia")
    source_metadata: dict[str, Any] | None = Field(default=None, description="Metadatos adicionales del conector")

    # Metadatos de búsqueda
    search_query: str | None = None
    # S2.1 (research-pipeline-strategies): el nicho que produjo la evidencia
    # (born tag del worker). Sin este campo, response_model=ResearchResponse
    # lo strippeaba en el borde HTTP.
    niche_id: str | None = None
    search_score: float | None = None
    published_date: str | None = None
    favicon: str | None = None

    # Clasificación de evidencia
    geo_relevance: str | None = None
    source_type: str | None = None
    evidence_type: str | None = None  # Duplicado intencional para compatibilidad - el primero tiene prioridad
    relevance_score: float | None = None

    # S1 (research-wave-6): hechos estructurados extraídos por LLM del crawl
    # de la página de producto (price/rating/sales_count/title/pain_points/
    # claims). Sin este campo, response_model=ResearchResponse los strippeaba
    # en el borde HTTP aunque el worker los hubiera adjuntado.
    facts: dict[str, Any] | None = Field(
        default=None, description="Hechos estructurados del crawl (wave 6)")



class ResearchScore(BaseModel):
    criterion: str
    score: float = Field(ge=0, le=10)
    rationale: str
    evidence_count: int = Field(ge=0)


class Candidate(BaseModel):
    """Sellable candidate product derived from commercial evidence (B3/B4).

    Additive to the report contract: all fields optional or defaulted where
    data may be missing.
    """
    marketplace: str
    title_stem: str
    price: float | None = None
    currency: str | None = None
    sales_count: int | None = None
    reviews_count: int | None = None
    sellability: float = Field(ge=0, le=10)
    evidence_urls: list[str] = Field(default_factory=list)
    # Additive (B7 multi-marketplace validation): defaults keep serialization valid.
    validated_marketplaces: int = 1
    multi_marketplace_validated: bool = False
    # Additive (Fase 3 / R5): per-field data provenance (real/derived/unavailable).
    provenance: dict[str, Any] | None = None
    # Additive (Fase 5 / T1): research dimensions with honest provenance.
    economics: dict[str, Any] | None = Field(
        default=None, description="Economía real (R4): price, fees, margin; None sin precio"
    )
    feasibility: dict[str, Any] | None = Field(
        default=None, description="Factibilidad (R3): score 0-10 sobre señales medibles"
    )
    audience_channels: dict[str, Any] | None = Field(
        default=None, description="Audiencia/canal (R6): keywords de canal en la evidencia"
    )
    # Additive (Fase 5 / T3 R7): real post-publish validation feedback annotation.
    validation_feedback: dict[str, Any] | None = Field(
        default=None, description="Validación R7: señal de demanda real post-publicación"
    )


class NicheOpportunity(BaseModel):
    """One ranked niche for niche_discovery reports (additive, S1).

    Score reuses candidate_scoring: sellability when commercial evidence
    exists, otherwise an evidence-support score (no sales fabricated).
    """
    rank: int = Field(ge=1)
    niche: str
    score: float = Field(ge=0, le=10)
    score_basis: Literal["sellability", "evidence_support"] = "evidence_support"
    suggested_product: str
    demand: dict[str, Any] = Field(default_factory=dict)
    competition: dict[str, Any] = Field(default_factory=dict)
    price: float | None = None
    currency: str | None = None
    economics: dict[str, Any] | None = None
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
    # Additive (sellability scoring): default keeps existing serialization valid.
    candidates: list[Candidate] = Field(default_factory=list)
    # Additive (Fase 4 / R2): executor handoff brief; default None keeps
    # existing serialization valid.
    executor_brief: dict[str, Any] | None = Field(
        default=None, description="Brief estructurado para el agente ejecutor"
    )
    # Additive (niche discovery / S1): ranked niche opportunities; only present
    # for research_type == "niche_discovery". Default None keeps existing
    # serialization valid (S4).
    niche_ranking: list[NicheOpportunity] | None = Field(
        default=None, description="Nichos rankeados por sellabilidad/rentabilidad (solo modo niche_discovery)"
    )
    # Additive (research-pipeline-strategies S2.3): plan de queries generado
    # (area/niche/queries) persistido dentro del report blob. Default None
    # keeps existing serialization valid.
    query_plan: list[dict[str, Any]] | None = Field(
        default=None, description="Plan de queries generado por el planner (traceabilidad)"
    )



class ResearchResponse(BaseModel):
    research_id: str
    thread_id: str = Field(description="Thread ID original de la solicitud")
    status: str
    report: ResearchReport | None = None
    errors: list[str] = Field(default_factory=list, description="Errores durante las búsquedas")


# ==============================================================================
# Durable Execution API Schemas (Phase 2-4)
# ==============================================================================

ContractVersion = Literal["1.0"]

class ResearchExecutionRequest(BaseModel):
    """POST /v1/research-executions request body per contract v1.0."""
    contract_version: ContractVersion = Field(..., description="Contract version, must be '1.0'")
    job_id: str = Field(..., description="Backend ResearchJob ID (UUID)")
    attempt_id: str = Field(..., description="Backend ResearchJobAttempt ID (UUID)")
    execution_id: str = Field(..., description="Public correlation identity (UUID)")
    deadline_at: str = Field(..., description="RFC 3339 UTC absolute datetime deadline")
    market: str = Field(..., min_length=2, max_length=200)
    target_segment: str = Field(..., min_length=2, max_length=200)
    objective: str = Field(..., min_length=5, max_length=1000)
    geography: Optional[str] = Field(None, max_length=120)
    language: str = "es"
    max_results_per_query: int = Field(5, ge=1, le=10)
    use_data_connectors: bool = Field(True, description="Activar conectores de datos reales (Gumroad, etc.); ON por default")
    research_type: ResearchType = Field(
        "market_validation",
        description="Tipo de investigación: validación de mercado (default) o descubrimiento de nichos",
    )


class ResearchExecutionResponse(BaseModel):
    """Common response fields for execution resources."""
    contract_version: ContractVersion
    execution_id: str
    job_id: str
    attempt_id: str
    state: Literal["accepted", "running", "cancellation_requested", "succeeded", "failed", "cancelled"]
    created_at: datetime
    deadline_at: datetime
    started_at: Optional[datetime] = None
    ended_at: Optional[datetime] = None


class ResearchExecutionAcceptedResponse(ResearchExecutionResponse):
    """POST 202 Accepted response (no result yet)."""
    state: Literal["accepted"] = "accepted"
    result: None = None


class ResearchExecutionPollResponse(ResearchExecutionResponse):
    """GET 200 OK polling response."""
    result: Optional[Any] = Field(None, description="Research report/result for succeeded state")
    error: Optional[dict[str, str]] = Field(None, description="Error object for failed state")


class ResearchExecutionCancelResponse(ResearchExecutionPollResponse):
    """DELETE 202/200 cancellation response."""
    pass


class ProblemDetail(BaseModel):
    """RFC 9457 HTTP Problem Details format per contract v1.0."""
    type: str = Field(..., description="URI reference identifying problem type")
    title: str = Field(..., description="Short summary of problem type")
    status: int = Field(..., ge=100, le=999)
    detail: str = Field(..., description="Human-readable explanation")
    instance: str = Field(..., description="URI path of the target resource")
    code: str = Field(..., description="Stable error code (e.g., INVALID_REQUEST)")
    retryable: bool = Field(..., description="Advisory flag indicating if request may be retried")
    retry_after_seconds: Optional[int] = Field(None, ge=0, le=30)


class ErrorBadRequest(ProblemDetail):
    """400 Invalid Request error."""
    title: str = "Invalid Request"
    status: int = 400


class ErrorUnsupportedContractVersion(ProblemDetail):
    """400 Unsupported contract version."""
    type: str = "https://api.example.com/errors/unsupported-contract-version"
    title: str = "Unsupported Version"
    status: int = 400
    code: str = "UNSUPPORTED_CONTRACT_VERSION"


class ErrorPayloadTooLarge(ProblemDetail):
    """413 Request too large."""
    type: str = "https://api.example.com/errors/payload-too-large"
    title: str = "Payload Too Large"
    status: int = 413
    code: str = "PAYLOAD_TOO_LARGE"


class ErrorUnauthorized(ProblemDetail):
    """401 Unauthorized."""
    type: str = "https://api.example.com/errors/unauthorized"
    title: str = "Unauthorized"
    status: int = 401
    code: str = "UNAUTHORIZED"


class ErrorIdempotencyConflict(ProblemDetail):
    """409 Idempotency conflict."""
    type: str = "https://api.example.com/errors/idempotency-conflict"
    title: str = "Idempotency Conflict"
    status: int = 409
    code: str = "IDEMPOTENCY_CONFLICT"
    existing_execution_id: str = Field(..., description="Existing execution ID from idempotency lookup")
    existing_state: str = Field(..., description="State of existing execution")


class ErrorNotFound(ProblemDetail):
    """404 Not found."""
    type: str = "https://api.example.com/errors/not-found"
    title: str = "Not Found"
    status: int = 404
    code: str = "NOT_FOUND"


class ErrorExecutionResultExpired(ProblemDetail):
    """410 Result expired."""
    type: str = "https://api.example.com/errors/execution-result-expired"
    title: str = "Execution Result Expired"
    status: int = 410
    code: str = "EXECUTION_RESULT_EXPIRED"


class ErrorFailed(ProblemDetail):
    """Resource-level failed state with error object."""
    type: str = "https://api.example.com/errors/execution-failed"
    title: str = "Execution Failed"
    status: int = 500  # Resource-level, not HTTP error
    code: str = Field(..., description="Error code like DEADLINE_EXCEEDED or RESULT_TOO_LARGE")
