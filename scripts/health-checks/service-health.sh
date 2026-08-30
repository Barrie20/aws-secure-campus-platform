#!/bin/bash
# Service Health Check Script
# Used for operational monitoring and quick status checks via MobaXterm SSH sessions
# Author: Alpha Yerroh Barrie

set -euo pipefail

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

NAMESPACE="campus"

echo "=========================================="
echo "  Campus Platform Health Check"
echo "  $(date -u +%Y-%m-%dT%H:%M:%SZ)"
echo "=========================================="
echo ""

# Check pod status
echo "--- Pod Status ---"
kubectl get pods -n $NAMESPACE -o wide

echo ""
echo "--- Service Endpoints ---"
kubectl get svc -n $NAMESPACE

echo ""
echo "--- Recent Events (last 10 min) ---"
kubectl get events -n $NAMESPACE --sort-by='.lastTimestamp' | tail -20

echo ""
echo "--- Resource Usage ---"
kubectl top pods -n $NAMESPACE 2>/dev/null || echo "Metrics server not available"

echo ""
echo "--- Health Endpoint Checks ---"

SERVICES=("grades-service:80" "payments-service:80" "auth-service:80" "audit-service:80")

for svc in "${SERVICES[@]}"; do
    name=$(echo $svc | cut -d: -f1)
    port=$(echo $svc | cut -d: -f2)

    # Port-forward and check health
    response=$(kubectl exec -n $NAMESPACE deployment/$name -- \
        wget -qO- http://localhost:${port}/health 2>/dev/null || echo "FAILED")

    if echo "$response" | grep -q "healthy"; then
        echo -e "  ${GREEN}✓${NC} $name: healthy"
    else
        echo -e "  ${RED}✗${NC} $name: UNHEALTHY"
    fi
done

echo ""
echo "--- Database Connectivity ---"
DB_POD=$(kubectl get pods -n $NAMESPACE -l app=grades-service -o jsonpath='{.items[0].metadata.name}' 2>/dev/null)
if [ -n "$DB_POD" ]; then
    ready_check=$(kubectl exec -n $NAMESPACE $DB_POD -- \
        wget -qO- http://localhost:8000/ready 2>/dev/null || echo "FAILED")
    if echo "$ready_check" | grep -q "ready"; then
        echo -e "  ${GREEN}✓${NC} Database: connected"
    else
        echo -e "  ${RED}✗${NC} Database: NOT CONNECTED"
    fi
fi

echo ""
echo "--- Node Status ---"
kubectl get nodes -o wide

echo ""
echo "=========================================="
echo "  Health check complete"
echo "=========================================="
