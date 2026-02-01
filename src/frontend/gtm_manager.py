"""GTM Manager - Reflex UI Application."""

import reflex as rx
import httpx


API_BASE = "http://localhost:8001"


class ProductItem(rx.Base):
    id: str = ""
    name: str = ""


class LaunchItem(rx.Base):
    id: str = ""
    name: str = ""
    owner: str = ""
    target_date: str = ""
    status: str = "not_started"


class TimelineItemModel(rx.Base):
    id: str = ""
    name: str = ""
    end_date: str = ""
    owner: str = ""
    status: str = "not_started"


class MilestoneItem(rx.Base):
    id: str = ""
    name: str = ""
    owner: str = ""
    due_date: str = ""
    status: str = "not_started"


class AssetItem(rx.Base):
    id: str = ""
    name: str = ""
    asset_type: str = ""
    owner: str = ""
    status: str = "not_started"


class ExtractedEntityItem(rx.Base):
    entity_type: str = ""
    entity_name: str = ""
    confidence: float = 0.0
    is_duplicate: bool = False


class AlertItem(rx.Base):
    id: str = ""
    type: str = ""
    severity: str = ""
    message: str = ""
    suggested_action: str = ""


class AppState(rx.State):
    """Main application state."""

    products: list[ProductItem] = []
    current_product_id: str = ""
    current_product_name: str = ""

    launches: list[LaunchItem] = []
    current_launch_id: str = ""
    current_launch_name_val: str = ""

    timeline: list[TimelineItemModel] = []
    milestones: list[MilestoneItem] = []
    assets: list[AssetItem] = []

    alerts: list[AlertItem] = []
    alerts_summary_critical: int = 0
    alerts_summary_high: int = 0
    alerts_summary_medium: int = 0
    alerts_summary_low: int = 0

    extracted_entities: list[ExtractedEntityItem] = []
    paste_text: str = ""

    generated_artifact: str = ""

    scenario_affected_count_val: int = 0
    slip_days: int = 7
    slip_milestone_id: str = ""

    progress_percent_val: int = 0
    has_status_rollup_val: bool = False

    loading: bool = False
    error_message: str = ""

    active_tab: str = "roadmap"

    new_product_name: str = ""
    new_launch_name: str = ""
    new_launch_owner: str = ""
    new_launch_date: str = ""

    new_milestone_name: str = ""
    new_milestone_owner: str = ""
    new_milestone_date: str = ""

    new_asset_name: str = ""
    new_asset_type: str = "prd"
    new_asset_owner: str = ""

    @rx.var
    def is_roadmap_tab(self) -> bool:
        return self.active_tab == "roadmap"

    @rx.var
    def is_import_tab(self) -> bool:
        return self.active_tab == "import"

    @rx.var
    def is_artifacts_tab(self) -> bool:
        return self.active_tab == "artifacts"

    @rx.var
    def is_alerts_tab(self) -> bool:
        return self.active_tab == "alerts"

    @rx.var
    def has_launch_selected(self) -> bool:
        return self.current_launch_id != ""

    @rx.var
    def has_extracted_entities(self) -> bool:
        return len(self.extracted_entities) > 0

    @rx.var
    def has_generated_artifact(self) -> bool:
        return self.generated_artifact != ""

    @rx.var
    def has_scenario_result(self) -> bool:
        return self.scenario_affected_count_val > 0

    @rx.event
    async def load_products(self):
        self.loading = True
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(f"{API_BASE}/api/products")
                if resp.status_code == 200:
                    data = resp.json().get("products", [])
                    self.products = [ProductItem(id=p.get("id", ""), name=p.get("name", "")) for p in data]
        except Exception:
            pass
        self.loading = False

    @rx.event
    async def create_product(self):
        if not self.new_product_name:
            return
        self.loading = True
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(
                    f"{API_BASE}/api/products",
                    json={"name": self.new_product_name},
                )
                if resp.status_code == 200:
                    product = resp.json()
                    self.products.append(ProductItem(id=product.get("id", ""), name=product.get("name", "")))
                    self.current_product_id = product["id"]
                    self.current_product_name = product["name"]
                    self.new_product_name = ""
        except Exception:
            pass
        self.loading = False

    @rx.event
    async def select_product(self, product_id: str):
        self.current_product_id = product_id
        for p in self.products:
            if p.id == product_id:
                self.current_product_name = p.name
                break
        await self.load_launches()
        await self.load_alerts()

    @rx.event
    async def load_launches(self):
        if not self.current_product_id:
            return
        self.loading = True
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(
                    f"{API_BASE}/api/products/{self.current_product_id}/launches"
                )
                if resp.status_code == 200:
                    data = resp.json().get("launches", [])
                    self.launches = [
                        LaunchItem(
                            id=l.get("id", ""),
                            name=l.get("name", ""),
                            owner=l.get("owner", "") or "",
                            target_date=str(l.get("target_date", "")) or "",
                            status=l.get("status", "not_started"),
                        )
                        for l in data
                    ]
        except Exception:
            pass
        self.loading = False

    @rx.event
    async def create_launch(self):
        if not self.current_product_id or not self.new_launch_name:
            return
        self.loading = True
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(
                    f"{API_BASE}/api/launches",
                    json={
                        "product_id": self.current_product_id,
                        "name": self.new_launch_name,
                        "owner": self.new_launch_owner or None,
                        "target_date": self.new_launch_date or None,
                    },
                )
                if resp.status_code == 200:
                    self.launches.append(resp.json())
                    self.new_launch_name = ""
                    self.new_launch_owner = ""
                    self.new_launch_date = ""
        except Exception:
            pass
        self.loading = False

    @rx.event
    async def select_launch(self, launch_id: str):
        self.current_launch_id = launch_id
        await self.load_launch_details()
        await self.load_timeline()
        await self.load_status_rollup()

    @rx.event
    async def load_launch_details(self):
        if not self.current_product_id or not self.current_launch_id:
            return
        self.loading = True
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(
                    f"{API_BASE}/api/products/{self.current_product_id}/launches/{self.current_launch_id}"
                )
                if resp.status_code == 200:
                    data = resp.json()
                    launch = data.get("launch", {})
                    self.current_launch_name_val = launch.get("name", "")
                    self.milestones = [
                        MilestoneItem(
                            id=m.get("id", ""),
                            name=m.get("name", ""),
                            owner=m.get("owner", "") or "",
                            due_date=str(m.get("due_date", "")) or "",
                            status=m.get("status", "not_started"),
                        )
                        for m in data.get("milestones", [])
                    ]
                    self.assets = [
                        AssetItem(
                            id=a.get("id", ""),
                            name=a.get("name", ""),
                            asset_type=a.get("asset_type", ""),
                            owner=a.get("owner", "") or "",
                            status=a.get("status", "not_started"),
                        )
                        for a in data.get("assets", [])
                    ]
        except Exception:
            pass
        self.loading = False

    @rx.event
    async def load_timeline(self):
        if not self.current_product_id:
            return
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                params = {}
                if self.current_launch_id:
                    params["launch_id"] = self.current_launch_id
                resp = await client.get(
                    f"{API_BASE}/api/products/{self.current_product_id}/timeline",
                    params=params,
                )
                if resp.status_code == 200:
                    data = resp.json().get("timeline", [])
                    self.timeline = [
                        TimelineItemModel(
                            id=t.get("id", ""),
                            name=t.get("name", ""),
                            end_date=str(t.get("end_date", "")) or "TBD",
                            owner=t.get("owner", "") or "Unassigned",
                            status=t.get("status", "not_started"),
                        )
                        for t in data
                    ]
        except Exception:
            pass

    @rx.event
    async def load_alerts(self):
        if not self.current_product_id:
            return
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(
                    f"{API_BASE}/api/products/{self.current_product_id}/alerts"
                )
                if resp.status_code == 200:
                    data = resp.json().get("alerts", [])
                    self.alerts = [
                        AlertItem(
                            id=a.get("id", ""),
                            type=a.get("type", ""),
                            severity=a.get("severity", "low"),
                            message=a.get("message", ""),
                            suggested_action=a.get("suggested_action", "") or "",
                        )
                        for a in data
                    ]

                resp = await client.get(
                    f"{API_BASE}/api/products/{self.current_product_id}/alerts/summary"
                )
                if resp.status_code == 200:
                    summary = resp.json()
                    self.alerts_summary_critical = summary.get("critical", 0)
                    self.alerts_summary_high = summary.get("high", 0)
                    self.alerts_summary_medium = summary.get("medium", 0)
                    self.alerts_summary_low = summary.get("low", 0)
        except Exception:
            pass

    @rx.event
    async def load_status_rollup(self):
        if not self.current_product_id or not self.current_launch_id:
            return
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(
                    f"{API_BASE}/api/products/{self.current_product_id}/launches/{self.current_launch_id}/status-rollup"
                )
                if resp.status_code == 200:
                    data = resp.json()
                    self.progress_percent_val = data.get("progress_percent", 0)
                    self.has_status_rollup_val = data.get("total", 0) > 0
        except Exception:
            pass

    @rx.event
    async def create_milestone(self):
        if not self.current_product_id or not self.current_launch_id or not self.new_milestone_name:
            return
        self.loading = True
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(
                    f"{API_BASE}/api/milestones",
                    json={
                        "product_id": self.current_product_id,
                        "launch_id": self.current_launch_id,
                        "name": self.new_milestone_name,
                        "owner": self.new_milestone_owner or None,
                        "due_date": self.new_milestone_date or None,
                    },
                )
                if resp.status_code == 200:
                    m = resp.json()
                    self.milestones.append(MilestoneItem(
                        id=m.get("id", ""),
                        name=m.get("name", ""),
                        owner=m.get("owner", "") or "",
                        due_date=str(m.get("due_date", "")) or "",
                        status=m.get("status", "not_started"),
                    ))
                    self.new_milestone_name = ""
                    self.new_milestone_owner = ""
                    self.new_milestone_date = ""
                    await self.load_timeline()
        except Exception:
            pass
        self.loading = False

    @rx.event
    async def create_asset(self):
        if not self.current_product_id or not self.new_asset_name:
            return
        self.loading = True
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(
                    f"{API_BASE}/api/assets",
                    json={
                        "product_id": self.current_product_id,
                        "launch_id": self.current_launch_id or None,
                        "name": self.new_asset_name,
                        "asset_type": self.new_asset_type,
                        "owner": self.new_asset_owner or None,
                    },
                )
                if resp.status_code == 200:
                    a = resp.json()
                    self.assets.append(AssetItem(
                        id=a.get("id", ""),
                        name=a.get("name", ""),
                        asset_type=a.get("asset_type", ""),
                        owner=a.get("owner", "") or "",
                        status=a.get("status", "not_started"),
                    ))
                    self.new_asset_name = ""
                    self.new_asset_owner = ""
                    await self.load_timeline()
        except Exception:
            pass
        self.loading = False

    @rx.event
    async def update_item_status(self, item_id: str, status: str):
        if not self.current_product_id:
            return
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                await client.patch(
                    f"{API_BASE}/api/products/{self.current_product_id}/items/{item_id}/status",
                    json={"status": status},
                )
                await self.load_launch_details()
                await self.load_timeline()
                await self.load_status_rollup()
                await self.load_alerts()
        except Exception:
            pass

    @rx.event
    async def ingest_pasted_text(self):
        if not self.current_product_id or not self.paste_text:
            return
        self.loading = True
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.post(
                    f"{API_BASE}/api/ingest/paste",
                    json={
                        "product_id": self.current_product_id,
                        "text": self.paste_text,
                    },
                )
                if resp.status_code == 200:
                    data = resp.json().get("extracted_entities", [])
                    self.extracted_entities = [
                        ExtractedEntityItem(
                            entity_type=e.get("entity", {}).get("type", ""),
                            entity_name=e.get("entity", {}).get("name", ""),
                            confidence=e.get("confidence", 0.0),
                            is_duplicate=e.get("is_duplicate", False),
                        )
                        for e in data
                    ]
        except Exception:
            pass
        self.loading = False

    @rx.event
    async def confirm_entities(self):
        if not self.current_product_id or not self.extracted_entities:
            return
        self.loading = True
        self.extracted_entities = []
        self.paste_text = ""
        await self.load_launches()
        await self.load_alerts()
        self.loading = False

    @rx.event
    async def generate_artifact(self, artifact_type: str):
        if not self.current_product_id or not self.current_launch_id:
            return
        self.loading = True
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.post(
                    f"{API_BASE}/api/artifacts/generate",
                    json={
                        "product_id": self.current_product_id,
                        "launch_id": self.current_launch_id,
                        "artifact_type": artifact_type,
                    },
                )
                if resp.status_code == 200:
                    data = resp.json()
                    self.generated_artifact = data.get("content", "")
        except Exception:
            pass
        self.loading = False

    @rx.event
    async def simulate_slip(self):
        if not self.current_product_id or not self.slip_milestone_id:
            return
        self.loading = True
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(
                    f"{API_BASE}/api/products/{self.current_product_id}/scenario/slip",
                    json={
                        "milestone_id": self.slip_milestone_id,
                        "slip_days": self.slip_days,
                    },
                )
                if resp.status_code == 200:
                    data = resp.json()
                    self.scenario_affected_count_val = len(data.get("affected_items", []))
        except Exception:
            pass
        self.loading = False

    @rx.event
    def set_active_tab(self, tab: str):
        self.active_tab = tab

    @rx.event
    def set_new_product_name(self, value: str):
        self.new_product_name = value

    @rx.event
    def set_new_launch_name(self, value: str):
        self.new_launch_name = value

    @rx.event
    def set_new_launch_owner(self, value: str):
        self.new_launch_owner = value

    @rx.event
    def set_new_launch_date(self, value: str):
        self.new_launch_date = value

    @rx.event
    def set_new_milestone_name(self, value: str):
        self.new_milestone_name = value

    @rx.event
    def set_new_milestone_owner(self, value: str):
        self.new_milestone_owner = value

    @rx.event
    def set_new_milestone_date(self, value: str):
        self.new_milestone_date = value

    @rx.event
    def set_new_asset_name(self, value: str):
        self.new_asset_name = value

    @rx.event
    def set_new_asset_type(self, value: str):
        self.new_asset_type = value

    @rx.event
    def set_new_asset_owner(self, value: str):
        self.new_asset_owner = value

    @rx.event
    def set_paste_text(self, value: str):
        self.paste_text = value

    @rx.event
    def set_slip_milestone_id(self, value: str):
        self.slip_milestone_id = value

    @rx.event
    def set_slip_days(self, value: str):
        try:
            self.slip_days = int(value)
        except ValueError:
            self.slip_days = 0


