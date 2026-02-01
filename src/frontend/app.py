"""Flask frontend for GTM Manager."""

import httpx
import json
from flask import Flask, render_template, request, jsonify, redirect, url_for
from typing import Optional

app = Flask(__name__)
app.config["TEMPLATES_AUTO_RELOAD"] = True

API_BASE = "http://localhost:8001"


def api_get(endpoint: str) -> dict:
    """Make GET request to API."""
    with httpx.Client(timeout=30.0) as client:
        resp = client.get(f"{API_BASE}{endpoint}")
        resp.raise_for_status()
        return resp.json()


def api_post(endpoint: str, data: dict = None, files: dict = None) -> dict:
    """Make POST request to API."""
    with httpx.Client(timeout=60.0) as client:
        if files:
            resp = client.post(f"{API_BASE}{endpoint}", data=data, files=files)
        else:
            resp = client.post(f"{API_BASE}{endpoint}", json=data)
        resp.raise_for_status()
        return resp.json()


def api_patch(endpoint: str, data: dict) -> dict:
    """Make PATCH request to API."""
    with httpx.Client(timeout=30.0) as client:
        resp = client.patch(f"{API_BASE}{endpoint}", json=data)
        resp.raise_for_status()
        return resp.json()


def api_delete(endpoint: str) -> dict:
    """Make DELETE request to API."""
    with httpx.Client(timeout=30.0) as client:
        resp = client.delete(f"{API_BASE}{endpoint}")
        resp.raise_for_status()
        return resp.json()


# ============================================================================
# Main Pages
# ============================================================================

@app.route("/")
def index():
    """Main dashboard page."""
    products = api_get("/api/products").get("products", [])
    selected_product = None
    
    # Check if a product is selected
    product_id = request.args.get("product_id")
    if product_id:
        for p in products:
            if p.get("id") == product_id:
                selected_product = p
                break
    elif products:
        # Default to first product if available
        selected_product = products[0]
    
    return render_template(
        "index.html",
        products=products,
        selected_product=selected_product,
    )


@app.route("/dashboard-content")
def dashboard_content():
    """Get dashboard panel content."""
    products = api_get("/api/products").get("products", [])
    return render_template("partials/dashboard_panel.html", products=products)


# ============================================================================
# Product Routes
# ============================================================================

@app.route("/products", methods=["GET"])
def get_products():
    """Get products list partial."""
    products = api_get("/api/products").get("products", [])
    return render_template("partials/products_list.html", products=products)


@app.route("/products", methods=["POST"])
def create_product():
    """Create a new product."""
    name = request.form.get("name", "").strip()
    description = request.form.get("description", "").strip()
    
    product = api_post("/api/products", {"name": name, "description": description or None})
    
    return render_template("partials/model_selection.html", product=product)


@app.route("/products/<product_id>", methods=["DELETE"])
def delete_product(product_id: str):
    """Delete a product."""
    result = api_delete(f"/api/products/{product_id}")
    return jsonify(result)


# ============================================================================
# Ingestion Routes
# ============================================================================

@app.route("/products/<product_id>/ingestion")
def ingestion_panel(product_id: str):
    """Get ingestion panel for a product."""
    return render_template("partials/ingestion_panel.html", product_id=product_id)


@app.route("/ingest/upload", methods=["POST"])
def upload_document():
    """Upload and process a document."""
    product_id = request.form.get("product_id")
    file = request.files.get("file")
    
    if not product_id or not file:
        return jsonify({"error": "Missing product_id or file"}), 400
    
    result = api_post(
        "/api/ingest/upload",
        data={"product_id": product_id},
        files={"file": (file.filename, file.read(), file.content_type)}
    )
    
    return jsonify(result)


@app.route("/ingest/paste", methods=["POST"])
def paste_text():
    """Process pasted text."""
    data = request.get_json()
    
    result = api_post("/api/ingest/paste", {
        "product_id": data.get("product_id"),
        "text": data.get("text"),
        "source_name": data.get("source_name", "pasted_text")
    })
    
    return jsonify(result)


@app.route("/graph/confirm", methods=["POST"])
def confirm_entities():
    """Confirm extracted entities."""
    data = request.get_json()
    
    result = api_post("/api/graph/confirm", {
        "product_id": data.get("product_id"),
        "entities": data.get("entities", [])
    })
    
    return jsonify(result)


# ============================================================================
# Roadmap Routes
# ============================================================================

