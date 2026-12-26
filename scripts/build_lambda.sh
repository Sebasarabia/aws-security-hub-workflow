#!/usr/bin/env bash
# SPDX-License-Identifier: MIT-0
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BUILD="$ROOT/build"
STAGE="$BUILD/lambda"
REQUIREMENTS="$BUILD/requirements.txt"
ZIP="$BUILD/finding-processor.zip"

rm -rf "$STAGE" "$ZIP"
mkdir -p "$STAGE"
# Install exactly what uv.lock records; every download must match its hash.
uv export --project "$ROOT" --locked --no-dev --no-emit-project --quiet --output-file "$REQUIREMENTS"
uv pip install \
  --requirement "$REQUIREMENTS" \
  --require-hashes \
  --target "$STAGE" \
  --python-platform aarch64-manylinux2014 \
  --python-version 3.13 \
  --only-binary :all: \
  --link-mode copy
# Console scripts are unused in Lambda and embed the build machine interpreter path.
rm -rf "$STAGE/.lock" "$STAGE/bin"
# Their hashes also appear in the RECORD files, which Lambda does not use.
find "$STAGE" -path "*.dist-info/RECORD" -delete
cp -R "$ROOT/src/finding_processor" "$STAGE/finding_processor"
mkdir -p "$STAGE/config"
cp "$ROOT/config/triage-policy.json" "$STAGE/config/triage-policy.json"
find "$STAGE" -type d -name '__pycache__' -prune -exec rm -rf {} +
find "$STAGE" -type f -name '*.pyc' -delete
find "$STAGE" -exec touch -t 202601010000 {} +
(
  cd "$STAGE"
  find . -type f -print | LC_ALL=C sort | zip -X -q "$ZIP" -@
)
shasum -a 256 "$ZIP" | tee "$ZIP.sha256"

