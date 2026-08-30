#!/bin/bash
# Renders kubernetes/base/*.yaml by substituting ${AWS_ACCOUNT_ID} / ${AWS_REGION}
# placeholders with real values, then applies (or just prints) the result.
# Usage:
#   AWS_ACCOUNT_ID=123456789012 AWS_REGION=us-west-2 ./scripts/deploy/render-manifests.sh | kubectl apply -f -
set -euo pipefail

: "${AWS_ACCOUNT_ID:?Set AWS_ACCOUNT_ID before running (e.g. \$(aws sts get-caller-identity --query Account --output text))}"
: "${AWS_REGION:=us-west-2}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BASE_DIR="${SCRIPT_DIR}/../../kubernetes/base"

for f in "$BASE_DIR"/*.yaml; do
    envsubst '${AWS_ACCOUNT_ID} ${AWS_REGION}' < "$f"
    echo "---"
done
