FROM python:3.12-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Install uv
RUN pip install uv

# Copy all files
COPY pyproject.toml README.md ./
COPY src/ ./src/

# Install dependencies
RUN uv pip install --system .

# Expose ports
EXPOSE 5000 8001

# Start script
COPY run_docker.sh ./
RUN chmod +x run_docker.sh

CMD ["./run_docker.sh"]