# --- Helper function for status badges ---
def status_badge(status: str) -> rx.Component:
    color_map = {
        "done": "grass",
        "in_progress": "cyan",
        "blocked": "tomato",
        "not_started": "gray",
    }
    return rx.badge(
        status.replace("_", " ").title(),
        color_scheme=color_map.get(status, "gray"),
        variant="soft",
        radius="full",
    )


# --- Product card in sidebar ---
def product_card(p: ProductItem) -> rx.Component:
    return rx.box(
        rx.flex(
            rx.icon("package", size=16, color=rx.color("cyan", 9)),
            rx.text(p.name, size="2", weight="medium"),
            gap="2",
            align="center",
        ),
        on_click=lambda: AppState.select_product(p.id),
        padding="3",
        border_radius="8px",
        cursor="pointer",
        background=rx.color("gray", 3),
        _hover={"background": rx.color("cyan", 4)},
        transition="all 0.2s ease",
        width="100%",
    )


# --- Navigation item with icon ---
def nav_item(label: str, tab: str, icon_name: str) -> rx.Component:
    return rx.box(
        rx.flex(
            rx.icon(icon_name, size=18, color=rx.color("gray", 11)),
            rx.text(label, size="2", weight="medium", color=rx.color("gray", 12)),
            gap="3",
            align="center",
        ),
        on_click=lambda: AppState.set_active_tab(tab),
        padding="3",
        border_radius="8px",
        cursor="pointer",
        _hover={"background": rx.color("gray", 4)},
        transition="all 0.2s ease",
        width="100%",
    )


