"""Artifact generation: Launch Plan, Messaging Doc, Sales Enablement with citations."""

from typing import Optional
from datetime import datetime

from src.backend.models import (
    EntityType,
    Launch,
    ICP,
    ValueProp,
    Positioning,
    Risk,
    Assumption,
    AssetType,
    Source,
    ArtifactRequest,
    GeneratedArtifact,
)
from src.backend.graph import get_graph, GTMGraph
from src.backend.backboard_client import get_backboard_client, BackboardClient


LAUNCH_PLAN_TEMPLATE = """# Launch Plan: {launch_name}

## Overview
**Target Date:** {target_date}
**Owner:** {owner}
**Status:** {status}

## Product
{product_description}

## Target Segments
{icps}

## Value Propositions
{value_props}

## Key Milestones
{milestones}

## Required Assets
{assets}

## Risks
{risks}

## Assumptions
{assumptions}

---
*Generated: {generated_at}*
"""


MESSAGING_DOC_TEMPLATE = """# Messaging Document: {product_name}

## Positioning
{positioning}

## Target Audiences
{icps}

## Value Propositions by Segment
{value_props_by_segment}

## Key Messages
{key_messages}

## Proof Points
{proof_points}

---
*Generated: {generated_at}*
"""


ENABLEMENT_TEMPLATE = """# Sales Enablement Package: {launch_name}

## Quick Reference

**Launch:** {launch_name}
**Date:** {target_date}
**Key Value Props:** {key_value_props}

## Target Customer Profiles
{icps}

## Objection Handling
{objections}

## Key Talking Points
{talking_points}

## FAQ
{faq}

## Supporting Materials
{materials}

---
*Generated: {generated_at}*
"""


def format_with_citations(text: str, sources: list[Source]) -> str:
    """Format text with inline citations."""
    if not sources:
        return text

    citations = []
    for i, source in enumerate(sources, 1):
        citations.append(f"[{i}] {source.doc_name}: \"{source.snippet[:100]}...\"")

    return f"{text}\n\n**Sources:**\n" + "\n".join(citations)


async def gather_launch_data(
    product_id: str,
    launch_id: str,
    graph: GTMGraph,
    client: BackboardClient,
) -> dict:
    """Gather all data needed for launch artifacts."""
    launch_data = await graph.get_launch_with_details(product_id, launch_id)

    launch: Launch = launch_data.get("launch")
    if not launch:
        return {}

    product = await graph.get_product(product_id)

    icps = await graph.list_entities(product_id, EntityType.ICP)
    value_props = await graph.list_entities(product_id, EntityType.VALUE_PROP)
    positioning = await graph.list_entities(product_id, EntityType.POSITIONING)

    all_sources = []
    for entity_list in [icps, value_props, positioning]:
        for entity in entity_list:
            all_sources.extend(entity.sources)

    return {
        "product": product,
        "launch": launch,
        "milestones": launch_data.get("milestones", []),
        "assets": launch_data.get("assets", []),
        "risks": launch_data.get("risks", []),
        "assumptions": launch_data.get("assumptions", []),
        "icps": [e for e in icps if isinstance(e, ICP)],
        "value_props": [e for e in value_props if isinstance(e, ValueProp)],
        "positioning": [e for e in positioning if isinstance(e, Positioning)],
        "sources": all_sources,
    }


async def generate_launch_plan(
    product_id: str,
    launch_id: str,
    graph: Optional[GTMGraph] = None,
    client: Optional[BackboardClient] = None,
) -> GeneratedArtifact:
    """Generate Launch Plan document with citations."""
    graph = graph or get_graph()
    client = client or get_backboard_client()

    data = await gather_launch_data(product_id, launch_id, graph, client)

    if not data:
        return GeneratedArtifact(
            artifact_type=AssetType.LAUNCH_PLAN,
            content="# Launch Not Found",
            citations=[],
        )

    launch: Launch = data["launch"]
    product = data["product"]

    icps_text = "\n".join([
        f"- **{icp.name}**: {icp.description or icp.segment or ''}"
        for icp in data["icps"]
    ]) or "No segments defined"

    value_props_text = "\n".join([
        f"- **{vp.name}**: {vp.benefit}"
        for vp in data["value_props"]
    ]) or "No value propositions defined"

    milestones_text = "\n".join([
        f"- [ ] **{m.name}** - Due: {m.due_date or 'TBD'} - Owner: {m.owner or 'TBD'} - Status: {m.status.value}"
        for m in data["milestones"]
    ]) or "No milestones defined"

    assets_text = "\n".join([
        f"- [ ] **{a.name}** ({a.asset_type.value}) - Owner: {a.owner or 'TBD'} - Status: {a.status.value}"
        for a in data["assets"]
    ]) or "No assets defined"

    risks_text = "\n".join([
        f"- **{r.name}**: {r.description or ''} (Likelihood: {r.likelihood or 'TBD'}, Impact: {r.impact or 'TBD'})"
        for r in data["risks"]
    ]) or "No risks identified"

    assumptions_text = "\n".join([
        f"- {'✓' if a.validated else '?'} **{a.name}**: {a.description or ''}"
        for a in data["assumptions"]
    ]) or "No assumptions documented"

    content = LAUNCH_PLAN_TEMPLATE.format(
        launch_name=launch.name,
        target_date=launch.target_date or "TBD",
        owner=launch.owner or "TBD",
        status=launch.status.value,
        product_description=product.description if product else "No product description",
        icps=icps_text,
        value_props=value_props_text,
        milestones=milestones_text,
        assets=assets_text,
        risks=risks_text,
        assumptions=assumptions_text,
        generated_at=datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"),
    )

    content = format_with_citations(content, data["sources"][:5])

    return GeneratedArtifact(
        artifact_type=AssetType.LAUNCH_PLAN,
        content=content,
        citations=data["sources"],
    )


