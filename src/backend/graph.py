"""GTM Graph operations - CRUD for all GTM objects via Backboard."""

import json
from typing import Optional, TypeVar, Type
from datetime import datetime

from src.backend.models import (
    GTMEntity,
    EntityType,
    Product,
    Launch,
    Milestone,
    Asset,
    ICP,
    ValueProp,
    Positioning,
    Dependency,
    Risk,
    Assumption,
    Decision,
    Learning,
    Status,
    Guardrail,
    Scenario,
)
from src.backend.backboard_client import get_backboard_client, BackboardClient


T = TypeVar("T", bound=GTMEntity)

ENTITY_TYPE_MAP: dict[EntityType, Type[GTMEntity]] = {
    EntityType.PRODUCT: Product,
    EntityType.LAUNCH: Launch,
    EntityType.MILESTONE: Milestone,
    EntityType.ASSET: Asset,
    EntityType.ICP: ICP,
    EntityType.VALUE_PROP: ValueProp,
    EntityType.POSITIONING: Positioning,
    EntityType.DEPENDENCY: Dependency,
    EntityType.RISK: Risk,
    EntityType.ASSUMPTION: Assumption,
    EntityType.DECISION: Decision,
    EntityType.LEARNING: Learning,
    EntityType.GUARDRAIL: Guardrail,
    EntityType.SCENARIO: Scenario,
}


def parse_entity(data: dict) -> GTMEntity:
    """Parse entity from Backboard memory response."""
    if "content" in data:
        content = json.loads(data["content"])
    else:
        content = data

    entity_type = EntityType(content.get("type"))
    entity_class = ENTITY_TYPE_MAP.get(entity_type, GTMEntity)
    return entity_class.model_validate(content)