# --- Modern sidebar ---
def sidebar() -> rx.Component:
    return rx.box(
        rx.flex(
            # Header with logo
            rx.flex(
                rx.icon("rocket", size=28, color=rx.color("cyan", 9)),
                rx.heading("GTM Manager", size="5", weight="bold"),
                gap="3",
                align="center",
                padding="4",
            ),
            rx.separator(size="4", color_scheme="gray"),
            # Products section
            rx.flex(
                rx.flex(
                    rx.icon("layers", size=14, color=rx.color("gray", 9)),
                    rx.text("Products", size="1", weight="bold", color=rx.color("gray", 10)),
                    gap="2",
                    align="center",
                ),
                rx.foreach(AppState.products, product_card),
                rx.flex(
                    rx.input(
                        placeholder="New product...",
                        value=AppState.new_product_name,
                        on_change=AppState.set_new_product_name,
                        size="2",
                        radius="large",
                        variant="soft",
                        width="100%",
                    ),
                    rx.icon_button(
                        rx.icon("plus", size=16),
                        on_click=AppState.create_product,
                        size="2",
                        radius="large",
                        variant="soft",
                        color_scheme="cyan",
                    ),
                    gap="2",
                    width="100%",
                ),
                direction="column",
                gap="2",
                padding="4",
            ),
            rx.separator(size="4", color_scheme="gray"),
            # Navigation section
            rx.flex(
                rx.flex(
                    rx.icon("compass", size=14, color=rx.color("gray", 9)),
                    rx.text("Navigation", size="1", weight="bold", color=rx.color("gray", 10)),
                    gap="2",
                    align="center",
                ),
                nav_item("Roadmap", "roadmap", "map"),
                nav_item("Import", "import", "file-up"),
                nav_item("Artifacts", "artifacts", "file-text"),
                nav_item("Alerts", "alerts", "bell"),
                direction="column",
                gap="2",
                padding="4",
            ),
            rx.spacer(),
            # Footer
            rx.flex(
                rx.text("v1.0", size="1", color=rx.color("gray", 8)),
                padding="4",
                justify="center",
            ),
            direction="column",
            height="100%",
        ),
        width="260px",
        min_height="100vh",
        background=rx.color("gray", 2),
        border_right=f"1px solid {rx.color('gray', 5)}",
    )


