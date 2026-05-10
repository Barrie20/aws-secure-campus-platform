# Runbook: High Error Rate

## Alert
`HighErrorRate` - Service error rate exceeds 5% for 2+ minutes

## Severity
Critical

## Impact
Students unable to view grades or make payments. Potential data inconsistency.

## Diagnosis Steps

### 1. Identify affected service
```bash
# Check which service is throwing errors
kubectl get pods -n campus
kubectl logs -n campus deployment/<service-name> --tail=100
```

### 2. Check recent deployments
```bash
# Was there a recent deployment?
kubectl rollout history deployment/<service-name> -n campus
```

### 3. Check database connectivity
```bash
# Verify RDS is accessible
kubectl exec -n campus deployment/grades-service -- python -c "
import psycopg2
conn = psycopg2.connect(host='<rds-endpoint>', dbname='campus_db')
print('DB OK')
"
```

### 4. Check resource usage
```bash
kubectl top pods -n campus
kubectl describe pod <pod-name> -n campus | grep -A5 "Conditions"
```

## Resolution

### If caused by bad deployment:
```bash
kubectl rollout undo deployment/<service-name> -n campus
```

### If caused by database issues:
```bash
# Check RDS metrics in CloudWatch
aws cloudwatch get-metric-statistics \
  --namespace AWS/RDS \
  --metric-name CPUUtilization \
  --dimensions Name=DBInstanceIdentifier,Value=campus-platform-dev-postgres \
  --start-time $(date -u -d '30 minutes ago' +%Y-%m-%dT%H:%M:%S) \
  --end-time $(date -u +%Y-%m-%dT%H:%M:%S) \
  --period 60 \
  --statistics Average
```

### If caused by memory/CPU pressure:
```bash
# Scale up the deployment
kubectl scale deployment/<service-name> -n campus --replicas=4
```

## Post-Incident
- Update the incident log in `docs/incident-reports/`
- Review if alert thresholds need adjustment
- Check if the issue exposed a gap in monitoring