@app.route("/products/<product_id>/roadmap-panel")
def roadmap_panel(product_id: str):
    """Get roadmap panel for a product."""
    launch_id = request.args.get("launch_id")
    product = api_get(f"/api/products/{product_id}")
    launches = api_get(f"/api/products/{product_id}/launches").get("launches", [])
    if not launch_id and launches:
        launches_sorted = sorted(
            launches,
            key=lambda l: l.get("created_at") or "",
            reverse=True,
        )
        launch_id = launches_sorted[0].get("id")

    timeline_params = f"?launch_id={launch_id}" if launch_id else ""
    timeline = api_get(f"/api/products/{product_id}/timeline{timeline_params}").get("timeline", [])
    dependencies = api_get(f"/api/products/{product_id}/dependencies").get("dependencies", [])
    if timeline:
        timeline_ids = {item.get("id") for item in timeline}
        dependencies = [
            d
            for d in dependencies
            if d.get("source_id") in timeline_ids or d.get("target_id") in timeline_ids
        ]
    
    return render_template(
        "partials/roadmap_panel.html",
        product=product,
        launches=launches,
        timeline=timeline,
        dependencies=dependencies,
        selected_launch_id=launch_id,
    )


@app.route("/products/<product_id>/roadmap")
def get_roadmap(product_id: str):
    """Get roadmap view for a product (legacy support)."""
    product = api_get(f"/api/products/{product_id}")
    launches = api_get(f"/api/products/{product_id}/launches").get("launches", [])
    timeline = api_get(f"/api/products/{product_id}/timeline").get("timeline", [])
    
    return render_template(
        "partials/roadmap_view.html",
        product=product,
        launches=launches,
        timeline=timeline
    )


@app.route("/products/<product_id>/generate-roadmap-draft", methods=["POST"])
def generate_roadmap_draft(product_id: str):
    """Generate roadmap draft and compare against current version."""
    model_id = request.form.get("model_id", "gpt-4o")
    llm_provider = request.form.get("llm_provider", "openai")
    base_launch_id = request.form.get("base_launch_id") or None

    draft = api_post(
        f"/api/products/{product_id}/roadmap-draft",
        {"model_id": model_id, "llm_provider": llm_provider},
    )
    comparison = api_post(
        f"/api/products/{product_id}/roadmap-compare",
        {"draft": draft, "base_launch_id": base_launch_id},
    )

    return render_template(
        "partials/roadmap_compare.html",
        draft=draft,
        comparison=comparison,
        product_id=product_id,
    )


@app.route("/products/<product_id>/accept-roadmap", methods=["POST"])
def accept_roadmap(product_id: str):
    """Accept a roadmap draft and persist as a new version."""
    draft_json = request.form.get("draft_json")
    if not draft_json:
        return jsonify({"error": "Missing draft"}), 400
    draft = json.loads(draft_json)
    base_launch_id = request.form.get("base_launch_id") or None
    revision_label = request.form.get("revision_label") or None

    result = api_post(
        f"/api/products/{product_id}/roadmap-accept",
        {
            "draft": draft,
            "base_launch_id": base_launch_id,
            "revision_label": revision_label,
        },
    )
    return render_template("partials/roadmap_result.html", result=result, product_id=product_id)


@app.route("/products/<product_id>/generate-roadmap", methods=["POST"])
def generate_roadmap(product_id: str):
    """Generate roadmap for a product."""
    model_id = request.form.get("model_id", "gpt-4o")
    llm_provider = request.form.get("llm_provider", "openai")
    
    product = api_get(f"/api/products/{product_id}")
    result = api_post(
        f"/api/products/{product_id}/generate-roadmap",
        {"model_id": model_id, "llm_provider": llm_provider}
    )
    
    return render_template("partials/roadmap_result.html", result=result, product_id=product_id, product_name=product.get("name", ""))


@app.route("/products/<product_id>/generate-modal")
def generate_modal(product_id: str):
    """Return the generate roadmap modal."""
    models = api_get("/api/models").get("models", [])
    product = api_get(f"/api/products/{product_id}")
    return render_template("partials/generate_modal.html", product=product, models=models)


@app.route("/products/<product_id>/scenario/slip", methods=["POST"])
def scenario_slip(product_id: str):
    """Run slip scenario simulation."""
    data = request.get_json()
    
    result = api_post(f"/api/products/{product_id}/scenario/slip", {
        "milestone_id": data.get("milestone_id"),
        "slip_days": data.get("slip_days", 7)
    })
    
    return jsonify(result)


@app.route("/products/<product_id>/scenario/what-if", methods=["POST"])
def scenario_what_if(product_id: str):
    """Run LLM-powered what-if scenario analysis."""
    data = request.get_json()
    
    result = api_post(f"/api/products/{product_id}/scenario/what-if", {
        "scenario_text": data.get("scenario_text", "")
    })
    
    return jsonify(result)


# ============================================================================
# Scenarios Routes
# ============================================================================

@app.route("/products/<product_id>/scenarios-sidebar")
def scenarios_sidebar(product_id: str):
    """Get scenarios sidebar partial."""
    scenarios = api_get(f"/api/products/{product_id}/scenarios").get("scenarios", [])
    return render_template("partials/scenarios_sidebar.html", scenarios=scenarios)