# --- Timeline card with icon ---
def timeline_card(item: TimelineItemModel) -> rx.Component:
    return rx.card(
        rx.flex(
            rx.flex(
                rx.icon("calendar", size=18, color=rx.color("cyan", 9)),
                rx.flex(
                    rx.text(item.name, weight="bold", size="3"),
                    rx.flex(
                        rx.icon("clock", size=12, color=rx.color("gray", 9)),
                        rx.text(item.end_date, size="1", color=rx.color("gray", 10)),
                        gap="1",
                        align="center",
                    ),
                    rx.flex(
                        rx.icon("user", size=12, color=rx.color("gray", 9)),
                        rx.text(item.owner, size="1", color=rx.color("gray", 10)),
                        gap="1",
                        align="center",
                    ),
                    direction="column",
                    gap="1",
                ),
                gap="3",
                align="start",
            ),
            rx.spacer(),
            status_badge(item.status),
            width="100%",
            align="center",
        ),
        size="2",
        variant="surface",
    )


# --- Milestone row with status dropdown ---
def milestone_row(m: MilestoneItem) -> rx.Component:
    return rx.flex(
        rx.flex(
            rx.icon("flag", size=14, color=rx.color("iris", 9)),
            rx.text(m.name, size="2", weight="medium"),
            gap="2",
            align="center",
            flex="1",
        ),
        rx.select(
            ["not_started", "in_progress", "blocked", "done"],
            default_value="not_started",
            on_change=lambda v: AppState.update_item_status(m.id, v),
            size="1",
            radius="large",
        ),
        width="100%",
        align="center",
        gap="3",
        padding="2",
        border_radius="6px",
        _hover={"background": rx.color("gray", 3)},
    )


