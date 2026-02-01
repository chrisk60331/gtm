"""Drift detection: conflicts, missing owners, slipping dependencies, stale assumptions."""

from datetime import datetime, date, timedelta
from typing import Optional

from src.backend.models import (
    EntityType,
    Status,
    Alert,
    AlertType,
    AlertSeverity,
    Risk,
    Assumption,
)
from src.backend.graph import get_graph, GTMGraph
from src.backend.roadmap import get_overdue_items


async def detect_missing_owners(
    product_id: str,
    graph: Optional[GTMGraph] = None,
) -> list[Alert]:
    """Detect milestones and assets without owners."""
    graph = graph or get_graph()
    alerts = []

    milestones = await graph.list_milestones(product_id)
    for m in milestones:
        if not m.owner and m.status != Status.DONE:
            alerts.append(
                Alert(
                    type=AlertType.MISSING_OWNER,
                    severity=AlertSeverity.MEDIUM,
                    entity_id=m.id,
                    entity_type=EntityType.MILESTONE,
                    message=f"Milestone '{m.name}' has no owner assigned",
                    suggested_action="Assign an owner to this milestone",
                )
            )

    assets = await graph.list_assets(product_id)
    for a in assets:
        if not a.owner and a.status != Status.DONE:
            alerts.append(
                Alert(
                    type=AlertType.MISSING_OWNER,
                    severity=AlertSeverity.MEDIUM,
                    entity_id=a.id,
                    entity_type=EntityType.ASSET,
                    message=f"Asset '{a.name}' has no owner assigned",
                    suggested_action="Assign an owner to this asset",
                )
            )

    launches = await graph.list_launches(product_id)
    for launch in launches:
        if not launch.owner and launch.status != Status.DONE:
            alerts.append(
                Alert(
                    type=AlertType.MISSING_OWNER,
                    severity=AlertSeverity.HIGH,
                    entity_id=launch.id,
                    entity_type=EntityType.LAUNCH,
                    message=f"Launch '{launch.name}' has no owner assigned",
                    suggested_action="Assign an owner to this launch",
                )
            )

    return alerts


async def detect_overdue_items_alerts(
    product_id: str,
    graph: Optional[GTMGraph] = None,
) -> list[Alert]:
    """Detect items past their due date."""
    graph = graph or get_graph()
    alerts = []

    overdue = await get_overdue_items(product_id, graph)
    today = date.today()

    for item in overdue:
        days_overdue = (today - item.end_date).days if item.end_date else 0

        if days_overdue > 14:
            severity = AlertSeverity.CRITICAL
        elif days_overdue > 7:
            severity = AlertSeverity.HIGH
        else:
            severity = AlertSeverity.MEDIUM

        alerts.append(
            Alert(
                type=AlertType.OVERDUE,
                severity=severity,
                entity_id=item.id,
                entity_type=item.type,
                message=f"'{item.name}' is {days_overdue} days overdue (due: {item.end_date})",
                suggested_action="Update status or revise due date",
            )
        )

    return alerts


async def detect_stale_assumptions(
    product_id: str,
    stale_days: int = 30,
    graph: Optional[GTMGraph] = None,
) -> list[Alert]:
    """Detect assumptions without recent evidence."""
    graph = graph or get_graph()
    alerts = []

    entities = await graph.list_entities(product_id, EntityType.ASSUMPTION)
    cutoff = datetime.utcnow() - timedelta(days=stale_days)

    for entity in entities:
        if not isinstance(entity, Assumption):
            continue

        if entity.validated:
            continue

        is_stale = False
        if entity.last_evidence_date:
            if entity.last_evidence_date < cutoff:
                is_stale = True
        else:
            if entity.created_at < cutoff:
                is_stale = True

        if is_stale:
            alerts.append(
                Alert(
                    type=AlertType.STALE_ASSUMPTION,
                    severity=AlertSeverity.MEDIUM,
                    entity_id=entity.id,
                    entity_type=EntityType.ASSUMPTION,
                    message=f"Assumption '{entity.name}' has no recent evidence (>{stale_days} days)",
                    suggested_action="Validate this assumption or mark it as validated",
                )
            )

    return alerts


