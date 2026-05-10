#!/bin/bash
# Incident Response: Unauthorized Access Detection
# This script is triggered when GuardDuty or CloudWatch detects suspicious access patterns
# Author: Alpha Yerroh Barrie

set -euo pipefail

TIMESTAMP=$(date -u +"%Y-%m-%dT%H:%M:%SZ")
INCIDENT_ID="INC-$(date +%s)"
LOG_FILE="/var/log/campus/incidents/${INCIDENT_ID}.log"
SLACK_WEBHOOK="${SLACK_WEBHOOK_URL:-}"
SNS_TOPIC="${ALERT_SNS_TOPIC:-}"

log() {
    echo "[${TIMESTAMP}] $1" | tee -a "$LOG_FILE"
}

alert() {
    local message="$1"
    local severity="$2"

    # Send to SNS
    if [ -n "$SNS_TOPIC" ]; then
        aws sns publish \
            --topic-arn "$SNS_TOPIC" \
            --message "$message" \
            --subject "SECURITY ALERT [$severity]: Campus Platform"
    fi

    log "ALERT SENT: $message"
}

# Step 1: Identify the source
identify_source() {
    log "=== STEP 1: Identifying unauthorized access source ==="

    # Check recent CloudTrail events for denied actions
    aws cloudtrail lookup-events \
        --lookup-attributes AttributeKey=EventName,AttributeValue=ConsoleLogin \
        --start-time "$(date -u -d '1 hour ago' +%Y-%m-%dT%H:%M:%SZ)" \
        --max-results 50 \
        --output json > /tmp/recent_logins.json

    # Check for failed API calls
    aws cloudtrail lookup-events \
        --lookup-attributes AttributeKey=ReadOnly,AttributeValue=false \
        --start-time "$(date -u -d '30 minutes ago' +%Y-%m-%dT%H:%M:%SZ)" \
        --output json > /tmp/recent_writes.json

    log "CloudTrail events captured"
}

# Step 2: Check GuardDuty findings
check_guardduty() {
    log "=== STEP 2: Checking GuardDuty findings ==="

    DETECTOR_ID=$(aws guardduty list-detectors --query 'DetectorIds[0]' --output text)

    aws guardduty list-findings \
        --detector-id "$DETECTOR_ID" \
        --finding-criteria '{"Criterion":{"severity":{"Gte":7}}}' \
        --output json > /tmp/guardduty_findings.json

    FINDING_COUNT=$(jq '.FindingIds | length' /tmp/guardduty_findings.json)
    log "Found $FINDING_COUNT high-severity GuardDuty findings"

    if [ "$FINDING_COUNT" -gt 0 ]; then
        alert "GuardDuty detected $FINDING_COUNT high-severity findings" "CRITICAL"
    fi
}

# Step 3: Block suspicious IPs
block_suspicious_ips() {
    log "=== STEP 3: Blocking suspicious IPs via WAF ==="

    local suspicious_ip="$1"

    # Add IP to WAF block list
    aws wafv2 update-ip-set \
        --name "campus-blocked-ips" \
        --scope REGIONAL \
        --id "${WAF_IP_SET_ID}" \
        --addresses "$suspicious_ip/32" \
        --lock-token "$(aws wafv2 get-ip-set --name campus-blocked-ips --scope REGIONAL --id ${WAF_IP_SET_ID} --query 'LockToken' --output text)"

    log "Blocked IP: $suspicious_ip"
    alert "Blocked suspicious IP: $suspicious_ip" "HIGH"
}

# Step 4: Rotate compromised credentials
rotate_credentials() {
    log "=== STEP 4: Rotating potentially compromised credentials ==="

    # Rotate the database password
    aws secretsmanager rotate-secret \
        --secret-id "campus-platform/dev/db-credentials" \
        --rotation-lambda-arn "${ROTATION_LAMBDA_ARN}"

    # Invalidate all active sessions
    # This would call the auth-service to flush the Redis session store
    kubectl exec -n campus deployment/auth-service -- \
        python -c "import redis; r = redis.Redis(); r.flushdb()"

    log "Credentials rotated and sessions invalidated"
    alert "Emergency credential rotation completed" "HIGH"
}

# Step 5: Capture forensic data
capture_forensics() {
    log "=== STEP 5: Capturing forensic data ==="

    # Snapshot current pod states
    kubectl get pods -n campus -o yaml > "/tmp/forensics/pod-state-${INCIDENT_ID}.yaml"

    # Capture network connections
    kubectl exec -n campus deployment/auth-service -- netstat -an > "/tmp/forensics/network-${INCIDENT_ID}.txt" 2>/dev/null || true

    # Export CloudWatch logs for the last hour
    aws logs filter-log-events \
        --log-group-name "/campus/dev/auth-service" \
        --start-time "$(date -u -d '1 hour ago' +%s)000" \
        --output json > "/tmp/forensics/auth-logs-${INCIDENT_ID}.json"

    # Upload forensics to S3
    aws s3 cp /tmp/forensics/ "s3://campus-platform-incidents/${INCIDENT_ID}/" --recursive

    log "Forensic data captured and uploaded to S3"
}

# Step 6: Generate incident report
generate_report() {
    log "=== STEP 6: Generating incident report ==="

    cat > "/tmp/incident-report-${INCIDENT_ID}.md" << EOF
# Incident Report: ${INCIDENT_ID}

## Summary
- **Time Detected:** ${TIMESTAMP}
- **Type:** Unauthorized Access Attempt
- **Severity:** High
- **Status:** Investigating

## Timeline
- ${TIMESTAMP}: Alert triggered
- Actions taken: IP blocked, credentials rotated, forensics captured

## Impact
- Services affected: TBD
- Data exposure: Under investigation

## Next Steps
- [ ] Review CloudTrail logs
- [ ] Analyze GuardDuty findings
- [ ] Verify no data exfiltration
- [ ] Update WAF rules
- [ ] Post-incident review scheduled
EOF

    log "Incident report generated: /tmp/incident-report-${INCIDENT_ID}.md"
}

# Main execution
main() {
    log "=== INCIDENT RESPONSE INITIATED: ${INCIDENT_ID} ==="
    alert "Incident response initiated: ${INCIDENT_ID}" "CRITICAL"

    mkdir -p /tmp/forensics

    identify_source
    check_guardduty
    capture_forensics
    generate_report

    log "=== INITIAL RESPONSE COMPLETE ==="
    log "Manual review required. Check /tmp/incident-report-${INCIDENT_ID}.md"
}

main "$@"
