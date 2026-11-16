#!/usr/bin/env bash
cd "$(dirname "$0")"
source .venv/bin/activate
python -m backend.healthcheck
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