async def detect_conflicts(
    product_id: str,
    graph: Optional[GTMGraph] = None,
) -> list[Alert]:
    """Detect conflicts between messaging sources."""
    graph = graph or get_graph()
    alerts = []

    value_props = await graph.list_entities(product_id, EntityType.VALUE_PROP)
    assets = await graph.list_assets(product_id)

    messaging_assets = [a for a in assets if a.asset_type.value in ("messaging_doc", "deck", "enablement")]

    for vp in value_props:
        for asset in messaging_assets:
            vp_sources = set(s.doc_id for s in vp.sources)
            asset_sources = set(s.doc_id for s in asset.sources)

            if vp_sources and asset_sources and not vp_sources.intersection(asset_sources):
                alerts.append(
                    Alert(
                        type=AlertType.CONFLICT,
                        severity=AlertSeverity.LOW,
                        entity_id=vp.id,
                        entity_type=EntityType.VALUE_PROP,
                        message=f"Value prop '{vp.name}' may not be reflected in asset '{asset.name}'",
                        suggested_action="Review and align messaging across assets",
                    )
                )

    return alerts


async def detect_missing_dependencies(
    product_id: str,
    graph: Optional[GTMGraph] = None,
) -> list[Alert]:
    """Detect launches with no milestones or assets."""
    graph = graph or get_graph()
    alerts = []

    launches = await graph.list_launches(product_id)

    for launch in launches:
        if launch.status == Status.DONE:
            continue

        milestones = await graph.list_milestones(product_id, launch.id)
        assets = await graph.list_assets(product_id, launch.id)

        if not milestones:
            alerts.append(
                Alert(
                    type=AlertType.MISSING_DEPENDENCY,
                    severity=AlertSeverity.HIGH,
                    entity_id=launch.id,
                    entity_type=EntityType.LAUNCH,
                    message=f"Launch '{launch.name}' has no milestones defined",
                    suggested_action="Add milestones to track progress",
                )
            )

        if not assets:
            alerts.append(
                Alert(
                    type=AlertType.MISSING_DEPENDENCY,
                    severity=AlertSeverity.MEDIUM,
                    entity_id=launch.id,
                    entity_type=EntityType.LAUNCH,
                    message=f"Launch '{launch.name}' has no assets defined",
                    suggested_action="Add required assets (PRD, deck, landing page, etc.)",
                )
            )

    return alerts


async def get_all_alerts(
    product_id: str,
    graph: Optional[GTMGraph] = None,
) -> list[Alert]:
    """Run all drift detection checks and return alerts."""
    graph = graph or get_graph()

    all_alerts = []

    missing_owners = await detect_missing_owners(product_id, graph)
    all_alerts.extend(missing_owners)

    overdue = await detect_overdue_items_alerts(product_id, graph)
    all_alerts.extend(overdue)

    stale = await detect_stale_assumptions(product_id, graph=graph)
    all_alerts.extend(stale)

    conflicts = await detect_conflicts(product_id, graph)
    all_alerts.extend(conflicts)

    missing_deps = await detect_missing_dependencies(product_id, graph)
    all_alerts.extend(missing_deps)

    severity_order = {
        AlertSeverity.CRITICAL: 0,
        AlertSeverity.HIGH: 1,
        AlertSeverity.MEDIUM: 2,
        AlertSeverity.LOW: 3,
    }
    all_alerts.sort(key=lambda a: severity_order.get(a.severity, 4))

    return all_alerts


async def get_alerts_summary(
    product_id: str,
    graph: Optional[GTMGraph] = None,
) -> dict:
    """Get summary of alerts by severity."""
    alerts = await get_all_alerts(product_id, graph)

    summary = {
        "total": len(alerts),
        "critical": 0,
        "high": 0,
        "medium": 0,
        "low": 0,
    }

    for alert in alerts:
        if alert.severity == AlertSeverity.CRITICAL:
            summary["critical"] += 1
        elif alert.severity == AlertSeverity.HIGH:
            summary["high"] += 1
        elif alert.severity == AlertSeverity.MEDIUM:
            summary["medium"] += 1
        else:
            summary["low"] += 1

    return summary
