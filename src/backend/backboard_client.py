"""Backboard SDK wrapper for per-product assistant memory."""

import os
import json
import tempfile
from typing import Optional

from backboard import BackboardClient as SDKClient

from src.backend.models import (
    GTMEntity,
    Source,
    EntityType,
    Guardrail,
    ProductClassification,
)


def _format_guardrails(guardrails: list[Guardrail]) -> str:
    lines = []
    for guardrail in guardrails:
        lines.append(f"- [{guardrail.name}] {guardrail.label}: {guardrail.rationale}")
    return "\n".join(lines)


class BackboardClient:
    """Client for Backboard.io with per-product assistant isolation (global guardrails)."""

    BASE_URL = "https://app.backboard.io/api"

    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or os.environ.get("BACKBOARD_API_KEY")
        if not self.api_key:
            raise ValueError("BACKBOARD_API_KEY is required")
        self._assistants: dict[str, str] = {}
        self._guardrail_assistant_id: Optional[str] = None
        self._threads: dict[str, str] = {}
        self._client = SDKClient(api_key=self.api_key, base_url=self.BASE_URL)

    async def close(self):
        await self._client.aclose()

    async def _create_assistant(self, name: str) -> dict:
        """Create a new Backboard assistant."""
        assistant = await self._client.create_assistant(
            name=name,
            description=f"GTM Manager assistant for {name}. Store and retrieve GTM entities."
        )
        return {"id": str(assistant.assistant_id), "name": assistant.name}

    async def _list_assistants(self) -> list[dict]:
        """List all assistants."""
        assistants = await self._client.list_assistants()
        return [{"id": str(a.assistant_id), "name": a.name} for a in assistants]

    async def get_assistant(self, product_id: str) -> str:
        """Get or create assistant for a product."""
        if product_id in self._assistants:
            return self._assistants[product_id]

        assistant_name = f"gtm-{product_id}"
        assistants = await self._list_assistants()
        for assistant in assistants:
            if assistant.get("name") == assistant_name:
                self._assistants[product_id] = assistant["id"]
                return assistant["id"]

        assistant = await self._create_assistant(assistant_name)
        self._assistants[product_id] = assistant["id"]
        return assistant["id"]

    @staticmethod
    def _guardrail_assistant_name() -> str:
        return "gtm-guardrails-global"

    async def get_guardrail_assistant(self) -> str:
        """Get or create the global guardrail assistant."""
        if self._guardrail_assistant_id:
            return self._guardrail_assistant_id

        assistant_name = self._guardrail_assistant_name()
        assistants = await self._list_assistants()
        for assistant in assistants:
            if assistant.get("name") == assistant_name:
                self._guardrail_assistant_id = assistant["id"]
                return assistant["id"]

        assistant = await self._create_assistant(assistant_name)
        self._guardrail_assistant_id = assistant["id"]
        return assistant["id"]

    async def _get_thread(self, product_id: str) -> str:
        """Get or create thread for a product."""
        if product_id in self._threads:
            return self._threads[product_id]

        assistant_id = await self.get_assistant(product_id)
        thread = await self._client.create_thread(assistant_id)
        self._threads[product_id] = str(thread.thread_id)
        return str(thread.thread_id)

    async def store_entity(self, product_id: str, entity: GTMEntity) -> dict:
        """Store GTM object in product's assistant memory."""
        assistant_id = await self.get_assistant(product_id)
        content = entity.model_dump_json()
        metadata = {
            "type": entity.type.value,
            "entity_id": entity.id,
            "name": entity.name,
        }

        result = await self._client.add_memory(
            assistant_id=assistant_id,
            content=content,
            metadata=metadata,
        )
        return {"id": result.get("memory_id", entity.id), "content": content}

    async def get_entity(self, product_id: str, entity_id: str) -> Optional[dict]:
        """Retrieve entity from product memory by ID."""
        results = await self.list_entities(product_id)
        for result in results:
            metadata = result.get("metadata", {})
            if metadata.get("entity_id") == entity_id:
                return result
        return None

    async def update_entity(self, product_id: str, entity: GTMEntity) -> dict:
        """Update existing entity in memory."""
        return await self.store_entity(product_id, entity)

    async def delete_entity(self, product_id: str, entity_id: str) -> bool:
        """Delete entity from product memory by resolving the memory_id first."""
        assistant_id = await self.get_assistant(product_id)
        target_memory_id: Optional[str] = None

        try:
            memories = await self._client.get_memories(assistant_id=assistant_id)
            for m in getattr(memories, "memories", []):
                m_id = str(m.memory_id) if hasattr(m, "memory_id") else None
                meta = m.metadata if hasattr(m, "metadata") else {}
                if meta.get("entity_id") == entity_id or m_id == entity_id:
                    target_memory_id = m_id
                    break

            if not target_memory_id:
                return False

            await self._client.delete_memory(
                assistant_id=assistant_id,
                memory_id=target_memory_id,
            )
            return True
        except Exception:
            return False

    async def delete_assistant(self, product_id: str) -> bool:
        """Delete the assistant (and all memories) for a product."""
        assistant_id = await self.get_assistant(product_id)
        try:
            await self._client.delete_assistant(assistant_id)
            # clear caches
            self._assistants.pop(product_id, None)
            self._threads.pop(product_id, None)
            return True
        except Exception:
            return False

    async def delete_guardrail_assistant(self) -> bool:
        """Delete the global guardrail assistant (rarely used)."""
        assistant_id = self._guardrail_assistant_id
        if not assistant_id:
            assistants = await self._list_assistants()
            assistant_name = self._guardrail_assistant_name()
            assistant_id = next(
                (a["id"] for a in assistants if a.get("name") == assistant_name),
                None,
            )
        if not assistant_id:
            return False
        try:
            await self._client.delete_assistant(assistant_id)
            self._guardrail_assistant_id = None
            return True
        except Exception:
            return False

    async def store_guardrail(self, guardrail: Guardrail) -> dict:
        """Store guardrail in the global guardrail assistant."""
        assistant_id = await self.get_guardrail_assistant()
        content = guardrail.model_dump_json()
        metadata = {
            "type": guardrail.type.value,
            "entity_id": guardrail.id,
            "name": guardrail.name,
        }
        result = await self._client.add_memory(
            assistant_id=assistant_id,
            content=content,
            metadata=metadata,
        )
        return {"id": result.get("memory_id", guardrail.id), "content": content}

    async def list_guardrails(self, product_id: Optional[str] = None) -> list[Guardrail]:
        """List guardrails from the global guardrail assistant."""
        assistant_id = await self.get_guardrail_assistant()
        response = await self._client.get_memories(assistant_id=assistant_id)
        memories = response.memories if hasattr(response, "memories") else []
        guardrails: list[Guardrail] = []
        for m in memories:
            content = m.content if hasattr(m, "content") else ""
            if not content:
                continue
            try:
                guardrail_data = json.loads(content)
                guardrails.append(Guardrail.model_validate(guardrail_data))
            except Exception:
                continue
        return guardrails

    async def update_guardrail(self, guardrail: Guardrail) -> dict:
        """Update existing guardrail in memory."""
        return await self.store_guardrail(guardrail)

    async def delete_guardrail(self, guardrail_id: str) -> bool:
        """Delete guardrail from guardrail memory by resolving the memory_id first."""
        assistant_id = await self.get_guardrail_assistant()
        target_memory_id: Optional[str] = None

        try:
            memories = await self._client.get_memories(assistant_id=assistant_id)
            for m in getattr(memories, "memories", []):
                m_id = str(m.memory_id) if hasattr(m, "memory_id") else None
                meta = m.metadata if hasattr(m, "metadata") else {}
                if meta.get("entity_id") == guardrail_id or m_id == guardrail_id:
                    target_memory_id = m_id
                    break

            if not target_memory_id:
                return False

            await self._client.delete_memory(
                assistant_id=assistant_id,
                memory_id=target_memory_id,
            )
            return True
        except Exception:
            return False

    async def list_entities(
        self,
        product_id: str,
        entity_type: Optional[EntityType] = None,
        limit: int = 100,
    ) -> list[dict]:
        """List entities from product memory."""
        assistant_id = await self.get_assistant(product_id)
        response = await self._client.get_memories(assistant_id=assistant_id)
        
        results = []
        memories = response.memories if hasattr(response, 'memories') else []
        for m in memories:
            memory_data = {
                "id": str(m.memory_id) if hasattr(m, 'memory_id') else "",
                "content": m.content if hasattr(m, 'content') else "",
                "metadata": m.metadata if hasattr(m, 'metadata') else {},
            }
            if entity_type:
                metadata = memory_data.get("metadata", {})
                if metadata.get("type") != entity_type.value:
                    continue
            results.append(memory_data)
        return results[:limit]

    async def search(
        self,
        product_id: str,
        query: str,
        entity_type: Optional[EntityType] = None,
        limit: int = 10,
    ) -> list[dict]:
        """Query product's memory - for now just list and filter."""
        # The SDK might not have a dedicated search method, so we list and filter
        entities = await self.list_entities(product_id, entity_type, limit=100)
        
        # Simple text search in content
        query_lower = query.lower()
        matches = []
        for e in entities:
            content = e.get("content", "").lower()
            if query_lower in content:
                matches.append(e)
                if len(matches) >= limit:
                    break
        return matches

    async def upload_document(
        self,
        product_id: str,
        content: str,
        doc_name: str,
    ) -> dict:
        """Upload document for RAG indexing."""
        assistant_id = await self.get_assistant(product_id)
        
        # SDK requires a file path, so we create a temp file
        with tempfile.NamedTemporaryFile(mode='w', suffix='.txt', delete=False) as f:
            f.write(content)
            temp_path = f.name
        
        try:
            doc = await self._client.upload_document_to_assistant(
                assistant_id=assistant_id,
                file_path=temp_path,
            )
            return {"id": str(doc.document_id), "name": doc_name}
        finally:
            os.unlink(temp_path)

    async def chat(
        self,
        product_id: str,
        message: str,
        system_prompt: Optional[str] = None,
        model_name: str = "gpt-4o",
        llm_provider: str = "openai",
    ) -> str:
        """Send chat message to product's assistant."""
        thread_id = await self._get_thread(product_id)
        
        full_message = message
        if system_prompt:
            full_message = f"{system_prompt}\n\n{message}"
        
        response = await self._client.add_message(
            thread_id=thread_id,
            content=full_message,
            llm_provider=llm_provider,
            model_name=model_name,
            stream=False,
            memory="Auto",
        )
        return response.content if hasattr(response, 'content') else str(response)

    async def classify_product_type(
        self,
        product_id: str,
        product_name: str,
        product_description: str,
        model_name: str = "gpt-4o",
        llm_provider: str = "openai",
    ) -> ProductClassification:
        """Classify product type using LLM."""
        system_prompt = """You are classifying a product into a fixed GTM product type.
Return ONLY valid JSON, no markdown.

Schema:
{
  "product_type": "software|saas|ai|e_comm|marketplace|devtool|hardware",
  "confidence": 0.0-1.0,
  "rationale": "short justification"
}
"""
        message = f"""Classify this product:

Product Name: {product_name}
Description: {product_description}"""

        response = await self.chat(
            product_id=product_id,
            message=message,
            system_prompt=system_prompt,
            model_name=model_name,
            llm_provider=llm_provider,
        )
        data = json.loads(response.strip())
        return ProductClassification.model_validate(data)

    async def generate_roadmap(
        self,
        product_id: str,
        product_name: str,
        product_description: str,
        model_name: str = "gpt-4o",
        llm_provider: str = "openai",
    ) -> dict:
        """Generate a roadmap with milestones using LLM."""
        system_prompt = """You are a GTM (Go-To-Market) planning expert. Generate a roadmap with milestones for the given product.

Return a JSON object with this structure:
{
    "launch": {
        "name": "Product Launch",
        "target_date": "YYYY-MM-DD",
        "owner": null
    },
    "milestones": [
        {
            "name": "Milestone name",
            "due_date": "YYYY-MM-DD",
            "owner": null,
            "description": "Brief description",
            "depends_on": [0]
        }
    ]
}

The depends_on field is an array of milestone indices (0-based) that must complete before this milestone can start.

Generate 4-6 realistic milestones spanning 2-3 months from today. Include milestones for:
- Market research / ICP definition (first, no dependencies)
- Messaging and positioning (depends on ICP)
- Content/collateral creation (depends on messaging)
- Sales enablement (depends on content)
- Launch execution (depends on all above)

Create a logical dependency chain reflecting real GTM workflow where each phase builds on the previous.

Return ONLY valid JSON, no markdown or explanation."""

        message = f"""Create a GTM roadmap for this product:

Product Name: {product_name}
Description: {product_description}"""

        response = await self.chat(
            product_id=product_id,
            message=message,
            system_prompt=system_prompt,
            model_name=model_name,
            llm_provider=llm_provider,
        )
        
        try:
            return json.loads(response)
        except json.JSONDecodeError:
            clean_response = response.strip()
            if clean_response.startswith("```"):
                lines = clean_response.split("\n")
                clean_response = "\n".join(lines[1:-1] if lines[-1] == "```" else lines[1:])
            return json.loads(clean_response)

    async def audit_guardrails(
        self,
        product_id: str,
        product_name: str,
        product_description: str,
        milestones: list[dict],
        guardrails: list[Guardrail],
        model_name: str = "gpt-4o",
        llm_provider: str = "openai",
    ) -> dict:
        """Audit milestones for guardrail coverage and add missing items."""
        guardrail_block = _format_guardrails(guardrails)
        system_prompt = f"""You are validating GTM guardrails for a roadmap.
Return ONLY valid JSON, no markdown.

You may modify milestones to include missing guardrails.
If a necessary guardrail is NOT in the list, propose it under new_guardrails.

Schema:
{{
  "milestones": [
    {{
      "name": "Milestone name (include [guardrail_id] tags)",
      "due_date": "YYYY-MM-DD",
      "owner": null,
      "description": "Brief description"
    }}
  ],
  "new_guardrails": [
    {{
      "id": "short_id",
      "label": "short label",
      "rationale": "why needed"
    }}
  ]
}}

Guardrails (required tags):
{guardrail_block}
"""
        message = f"""Product: {product_name}
Description: {product_description}

Current milestones:
{json.dumps(milestones)}"""

        response = await self.chat(
            product_id=product_id,
            message=message,
            system_prompt=system_prompt,
            model_name=model_name,
            llm_provider=llm_provider,
        )
        try:
            return json.loads(response)
        except json.JSONDecodeError:
            clean_response = response.strip()
            if clean_response.startswith("```"):
                lines = clean_response.split("\n")
                clean_response = "\n".join(lines[1:-1] if lines[-1] == "```" else lines[1:])
            return json.loads(clean_response)

    async def get_document_snippets(
        self,
        product_id: str,
        query: str,
        limit: int = 5,
    ) -> list[Source]:
        """Retrieve relevant document snippets for citations."""
        # For now, just return empty - would need document search API
        return []

    async def generate_messaging(
        self,
        product_id: str,
        product_name: str,
        product_description: str,
        model_name: str = "gpt-4o",
        llm_provider: str = "openai",
    ) -> dict:
        """Generate ICPs, value props, and positioning from product description."""
        system_prompt = """You are a GTM (Go-To-Market) expert. Generate ICPs, value propositions, and positioning statements.

Return a JSON object with this structure:
{
    "icps": [
        {
            "name": "ICP name",
            "segment": "Segment type (e.g., Enterprise, SMB)",
            "description": "Description of this customer profile"
        }
    ],
    "value_props": [
        {
            "name": "Value prop name",
            "benefit": "Key benefit statement",
            "description": "Additional details"
        }
    ],
    "positioning": [
        {
            "name": "Positioning pillar name",
            "pillar": "Short pillar label (e.g., Speed, Security)",
            "messaging": "Core messaging for this pillar"
        }
    ]
}

Generate 2-3 ICPs, 3-4 value propositions, and 2-3 positioning pillars.
Return ONLY valid JSON, no markdown or explanation."""

        message = f"""Generate GTM messaging for this product:

Product Name: {product_name}
Description: {product_description}"""

        response = await self.chat(
            product_id=product_id,
            message=message,
            system_prompt=system_prompt,
            model_name=model_name,
            llm_provider=llm_provider,
        )

        try:
            return json.loads(response)
        except json.JSONDecodeError:
            clean_response = response.strip()
            if clean_response.startswith("```"):
                lines = clean_response.split("\n")
                clean_response = "\n".join(lines[1:-1] if lines[-1] == "```" else lines[1:])
            return json.loads(clean_response)

    async def analyze_scenario(
        self,
        product_id: str,
        roadmap_context: str,
        scenario_text: str,
        model_name: str = "gpt-4o",
        llm_provider: str = "openai",
    ) -> dict:
        """Analyze a what-if scenario against the current roadmap using LLM."""
        system_prompt = """You are a GTM (Go-To-Market) planning expert analyzing hypothetical scenarios.

Given a roadmap and a "what if" scenario, analyze the potential impacts and provide recommendations.

Return a JSON object with this structure:
{
    "scenario_summary": "Brief summary of the scenario and its context",
    "impacts": [
        {
            "item_name": "Name of affected milestone/asset/launch",
            "impact_type": "delay|risk|opportunity|dependency|resource",
            "description": "Detailed description of the impact",
            "severity": "low|medium|high"
        }
    ],
    "recommendations": [
        "Actionable recommendation 1",
        "Actionable recommendation 2"
    ]
}

Analyze the scenario thoroughly, considering:
- Direct timeline impacts on milestones and launches
- Downstream dependency effects
- Resource and team implications
- Risk factors introduced or mitigated
- Potential opportunities that may arise

Return ONLY valid JSON, no markdown or explanation."""

        message = f"""Analyze this scenario against the current roadmap:

CURRENT ROADMAP:
{roadmap_context}

SCENARIO:
{scenario_text}"""

        response = await self.chat(
            product_id=product_id,
            message=message,
            system_prompt=system_prompt,
            model_name=model_name,
            llm_provider=llm_provider,
        )

        try:
            return json.loads(response)
        except json.JSONDecodeError:
            clean_response = response.strip()
            if clean_response.startswith("```"):
                lines = clean_response.split("\n")
                clean_response = "\n".join(lines[1:-1] if lines[-1] == "```" else lines[1:])
            return json.loads(clean_response)

    async def list_models(self) -> list[dict]:
        """List available LLM models supported by Backboard."""
        # Backboard supports these models via add_message API
        return [
            {"id": "gpt-4o", "name": "GPT-4o", "provider": "openai"},
            {"id": "gpt-4o-mini", "name": "GPT-4o Mini", "provider": "openai"},
            {"id": "gpt-4-turbo", "name": "GPT-4 Turbo", "provider": "openai"},
            {"id": "claude-3-5-sonnet-20241022", "name": "Claude 3.5 Sonnet", "provider": "anthropic"},
            {"id": "claude-3-opus-20240229", "name": "Claude 3 Opus", "provider": "anthropic"},
            {"id": "claude-3-haiku-20240307", "name": "Claude 3 Haiku", "provider": "anthropic"},
        ]


_client: Optional[BackboardClient] = None


def get_backboard_client() -> BackboardClient:
    """Get singleton Backboard client instance."""
    global _client
    if _client is None:
        _client = BackboardClient()
    return _client


async def init_backboard_client(api_key: Optional[str] = None) -> BackboardClient:
    """Initialize Backboard client."""
    global _client
    _client = BackboardClient(api_key)
    return _client
