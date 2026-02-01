"""FastAPI routes for GTM Manager."""

import os
from typing import Optional
from contextlib import asynccontextmanager

from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from src.backend.models import (
    Product,
    Launch,
    Milestone,
    Asset,
    Dependency,
    Status,
    AssetType,
    EntityType,
    ArtifactRequest,
    GeneratedArtifact,
    ScenarioRequest,
    Guardrail,
    ICP,
    ValueProp,
    Positioning,
    ProductType,
    WhatIfRequest,
    WhatIfImpact,
    WhatIfResult,
    Scenario,
)
from src.backend.backboard_client import init_backboard_client, get_backboard_client
from src.backend.graph import get_graph, parse_entity
from src.backend.ingestion import ingest_document, ingest_text, confirm_entities
from src.backend.roadmap import (
    get_timeline,
    calculate_critical_path,
    propagate_slip,
    compute_status_rollup,
    get_overdue_items,
    get_upcoming_items,
)
from src.backend.artifacts import generate_artifact
from src.backend.drift import get_all_alerts, get_alerts_summary
from src.backend.guardrails import build_guardrails, merge_guardrails


@asynccontextmanager
async def lifespan(app: FastAPI):
    api_key = os.environ.get("BACKBOARD_API_KEY")
    if api_key:
        await init_backboard_client(api_key)
    yield
    try:
        client = get_backboard_client()
        await client.close()
    except ValueError:
        pass


