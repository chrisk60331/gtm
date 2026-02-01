"""Document ingestion, parsing, and entity extraction."""

import json
import io
from typing import Optional

from src.backend.models import (
    GTMEntity,
    Launch,
    Milestone,
    Asset,
    ICP,
    ValueProp,
    Positioning,
    Risk,
    Assumption,
    Decision,
    Learning,
    Source,
    ExtractedEntity,
    IngestResult,
    AssetType,
    Status,
    generate_id,
)
from src.backend.backboard_client import get_backboard_client, BackboardClient
from src.backend.graph import get_graph, GTMGraph


EXTRACTION_PROMPT = """You are an entity extraction assistant for GTM (Go-To-Market) planning.
Analyze the provided document and extract structured entities.

Extract the following entity types:
- Product: Product names and descriptions
- ICP: Ideal Customer Profiles, segments, personas
- ValueProp: Value propositions, benefits, proof points
- Positioning: Positioning statements, messaging pillars
- Launch: Launch events with dates and owners
- Milestone: Key milestones with dates
- Asset: Deliverables (PRD, deck, landing page, email, enablement, FAQ)
- Risk: Identified risks with likelihood/impact
- Assumption: Assumptions that need validation
- Decision: Decisions made with rationale
- Learning: Learnings from execution

Return a JSON array of extracted entities with this structure:
{
  "entities": [
    {
      "type": "launch|milestone|asset|icp|value_prop|positioning|risk|assumption|decision|learning",
      "name": "Entity name",
      "description": "Description or details",
      "confidence": 0.0-1.0,
      "extra_fields": {}
    }
  ]
}

For dates, use ISO format (YYYY-MM-DD).
For owners, extract any mentioned person names.
Be specific and extract all relevant entities from the text.
"""


async def parse_document(content: bytes, filename: str) -> str:
    """Parse document content to text."""
    extension = filename.lower().split(".")[-1] if "." in filename else ""

    if extension in ("txt", "md", "markdown"):
        return content.decode("utf-8")

    if extension == "docx":
        try:
            from docx import Document

            doc = Document(io.BytesIO(content))
            paragraphs = [p.text for p in doc.paragraphs]
            return "\n".join(paragraphs)
        except ImportError:
            raise ValueError("python-docx required for .docx files")

    return content.decode("utf-8", errors="ignore")


def build_entity_from_extracted(
    data: dict,
    product_id: str,
    source: Source,
) -> Optional[GTMEntity]:
    """Build typed entity from extracted data."""
    entity_type_str = data.get("type", "").lower()
    name = data.get("name", "")
    description = data.get("description", "")
    extra = data.get("extra_fields", {})

    if not name:
        return None

    common = {
        "name": name,
        "description": description,
        "sources": [source],
        "product_id": product_id,
    }

    if entity_type_str == "launch":
        return Launch(
            **common,
            owner=extra.get("owner"),
            target_date=extra.get("target_date"),
            status=Status.NOT_STARTED,
        )

    if entity_type_str == "milestone":
        return Milestone(
            **common,
            launch_id=extra.get("launch_id", ""),
            owner=extra.get("owner"),
            due_date=extra.get("due_date"),
            status=Status.NOT_STARTED,
        )

    if entity_type_str == "asset":
        asset_type_str = extra.get("asset_type", "prd").lower()
        try:
            asset_type = AssetType(asset_type_str)
        except ValueError:
            asset_type = AssetType.PRD

        return Asset(
            **common,
            asset_type=asset_type,
            owner=extra.get("owner"),
            status=Status.NOT_STARTED,
        )

    if entity_type_str == "icp":
        return ICP(
            **common,
            segment=extra.get("segment"),
            characteristics=extra.get("characteristics", []),
        )

    if entity_type_str == "value_prop":
        return ValueProp(
            **common,
            icp_id=extra.get("icp_id"),
            benefit=extra.get("benefit", description),
            proof_points=extra.get("proof_points", []),
        )

    if entity_type_str == "positioning":
        return Positioning(
            **common,
            pillar=extra.get("pillar", name),
            messaging=extra.get("messaging", description),
        )

    if entity_type_str == "risk":
        return Risk(
            **common,
            launch_id=extra.get("launch_id", ""),
            likelihood=extra.get("likelihood"),
            impact=extra.get("impact"),
            mitigation=extra.get("mitigation"),
        )

    if entity_type_str == "assumption":
        return Assumption(
            **common,
            launch_id=extra.get("launch_id"),
            validated=False,
        )

    if entity_type_str == "decision":
        return Decision(
            **common,
            launch_id=extra.get("launch_id"),
            decision_maker=extra.get("decision_maker"),
            rationale=extra.get("rationale"),
        )

    if entity_type_str == "learning":
        return Learning(
            **common,
            launch_id=extra.get("launch_id"),
        )

    return None


