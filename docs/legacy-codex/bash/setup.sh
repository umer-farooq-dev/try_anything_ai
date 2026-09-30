#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"

cd "$PROJECT_ROOT"

if [[ ! -f .env ]]; then
  cp .env.example .env
fi

uv sync --extra dev
.venv/bin/python manage.py migrate
.venv/bin/python manage.py check

echo "Setup complete. Create an administrator with:"
echo "  .venv/bin/python manage.py createsuperuser"