# --- Asset row with status dropdown ---
def asset_row(a: AssetItem) -> rx.Component:
    return rx.flex(
        rx.flex(
            rx.icon("file", size=14, color=rx.color("amber", 9)),
            rx.text(a.name, size="2", weight="medium"),
            rx.badge(a.asset_type, size="1", variant="outline", color_scheme="gray"),
            gap="2",
            align="center",
            flex="1",
        ),
        rx.select(
            ["not_started", "in_progress", "blocked", "done"],
            default_value="not_started",
            on_change=lambda v: AppState.update_item_status(a.id, v),
            size="1",
            radius="large",
        ),
        width="100%",
        align="center",
        gap="3",
        padding="2",
        border_radius="6px",
        _hover={"background": rx.color("gray", 3)},
    )


# --- Launch details panel ---
def launch_details() -> rx.Component:
    return rx.flex(
        # Header with progress
        rx.flex(
            rx.flex(
                rx.icon("rocket", size=24, color=rx.color("cyan", 9)),
                rx.heading(AppState.current_launch_name_val, size="5"),
                gap="3",
                align="center",
            ),
            rx.spacer(),
            rx.cond(
                AppState.has_status_rollup_val,
                rx.flex(
                    rx.text(AppState.progress_percent_val, "%", size="3", weight="bold", color=rx.color("cyan", 11)),
                    rx.progress(value=AppState.progress_percent_val, width="120px", color_scheme="cyan"),
                    gap="3",
                    align="center",
                ),
                rx.fragment(),
            ),
            width="100%",
            align="center",
        ),
        rx.separator(size="4"),
        # Timeline section
        rx.flex(
            rx.flex(
                rx.icon("git-branch", size=18, color=rx.color("gray", 11)),
                rx.text("Timeline", size="3", weight="bold"),
                gap="2",
                align="center",
            ),
            rx.foreach(AppState.timeline, timeline_card),
            direction="column",
            gap="3",
        ),
        rx.separator(size="4"),
        # Milestones and Assets in columns
        rx.flex(
            # Milestones card
            rx.card(
                rx.flex(
                    rx.flex(
                        rx.icon("flag", size=18, color=rx.color("iris", 9)),
                        rx.text("Milestones", size="3", weight="bold"),
                        gap="2",
                        align="center",
                    ),
                    rx.foreach(AppState.milestones, milestone_row),
                    rx.separator(size="4"),
                    rx.flex(
                        rx.text("Add Milestone", size="2", weight="medium", color=rx.color("gray", 11)),
                        rx.input(
                            placeholder="Milestone name",
                            value=AppState.new_milestone_name,
                            on_change=AppState.set_new_milestone_name,
                            size="2",
                            radius="large",
                            variant="soft",
                        ),
                        rx.input(
                            placeholder="Owner",
                            value=AppState.new_milestone_owner,
                            on_change=AppState.set_new_milestone_owner,
                            size="2",
                            radius="large",
                            variant="soft",
                        ),
                        rx.input(
                            placeholder="Due date (YYYY-MM-DD)",
                            value=AppState.new_milestone_date,
                            on_change=AppState.set_new_milestone_date,
                            size="2",
                            radius="large",
                            variant="soft",
                        ),
                        rx.button(
                            rx.icon("plus", size=14),
                            "Add",
                            on_click=AppState.create_milestone,
                            size="2",
                            radius="large",
                            variant="soft",
                            color_scheme="iris",
                        ),
                        direction="column",
                        gap="2",
                    ),
                    direction="column",
                    gap="3",
                ),
                size="3",
                flex="1",
            ),
            # Assets card
            rx.card(
                rx.flex(
                    rx.flex(
                        rx.icon("files", size=18, color=rx.color("amber", 9)),
                        rx.text("Assets", size="3", weight="bold"),
                        gap="2",
                        align="center",
                    ),
                    rx.foreach(AppState.assets, asset_row),
                    rx.separator(size="4"),
                    rx.flex(
                        rx.text("Add Asset", size="2", weight="medium", color=rx.color("gray", 11)),
                        rx.input(
                            placeholder="Asset name",
                            value=AppState.new_asset_name,
                            on_change=AppState.set_new_asset_name,
                            size="2",
                            radius="large",
                            variant="soft",
                        ),
                        rx.select(
                            ["prd", "deck", "landing_page", "email", "enablement", "faq"],
                            default_value="prd",
                            on_change=AppState.set_new_asset_type,
                            size="2",
                            radius="large",
                        ),
                        rx.input(
                            placeholder="Owner",
                            value=AppState.new_asset_owner,
                            on_change=AppState.set_new_asset_owner,
                            size="2",
                            radius="large",
                            variant="soft",
                        ),
                        rx.button(
                            rx.icon("plus", size=14),
                            "Add",
                            on_click=AppState.create_asset,
                            size="2",
                            radius="large",
                            variant="soft",
                            color_scheme="amber",
                        ),
                        direction="column",
                        gap="2",
                    ),
                    direction="column",
                    gap="3",
                ),
                size="3",
                flex="1",
            ),
            gap="4",
            width="100%",
            flex_wrap="wrap",
        ),
        rx.separator(size="4"),
        # What-if scenario card
        rx.card(
            rx.flex(
                rx.flex(
                    rx.icon("git-compare", size=18, color=rx.color("orange", 9)),
                    rx.text("What-If Scenario", size="3", weight="bold"),
                    gap="2",
                    align="center",
                ),
                rx.flex(
                    rx.input(
                        placeholder="Milestone ID",
                        on_change=AppState.set_slip_milestone_id,
                        size="2",
                        radius="large",
                        variant="soft",
                        width="200px",
                    ),
                    rx.input(
                        type="number",
                        placeholder="Days",
                        on_change=AppState.set_slip_days,
                        size="2",
                        radius="large",
                        variant="soft",
                        width="80px",
                    ),
                    rx.button(
                        rx.icon("play", size=14),
                        "Simulate",
                        on_click=AppState.simulate_slip,
                        size="2",
                        radius="large",
                        color_scheme="orange",
                    ),
                    gap="2",
                    align="center",
                ),
                rx.cond(
                    AppState.has_scenario_result,
                    rx.callout(
                        rx.text(AppState.scenario_affected_count_val, " items would be affected"),
                        icon="alert-triangle",
                        color_scheme="orange",
                        size="2",
                    ),
                    rx.fragment(),
                ),
                direction="column",
                gap="3",
            ),
            size="3",
        ),
        direction="column",
        gap="5",
        width="100%",
    )


