#!/bin/bash

# Start API server in background
python -m uvicorn src.backend.api:app --host 0.0.0.0 --port 8001 &

# Start Flask frontend
cd /app && FLASK_APP=src.frontend.app python -m flask run --host 0.0.0.0 --port 5000
