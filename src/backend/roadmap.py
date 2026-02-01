"""Roadmap operations: timeline, dependencies, critical path, scenario analysis."""

from datetime import date, timedelta
from typing import Optional
from collections import defaultdict

from src.backend.models import (
    EntityType,
    Launch,
    Status,
    TimelineItem,
    ScenarioRequest,
    ScenarioResult,
)
from src.backend.graph import get_graph, GTMGraph


async def get_timeline(
    product_id: str,
    launch_id: Optional[str] = None,
    graph: Optional[GTMGraph] = None,
) -> list[TimelineItem]:
    """Get timeline items for visualization."""
    graph = graph or get_graph()

    items = []

    if launch_id:
        launches = [await graph.get_entity(product_id, launch_id, EntityType.LAUNCH)]
        launches = [l for l in launches if l and isinstance(l, Launch)]
    else:
        launches = await graph.list_launches(product_id)

    for launch in launches:
        deps = await graph.list_dependencies(product_id, target_id=launch.id)
        items.append(
            TimelineItem(
                id=launch.id,
                name=launch.name,
                type=EntityType.LAUNCH,
                start_date=None,
                end_date=launch.target_date,
                owner=launch.owner,
                status=launch.status,
                dependencies=[d.source_id for d in deps],
                is_critical_path=True,
            )
        )

        milestones = await graph.list_milestones(product_id, launch.id)
        for m in milestones:
            m_deps = await graph.list_dependencies(product_id, target_id=m.id)
            items.append(
                TimelineItem(
                    id=m.id,
                    name=m.name,
                    type=EntityType.MILESTONE,
                    start_date=None,
                    end_date=m.due_date,
                    owner=m.owner,
                    status=m.status,
                    dependencies=[d.source_id for d in m_deps],
                    is_critical_path=m.is_critical_path,
                )
            )

        assets = await graph.list_assets(product_id, launch.id)
        for a in assets:
            a_deps = await graph.list_dependencies(product_id, target_id=a.id)
            items.append(
                TimelineItem(
                    id=a.id,
                    name=a.name,
                    type=EntityType.ASSET,
                    start_date=None,
                    end_date=a.due_date,
                    owner=a.owner,
                    status=a.status,
                    dependencies=[d.source_id for d in a_deps],
                    is_critical_path=False,
                )
            )

    items.sort(key=lambda x: x.end_date or date.max)
    return items


def build_dependency_graph(
    items: list[TimelineItem],
) -> dict[str, list[str]]:
    """Build adjacency list for dependency graph."""
    graph = defaultdict(list)
    for item in items:
        for dep_id in item.dependencies:
            graph[dep_id].append(item.id)
    return dict(graph)


def get_downstream_items(
    start_id: str,
    dep_graph: dict[str, list[str]],
) -> set[str]:
    """Get all items downstream of a given item."""
    visited = set()
    stack = [start_id]

    while stack:
        current = stack.pop()
        if current in visited:
            continue
        visited.add(current)
        stack.extend(dep_graph.get(current, []))

    visited.discard(start_id)
    return visited


async def calculate_critical_path(
    product_id: str,
    launch_id: str,
    graph: Optional[GTMGraph] = None,
) -> list[str]:
    """Calculate critical path for a launch."""
    graph = graph or get_graph()

    items = await get_timeline(product_id, launch_id, graph)
    item_map = {item.id: item for item in items}
    dep_graph = build_dependency_graph(items)

    launch_item = item_map.get(launch_id)
    if not launch_item:
        return []

    def find_longest_path(item_id: str, memo: dict) -> tuple[int, list[str]]:
        if item_id in memo:
            return memo[item_id]

        item = item_map.get(item_id)
        if not item or not item.dependencies:
            memo[item_id] = (0, [item_id])
            return memo[item_id]

        max_len = 0
        max_path = [item_id]

        for dep_id in item.dependencies:
            if dep_id in item_map:
                length, path = find_longest_path(dep_id, memo)
                if length + 1 > max_len:
                    max_len = length + 1
                    max_path = path + [item_id]

        memo[item_id] = (max_len, max_path)
        return memo[item_id]

    _, critical_path = find_longest_path(launch_id, {})

    for item in items:
        if item.id in critical_path:
            item.is_critical_path = True
            if hasattr(item, "is_critical_path"):
                entity = await graph.get_entity(product_id, item.id)
                if entity and hasattr(entity, "is_critical_path"):
                    entity.is_critical_path = True
                    await graph.update_entity(product_id, entity)

    return critical_path