# --- Launch card for sidebar ---
def launch_card(l: LaunchItem) -> rx.Component:
    return rx.box(
        rx.flex(
            rx.icon("rocket", size=14, color=rx.color("cyan", 9)),
            rx.text(l.name, size="2", weight="medium"),
            gap="2",
            align="center",
        ),
        on_click=lambda: AppState.select_launch(l.id),
        padding="2",
        border_radius="6px",
        cursor="pointer",
        background=rx.color("gray", 3),
        _hover={"background": rx.color("cyan", 4)},
        transition="all 0.2s ease",
        width="100%",
    )


# --- Roadmap view ---
def roadmap_view() -> rx.Component:
    return rx.flex(
        # Header
        rx.flex(
            rx.flex(
                rx.icon("map", size=28, color=rx.color("cyan", 9)),
                rx.heading("Roadmap", size="6"),
                rx.cond(
                    AppState.current_product_name != "",
                    rx.badge(AppState.current_product_name, size="2", variant="soft", color_scheme="cyan"),
                    rx.fragment(),
                ),
                gap="3",
                align="center",
            ),
            width="100%",
        ),
        rx.separator(size="4"),
        # Main content
        rx.flex(
            # Launches panel
            rx.card(
                rx.flex(
                    rx.flex(
                        rx.icon("layers", size=18, color=rx.color("gray", 11)),
                        rx.text("Launches", size="3", weight="bold"),
                        gap="2",
                        align="center",
                    ),
                    rx.foreach(AppState.launches, launch_card),
                    rx.separator(size="4"),
                    rx.flex(
                        rx.text("New Launch", size="2", weight="medium", color=rx.color("gray", 11)),
                        rx.input(
                            placeholder="Launch name",
                            value=AppState.new_launch_name,
                            on_change=AppState.set_new_launch_name,
                            size="2",
                            radius="large",
                            variant="soft",
                        ),
                        rx.input(
                            placeholder="Owner",
                            value=AppState.new_launch_owner,
                            on_change=AppState.set_new_launch_owner,
                            size="2",
                            radius="large",
                            variant="soft",
                        ),
                        rx.input(
                            placeholder="Target date (YYYY-MM-DD)",
                            value=AppState.new_launch_date,
                            on_change=AppState.set_new_launch_date,
                            size="2",
                            radius="large",
                            variant="soft",
                        ),
                        rx.button(
                            rx.icon("plus", size=14),
                            "Create Launch",
                            on_click=AppState.create_launch,
                            size="2",
                            radius="large",
                            width="100%",
                        ),
                        direction="column",
                        gap="2",
                    ),
                    direction="column",
                    gap="3",
                ),
                size="3",
                width="280px",
            ),
            # Details panel
            rx.box(
                rx.cond(
                    AppState.has_launch_selected,
                    launch_details(),
                    rx.flex(
                        rx.icon("mouse-pointer-click", size=48, color=rx.color("gray", 6)),
                        rx.text("Select a launch to view details", size="3", color=rx.color("gray", 9)),
                        direction="column",
                        gap="3",
                        align="center",
                        justify="center",
                        height="300px",
                    ),
                ),
                flex="1",
                padding="4",
            ),
            gap="4",
            width="100%",
            align="start",
        ),
        direction="column",
        gap="4",
        padding="6",
        width="100%",
    )


