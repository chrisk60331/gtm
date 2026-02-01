# GTM Manager

GTM Manager is an AI-native go-to-market command center that turns product knowledge into launch plans, execution timelines, and messaging in minutes. Teams upload docs or paste context, and the system builds a structured launch roadmap with guardrails, dependencies, alerts, and artifacts. The UI is a lightweight example client for the API-first backend.

## Key Features

- Per-product memory in Backboard for GTM entities and history.
- Backboard-powered roadmap generation plus guardrail auditing and gaps detection.
- Backboard LLM workflows for product-type classification and messaging generation.
- Artifacts for launch plans, messaging docs, and enablement packs with citations.
- Execution views for timelines, dependencies, alerts, and status rollups.

## Dependencies

- Docker

## Run

Use `run.sh` for local orchestration:

- `./run.sh start` starts the app with Docker Compose.
- `./run.sh stop` stops and removes the containers.
- `./run.sh restart` rebuilds and restarts the stack.
- `./run.sh logs` tails the Docker Compose logs.
- `./run.sh dev` runs the API on `http://localhost:8001` and the UI on `http://localhost:5000` without Docker.