@app.route("/products/<product_id>/scenarios", methods=["POST"])
def create_scenario(product_id: str):
    """Save a scenario."""
    data = request.get_json()
    result = api_post(f"/api/products/{product_id}/scenarios", data)
    return jsonify(result)


@app.route("/products/<product_id>/scenarios/<scenario_id>", methods=["DELETE"])
def delete_scenario(product_id: str, scenario_id: str):
    """Delete a scenario."""
    result = api_delete(f"/api/products/{product_id}/scenarios/{scenario_id}")
    return jsonify(result)


# ============================================================================
# Guardrails Routes
# ============================================================================

@app.route("/products/<product_id>/guardrails")
def guardrails_page(product_id: str):
    """Guardrails admin page."""
    product = api_get(f"/api/products/{product_id}")
    guardrails = api_get(f"/api/products/{product_id}/guardrails")
    return render_template(
        "guardrails.html",
        product=product,
        guardrails=guardrails,
    )


@app.route("/products/<product_id>/guardrails", methods=["POST"])
def create_guardrail(product_id: str):
    """Create a custom guardrail."""
    guardrail_id = request.form.get("id")
    label = request.form.get("label")
    rationale = request.form.get("rationale")
    api_post(
        f"/api/products/{product_id}/guardrails",
        {"id": guardrail_id, "label": label, "rationale": rationale},
    )
    return redirect(url_for("guardrails_page", product_id=product_id))


@app.route("/products/<product_id>/guardrails/<guardrail_id>/update", methods=["POST"])
def update_guardrail(product_id: str, guardrail_id: str):
    """Update a custom guardrail."""
    label = request.form.get("label")
    rationale = request.form.get("rationale")
    api_patch(
        f"/api/products/{product_id}/guardrails/{guardrail_id}",
        {"label": label, "rationale": rationale},
    )
    return redirect(url_for("guardrails_page", product_id=product_id))


@app.route("/products/<product_id>/guardrails/<guardrail_id>/delete", methods=["POST"])
def delete_guardrail(product_id: str, guardrail_id: str):
    """Delete a custom guardrail."""
    api_delete(f"/api/products/{product_id}/guardrails/{guardrail_id}")
    return redirect(url_for("guardrails_page", product_id=product_id))


# ============================================================================
# Global Guardrails Routes (product-agnostic)
# ============================================================================

@app.route("/guardrails")
def global_guardrails_page():
    """Global guardrails admin page (no product required)."""
    guardrails = api_get("/api/guardrails")
    return render_template("guardrails_global.html", guardrails=guardrails)


@app.route("/guardrails", methods=["POST"])
def create_global_guardrail():
    """Create a global guardrail."""
    guardrail_id = request.form.get("id")
    label = request.form.get("label")
    rationale = request.form.get("rationale")
    api_post("/api/guardrails", {"id": guardrail_id, "label": label, "rationale": rationale})
    return redirect(url_for("global_guardrails_page"))


@app.route("/guardrails/<guardrail_id>/update", methods=["POST"])
def update_global_guardrail(guardrail_id: str):
    """Update a global guardrail."""
    label = request.form.get("label")
    rationale = request.form.get("rationale")
    api_patch(f"/api/guardrails/{guardrail_id}", {"label": label, "rationale": rationale})
    return redirect(url_for("global_guardrails_page"))


@app.route("/guardrails/<guardrail_id>/delete", methods=["POST"])
def delete_global_guardrail(guardrail_id: str):
    """Delete a global guardrail."""
    api_delete(f"/api/guardrails/{guardrail_id}")
    return redirect(url_for("global_guardrails_page"))


# ============================================================================
# Briefs Routes
# ============================================================================

@app.route("/products/<product_id>/briefs")
def briefs_panel(product_id: str):
    """Get briefs panel for a product."""
    launches = api_get(f"/api/products/{product_id}/launches").get("launches", [])
    return render_template("partials/briefs_panel.html", launches=launches)


@app.route("/products/<product_id>/briefs/generate", methods=["POST"])
def generate_brief(product_id: str):
    """Generate a brief artifact."""
    data = request.get_json()
    
    result = api_post("/api/artifacts/generate", {
        "product_id": product_id,
        "launch_id": data.get("launch_id"),
        "artifact_type": data.get("artifact_type")
    })
    
    return jsonify(result)


# ============================================================================
# Messaging Routes
# ============================================================================

@app.route("/products/<product_id>/messaging")
def messaging_panel(product_id: str):
    """Get messaging panel for a product."""
    data = api_get(f"/api/products/{product_id}/messaging")
    return render_template(
        "partials/messaging_panel.html",
        icps=data.get("icps", []),
        value_props=data.get("value_props", []),
        positioning=data.get("positioning", []),
    )


