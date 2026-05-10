# AWS Secure Campus Platform

A production-grade, cloud-native university management system built on AWS with full DevSecOps practices. Handles student grading, fee payments, role-based access control, and includes real security monitoring, incident detection, and automated disaster recovery.

## Why This Project Exists

I built this to solve a real problem: most university systems run on legacy on-prem infrastructure with weak access controls, no audit logging, and zero automation. This project demonstrates how a modern cloud-native approach handles student data securely while maintaining compliance and operational reliability.

## Architecture Overview

```
Internet → CloudFront + WAF → ALB → EKS Cluster
                                        ├── grades-service
                                        ├── payments-service
                                        ├── auth-service
                                        └── audit-service
                                              │
                              ┌────────────────┼────────────────┐
                              ▼                ▼                ▼
                         RDS Postgres    ElastiCache       S3 (backups)
```

## Key Features

- **Student Grading System** — CRUD operations for grades with professor/admin RBAC
- **Fee & Payment Processing** — Secure payment tracking with audit trail
- **Role-Based Access Control** — Students, Professors, Admins, Finance staff
- **Unauthorized Access Detection** — GuardDuty + custom CloudWatch alarms
- **Audit Logging** — Every data access logged to CloudTrail + S3
- **Backup & Disaster Recovery** — Automated RDS snapshots, cross-region replication
- **CI/CD Automation** — GitHub Actions with security scanning gates
- **Monitoring & Alerting** — Prometheus + Grafana + CloudWatch
- **Security Hardening** — WAF rules, network policies, pod security standards

## Tech Stack

| Category | Tools |
|----------|-------|
| Cloud | AWS (EKS, RDS, S3, CloudFront, WAF, IAM, GuardDuty, CloudWatch) |
| IaC | Terraform |
| Containers | Docker, Kubernetes, Helm |
| CI/CD | GitHub Actions |
| Security | Trivy, SonarQube, OWASP ZAP, OPA/Kyverno, Falco |
| Monitoring | Prometheus, Grafana, CloudWatch, AlertManager |
| Languages | Python (FastAPI), Bash |
| Database | PostgreSQL (RDS), ElastiCache (Redis) |

## Quick Start (Local Development)

```bash
git clone https://github.com/alphayerroh/aws-secure-campus-platform.git
cd aws-secure-campus-platform
docker-compose up -d
cd services/grades-service && python -m pytest tests/
```

## Deploy to AWS

```bash
cd terraform/environments/dev
terraform init
terraform plan
terraform apply
```

## Security Controls

- IAM roles follow least-privilege principle (IRSA per service)
- All secrets stored in AWS Secrets Manager (never in code)
- Network policies restrict pod-to-pod communication
- WAF blocks SQL injection, XSS, and rate-limits requests
- Container images scanned with Trivy before deployment
- Runtime monitoring with Falco for anomaly detection
- MFA enforced for all admin access
- Encryption at rest (KMS for RDS, S3) and in transit (TLS)
- Kyverno policies enforce pod security standards
- Row-level security in PostgreSQL for data isolation

## Monitoring & Alerting

- Prometheus scrapes all service metrics
- Grafana dashboards for real-time visibility
- CloudWatch alarms for AWS resource health
- Custom alerts for brute-force detection, unauthorized access, high error rates
- GuardDuty for threat detection
- CloudTrail for API audit logging

## Incident Response

Documented runbooks in `docs/runbooks/` for:
- High error rate response
- Brute-force attack mitigation
- Unauthorized access investigation
- Database failover procedures
- Secrets rotation after compromise

Automated response scripts in `scripts/incident-response/`.

## Project Structure

```
aws-secure-campus-platform/
├── .github/workflows/     # CI/CD pipeline (security scan → test → build → deploy)
├── terraform/             # Infrastructure as Code (VPC, EKS, RDS, WAF, IAM, monitoring)
├── kubernetes/            # K8s manifests (deployments, services, RBAC, network policies)
├── services/              # Microservices (grades, payments, auth, audit)
├── security/              # Falco rules, Kyverno policies, network policies
├── monitoring/            # Prometheus config, Grafana dashboards, alert rules
├── scripts/               # Operational scripts (backup, health checks, incident response)
├── docs/                  # Architecture docs and runbooks
└── docker-compose.yml     # Local development environment
```

## Author

**Alpha Yerroh Barrie**
- AWS Certified Solutions Architect Associate
- MSc Information Systems Management (California)
- DevSecOps Engineer | Cloud Security | Infrastructure Automation