class GTMGraph:
    """Graph operations for GTM objects."""

    def __init__(self, client: Optional[BackboardClient] = None):
        self.client = client or get_backboard_client()

    async def create_product(self, name: str, description: Optional[str] = None) -> Product:
        """Create a new product with its own Backboard assistant."""
        product = Product(name=name, description=description)
        assistant_id = await self.client.get_assistant(product.id)
        product.assistant_id = assistant_id
        await self.client.store_entity(product.id, product)
        return product

    async def get_product(self, product_id: str) -> Optional[Product]:
        """Get product by ID."""
        result = await self.client.get_entity(product_id, product_id)
        if result:
            return Product.model_validate(json.loads(result.get("content", "{}")))
        return None

    async def list_products(self) -> list[Product]:
        """List all products."""
        assistants = await self.client._list_assistants()
        products = []
        for assistant in assistants:
            name = assistant.get("name", "")
            if name.startswith("gtm-guardrails-"):
                continue
            if name.startswith("gtm-"):
                product_id = name[4:]
                product = await self.get_product(product_id)
                if product:
                    products.append(product)
        return products

    async def create_entity(self, product_id: str, entity: T) -> T:
        """Create any GTM entity in product's memory."""
        entity.created_at = datetime.utcnow()
        entity.updated_at = datetime.utcnow()
        await self.client.store_entity(product_id, entity)
        return entity

    async def get_entity(
        self,
        product_id: str,
        entity_id: str,
        entity_type: Optional[EntityType] = None,
    ) -> Optional[GTMEntity]:
        """Get entity by ID from product memory."""
        result = await self.client.get_entity(product_id, entity_id)
        if result:
            return parse_entity(result)
        return None

    async def update_entity(self, product_id: str, entity: GTMEntity) -> GTMEntity:
        """Update existing entity."""
        entity.updated_at = datetime.utcnow()
        await self.client.update_entity(product_id, entity)
        return entity

    async def delete_entity(self, product_id: str, entity_id: str) -> bool:
        """Delete entity from product memory."""
        return await self.client.delete_entity(product_id, entity_id)

    async def list_entities(
        self,
        product_id: str,
        entity_type: Optional[EntityType] = None,
    ) -> list[GTMEntity]:
        """List entities from product memory."""
        results = await self.client.list_entities(product_id, entity_type)
        entities = []
        for result in results:
            try:
                entities.append(parse_entity(result))
            except Exception:
                continue
        return entities

    async def list_launches(self, product_id: str) -> list[Launch]:
        """List all launches for a product."""
        entities = await self.list_entities(product_id, EntityType.LAUNCH)
        return [e for e in entities if isinstance(e, Launch)]

    async def list_milestones(
        self,
        product_id: str,
        launch_id: Optional[str] = None,
    ) -> list[Milestone]:
        """List milestones, optionally filtered by launch."""
        entities = await self.list_entities(product_id, EntityType.MILESTONE)
        milestones = [e for e in entities if isinstance(e, Milestone)]
        if launch_id:
            milestones = [m for m in milestones if m.launch_id == launch_id]
        return milestones

    async def list_assets(
        self,
        product_id: str,
        launch_id: Optional[str] = None,
    ) -> list[Asset]:
        """List assets, optionally filtered by launch."""
        entities = await self.list_entities(product_id, EntityType.ASSET)
        assets = [e for e in entities if isinstance(e, Asset)]
        if launch_id:
            assets = [a for a in assets if a.launch_id == launch_id]
        return assets

    async def list_dependencies(
        self,
        product_id: str,
        source_id: Optional[str] = None,
        target_id: Optional[str] = None,
    ) -> list[Dependency]:
        """List dependencies, optionally filtered by source or target."""
        entities = await self.list_entities(product_id, EntityType.DEPENDENCY)
        deps = [e for e in entities if isinstance(e, Dependency)]
        if source_id:
            deps = [d for d in deps if d.source_id == source_id]
        if target_id:
            deps = [d for d in deps if d.target_id == target_id]
        return deps

    async def get_launch_with_details(self, product_id: str, launch_id: str) -> dict:
        """Get launch with all related entities."""
        launch = await self.get_entity(product_id, launch_id, EntityType.LAUNCH)
        if not launch or not isinstance(launch, Launch):
            return {}

        milestones = await self.list_milestones(product_id, launch_id)
        assets = await self.list_assets(product_id, launch_id)
        dependencies = await self.list_dependencies(product_id)

        launch_deps = [
            d
            for d in dependencies
            if d.source_id in [m.id for m in milestones] + [a.id for a in assets]
            or d.target_id in [m.id for m in milestones] + [a.id for a in assets]
        ]

        risks = await self.list_entities(product_id, EntityType.RISK)
        launch_risks = [r for r in risks if isinstance(r, Risk) and r.launch_id == launch_id]

        assumptions = await self.list_entities(product_id, EntityType.ASSUMPTION)
        launch_assumptions = [
            a for a in assumptions if isinstance(a, Assumption) and a.launch_id == launch_id
        ]

        return {
            "launch": launch,
            "milestones": milestones,
            "assets": assets,
            "dependencies": launch_deps,
            "risks": launch_risks,
            "assumptions": launch_assumptions,
        }

    async def update_status(
        self,
        product_id: str,
        entity_id: str,
        status: Status,
    ) -> Optional[GTMEntity]:
        """Update status of a milestone or asset."""
        entity = await self.get_entity(product_id, entity_id)
        if entity and hasattr(entity, "status"):
            entity.status = status
            return await self.update_entity(product_id, entity)
        return None

    async def search(
        self,
        product_id: str,
        query: str,
        entity_type: Optional[EntityType] = None,
    ) -> list[GTMEntity]:
        """Search entities by query."""
        results = await self.client.search(product_id, query, entity_type)
        entities = []
        for result in results:
            try:
                entities.append(parse_entity(result))
            except Exception:
                continue
        return entities


_graph: Optional[GTMGraph] = None


def get_graph() -> GTMGraph:
    """Get singleton GTMGraph instance."""
    global _graph
    if _graph is None:
        _graph = GTMGraph()
    return _graph