async def propagate_slip(
    product_id: str,
    request: ScenarioRequest,
    graph: Optional[GTMGraph] = None,
) -> ScenarioResult:
    """Propagate date slip through dependencies."""
    graph = graph or get_graph()

    items = await get_timeline(product_id, graph=graph)
    item_map = {item.id: item for item in items}
    dep_graph = build_dependency_graph(items)

    slipped_item = item_map.get(request.milestone_id)
    if not slipped_item:
        return ScenarioResult(
            original_dates={},
            new_dates={},
            affected_items=[],
        )

    original_dates = {}
    new_dates = {}
    affected = []

    for item in items:
        if item.end_date:
            original_dates[item.id] = item.end_date

    downstream = get_downstream_items(request.milestone_id, dep_graph)
    downstream.add(request.milestone_id)

    slip_delta = timedelta(days=request.slip_days)

    for item_id in downstream:
        item = item_map.get(item_id)
        if item and item.end_date:
            new_date = item.end_date + slip_delta
            new_dates[item_id] = new_date
            affected.append(item_id)

    launch_impact = None
    for item in items:
        if item.type == EntityType.LAUNCH and item.id in affected:
            if item.end_date:
                launch_impact = request.slip_days
                break

    return ScenarioResult(
        original_dates=original_dates,
        new_dates=new_dates,
        affected_items=affected,
        launch_impact=launch_impact,
    )


async def compute_status_rollup(
    product_id: str,
    launch_id: str,
    graph: Optional[GTMGraph] = None,
) -> dict:
    """Compute status rollup for a launch."""
    graph = graph or get_graph()

    milestones = await graph.list_milestones(product_id, launch_id)
    assets = await graph.list_assets(product_id, launch_id)

    all_items = milestones + assets
    total = len(all_items)

    if total == 0:
        return {
            "total": 0,
            "done": 0,
            "in_progress": 0,
            "blocked": 0,
            "not_started": 0,
            "progress_percent": 0,
        }

    status_counts = {
        Status.DONE: 0,
        Status.IN_PROGRESS: 0,
        Status.BLOCKED: 0,
        Status.NOT_STARTED: 0,
    }

    for item in all_items:
        status_counts[item.status] = status_counts.get(item.status, 0) + 1

    done = status_counts[Status.DONE]
    progress_percent = int((done / total) * 100) if total > 0 else 0

    return {
        "total": total,
        "done": done,
        "in_progress": status_counts[Status.IN_PROGRESS],
        "blocked": status_counts[Status.BLOCKED],
        "not_started": status_counts[Status.NOT_STARTED],
        "progress_percent": progress_percent,
    }


async def get_overdue_items(
    product_id: str,
    graph: Optional[GTMGraph] = None,
) -> list[TimelineItem]:
    """Get items that are past their due date but not done."""
    graph = graph or get_graph()

    items = await get_timeline(product_id, graph=graph)
    today = date.today()

    overdue = []
    for item in items:
        if item.end_date and item.end_date < today and item.status != Status.DONE:
            overdue.append(item)

    return overdue


async def get_upcoming_items(
    product_id: str,
    days: int = 7,
    graph: Optional[GTMGraph] = None,
) -> list[TimelineItem]:
    """Get items due in the next N days."""
    graph = graph or get_graph()

    items = await get_timeline(product_id, graph=graph)
    today = date.today()
    cutoff = today + timedelta(days=days)

    upcoming = []
    for item in items:
        if item.end_date and today <= item.end_date <= cutoff and item.status != Status.DONE:
            upcoming.append(item)

    return upcoming
