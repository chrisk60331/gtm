"""Pydantic models for GTM object graph."""

from datetime import date, datetime
from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field
import uuid


def generate_id() -> str:
    return str(uuid.uuid4())[:8]


class EntityType(str, Enum):
    PRODUCT = "product"
    LAUNCH = "launch"
    MILESTONE = "milestone"
    ASSET = "asset"
    ICP = "icp"
    VALUE_PROP = "value_prop"
    POSITIONING = "positioning"
    RISK = "risk"
    ASSUMPTION = "assumption"
    DECISION = "decision"
    LEARNING = "learning"
    DEPENDENCY = "dependency"
    GUARDRAIL = "guardrail"
    SCENARIO = "scenario"


class Status(str, Enum):
    NOT_STARTED = "not_started"
    IN_PROGRESS = "in_progress"
    BLOCKED = "blocked"
    DONE = "done"


class AssetType(str, Enum):
    PRD = "prd"
    DECK = "deck"
    LANDING_PAGE = "landing_page"
    EMAIL = "email"
    ENABLEMENT = "enablement"
    FAQ = "faq"
    MESSAGING_DOC = "messaging_doc"
    LAUNCH_PLAN = "launch_plan"


class AlertSeverity(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class AlertType(str, Enum):
    MISSING_OWNER = "missing_owner"
    OVERDUE = "overdue"
    STALE_ASSUMPTION = "stale_assumption"
    CONFLICT = "conflict"
    MISSING_DEPENDENCY = "missing_dependency"


class Source(BaseModel):
    """Provenance link to source document/snippet."""
    doc_id: str
    doc_name: str
    snippet: str
    offset: Optional[int] = None
    timestamp: datetime = Field(default_factory=datetime.utcnow)


class GTMEntity(BaseModel):
    """Base class for all GTM entities."""
    id: str = Field(default_factory=generate_id)
    type: EntityType
    name: str
    description: Optional[str] = None
    sources: list[Source] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)


class ProductType(str, Enum):
    SOFTWARE = "software"
    SAAS = "saas"
    AI = "ai"
    E_COMM = "e_comm"
    MARKETPLACE = "marketplace"
    DEVTOOL = "devtool"
    HARDWARE = "hardware"


class Product(GTMEntity):
    """Top-level product - each gets its own Backboard assistant."""
    type: EntityType = EntityType.PRODUCT
    assistant_id: Optional[str] = None
    product_type: Optional[ProductType] = None


class ICP(GTMEntity):
    """Ideal Customer Profile / Segment / Persona."""
    type: EntityType = EntityType.ICP
    product_id: str
    segment: Optional[str] = None
    characteristics: list[str] = Field(default_factory=list)


class ValueProp(GTMEntity):
    """Value proposition tied to an ICP."""
    type: EntityType = EntityType.VALUE_PROP
    product_id: str
    icp_id: Optional[str] = None
    benefit: str
    proof_points: list[str] = Field(default_factory=list)


class Positioning(GTMEntity):
    """Positioning/messaging pillar."""
    type: EntityType = EntityType.POSITIONING
    product_id: str
    pillar: str
    messaging: str
    value_prop_ids: list[str] = Field(default_factory=list)


class Launch(GTMEntity):
    """Launch event with timeline and dependencies."""
    type: EntityType = EntityType.LAUNCH
    product_id: str
    owner: Optional[str] = None
    target_date: Optional[date] = None
    status: Status = Status.NOT_STARTED
    icp_ids: list[str] = Field(default_factory=list)
    revision_of: Optional[str] = None
    revision_label: Optional[str] = None


class Milestone(GTMEntity):
    """Milestone within a launch."""
    type: EntityType = EntityType.MILESTONE
    product_id: str
    launch_id: str
    owner: Optional[str] = None
    due_date: Optional[date] = None
    status: Status = Status.NOT_STARTED
    is_critical_path: bool = False


class Asset(GTMEntity):
    """Deliverable asset (PRD, deck, landing page, etc.)."""
    type: EntityType = EntityType.ASSET
    product_id: str
    launch_id: Optional[str] = None
    asset_type: AssetType
    owner: Optional[str] = None
    status: Status = Status.NOT_STARTED
    due_date: Optional[date] = None


