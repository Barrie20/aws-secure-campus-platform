# AWS Secure Campus Platform

[![CI/CD](https://github.com/Barrie20/aws-secure-campus-platform/actions/workflows/ci-cd.yaml/badge.svg)](https://github.com/Barrie20/aws-secure-campus-platform/actions/workflows/ci-cd.yaml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/)
[![Terraform](https://img.shields.io/badge/terraform-validated-623CE4.svg)](terraform/)
[![Kubernetes](https://img.shields.io/badge/k8s-kustomize-326CE5.svg)](kubernetes/)

A production-grade, cloud-native university management system built on AWS with full DevSecOps practices. Handles student grading, fee payments, role-based access control, and includes real security monitoring, incident detection, and automated disaster recovery.

**Status**: 4 microservices (auth, grades, payments, audit) with 44 passing unit tests, Terraform validated end-to-end (`terraform validate` clean, zero warnings), Kubernetes manifests validated via `kustomize build` for both `dev` and `prod` overlays.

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
git clone https://github.com/Barrie20/aws-secure-campus-platform.git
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

## Services

| Service | Port | Responsibility | Auth model |
|---|---|---|---|
| `auth-service` | 8002 | Login, JWT issuance, logout/revocation, brute-force lockout | Owns bcrypt+JWT signing; Redis token blocklist |
| `grades-service` | 8000 | Grade CRUD, GPA calculation | Delegates token validation to auth-service via HTTP |
| `payments-service` | 8001 | Balance, payment processing, overdue reporting | Delegates token validation to auth-service via HTTP |
| `audit-service` | 8003 | Central tamper-evident audit trail (Postgres + S3) | Shared `X-Internal-Token` header (service-to-service), JWT for admin reads |

All 4 services: FastAPI + SQLAlchemy 2.0, `/health` + `/ready` probes, non-root containers, 44 passing pytest tests combined.

## Project Structure

```
aws-secure-campus-platform/
├── .github/workflows/     # CI/CD: lint → security-scan → test → build → deploy → terraform-plan
├── .github/dependabot.yml # Automated dependency updates (pip, docker, github-actions)
├── terraform/             # IaC: VPC, EKS (+IRSA/OIDC), RDS, WAF, IAM, ECR, S3, monitoring
├── kubernetes/
│   ├── base/              # Deployments, Services, HPA, PDB, Ingress, ServiceAccounts
│   ├── policies/          # RBAC, NetworkPolicies
│   └── overlays/          # dev/ and prod/ kustomize overlays (kustomize build-validated)
├── services/              # Microservices (grades, payments, auth, audit) + tests
├── security/               # Falco rules, Kyverno policies, pod security standards
├── monitoring/             # Prometheus config, Grafana dashboards, alert rules
├── scripts/                # Backup, health checks, incident response, manifest rendering
├── docs/                   # Architecture docs and runbooks
├── Makefile                # make up/test-all/lint/fmt/tf-validate/k8s-dev/k8s-prod
├── SECURITY.md / CONTRIBUTING.md
└── docker-compose.yml      # Local development environment
```

## Author

**Alpha Yerroh Barrie**
- AWS Certified Solutions Architect Associate
- MSc Information Systems Management (California)
- DevSecOps Engineer | Cloud Security | Infrastructure Automation