app = FastAPI(
    title="GTM Manager API",
    description="Go-To-Market planning with persistent memory",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class CreateProductRequest(BaseModel):
    name: str
    description: Optional[str] = None


class CreateLaunchRequest(BaseModel):
    product_id: str
    name: str
    description: Optional[str] = None
    owner: Optional[str] = None
    target_date: Optional[str] = None


class CreateMilestoneRequest(BaseModel):
    product_id: str
    launch_id: str
    name: str
    description: Optional[str] = None
    owner: Optional[str] = None
    due_date: Optional[str] = None


class CreateAssetRequest(BaseModel):
    product_id: str
    launch_id: Optional[str] = None
    name: str
    asset_type: AssetType
    description: Optional[str] = None
    owner: Optional[str] = None
    due_date: Optional[str] = None


class CreateDependencyRequest(BaseModel):
    product_id: str
    source_id: str
    source_type: EntityType
    target_id: str
    target_type: EntityType


class UpdateStatusRequest(BaseModel):
    status: Status


class UpdateEntityRequest(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    owner: Optional[str] = None
    target_date: Optional[str] = None
    due_date: Optional[str] = None


class PasteTextRequest(BaseModel):
    product_id: str
    text: str
    source_name: Optional[str] = "pasted_text"


class ConfirmEntitiesRequest(BaseModel):
    product_id: str
    entities: list[dict]


class GenerateRoadmapRequest(BaseModel):
    model_id: str
    llm_provider: str = "openai"


class RoadmapDraftLaunch(BaseModel):
    name: str
    target_date: Optional[str] = None
    owner: Optional[str] = None


class RoadmapDraftMilestone(BaseModel):
    name: str
    description: str
    due_date: Optional[str] = None
    owner: Optional[str] = None
    depends_on: list[int] = Field(default_factory=list)


class RoadmapDraft(BaseModel):
    launch: RoadmapDraftLaunch
    milestones: list[RoadmapDraftMilestone]


class RoadmapCompareRequest(BaseModel):
    draft: RoadmapDraft
    base_launch_id: Optional[str] = None


class MilestoneSummary(BaseModel):
    name: str
    description: Optional[str] = None
    due_date: Optional[str] = None
    owner: Optional[str] = None


class LaunchSummary(BaseModel):
    id: str
    name: str
    target_date: Optional[str] = None
    owner: Optional[str] = None
    revision_label: Optional[str] = None


class RoadmapCompareItem(BaseModel):
    name: str
    status: str
    draft: Optional[RoadmapDraftMilestone] = None
    base: Optional[MilestoneSummary] = None
    changes: list[str] = []


class RoadmapCompareResponse(BaseModel):
    base_launch: Optional[LaunchSummary] = None
    items: list[RoadmapCompareItem]


class RoadmapAcceptRequest(BaseModel):
    draft: RoadmapDraft
    base_launch_id: Optional[str] = None
    revision_label: Optional[str] = None


class CreateGuardrailRequest(BaseModel):
    id: str
    label: str
    rationale: str


class UpdateGuardrailRequest(BaseModel):
    label: str
    rationale: str


def _validate_guardrail_coverage(milestones: list[dict], guardrails: list[Guardrail], strict: bool = False) -> list[str]:
    """Validate guardrail coverage. Returns list of missing guardrail names.
    
    Args:
        milestones: List of milestone dicts
        guardrails: List of guardrails to check
        strict: If True, raises ValueError on missing guardrails. If False, returns warnings.
    
    Returns:
        List of guardrail names that are missing
    """
    missing = []
    for guardrail in guardrails:
        marker = f"[{guardrail.name}]"
        found = any(
            _milestone_has_guardrail(milestone, marker)
            for milestone in milestones
        )
        if not found:
            missing.append(guardrail.name)
    if missing and strict:
        raise ValueError(f"Guardrails missing from roadmap milestones: {', '.join(missing)}")
    return missing


def _milestone_has_guardrail(milestone: dict, marker: str) -> bool:
    name = milestone["name"]
    description = milestone["description"]
    if not isinstance(name, str) or not isinstance(description, str):
        raise ValueError("Milestones must include name and description strings")
    return marker in f"{name} {description}"


async def _seed_guardrails(
    product_id: str,
    product_type: ProductType,
) -> list[Guardrail]:
    client = get_backboard_client()
    existing_guardrails = await client.list_guardrails()

    # Only consider guardrails for the product_type in scope.
    type_guardrails = [g for g in existing_guardrails if g.product_type == product_type]
    deduped: dict[str, Guardrail] = {}
    duplicates: list[Guardrail] = []
    for guardrail in type_guardrails:
        if guardrail.name in deduped:
            duplicates.append(guardrail)
            continue
        deduped[guardrail.name] = guardrail
    for guardrail in duplicates:
        await client.delete_guardrail(guardrail.id)
    existing_guardrails = list(deduped.values())

    base_guardrails = build_guardrails(product_type)
    existing_ids = {g.name for g in existing_guardrails}
    new_guardrails = [g for g in base_guardrails if g.name not in existing_ids]
    for guardrail in new_guardrails:
        await client.store_guardrail(guardrail)
    return merge_guardrails(existing_guardrails, new_guardrails)


def _date_to_str(value) -> Optional[str]:
    if not value:
        return None
    return value.isoformat()


def _normalize_name(name: str) -> str:
    return " ".join(name.strip().lower().split())


def _latest_launch(launches: list[Launch]) -> Optional[Launch]:
    if not launches:
        return None
    return max(launches, key=lambda l: l.created_at)


def _milestone_summary(milestone: Milestone) -> MilestoneSummary:
    return MilestoneSummary(
        name=milestone.name,
        description=milestone.description,
        due_date=_date_to_str(milestone.due_date),
        owner=milestone.owner,
    )


def _launch_summary(launch: Launch) -> LaunchSummary:
    return LaunchSummary(
        id=launch.id,
        name=launch.name,
        target_date=_date_to_str(launch.target_date),
        owner=launch.owner,
        revision_label=launch.revision_label,
    )


def _compare_roadmaps(
    draft: RoadmapDraft,
    base_launch: Optional[Launch],
    base_milestones: list[Milestone],
) -> RoadmapCompareResponse:
    base_map = {_normalize_name(m.name): m for m in base_milestones}
    base_used = set()
    items: list[RoadmapCompareItem] = []

    for milestone in draft.milestones:
        key = _normalize_name(milestone.name)
        base = base_map.get(key)
        if not base:
            items.append(
                RoadmapCompareItem(
                    name=milestone.name,
                    status="added",
                    draft=milestone,
                    base=None,
                    changes=[],
                )
            )
            continue

        base_used.add(key)
        changes = []
        base_due = _date_to_str(base.due_date)
        if (base.description or "") != (milestone.description or ""):
            changes.append("description")
        if (base.owner or "") != (milestone.owner or ""):
            changes.append("owner")
        if (base_due or "") != (milestone.due_date or ""):
            changes.append("due_date")

        status = "modified" if changes else "unchanged"
        items.append(
            RoadmapCompareItem(
                name=milestone.name,
                status=status,
                draft=milestone,
                base=_milestone_summary(base),
                changes=changes,
            )
        )

    for milestone in base_milestones:
        key = _normalize_name(milestone.name)
        if key in base_used:
            continue
        items.append(
            RoadmapCompareItem(
                name=milestone.name,
                status="removed",
                draft=None,
                base=_milestone_summary(milestone),
                changes=[],
            )
        )

    return RoadmapCompareResponse(
        base_launch=_launch_summary(base_launch) if base_launch else None,
        items=items,
    )


async def _build_roadmap_draft(
    product_id: str,
    request: GenerateRoadmapRequest,
) -> RoadmapDraft:
    graph = get_graph()
    product = await graph.get_product(product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    if not product.description:
        raise HTTPException(status_code=400, detail="Product description is required")

    client = get_backboard_client()
    description = product.description
    if not product.product_type:
        classification = await client.classify_product_type(
            product_id=product_id,
            product_name=product.name,
            product_description=description,
            model_name=request.model_id,
            llm_provider=request.llm_provider,
        )
        product.product_type = classification.product_type
        await graph.update_entity(product_id, product)

    guardrails = await _seed_guardrails(
        product_id,
        product.product_type,
    )

    roadmap_data = await client.generate_roadmap(
        product_id=product_id,
        product_name=product.name,
        product_description=description,
        model_name=request.model_id,
        llm_provider=request.llm_provider,
    )
    audit = await client.audit_guardrails(
        product_id=product_id,
        product_name=product.name,
        product_description=description,
        milestones=roadmap_data["milestones"],
        guardrails=guardrails,
        model_name=request.model_id,
        llm_provider=request.llm_provider,
    )
    audit_milestones = audit["milestones"]
    new_guardrails = audit["new_guardrails"]
    existing_ids = {g.name for g in guardrails}
    new_guardrail_entities = [
        Guardrail(
            product_id="global",
            product_type=product.product_type,
            name=guardrail["id"],
            label=guardrail["label"],
            rationale=guardrail["rationale"],
        )
        for guardrail in new_guardrails
        if guardrail["id"] not in existing_ids
    ]
    guardrails = merge_guardrails(guardrails, new_guardrail_entities)
    for guardrail in new_guardrail_entities:
        await client.store_guardrail(guardrail)

    missing_guardrails = _validate_guardrail_coverage(audit_milestones, guardrails, strict=False)
    # Log warnings but don't fail - drafts are for review
    if missing_guardrails:
        import logging
        logger = logging.getLogger(__name__)
        logger.warning(f"Guardrails not tagged in draft milestones: {', '.join(missing_guardrails)}")
    roadmap_data["milestones"] = audit_milestones

    launch_data = roadmap_data["launch"]
    launch = RoadmapDraftLaunch(
        name=launch_data["name"],
        target_date=launch_data["target_date"],
        owner=launch_data["owner"],
    )
    milestones = [
        RoadmapDraftMilestone(
            name=m_data["name"],
            description=m_data["description"],
            owner=m_data["owner"],
            due_date=m_data["due_date"],
        )
        for m_data in roadmap_data["milestones"]
    ]
    return RoadmapDraft(launch=launch, milestones=milestones)


@app.get("/api/health")
async def health_check():
    return {"status": "ok"}


@app.post("/api/products", response_model=Product)
async def create_product(request: CreateProductRequest):
    graph = get_graph()
    product = await graph.create_product(request.name, request.description)
    return product


@app.get("/api/products")
async def list_products():
    graph = get_graph()
    products = await graph.list_products()
    return {"products": [p.model_dump() for p in products]}


@app.get("/api/products/{product_id}")
async def get_product(product_id: str):
    graph = get_graph()
    product = await graph.get_product(product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    return product.model_dump()


@app.delete("/api/products/{product_id}")
async def delete_product(product_id: str):
    """Delete a product and all its related entities."""
    client = get_backboard_client()
    success = await client.delete_assistant(product_id)
    if not success:
        raise HTTPException(status_code=404, detail="Product not found or could not be deleted")
    return {"deleted": True}


@app.post("/api/launches", response_model=Launch)
async def create_launch(request: CreateLaunchRequest):
    graph = get_graph()
    from datetime import date as date_type

    target_date = None
    if request.target_date:
        target_date = date_type.fromisoformat(request.target_date)

    launch = Launch(
        product_id=request.product_id,
        name=request.name,
        description=request.description,
        owner=request.owner,
        target_date=target_date,
    )
    return await graph.create_entity(request.product_id, launch)


@app.get("/api/products/{product_id}/launches")
async def list_launches(product_id: str):
    graph = get_graph()
    launches = await graph.list_launches(product_id)
    return {"launches": [l.model_dump() for l in launches]}


@app.get("/api/products/{product_id}/launches/{launch_id}")
async def get_launch(product_id: str, launch_id: str):
    graph = get_graph()
    data = await graph.get_launch_with_details(product_id, launch_id)
    if not data:
        raise HTTPException(status_code=404, detail="Launch not found")

    return {
        "launch": data["launch"].model_dump(),
        "milestones": [m.model_dump() for m in data["milestones"]],
        "assets": [a.model_dump() for a in data["assets"]],
        "dependencies": [d.model_dump() for d in data["dependencies"]],
        "risks": [r.model_dump() for r in data["risks"]],
        "assumptions": [a.model_dump() for a in data["assumptions"]],
    }


@app.post("/api/milestones", response_model=Milestone)
async def create_milestone(request: CreateMilestoneRequest):
    graph = get_graph()
    from datetime import date as date_type

    due_date = None
    if request.due_date:
        due_date = date_type.fromisoformat(request.due_date)

    milestone = Milestone(
        product_id=request.product_id,
        launch_id=request.launch_id,
        name=request.name,
        description=request.description,
        owner=request.owner,
        due_date=due_date,
    )
    return await graph.create_entity(request.product_id, milestone)


@app.get("/api/products/{product_id}/milestones")
async def list_milestones(product_id: str, launch_id: Optional[str] = None):
    graph = get_graph()
    milestones = await graph.list_milestones(product_id, launch_id)
    return {"milestones": [m.model_dump() for m in milestones]}


@app.post("/api/assets", response_model=Asset)
async def create_asset(request: CreateAssetRequest):
    graph = get_graph()
    from datetime import date as date_type

    due_date = None
    if request.due_date:
        due_date = date_type.fromisoformat(request.due_date)

    asset = Asset(
        product_id=request.product_id,
        launch_id=request.launch_id,
        name=request.name,
        asset_type=request.asset_type,
        description=request.description,
        owner=request.owner,
        due_date=due_date,
    )
    return await graph.create_entity(request.product_id, asset)


@app.get("/api/products/{product_id}/assets")
async def list_assets(product_id: str, launch_id: Optional[str] = None):
    graph = get_graph()
    assets = await graph.list_assets(product_id, launch_id)
    return {"assets": [a.model_dump() for a in assets]}


@app.post("/api/dependencies", response_model=Dependency)
async def create_dependency(request: CreateDependencyRequest):
    graph = get_graph()
    dependency = Dependency(
        product_id=request.product_id,
        name=f"{request.source_id} -> {request.target_id}",
        source_id=request.source_id,
        source_type=request.source_type,
        target_id=request.target_id,
        target_type=request.target_type,
    )
    return await graph.create_entity(request.product_id, dependency)


@app.get("/api/products/{product_id}/dependencies")
async def list_dependencies(
    product_id: str,
    source_id: Optional[str] = None,
    target_id: Optional[str] = None,
):
    graph = get_graph()
    deps = await graph.list_dependencies(product_id, source_id, target_id)
    return {"dependencies": [d.model_dump() for d in deps]}


@app.patch("/api/products/{product_id}/items/{item_id}/status")
async def update_item_status(
    product_id: str,
    item_id: str,
    request: UpdateStatusRequest,
):
    graph = get_graph()
    entity = await graph.update_status(product_id, item_id, request.status)
    if not entity:
        raise HTTPException(status_code=404, detail="Item not found")
    return entity.model_dump()


@app.patch("/api/products/{product_id}/items/{item_id}")
async def update_item(
    product_id: str,
    item_id: str,
    request: UpdateEntityRequest,
):
    graph = get_graph()
    entity = await graph.get_entity(product_id, item_id)
    if not entity:
        raise HTTPException(status_code=404, detail="Item not found")

    if request.name:
        entity.name = request.name
    if request.description:
        entity.description = request.description
    if request.owner and hasattr(entity, "owner"):
        entity.owner = request.owner

    from datetime import date as date_type

    if request.target_date and hasattr(entity, "target_date"):
        entity.target_date = date_type.fromisoformat(request.target_date)
    if request.due_date and hasattr(entity, "due_date"):
        entity.due_date = date_type.fromisoformat(request.due_date)

    updated = await graph.update_entity(product_id, entity)
    return updated.model_dump()


@app.delete("/api/products/{product_id}/items/{item_id}")
async def delete_item(product_id: str, item_id: str):
    graph = get_graph()
    success = await graph.delete_entity(product_id, item_id)
    if not success:
        raise HTTPException(status_code=404, detail="Item not found")
    return {"deleted": True}


@app.post("/api/ingest/upload")
async def upload_document(
    product_id: str = Form(...),
    file: UploadFile = File(...),
):
    content = await file.read()
    result = await ingest_document(product_id, content, file.filename or "upload")
    return {
        "doc_id": result.doc_id,
        "doc_name": result.doc_name,
        "extracted_entities": [
            {
                "entity": e.entity.model_dump(),
                "confidence": e.confidence,
                "matched_existing_id": e.matched_existing_id,
                "is_duplicate": e.is_duplicate,
            }
            for e in result.extracted_entities
        ],
    }


@app.post("/api/ingest/paste")
async def paste_text(request: PasteTextRequest):
    result = await ingest_text(
        request.product_id,
        request.text,
        request.source_name or "pasted_text",
    )
    return {
        "doc_id": result.doc_id,
        "doc_name": result.doc_name,
        "extracted_entities": [
            {
                "entity": e.entity.model_dump(),
                "confidence": e.confidence,
                "matched_existing_id": e.matched_existing_id,
                "is_duplicate": e.is_duplicate,
            }
            for e in result.extracted_entities
        ],
    }


@app.post("/api/graph/confirm")
async def confirm_extracted_entities(request: ConfirmEntitiesRequest):
    entities = []
    for data in request.entities:
        entity = parse_entity({"content": data} if "content" not in data else data)
        entities.append(entity)

    confirmed = await confirm_entities(request.product_id, entities)
    return {"confirmed": [e.model_dump() for e in confirmed]}


@app.get("/api/products/{product_id}/timeline")
async def get_product_timeline(
    product_id: str,
    launch_id: Optional[str] = None,
):
    items = await get_timeline(product_id, launch_id)
    return {"timeline": [item.model_dump() for item in items]}


@app.get("/api/products/{product_id}/launches/{launch_id}/critical-path")
async def get_critical_path(product_id: str, launch_id: str):
    path = await calculate_critical_path(product_id, launch_id)
    return {"critical_path": path}


@app.post("/api/products/{product_id}/scenario/slip")
async def simulate_slip_for_product(product_id: str, request: ScenarioRequest):
    result = await propagate_slip(product_id, request)
    return result.model_dump()


@app.post("/api/products/{product_id}/scenario/what-if", response_model=WhatIfResult)
async def analyze_what_if(product_id: str, request: WhatIfRequest):
    """Analyze a what-if scenario using LLM against the current roadmap."""
    graph = get_graph()
    product = await graph.get_product(product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")

    timeline = await get_timeline(product_id)
    launches = await graph.list_launches(product_id)
    dependencies = await graph.list_dependencies(product_id)

    roadmap_lines = [f"Product: {product.name}"]
    if product.description:
        roadmap_lines.append(f"Description: {product.description}")
    roadmap_lines.append("")

    roadmap_lines.append("LAUNCHES:")
    for launch in launches:
        date_str = launch.target_date.isoformat() if launch.target_date else "TBD"
        roadmap_lines.append(f"- {launch.name} (Target: {date_str}, Status: {launch.status.value})")

    roadmap_lines.append("")
    roadmap_lines.append("TIMELINE ITEMS:")
    for item in timeline:
        date_str = item.end_date.isoformat() if item.end_date else "TBD"
        owner_str = f", Owner: {item.owner}" if item.owner else ""
        critical_str = " [CRITICAL PATH]" if item.is_critical_path else ""
        roadmap_lines.append(
            f"- [{item.type.value}] {item.name} (Due: {date_str}, Status: {item.status.value}{owner_str}){critical_str}"
        )

    roadmap_lines.append("")
    roadmap_lines.append("DEPENDENCIES:")
    for dep in dependencies:
        roadmap_lines.append(f"- {dep.source_id} -> {dep.target_id}")

    roadmap_context = "\n".join(roadmap_lines)

    client = get_backboard_client()
    result = await client.analyze_scenario(
        product_id=product_id,
        roadmap_context=roadmap_context,
        scenario_text=request.scenario_text,
    )

    impacts = [
        WhatIfImpact(
            item_name=i.get("item_name", "Unknown"),
            impact_type=i.get("impact_type", "risk"),
            description=i.get("description", ""),
            severity=i.get("severity", "medium"),
        )
        for i in result.get("impacts", [])
    ]

    return WhatIfResult(
        scenario_summary=result.get("scenario_summary", ""),
        impacts=impacts,
        recommendations=result.get("recommendations", []),
    )


# ============================================================================
# Scenario CRUD Endpoints
# ============================================================================


class CreateScenarioRequest(BaseModel):
    scenario_text: str
    result_summary: Optional[str] = None
    result_impacts: list[dict] = []
    result_recommendations: list[str] = []


@app.post("/api/products/{product_id}/scenarios", response_model=Scenario)
async def create_scenario(product_id: str, request: CreateScenarioRequest):
    """Save a what-if scenario with its analysis results."""
    graph = get_graph()
    product = await graph.get_product(product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")

    # Generate a short name from the scenario text
    name = request.scenario_text[:50] + ("..." if len(request.scenario_text) > 50 else "")

    scenario = Scenario(
        product_id=product_id,
        name=name,
        scenario_text=request.scenario_text,
        result_summary=request.result_summary,
        result_impacts=request.result_impacts,
        result_recommendations=request.result_recommendations,
    )
    created = await graph.create_entity(product_id, scenario)
    return created


@app.get("/api/products/{product_id}/scenarios")
async def list_scenarios(product_id: str):
    """List saved scenarios for a product."""
    graph = get_graph()
    scenarios = await graph.list_entities(product_id, EntityType.SCENARIO)
    return {
        "scenarios": [
            s.model_dump() for s in scenarios if isinstance(s, Scenario)
        ]
    }


@app.delete("/api/products/{product_id}/scenarios/{scenario_id}")
async def delete_scenario(product_id: str, scenario_id: str):
    """Delete a saved scenario."""
    graph = get_graph()
    success = await graph.delete_entity(product_id, scenario_id)
    if not success:
        raise HTTPException(status_code=404, detail="Scenario not found")
    return {"deleted": True}


@app.get("/api/products/{product_id}/launches/{launch_id}/status-rollup")
async def get_status_rollup(product_id: str, launch_id: str):
    rollup = await compute_status_rollup(product_id, launch_id)
    return rollup


@app.post("/api/artifacts/generate", response_model=GeneratedArtifact)
async def generate_artifact_endpoint(request: ArtifactRequest):
    artifact = await generate_artifact(request)
    return artifact


@app.get("/api/products/{product_id}/alerts")
async def get_alerts(product_id: str):
    alerts = await get_all_alerts(product_id)
    return {"alerts": [a.model_dump() for a in alerts]}


@app.get("/api/products/{product_id}/alerts/summary")
async def get_alerts_summary_endpoint(product_id: str):
    summary = await get_alerts_summary(product_id)
    return summary


@app.get("/api/products/{product_id}/overdue")
async def get_overdue(product_id: str):
    items = await get_overdue_items(product_id)
    return {"overdue": [item.model_dump() for item in items]}


@app.get("/api/products/{product_id}/upcoming")
async def get_upcoming(product_id: str, days: int = 7):
    items = await get_upcoming_items(product_id, days)
    return {"upcoming": [item.model_dump() for item in items]}


@app.get("/api/models")
async def list_models():
    """List available LLM models from Backboard."""
    client = get_backboard_client()
    models = await client.list_models()
    return {"models": models}


@app.post("/api/products/{product_id}/roadmap-draft")
async def generate_roadmap_draft(product_id: str, request: GenerateRoadmapRequest):
    """Generate a roadmap draft without persisting milestones."""
    draft = await _build_roadmap_draft(product_id, request)
    return draft.model_dump()


@app.post("/api/products/{product_id}/roadmap-compare", response_model=RoadmapCompareResponse)
async def compare_roadmap(product_id: str, request: RoadmapCompareRequest):
    graph = get_graph()
    base_launch = None
    if request.base_launch_id:
        entity = await graph.get_entity(product_id, request.base_launch_id, EntityType.LAUNCH)
        if not entity or not isinstance(entity, Launch):
            raise HTTPException(status_code=404, detail="Base launch not found")
        base_launch = entity
    else:
        launches = await graph.list_launches(product_id)
        base_launch = _latest_launch(launches)

    base_milestones = []
    if base_launch:
        base_milestones = await graph.list_milestones(product_id, base_launch.id)

    comparison = _compare_roadmaps(request.draft, base_launch, base_milestones)
    return comparison


@app.post("/api/products/{product_id}/roadmap-accept")
async def accept_roadmap(product_id: str, request: RoadmapAcceptRequest):
    graph = get_graph()
    product = await graph.get_product(product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")

    from datetime import date as date_type

    target_date = None
    if request.draft.launch.target_date:
        target_date = date_type.fromisoformat(request.draft.launch.target_date)

    launch = Launch(
        product_id=product_id,
        name=request.draft.launch.name,
        description=f"AI-generated launch for {product.name}",
        owner=request.draft.launch.owner,
        target_date=target_date,
        revision_of=request.base_launch_id,
        revision_label=request.revision_label,
    )
    created_launch = await graph.create_entity(product_id, launch)

    created_entities = [{"type": "launch", "entity": created_launch.model_dump()}]
    for milestone_data in request.draft.milestones:
        due_date = None
        if milestone_data.due_date:
            due_date = date_type.fromisoformat(milestone_data.due_date)
        milestone = Milestone(
            product_id=product_id,
            launch_id=created_launch.id,
            name=milestone_data.name,
            description=milestone_data.description,
            owner=milestone_data.owner,
            due_date=due_date,
        )
        created_milestone = await graph.create_entity(product_id, milestone)
        created_entities.append(
            {"type": "milestone", "entity": created_milestone.model_dump()}
        )

    return {
        "product_id": product_id,
        "launch_id": created_launch.id,
        "created_entities": created_entities,
    }


@app.post("/api/products/{product_id}/generate-roadmap")
async def generate_roadmap(product_id: str, request: GenerateRoadmapRequest):
    """Generate a roadmap with milestones using LLM."""
    graph = get_graph()
    product = await graph.get_product(product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")

    draft = await _build_roadmap_draft(product_id, request)

    from datetime import date as date_type

    created_entities = []

    target_date = None
    if draft.launch.target_date:
        target_date = date_type.fromisoformat(draft.launch.target_date)

    launch = Launch(
        product_id=product_id,
        name=draft.launch.name,
        description=f"AI-generated launch for {product.name}",
        owner=draft.launch.owner,
        target_date=target_date,
    )
    created_launch = await graph.create_entity(product_id, launch)
    created_entities.append({"type": "launch", "entity": created_launch.model_dump()})

    # Track milestone IDs by index for dependency creation
    milestone_ids: list[str] = []
    
    for m_data in draft.milestones:
        due_date = None
        if m_data.due_date:
            due_date = date_type.fromisoformat(m_data.due_date)

        milestone = Milestone(
            product_id=product_id,
            launch_id=created_launch.id,
            name=m_data.name,
            description=m_data.description,
            owner=m_data.owner,
            due_date=due_date,
        )
        created_milestone = await graph.create_entity(product_id, milestone)
        milestone_ids.append(created_milestone.id)
        created_entities.append({"type": "milestone", "entity": created_milestone.model_dump()})

    # Create dependencies based on depends_on indices
    for idx, m_data in enumerate(draft.milestones):
        target_id = milestone_ids[idx]
        for dep_idx in m_data.depends_on:
            if 0 <= dep_idx < len(milestone_ids) and dep_idx != idx:
                source_id = milestone_ids[dep_idx]
                dependency = Dependency(
                    product_id=product_id,
                    name=f"{draft.milestones[dep_idx].name} -> {m_data.name}",
                    source_id=source_id,
                    source_type=EntityType.MILESTONE,
                    target_id=target_id,
                    target_type=EntityType.MILESTONE,
                )
                created_dep = await graph.create_entity(product_id, dependency)
                created_entities.append({"type": "dependency", "entity": created_dep.model_dump()})

    return {
        "product_id": product_id,
        "launch_id": created_launch.id,
        "created_entities": created_entities,
    }


def _require_product_type(product: Product) -> ProductType:
    if not product.product_type:
        raise HTTPException(status_code=400, detail="Product type is required to manage guardrails")
    return product.product_type


@app.get("/api/products/{product_id}/guardrails")
async def list_guardrails(product_id: str):
    graph = get_graph()
    product = await graph.get_product(product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    product_type = _require_product_type(product)

    guardrails = await _seed_guardrails(
        product_id,
        product_type,
    )

    return {
        "product_id": product_id,
        "product_type": product_type.value,
        "guardrails": [
            {"id": g.name, "label": g.label, "rationale": g.rationale}
            for g in sorted(guardrails, key=lambda item: item.name)
        ],
    }


@app.post("/api/products/{product_id}/guardrails")
async def create_guardrail(product_id: str, request: CreateGuardrailRequest):
    graph = get_graph()
    product = await graph.get_product(product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    product_type = _require_product_type(product)

    client = get_backboard_client()
    existing_guardrails = await client.list_guardrails()
    existing_ids = {g.name for g in existing_guardrails if g.product_type == product_type}
    if request.id in existing_ids:
        raise HTTPException(status_code=400, detail="Guardrail id already exists")

    guardrail = Guardrail(
        product_id="global",
        product_type=product_type,
        name=request.id,
        label=request.label,
        rationale=request.rationale,
    )
    return await client.store_guardrail(guardrail)


@app.patch("/api/products/{product_id}/guardrails/{guardrail_id}")
async def update_guardrail(
    product_id: str,
    guardrail_id: str,
    request: UpdateGuardrailRequest,
):
    graph = get_graph()
    product = await graph.get_product(product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    _require_product_type(product)
    client = get_backboard_client()
    existing_guardrails = await client.list_guardrails()

    target = next(
        (
            g
            for g in existing_guardrails
            if g.name == guardrail_id and g.product_type == product.product_type
        ),
        None,
    )
    if not target:
        raise HTTPException(status_code=404, detail="Guardrail not found")

    target.label = request.label
    target.rationale = request.rationale
    return await client.update_guardrail(target)


@app.delete("/api/products/{product_id}/guardrails/{guardrail_id}")
async def delete_guardrail(product_id: str, guardrail_id: str):
    graph = get_graph()
    product = await graph.get_product(product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    _require_product_type(product)
    client = get_backboard_client()
    existing_guardrails = await client.list_guardrails()

    target = next(
        (
            g
            for g in existing_guardrails
            if g.name == guardrail_id and g.product_type == product.product_type
        ),
        None,
    )
    if not target:
        raise HTTPException(status_code=404, detail="Guardrail not found")

    deleted = await client.delete_guardrail(target.id)
    if not deleted:
        raise HTTPException(status_code=500, detail="Guardrail could not be deleted")
    return {"deleted": True, "id": guardrail_id}


# ============================================================================
# Global Guardrails Endpoints (product-agnostic)
# ============================================================================


@app.get("/api/guardrails")
async def list_all_guardrails():
    """List all guardrails (global, no product association)."""
    client = get_backboard_client()
    guardrails = await client.list_guardrails()
    return {
        "guardrails": [
            {"id": g.name, "label": g.label, "rationale": g.rationale, "product_type": g.product_type.value if g.product_type else None}
            for g in sorted(guardrails, key=lambda item: item.name)
        ],
    }


@app.post("/api/guardrails")
async def create_global_guardrail(request: CreateGuardrailRequest):
    """Create a global guardrail."""
    client = get_backboard_client()
    existing_guardrails = await client.list_guardrails()
    existing_ids = {g.name for g in existing_guardrails}
    if request.id in existing_ids:
        raise HTTPException(status_code=400, detail="Guardrail id already exists")

    guardrail = Guardrail(
        product_id="global",
        product_type=None,
        name=request.id,
        label=request.label,
        rationale=request.rationale,
    )
    return await client.store_guardrail(guardrail)


@app.patch("/api/guardrails/{guardrail_id}")
async def update_global_guardrail(guardrail_id: str, request: UpdateGuardrailRequest):
    """Update a global guardrail."""
    client = get_backboard_client()
    existing_guardrails = await client.list_guardrails()

    target = next((g for g in existing_guardrails if g.name == guardrail_id), None)
    if not target:
        raise HTTPException(status_code=404, detail="Guardrail not found")

    target.label = request.label
    target.rationale = request.rationale
    return await client.update_guardrail(target)


@app.delete("/api/guardrails/{guardrail_id}")
async def delete_global_guardrail(guardrail_id: str):
    """Delete a global guardrail."""
    client = get_backboard_client()
    existing_guardrails = await client.list_guardrails()

    target = next((g for g in existing_guardrails if g.name == guardrail_id), None)
    if not target:
        raise HTTPException(status_code=404, detail="Guardrail not found")

    deleted = await client.delete_guardrail(target.id)
    if not deleted:
        raise HTTPException(status_code=500, detail="Guardrail could not be deleted")
    return {"deleted": True, "id": guardrail_id}


@app.get("/api/products/{product_id}/execution-data")
async def get_execution_data(product_id: str, launch_id: Optional[str] = None, days: int = 7):
    """Get all execution data in a single request to avoid N+1 calls."""
    graph = get_graph()
    
    launches = await graph.list_launches(product_id)
    timeline = await get_timeline(product_id, launch_id)
    upcoming = await get_upcoming_items(product_id, days)
    
    rollups = []
    for launch in launches:
        rollup = await compute_status_rollup(product_id, launch.id)
        rollup["launch_name"] = launch.name
        rollup["launch_id"] = launch.id
        rollups.append(rollup)
    
    # Filter timeline by launch if specified
    timeline_data = [item.model_dump() for item in timeline]
    if launch_id:
        timeline_data = [item for item in timeline_data if item.get("launch_id") == launch_id or item.get("id") == launch_id]
    
    return {
        "launches": [l.model_dump() for l in launches],
        "timeline": timeline_data,
        "upcoming": [item.model_dump() for item in upcoming],
        "rollups": rollups,
    }


# ============================================================================
# Messaging Endpoints
# ============================================================================

@app.get("/api/products/{product_id}/messaging")
async def get_messaging_data(product_id: str):
    """Get all messaging data (ICPs, value props, positioning)."""
    graph = get_graph()
    
    icps = await graph.list_entities(product_id, EntityType.ICP)
    value_props = await graph.list_entities(product_id, EntityType.VALUE_PROP)
    positioning = await graph.list_entities(product_id, EntityType.POSITIONING)
    
    return {
        "icps": [e.model_dump() for e in icps if isinstance(e, ICP)],
        "value_props": [e.model_dump() for e in value_props if isinstance(e, ValueProp)],
        "positioning": [e.model_dump() for e in positioning if isinstance(e, Positioning)],
    }


class CreateICPRequest(BaseModel):
    name: str
    segment: Optional[str] = None
    description: Optional[str] = None


class CreateValuePropRequest(BaseModel):
    name: str
    benefit: Optional[str] = None
    description: Optional[str] = None


class CreatePositioningRequest(BaseModel):
    name: str
    pillar: Optional[str] = None
    messaging: Optional[str] = None
    description: Optional[str] = None


@app.post("/api/products/{product_id}/messaging/generate")
async def generate_messaging(product_id: str):
    """Generate ICPs, value props, and positioning from product description."""
    graph = get_graph()
    product = await graph.get_product(product_id)
    
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    if not product.description:
        raise HTTPException(status_code=400, detail="Product description is required to generate messaging")
    
    client = get_backboard_client()
    
    data = await client.generate_messaging(
        product_id=product_id,
        product_name=product.name,
        product_description=product.description,
    )
    
    created_count = 0
    
    # Create ICPs
    for icp_data in data.get("icps", []):
        icp = ICP(
            product_id=product_id,
            name=icp_data.get("name", "Unnamed ICP"),
            segment=icp_data.get("segment"),
            description=icp_data.get("description"),
        )
        await graph.create_entity(product_id, icp)
        created_count += 1
    
    # Create Value Props
    for vp_data in data.get("value_props", []):
        vp = ValueProp(
            product_id=product_id,
            name=vp_data.get("name", "Unnamed Value Prop"),
            benefit=vp_data.get("benefit", ""),
            description=vp_data.get("description"),
        )
        await graph.create_entity(product_id, vp)
        created_count += 1
    
    # Create Positioning
    for pos_data in data.get("positioning", []):
        pos = Positioning(
            product_id=product_id,
            name=pos_data.get("name", "Unnamed Positioning"),
            pillar=pos_data.get("pillar", pos_data.get("name", "")),
            messaging=pos_data.get("messaging", ""),
            description=pos_data.get("description"),
        )
        await graph.create_entity(product_id, pos)
        created_count += 1
    
    return {"created": created_count}


@app.post("/api/products/{product_id}/messaging/icp")
async def create_icp(product_id: str, request: CreateICPRequest):
    """Create a new ICP."""
    graph = get_graph()
    icp = ICP(
        product_id=product_id,
        name=request.name,
        segment=request.segment,
        description=request.description,
    )
    created = await graph.create_entity(product_id, icp)
    return created.model_dump()


@app.get("/api/products/{product_id}/messaging/icp/{entity_id}")
async def get_icp(product_id: str, entity_id: str):
    """Get an ICP by ID."""
    graph = get_graph()
    entity = await graph.get_entity(product_id, entity_id)
    if not entity or not isinstance(entity, ICP):
        raise HTTPException(status_code=404, detail="ICP not found")
    return entity.model_dump()


@app.patch("/api/products/{product_id}/messaging/icp/{entity_id}")
async def update_icp(product_id: str, entity_id: str, request: CreateICPRequest):
    """Update an ICP."""
    graph = get_graph()
    entity = await graph.get_entity(product_id, entity_id)
    if not entity or not isinstance(entity, ICP):
        raise HTTPException(status_code=404, detail="ICP not found")
    
    entity.name = request.name
    entity.segment = request.segment
    entity.description = request.description
    
    updated = await graph.update_entity(product_id, entity)
    return updated.model_dump()


@app.delete("/api/products/{product_id}/messaging/icp/{entity_id}")
async def delete_icp(product_id: str, entity_id: str):
    """Delete an ICP."""
    graph = get_graph()
    success = await graph.delete_entity(product_id, entity_id)
    if not success:
        raise HTTPException(status_code=404, detail="ICP not found")
    return {"deleted": True}


@app.post("/api/products/{product_id}/messaging/value_prop")
async def create_value_prop(product_id: str, request: CreateValuePropRequest):
    """Create a new value prop."""
    graph = get_graph()
    vp = ValueProp(
        product_id=product_id,
        name=request.name,
        benefit=request.benefit or "",
        description=request.description,
    )
    created = await graph.create_entity(product_id, vp)
    return created.model_dump()


@app.get("/api/products/{product_id}/messaging/value_prop/{entity_id}")
async def get_value_prop(product_id: str, entity_id: str):
    """Get a value prop by ID."""
    graph = get_graph()
    entity = await graph.get_entity(product_id, entity_id)
    if not entity or not isinstance(entity, ValueProp):
        raise HTTPException(status_code=404, detail="Value prop not found")
    return entity.model_dump()


@app.patch("/api/products/{product_id}/messaging/value_prop/{entity_id}")
async def update_value_prop(product_id: str, entity_id: str, request: CreateValuePropRequest):
    """Update a value prop."""
    graph = get_graph()
    entity = await graph.get_entity(product_id, entity_id)
    if not entity or not isinstance(entity, ValueProp):
        raise HTTPException(status_code=404, detail="Value prop not found")
    
    entity.name = request.name
    entity.benefit = request.benefit or ""
    entity.description = request.description
    
    updated = await graph.update_entity(product_id, entity)
    return updated.model_dump()


@app.delete("/api/products/{product_id}/messaging/value_prop/{entity_id}")
async def delete_value_prop(product_id: str, entity_id: str):
    """Delete a value prop."""
    graph = get_graph()
    success = await graph.delete_entity(product_id, entity_id)
    if not success:
        raise HTTPException(status_code=404, detail="Value prop not found")
    return {"deleted": True}


@app.post("/api/products/{product_id}/messaging/positioning")
async def create_positioning(product_id: str, request: CreatePositioningRequest):
    """Create a new positioning."""
    graph = get_graph()
    pos = Positioning(
        product_id=product_id,
        name=request.name,
        pillar=request.pillar or request.name,
        messaging=request.messaging or "",
        description=request.description,
    )
    created = await graph.create_entity(product_id, pos)
    return created.model_dump()


@app.get("/api/products/{product_id}/messaging/positioning/{entity_id}")
async def get_positioning(product_id: str, entity_id: str):
    """Get a positioning by ID."""
    graph = get_graph()
    entity = await graph.get_entity(product_id, entity_id)
    if not entity or not isinstance(entity, Positioning):
        raise HTTPException(status_code=404, detail="Positioning not found")
    return entity.model_dump()


@app.patch("/api/products/{product_id}/messaging/positioning/{entity_id}")
async def update_positioning(product_id: str, entity_id: str, request: CreatePositioningRequest):
    """Update a positioning."""
    graph = get_graph()
    entity = await graph.get_entity(product_id, entity_id)
    if not entity or not isinstance(entity, Positioning):
        raise HTTPException(status_code=404, detail="Positioning not found")
    
    entity.name = request.name
    entity.pillar = request.pillar or request.name
    entity.messaging = request.messaging or ""
    entity.description = request.description
    
    updated = await graph.update_entity(product_id, entity)
    return updated.model_dump()


@app.delete("/api/products/{product_id}/messaging/positioning/{entity_id}")
async def delete_positioning(product_id: str, entity_id: str):
    """Delete a positioning."""
    graph = get_graph()
    success = await graph.delete_entity(product_id, entity_id)
    if not success:
        raise HTTPException(status_code=404, detail="Positioning not found")
    return {"deleted": True}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8001)
