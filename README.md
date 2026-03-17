# Proma API

FastAPI backend for the Proma AI Chat Application.

## Setup

```bash
# Install dependencies
uv sync

# Copy environment file
cp .env.example .env
# Edit .env with your configuration

# Run development server
uv run uvicorn app.main:app --reload --port 8000
```

## API Documentation

- Swagger UI: http://localhost:8000/api/docs
- ReDoc: http://localhost:8000/api/redoc
- OpenAPI JSON: http://localhost:8000/api/openapi.json

## Environment Variables

See `.env.example` for required configuration.
