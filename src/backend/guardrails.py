"""Product-type GTM guardrails."""

from pydantic import BaseModel

from src.backend.models import Guardrail, ProductType


class GuardrailSeed(BaseModel):
    """Seed definition for deterministic guardrails."""

    id: str
    label: str
    rationale: str


PRODUCT_GUARDRAILS: dict[ProductType, list[GuardrailSeed]] = {
    ProductType.SOFTWARE: [
        GuardrailSeed(
            id="lunch_and_learn",
            label="Lunch-and-learns",
            rationale="Internal evangelism and adoption for software rollouts.",
        ),
        GuardrailSeed(
            id="hands_on_workshops",
            label="Hands-on workshops",
            rationale="Drive experiential learning and usage confidence.",
        ),
        GuardrailSeed(
            id="hackathons",
            label="Hackathons",
            rationale="Stimulate building and discovery of use cases.",
        ),
        GuardrailSeed(
            id="reseller_events",
            label="Reseller/partner events",
            rationale="Enable channel readiness and distribution.",
        ),
    ],
    ProductType.SAAS: [
        GuardrailSeed(
            id="lunch_and_learn",
            label="Lunch-and-learns",
            rationale="Enable internal champions and customer success.",
        ),
        GuardrailSeed(
            id="hands_on_workshops",
            label="Hands-on workshops",
            rationale="Reduce time-to-value and onboarding friction.",
        ),
        GuardrailSeed(
            id="reseller_events",
            label="Reseller/partner events",
            rationale="Channel enablement and co-selling readiness.",
        ),
    ],
    ProductType.AI: [
        GuardrailSeed(
            id="hands_on_workshops",
            label="Hands-on workshops",
            rationale="Build trust and explainability through practice.",
        ),
        GuardrailSeed(
            id="model_eval_sessions",
            label="Model evaluation sessions",
            rationale="Validate performance, bias, and safety with stakeholders.",
        ),
        GuardrailSeed(
            id="pilot_program",
            label="Pilot program",
            rationale="Controlled deployment to validate efficacy and risk.",
        ),
    ],
    ProductType.E_COMM: [
        GuardrailSeed(
            id="merchandising_test",
            label="Merchandising test",
            rationale="Optimize assortment and presentation before scale.",
        ),
        GuardrailSeed(
            id="conversion_experiments",
            label="Conversion experiments",
            rationale="Iterate on funnel performance and checkout.",
        ),
        GuardrailSeed(
            id="affiliate_partner_push",
            label="Affiliate/partner push",
            rationale="Distribution and demand acceleration.",
        ),
    ],
    ProductType.MARKETPLACE: [
        GuardrailSeed(
            id="liquidity_campaign",
            label="Liquidity campaign",
            rationale="Balance supply/demand early to avoid cold start.",
        ),
        GuardrailSeed(
            id="seller_enablement",
            label="Seller enablement",
            rationale="Reduce onboarding friction for suppliers.",
        ),
    ],
    ProductType.DEVTOOL: [
        GuardrailSeed(
            id="devrel_events",
            label="DevRel events",
            rationale="Hands-on community adoption and advocacy.",
        ),
        GuardrailSeed(
            id="hackathons",
            label="Hackathons",
            rationale="Accelerate experimentation and integrations.",
        ),
    ],
    ProductType.HARDWARE: [
        GuardrailSeed(
            id="field_trials",
            label="Field trials",
            rationale="Validate real-world performance and logistics.",
        ),
        GuardrailSeed(
            id="channel_training",
            label="Channel training",
            rationale="Ensure reseller/retail readiness and support.",
        ),
    ],
}


def build_guardrails(product_type: ProductType) -> list[Guardrail]:
    """Build guardrail entities from deterministic seeds."""
    seeds = PRODUCT_GUARDRAILS.get(product_type)
    if not seeds:
        raise ValueError(f"No guardrails configured for product_type={product_type}")

    return [
        Guardrail(
            product_id="global",
            product_type=product_type,
            name=seed.id,
            label=seed.label,
            rationale=seed.rationale,
        )
        for seed in seeds
    ]


def merge_guardrails(base: list[Guardrail], extra: list[Guardrail]) -> list[Guardrail]:
    """Merge guardrails by id, failing on duplicates."""
    merged: dict[str, Guardrail] = {}
    for guardrail in base + extra:
        if guardrail.name in merged:
            raise ValueError(f"Duplicate guardrail id: {guardrail.name}")
        merged[guardrail.name] = guardrail
    return list(merged.values())