async def generate_messaging_doc(
    product_id: str,
    launch_id: str,
    graph: Optional[GTMGraph] = None,
    client: Optional[BackboardClient] = None,
) -> GeneratedArtifact:
    """Generate Messaging Document with citations."""
    graph = graph or get_graph()
    client = client or get_backboard_client()

    data = await gather_launch_data(product_id, launch_id, graph, client)

    if not data:
        return GeneratedArtifact(
            artifact_type=AssetType.MESSAGING_DOC,
            content="# Launch Not Found",
            citations=[],
        )

    product = data["product"]

    positioning_text = "\n".join([
        f"### {p.pillar}\n{p.messaging}"
        for p in data["positioning"]
    ]) or "No positioning defined"

    icps_text = "\n".join([
        f"### {icp.name}\n{icp.description or ''}\n- Characteristics: {', '.join(icp.characteristics) if icp.characteristics else 'TBD'}"
        for icp in data["icps"]
    ]) or "No target audiences defined"

    vp_by_segment = {}
    for vp in data["value_props"]:
        segment = vp.icp_id or "General"
        if segment not in vp_by_segment:
            vp_by_segment[segment] = []
        vp_by_segment[segment].append(vp)

    vp_text_parts = []
    for segment, vps in vp_by_segment.items():
        vp_text_parts.append(f"### {segment}")
        for vp in vps:
            vp_text_parts.append(f"- **{vp.name}**: {vp.benefit}")
    value_props_by_segment = "\n".join(vp_text_parts) or "No value propositions defined"

    key_messages = []
    for vp in data["value_props"][:3]:
        key_messages.append(f"- {vp.benefit}")
    key_messages_text = "\n".join(key_messages) or "No key messages defined"

    proof_points = []
    for vp in data["value_props"]:
        for pp in vp.proof_points[:2]:
            proof_points.append(f"- {pp}")
    proof_points_text = "\n".join(proof_points) or "No proof points documented"

    content = MESSAGING_DOC_TEMPLATE.format(
        product_name=product.name if product else "Product",
        positioning=positioning_text,
        icps=icps_text,
        value_props_by_segment=value_props_by_segment,
        key_messages=key_messages_text,
        proof_points=proof_points_text,
        generated_at=datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"),
    )

    content = format_with_citations(content, data["sources"][:5])

    return GeneratedArtifact(
        artifact_type=AssetType.MESSAGING_DOC,
        content=content,
        citations=data["sources"],
    )


async def generate_enablement(
    product_id: str,
    launch_id: str,
    graph: Optional[GTMGraph] = None,
    client: Optional[BackboardClient] = None,
) -> GeneratedArtifact:
    """Generate Sales Enablement package with citations."""
    graph = graph or get_graph()
    client = client or get_backboard_client()

    data = await gather_launch_data(product_id, launch_id, graph, client)

    if not data:
        return GeneratedArtifact(
            artifact_type=AssetType.ENABLEMENT,
            content="# Launch Not Found",
            citations=[],
        )

    launch: Launch = data["launch"]

    key_vps = ", ".join([vp.name for vp in data["value_props"][:3]]) or "TBD"

    icps_text = "\n".join([
        f"### {icp.name}\n- **Segment:** {icp.segment or 'General'}\n- **Description:** {icp.description or 'TBD'}"
        for icp in data["icps"]
    ]) or "No customer profiles defined"

    objections = await client.search(product_id, "objections concerns pushback", EntityType.LEARNING)
    objections_text = "\n".join([
        f"- **Objection:** {o.get('content', 'Unknown')}"
        for o in objections[:5]
    ]) or "No objections documented yet"

    talking_points = []
    for vp in data["value_props"]:
        talking_points.append(f"- {vp.benefit}")
    talking_points_text = "\n".join(talking_points) or "No talking points defined"

    faq_results = await client.search(product_id, "FAQ question answer", EntityType.ASSET)
    faq_text = "\n".join([
        f"- **Q:** {f.get('content', 'Unknown')}"
        for f in faq_results[:5]
    ]) or "No FAQ entries yet"

    materials = []
    for a in data["assets"]:
        materials.append(f"- [{a.name}] ({a.asset_type.value}) - Status: {a.status.value}")
    materials_text = "\n".join(materials) or "No materials available"

    content = ENABLEMENT_TEMPLATE.format(
        launch_name=launch.name,
        target_date=launch.target_date or "TBD",
        key_value_props=key_vps,
        icps=icps_text,
        objections=objections_text,
        talking_points=talking_points_text,
        faq=faq_text,
        materials=materials_text,
        generated_at=datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"),
    )

    content = format_with_citations(content, data["sources"][:5])

    return GeneratedArtifact(
        artifact_type=AssetType.ENABLEMENT,
        content=content,
        citations=data["sources"],
    )


async def generate_artifact(
    request: ArtifactRequest,
    graph: Optional[GTMGraph] = None,
    client: Optional[BackboardClient] = None,
) -> GeneratedArtifact:
    """Generate artifact based on type."""
    generators = {
        AssetType.LAUNCH_PLAN: generate_launch_plan,
        AssetType.MESSAGING_DOC: generate_messaging_doc,
        AssetType.ENABLEMENT: generate_enablement,
    }

    generator = generators.get(request.artifact_type)
    if not generator:
        return GeneratedArtifact(
            artifact_type=request.artifact_type,
            content=f"# Unsupported artifact type: {request.artifact_type.value}",
            citations=[],
        )

    return await generator(request.product_id, request.launch_id, graph, client)