async def extract_entities(
    product_id: str,
    text: str,
    doc_id: str,
    doc_name: str,
    client: Optional[BackboardClient] = None,
) -> list[ExtractedEntity]:
    """Extract entities from text using Backboard LLM."""
    client = client or get_backboard_client()

    prompt = f"{EXTRACTION_PROMPT}\n\nDocument content:\n{text[:8000]}"

    response = await client.chat(product_id, prompt)

    try:
        start = response.find("{")
        end = response.rfind("}") + 1
        if start >= 0 and end > start:
            data = json.loads(response[start:end])
        else:
            data = {"entities": []}
    except json.JSONDecodeError:
        data = {"entities": []}

    source = Source(
        doc_id=doc_id,
        doc_name=doc_name,
        snippet=text[:500],
    )

    extracted = []
    for item in data.get("entities", []):
        entity = build_entity_from_extracted(item, product_id, source)
        if entity:
            extracted.append(
                ExtractedEntity(
                    entity=entity,
                    confidence=item.get("confidence", 0.5),
                )
            )

    return extracted


async def dedupe_entities(
    product_id: str,
    entities: list[ExtractedEntity],
    graph: Optional[GTMGraph] = None,
) -> list[ExtractedEntity]:
    """Check for duplicate entities and mark matches."""
    graph = graph or get_graph()

    for extracted in entities:
        entity = extracted.entity
        existing = await graph.search(product_id, entity.name, entity.type)

        for existing_entity in existing:
            if existing_entity.name.lower() == entity.name.lower():
                extracted.matched_existing_id = existing_entity.id
                extracted.is_duplicate = True
                break

    return entities


async def ingest_document(
    product_id: str,
    content: bytes,
    filename: str,
    client: Optional[BackboardClient] = None,
    graph: Optional[GTMGraph] = None,
) -> IngestResult:
    """Ingest a document: parse, extract entities, dedupe."""
    client = client or get_backboard_client()
    graph = graph or get_graph()

    text = await parse_document(content, filename)

    doc_result = await client.upload_document(product_id, text, filename)
    doc_id = doc_result.get("id", generate_id())

    entities = await extract_entities(product_id, text, doc_id, filename, client)
    entities = await dedupe_entities(product_id, entities, graph)

    return IngestResult(
        doc_id=doc_id,
        doc_name=filename,
        extracted_entities=entities,
        raw_text=text,
    )


async def ingest_text(
    product_id: str,
    text: str,
    source_name: str = "pasted_text",
    client: Optional[BackboardClient] = None,
    graph: Optional[GTMGraph] = None,
) -> IngestResult:
    """Ingest pasted text: extract entities, dedupe."""
    client = client or get_backboard_client()
    graph = graph or get_graph()

    doc_result = await client.upload_document(product_id, text, source_name)
    doc_id = doc_result.get("id", generate_id())

    entities = await extract_entities(product_id, text, doc_id, source_name, client)
    entities = await dedupe_entities(product_id, entities, graph)

    return IngestResult(
        doc_id=doc_id,
        doc_name=source_name,
        extracted_entities=entities,
        raw_text=text,
    )


async def confirm_entities(
    product_id: str,
    entities: list[GTMEntity],
    graph: Optional[GTMGraph] = None,
) -> list[GTMEntity]:
    """Confirm and store extracted entities in the graph."""
    graph = graph or get_graph()

    confirmed = []
    for entity in entities:
        stored = await graph.create_entity(product_id, entity)
        confirmed.append(stored)

    return confirmed
