from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, Field


class ContactEmail(BaseModel):
    """Extracted public email with role classification and provenance."""

    email: str
    category: Literal["decision_maker", "sales_ops", "general", "support"] = "general"
    source_page: str = "/"


class ScoreBreakdown(BaseModel):
    """Transparent 4-axis ICP scoring breakdown (sum = 0..100)."""

    fit_signals: int = Field(ge=0, le=35)
    tech_maturity: int = Field(ge=0, le=25)
    growth_signals: int = Field(ge=0, le=20)
    contactability: int = Field(ge=0, le=20)


class ColdEmailDraft(BaseModel):
    """Ready-to-send personalized outbound email."""

    subject: str
    body: str


class RawCompanySignal(BaseModel):
    """Raw multi-page extracted signals from a company website."""

    url: str
    domain: str
    title: str = ""
    description: str = ""
    text_snippet: str = ""
    og_site_name: str = ""
    jsonld_org_name: str = ""
    jsonld_industry: str = ""
    pages_crawled: list[str] = Field(default_factory=list)
    emails: list[ContactEmail] = Field(default_factory=list)
    social_links: dict[str, str] = Field(default_factory=dict)
    tech_stack: list[str] = Field(default_factory=list)
    booking_tools: list[str] = Field(default_factory=list)
    hiring_roles: list[str] = Field(default_factory=list)
    has_pricing_page: bool = False
    has_careers_page: bool = False
    has_contact_page: bool = False
    mx_valid: bool | None = None
    mx_provider: str = "Unknown"
    http_status: int | None = None
    transport: Literal["curl_cffi", "httpx", "demo"] = "httpx"
    fetch_ok: bool = True
    error: str | None = None


class EnrichedLead(BaseModel):
    """Qualified and enriched B2B lead stored in SQLite and served via API."""

    domain: str
    url: str
    company_name: str
    industry: str
    summary: str
    pages_crawled: list[str] = Field(default_factory=list)
    emails: list[ContactEmail] = Field(default_factory=list)
    social_links: dict[str, str] = Field(default_factory=dict)
    tech_stack: list[str] = Field(default_factory=list)
    booking_tools: list[str] = Field(default_factory=list)
    hiring_roles: list[str] = Field(default_factory=list)
    pain_points: list[str] = Field(default_factory=list)
    mx_valid: bool | None = None
    mx_provider: str = "Unknown"
    icp_score: int = Field(ge=0, le=100)
    score_breakdown: ScoreBreakdown
    outreach_angle: str
    cold_email: ColdEmailDraft
    source_mode: Literal["llm", "heuristic"] = "heuristic"
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class RunRecord(BaseModel):
    """Persisted metadata for a pipeline execution."""

    id: int
    mode: Literal["discover", "batch", "demo"]
    query_or_source: str
    total_targets: int
    succeeded: int
    failed: int
    high_icp_count: int
    duration_ms: int
    created_at: datetime


class RunSummary(BaseModel):
    """Summary returned after a pipeline execution."""

    run_id: int | None = None
    mode: Literal["discover", "batch", "demo"] = "batch"
    query_or_source: str = ""
    duration_ms: int = 0
    total_targets: int
    succeeded: int
    failed: int
    high_icp_count: int
    leads: list[EnrichedLead] = Field(default_factory=list)