# --- Entity row for import table ---
def entity_row(e: ExtractedEntityItem) -> rx.Component:
    return rx.table.row(
        rx.table.cell(
            rx.flex(
                rx.icon("tag", size=14, color=rx.color("gray", 9)),
                rx.text(e.entity_type, size="2"),
                gap="2",
                align="center",
            )
        ),
        rx.table.cell(rx.text(e.entity_name, size="2", weight="medium")),
        rx.table.cell(
            rx.badge("New", color_scheme="grass", variant="soft", radius="full")
        ),
    )


# --- Import view ---
def import_view() -> rx.Component:
    return rx.flex(
        # Header
        rx.flex(
            rx.icon("file-up", size=28, color=rx.color("cyan", 9)),
            rx.heading("Import Documents", size="6"),
            gap="3",
            align="center",
        ),
        rx.text("Paste text or upload documents to extract GTM entities", size="3", color=rx.color("gray", 10)),
        rx.separator(size="4"),
        # Import card
        rx.card(
            rx.flex(
                rx.text_area(
                    placeholder="Paste your GTM planning document here...",
                    value=AppState.paste_text,
                    on_change=AppState.set_paste_text,
                    width="100%",
                    min_height="200px",
                    size="3",
                    radius="large",
                ),
                rx.button(
                    rx.icon("sparkles", size=16),
                    "Extract Entities",
                    on_click=AppState.ingest_pasted_text,
                    size="3",
                    radius="large",
                ),
                direction="column",
                gap="3",
            ),
            size="3",
        ),
        # Extracted entities
        rx.cond(
            AppState.has_extracted_entities,
            rx.card(
                rx.flex(
                    rx.flex(
                        rx.icon("list-checks", size=18, color=rx.color("grass", 9)),
                        rx.text("Extracted Entities", size="3", weight="bold"),
                        gap="2",
                        align="center",
                    ),
                    rx.table.root(
                        rx.table.header(
                            rx.table.row(
                                rx.table.column_header_cell("Type"),
                                rx.table.column_header_cell("Name"),
                                rx.table.column_header_cell("Status"),
                            ),
                        ),
                        rx.table.body(
                            rx.foreach(AppState.extracted_entities, entity_row),
                        ),
                        width="100%",
                        variant="surface",
                    ),
                    rx.button(
                        rx.icon("check", size=16),
                        "Confirm & Import",
                        on_click=AppState.confirm_entities,
                        size="3",
                        radius="large",
                        color_scheme="grass",
                    ),
                    direction="column",
                    gap="4",
                ),
                size="3",
            ),
            rx.fragment(),
        ),
        direction="column",
        gap="4",
        padding="6",
        width="100%",
    )


# --- Artifacts view ---
def artifacts_view() -> rx.Component:
    return rx.flex(
        # Header
        rx.flex(
            rx.icon("file-text", size=28, color=rx.color("cyan", 9)),
            rx.heading("Artifact Factory", size="6"),
            gap="3",
            align="center",
        ),
        rx.text("Generate documents from your GTM graph with source citations", size="3", color=rx.color("gray", 10)),
        rx.separator(size="4"),
        rx.cond(
            AppState.has_launch_selected,
            rx.flex(
                # Generation buttons card
                rx.card(
                    rx.flex(
                        rx.flex(
                            rx.text("Generating for:", size="2", color=rx.color("gray", 10)),
                            rx.badge(AppState.current_launch_name_val, size="2", variant="soft", color_scheme="cyan"),
                            gap="2",
                            align="center",
                        ),
                        rx.flex(
                            rx.button(
                                rx.icon("file-text", size=16),
                                "Launch Plan",
                                on_click=lambda: AppState.generate_artifact("launch_plan"),
                                size="3",
                                radius="large",
                                variant="soft",
                            ),
                            rx.button(
                                rx.icon("message-square", size=16),
                                "Messaging Doc",
                                on_click=lambda: AppState.generate_artifact("messaging_doc"),
                                size="3",
                                radius="large",
                                variant="soft",
                            ),
                            rx.button(
                                rx.icon("graduation-cap", size=16),
                                "Sales Enablement",
                                on_click=lambda: AppState.generate_artifact("enablement"),
                                size="3",
                                radius="large",
                                variant="soft",
                            ),
                            gap="2",
                            flex_wrap="wrap",
                        ),
                        direction="column",
                        gap="4",
                    ),
                    size="3",
                ),
                # Generated content
                rx.cond(
                    AppState.has_generated_artifact,
                    rx.card(
                        rx.flex(
                            rx.flex(
                                rx.icon("scroll", size=18, color=rx.color("cyan", 9)),
                                rx.text("Generated Document", size="3", weight="bold"),
                                gap="2",
                                align="center",
                            ),
                            rx.box(
                                rx.markdown(AppState.generated_artifact),
                                width="100%",
                                max_height="500px",
                                overflow_y="auto",
                                padding="4",
                                background=rx.color("gray", 2),
                                border_radius="8px",
                            ),
                            direction="column",
                            gap="3",
                        ),
                        size="3",
                    ),
                    rx.fragment(),
                ),
                direction="column",
                gap="4",
                width="100%",
            ),
            rx.flex(
                rx.icon("mouse-pointer-click", size=48, color=rx.color("gray", 6)),
                rx.text("Select a launch from the Roadmap to generate artifacts", size="3", color=rx.color("gray", 9)),
                direction="column",
                gap="3",
                align="center",
                justify="center",
                height="300px",
            ),
        ),
        direction="column",
        gap="4",
        padding="6",
        width="100%",
    )


