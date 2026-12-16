#!/usr/bin/env bash
# Copyright (C) 2026 Intel Corporation
# SPDX-License-Identifier: Apache-2.0
#
# Regenerates the software bill of materials:
#   sbom/<service>.cdx.json  CycloneDX 1.6 SBOM per service image (runtime deps only)
#   SBOM.md                  human-readable BOM with license review
#
# Each service's locked runtime dependencies (`poetry install --only main`,
# exactly what its Dockerfile installs) are installed into a throwaway venv,
# then scanned with cyclonedx-py and pip-licenses.
#
# Usage: sbom/generate.sh [work-dir]   (default: a fresh mktemp dir)
# Requires: python3 (3.12 matches the Docker base image), network access.

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WORK="${1:-$(mktemp -d)}"
SERVICES=(ingestion-service retrieval-service mcp)
POETRY_VERSION=1.8.5   # keep in sync with the Dockerfiles

echo "Work dir: $WORK"
python3 -m venv "$WORK/tools"
"$WORK/tools/bin/pip" install -q "poetry==$POETRY_VERSION" cyclonedx-bom pip-licenses

for svc in "${SERVICES[@]}"; do
    echo "== $svc"
    env_dir="$WORK/env-$svc"
    python3 -m venv "$env_dir"
    (
        cd "$ROOT/rag-tool-microservice/$svc"
        VIRTUAL_ENV="$env_dir" PATH="$env_dir/bin:$PATH" POETRY_VIRTUALENVS_CREATE=false \
            "$WORK/tools/bin/poetry" install --no-root --only main --no-interaction
    )
    "$WORK/tools/bin/cyclonedx-py" environment \
        --pyproject "$ROOT/rag-tool-microservice/$svc/pyproject.toml" \
        --mc-type application --output-format JSON \
        --output-file "$ROOT/sbom/$svc.cdx.json" \
        "$env_dir/bin/python"
    "$WORK/tools/bin/pip-licenses" --python "$env_dir/bin/python" \
        --from=mixed --with-urls --format=json \
        --output-file "$WORK/$svc.licenses.json"
done

python3 "$ROOT/sbom/render_sbom.py" "$WORK" "$ROOT/SBOM.md" "${SERVICES[@]}"
echo "Wrote $ROOT/SBOM.md and sbom/*.cdx.json"