@app.route("/products/<product_id>/messaging/generate", methods=["POST"])
def generate_messaging(product_id: str):
    """Generate ICPs, value props, and positioning from product description."""
    try:
        result = api_post(f"/api/products/{product_id}/messaging/generate", {})
        return jsonify(result)
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@app.route("/products/<product_id>/messaging/<entity_type>", methods=["POST"])
def create_messaging_entity(product_id: str, entity_type: str):
    """Create a new messaging entity."""
    data = request.get_json()
    result = api_post(f"/api/products/{product_id}/messaging/{entity_type}", data)
    return jsonify(result)


@app.route("/products/<product_id>/messaging/<entity_type>/<entity_id>", methods=["GET"])
def get_messaging_entity(product_id: str, entity_type: str, entity_id: str):
    """Get a messaging entity by ID."""
    result = api_get(f"/api/products/{product_id}/messaging/{entity_type}/{entity_id}")
    return jsonify(result)


@app.route("/products/<product_id>/messaging/<entity_type>/<entity_id>", methods=["PUT"])
def update_messaging_entity(product_id: str, entity_type: str, entity_id: str):
    """Update a messaging entity."""
    data = request.get_json()
    result = api_patch(f"/api/products/{product_id}/messaging/{entity_type}/{entity_id}", data)
    return jsonify(result)


@app.route("/products/<product_id>/messaging/<entity_type>/<entity_id>", methods=["DELETE"])
def delete_messaging_entity(product_id: str, entity_type: str, entity_id: str):
    """Delete a messaging entity."""
    result = api_delete(f"/api/products/{product_id}/messaging/{entity_type}/{entity_id}")
    return jsonify(result)


# ============================================================================
# Alerts Routes
# ============================================================================

@app.route("/products/<product_id>/alerts")
def alerts_panel(product_id: str):
    """Get alerts panel for a product."""
    alerts = api_get(f"/api/products/{product_id}/alerts").get("alerts", [])
    summary = api_get(f"/api/products/{product_id}/alerts/summary")
    
    return render_template(
        "partials/alerts_panel.html",
        alerts=alerts,
        summary=summary,
    )


@app.route("/api-proxy/products/<product_id>/alerts/summary")
def alerts_summary_proxy(product_id: str):
    """Proxy for alerts summary API."""
    summary = api_get(f"/api/products/{product_id}/alerts/summary")
    return jsonify(summary)


# ============================================================================
# Execution Routes
# ============================================================================

@app.route("/products/<product_id>/execution")
def execution_panel(product_id: str):
    """Get execution panel for a product."""
    launch_id = request.args.get("launch_id")
    
    # Single API call for all execution data
    params = f"?days=7"
    if launch_id:
        params += f"&launch_id={launch_id}"
    
    data = api_get(f"/api/products/{product_id}/execution-data{params}")
    
    return render_template(
        "partials/execution_panel.html",
        launches=data.get("launches", []),
        timeline=data.get("timeline", []),
        upcoming=data.get("upcoming", []),
        rollups=data.get("rollups", []),
    )


# ============================================================================
# Item Operations
# ============================================================================

@app.route("/products/<product_id>/items/<item_id>", methods=["PATCH"])
def update_item(product_id: str, item_id: str):
    """Update a milestone or asset."""
    data = request.get_json()
    
    update_data = {}
    if data.get("owner"):
        update_data["owner"] = data["owner"]
    if data.get("due_date"):
        update_data["due_date"] = data["due_date"]
    if data.get("status"):
        # Update status separately via status endpoint
        api_patch(f"/api/products/{product_id}/items/{item_id}/status", {"status": data["status"]})
    
    if update_data:
        result = api_patch(f"/api/products/{product_id}/items/{item_id}", update_data)
        return jsonify(result)
    
    return jsonify({"success": True})


@app.route("/products/<product_id>/items/<item_id>", methods=["DELETE"])
def delete_item(product_id: str, item_id: str):
    """Delete a milestone or asset."""
    result = api_delete(f"/api/products/{product_id}/items/{item_id}")
    return jsonify(result)


# ============================================================================
# Modal Routes
# ============================================================================

@app.route("/modal/new-product")
def modal_new_product():
    """Return the new product modal content."""
    return render_template("partials/new_product_modal.html")


@app.route("/modal/delete-product/<product_id>")
def modal_delete_product(product_id: str):
    """Return the delete product confirmation modal."""
    product = api_get(f"/api/products/{product_id}")
    return render_template("partials/delete_product_modal.html", product=product)


@app.route("/models")
def get_models():
    """Get available models."""
    models = api_get("/api/models").get("models", [])
    return render_template("partials/models_list.html", models=models)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
