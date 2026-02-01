#!/bin/bash

set -e

case "$1" in
  start)
    echo "Starting GTM Manager..."
    docker-compose up -d --build
    echo "GTM Manager started!"
    echo "  UI: http://localhost:5000"
    echo "  API: http://localhost:8001"
    ;;
  stop)
    echo "Stopping GTM Manager..."
    docker-compose down
    echo "GTM Manager stopped."
    ;;
  restart)
    echo "Restarting GTM Manager..."
    docker-compose down --remove-orphans --volumes
    docker-compose up -d --build
    echo "GTM Manager restarted!"
    echo "  UI: http://localhost:5000"
    echo "  API: http://localhost:8001"
    ;;
  logs)
    docker-compose logs -f
    ;;
  dev)
    echo "Starting GTM Manager in dev mode..."
    echo "  Starting API on port 8001..."
    python -m uvicorn src.backend.api:app --host 0.0.0.0 --port 8001 &
    API_PID=$!
    echo "  Starting Flask UI on port 5000..."
    FLASK_APP=src.frontend.app FLASK_DEBUG=1 python -m flask run --host 0.0.0.0 --port 5000
    kill $API_PID 2>/dev/null
    ;;
  *)
    echo "Usage: $0 {start|stop|restart|logs|dev}"
    exit 1
    ;;
esac
