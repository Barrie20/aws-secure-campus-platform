# Architecture Documentation

## System Overview

The Campus Platform is a microservices-based university management system running on AWS EKS. It handles student grades, fee payments, authentication, and audit logging with enterprise-grade security controls.

## Design Decisions

### Why Microservices?
- Each service has different scaling needs (auth gets hammered during enrollment, grades during finals)
- Independent deployment reduces blast radius of failures
- Clear security boundaries between services (payments can't access grades directly)

### Why EKS over ECS?
- Network policies for pod-to-pod isolation
- IRSA (IAM Roles for Service Accounts) for fine-grained AWS access
- Kyverno/OPA for policy enforcement
- Better observability with Prometheus service discovery

### Why PostgreSQL over DynamoDB?
- Complex queries for grade calculations (GPA, class rank)
- Row-level security for multi-tenant access control
- ACID transactions for payment processing
- Familiar SQL for the team

## Service Communication

```
Client → CloudFront → WAF → ALB → Ingress Controller → Services
                                                            │
                                                    ┌───────┼───────┐
                                                    ▼       ▼       ▼
                                              grades   payments   auth
                                                    │       │       │
                                                    └───────┼───────┘
                                                            ▼
                                                      PostgreSQL (RDS)
```

All inter-service communication happens over the internal cluster network.
Services validate tokens by calling the auth-service internally.

## Security Layers

1. **Edge**: CloudFront + WAF (DDoS, SQLi, XSS, rate limiting)
2. **Network**: VPC isolation, private subnets, security groups
3. **Cluster**: Network policies, pod security standards, RBAC
4. **Application**: JWT auth, RBAC, input validation, audit logging
5. **Data**: Encryption at rest (KMS), encryption in transit (TLS), RLS
6. **Runtime**: Falco monitoring, container scanning, secrets management

## Scaling Strategy

| Service | Scaling Trigger | Min | Max |
|---------|----------------|-----|-----|
| auth-service | CPU > 70% | 2 | 10 |
| grades-service | Request rate > 100/s | 2 | 8 |
| payments-service | CPU > 60% | 2 | 5 |
| audit-service | Queue depth > 100 | 1 | 3 |

## Disaster Recovery

- **RPO**: 1 hour (RDS automated backups)
- **RTO**: 30 minutes (automated failover)
- **Strategy**: Multi-AZ RDS, cross-region S3 replication, EKS node auto-recovery