class Dependency(GTMEntity):
    """Dependency between milestones/assets."""
    type: EntityType = EntityType.DEPENDENCY
    product_id: str
    source_id: str
    source_type: EntityType
    target_id: str
    target_type: EntityType


class Risk(GTMEntity):
    """Risk associated with a launch."""
    type: EntityType = EntityType.RISK
    product_id: str
    launch_id: str
    likelihood: Optional[str] = None
    impact: Optional[str] = None
    mitigation: Optional[str] = None


class Assumption(GTMEntity):
    """Assumption that needs validation."""
    type: EntityType = EntityType.ASSUMPTION
    product_id: str
    launch_id: Optional[str] = None
    validated: bool = False
    last_evidence_date: Optional[datetime] = None


class Decision(GTMEntity):
    """Decision made during planning."""
    type: EntityType = EntityType.DECISION
    product_id: str
    launch_id: Optional[str] = None
    decision_date: Optional[date] = None
    decision_maker: Optional[str] = None
    rationale: Optional[str] = None


class Learning(GTMEntity):
    """Learning captured from execution."""
    type: EntityType = EntityType.LEARNING
    product_id: str
    launch_id: Optional[str] = None
    learning_date: Optional[date] = None


class Guardrail(GTMEntity):
    """Guardrail definition used to enforce GTM plan coverage."""
    type: EntityType = EntityType.GUARDRAIL
    # Guardrails are global; no product association.
    product_id: str = Field(default="global")
    product_type: Optional[ProductType] = None
    label: str
    rationale: str


class Scenario(GTMEntity):
    """Saved what-if scenario with analysis results."""
    type: EntityType = EntityType.SCENARIO
    product_id: str
    scenario_text: str
    result_summary: Optional[str] = None
    result_impacts: list[dict] = Field(default_factory=list)
    result_recommendations: list[str] = Field(default_factory=list)


class Alert(BaseModel):
    """Drift/conflict alert."""
    id: str = Field(default_factory=generate_id)
    type: AlertType
    severity: AlertSeverity
    entity_id: str
    entity_type: EntityType
    message: str
    suggested_action: Optional[str] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)


class ExtractedEntity(BaseModel):
    """Entity extracted during ingestion, pending confirmation."""
    entity: GTMEntity
    confidence: float
    matched_existing_id: Optional[str] = None
    is_duplicate: bool = False


class IngestResult(BaseModel):
    """Result of document ingestion."""
    doc_id: str
    doc_name: str
    extracted_entities: list[ExtractedEntity]
    raw_text: str


class TimelineItem(BaseModel):
    """Item for timeline visualization."""
    id: str
    name: str
    type: EntityType
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    owner: Optional[str] = None
    status: Status
    dependencies: list[str] = Field(default_factory=list)
    is_critical_path: bool = False


class ArtifactRequest(BaseModel):
    """Request to generate an artifact."""
    product_id: str
    launch_id: str
    artifact_type: AssetType


class GeneratedArtifact(BaseModel):
    """Generated artifact with citations."""
    id: str = Field(default_factory=generate_id)
    artifact_type: AssetType
    content: str
    citations: list[Source] = Field(default_factory=list)
    generated_at: datetime = Field(default_factory=datetime.utcnow)


class ScenarioRequest(BaseModel):
    """Request for what-if scenario analysis."""
    milestone_id: str
    slip_days: int


class ScenarioResult(BaseModel):
    """Result of scenario analysis showing propagated impacts."""
    original_dates: dict[str, date]
    new_dates: dict[str, date]
    affected_items: list[str]
    launch_impact: Optional[int] = None


class ProductClassification(BaseModel):
    """LLM classification result for product type."""
    product_type: ProductType
    confidence: float = Field(ge=0, le=1)
    rationale: str


class WhatIfRequest(BaseModel):
    """Request for LLM-powered what-if scenario analysis."""
    scenario_text: str


class WhatIfImpact(BaseModel):
    """Individual impact from scenario analysis."""
    item_name: str
    impact_type: str  # e.g., "delay", "risk", "opportunity", "dependency"
    description: str
    severity: str  # "low", "medium", "high"


class WhatIfResult(BaseModel):
    """Result of LLM scenario analysis."""
    scenario_summary: str
    impacts: list[WhatIfImpact]
    recommendations: list[str]