# --- Alert card with severity styling ---
def alert_card(alert: AlertItem) -> rx.Component:
    severity_colors = {
        "critical": "tomato",
        "high": "orange",
        "medium": "amber",
        "low": "gray",
    }
    severity_icons = {
        "critical": "alert-octagon",
        "high": "alert-triangle",
        "medium": "alert-circle",
        "low": "info",
    }
    return rx.card(
        rx.flex(
            rx.flex(
                rx.icon(
                    severity_icons.get(alert.severity, "info"),
                    size=20,
                    color=rx.color(severity_colors.get(alert.severity, "gray"), 9),
                ),
                rx.flex(
                    rx.text(alert.message, size="2", weight="bold"),
                    rx.text(alert.suggested_action, size="1", color=rx.color("gray", 10)),
                    direction="column",
                    gap="1",
                ),
                gap="3",
                align="start",
                flex="1",
            ),
            rx.flex(
                rx.badge(
                    alert.severity.title(),
                    color_scheme=severity_colors.get(alert.severity, "gray"),
                    variant="soft",
                    radius="full",
                ),
                rx.badge(alert.type, variant="outline", color_scheme="gray", radius="full"),
                gap="2",
            ),
            width="100%",
            align="center",
            justify="between",
        ),
        size="2",
        variant="surface",
    )


# --- Alert summary stat card ---
def alert_stat(count: int, label: str, color: str, icon_name: str) -> rx.Component:
    return rx.card(
        rx.flex(
            rx.icon(icon_name, size=24, color=rx.color(color, 9)),
            rx.flex(
                rx.text(count, size="6", weight="bold", color=rx.color(color, 11)),
                rx.text(label, size="2", color=rx.color("gray", 10)),
                direction="column",
                align="center",
            ),
            direction="column",
            gap="2",
            align="center",
            padding="2",
        ),
        size="2",
        variant="surface",
    )


# --- Alerts view ---
def alerts_view() -> rx.Component:
    return rx.flex(
        # Header
        rx.flex(
            rx.flex(
                rx.icon("bell", size=28, color=rx.color("cyan", 9)),
                rx.heading("Alerts & Drift Detection", size="6"),
                gap="3",
                align="center",
            ),
            rx.spacer(),
            rx.button(
                rx.icon("refresh-cw", size=16),
                "Refresh",
                on_click=AppState.load_alerts,
                size="2",
                radius="large",
                variant="soft",
            ),
            width="100%",
            align="center",
        ),
        rx.separator(size="4"),
        # Summary stats
        rx.flex(
            alert_stat(AppState.alerts_summary_critical, "Critical", "tomato", "alert-octagon"),
            alert_stat(AppState.alerts_summary_high, "High", "orange", "alert-triangle"),
            alert_stat(AppState.alerts_summary_medium, "Medium", "amber", "alert-circle"),
            alert_stat(AppState.alerts_summary_low, "Low", "gray", "info"),
            gap="4",
            flex_wrap="wrap",
        ),
        rx.separator(size="4"),
        # Alert list
        rx.flex(
            rx.foreach(AppState.alerts, alert_card),
            direction="column",
            gap="3",
            width="100%",
        ),
        direction="column",
        gap="4",
        padding="6",
        width="100%",
    )


# --- Main content area ---
def main_content() -> rx.Component:
    return rx.box(
        rx.cond(AppState.is_roadmap_tab, roadmap_view(), rx.fragment()),
        rx.cond(AppState.is_import_tab, import_view(), rx.fragment()),
        rx.cond(AppState.is_artifacts_tab, artifacts_view(), rx.fragment()),
        rx.cond(AppState.is_alerts_tab, alerts_view(), rx.fragment()),
        flex="1",
        overflow_y="auto",
        background=rx.color("gray", 1),
    )


# --- Main page ---
def index() -> rx.Component:
    return rx.flex(
        sidebar(),
        main_content(),
        width="100%",
        min_height="100vh",
        on_mount=AppState.load_products,
    )


# --- App configuration with modern theme ---
app = rx.App(
    theme=rx.theme(
        appearance="dark",
        accent_color="cyan",
        gray_color="slate",
        radius="large",
        panel_background="translucent",
    ),
)
app.add_page(index, route="/", title="GTM Manager")
