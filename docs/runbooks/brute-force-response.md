# Runbook: Brute Force Attack Response

## Alert
`BruteForceDetected` - More than 10 failed login attempts per second

## Severity
Critical - Potential unauthorized access to student data

## Immediate Actions

### 1. Verify the attack
```bash
# Check auth-service logs for failed attempts
kubectl logs -n campus deployment/auth-service --tail=200 | grep "SECURITY_EVENT"

# Check CloudWatch for the pattern
aws logs filter-log-events \
  --log-group-name "/campus/dev/auth-service" \
  --filter-pattern "LOGIN_ATTEMPT" \
  --start-time $(date -u -d '10 minutes ago' +%s)000
```

### 2. Identify source IPs
```bash
# Extract IPs from failed login events
kubectl logs -n campus deployment/auth-service --tail=500 | \
  grep "failed" | \
  jq -r '.ip_address' | \
  sort | uniq -c | sort -rn | head -10
```

### 3. Block attacking IPs via WAF
```bash
# Add IP to WAF block list
./scripts/incident-response/unauthorized-access-response.sh
```

### 4. Check for successful breaches
```bash
# Look for successful logins from the same IPs
kubectl logs -n campus deployment/auth-service --tail=1000 | \
  grep "LOGIN_SUCCESS" | \
  grep -f /tmp/suspicious_ips.txt
```

### 5. If breach confirmed
- Rotate all secrets immediately
- Invalidate all active sessions
- Enable MFA enforcement
- Notify affected users

## Prevention
- Rate limiting is enforced at WAF level (2000 req/5min per IP)
- Account lockout after 5 failed attempts (15 min lockout)
- CAPTCHA after 3 failed attempts (future enhancement)

## Escalation
If attack persists after IP blocking:
1. Enable AWS Shield Advanced
2. Contact AWS Support
3. Notify university IT security team
