# Security Policy

## Reporting a Vulnerability
Please **do not** open a public GitHub issue for security vulnerabilities.
Instead, email the maintainer directly (see GitHub profile) with:
- A description of the vulnerability and its impact
- Steps to reproduce (PoC if possible)
- Affected service(s)/file(s)

You should receive an acknowledgement within 72 hours. This is a personal
portfolio/reference project, not a commercially supported product, so there
is no formal SLA — but reports are taken seriously and fixed promptly.

## Supported Versions
Only the `main` branch is maintained. There are no released versions/tags;
always deploy from the latest commit on `main`.

## Security Controls in This Repository
- **AuthN/AuthZ**: JWT (HS256) issued by auth-service, bcrypt password
  hashing, account lockout after repeated failed logins, Redis-backed
  token-revocation blocklist for logout.
- **Service-to-service trust boundary**: grades/payments/audit services do
  NOT validate JWTs locally — they delegate to auth-service's
  `/api/v1/auth/validate`, so the JWT signing secret exists in exactly one
  service's trust boundary.
- **Internal service auth**: audit-service's ingestion endpoint is protected
  by a shared `X-Internal-Token` header, not end-user JWTs.
- **Secrets management**: AWS Secrets Manager in production (via IRSA, no
  long-lived AWS keys in pods); env-var fallback for local dev only.
- **Least privilege**: per-service IAM roles via EKS IRSA (OIDC federation,
  no wildcard `*` policies), Kubernetes RBAC Roles scoped per persona,
  default-deny NetworkPolicies with explicit per-service egress allowlists.
- **Pod hardening**: non-root, read-only root filesystem, all Linux
  capabilities dropped, Pod Security Standards `restricted` enforced at the
  namespace level, Kyverno policies as a second enforcement layer.
- **Supply chain**: Trivy (filesystem + built image) vulnerability scanning,
  TruffleHog verified-secret scanning, Bandit static analysis, Dependabot
  for dependency updates — all run in CI on every PR.
- **Data protection**: RDS + S3 + ECR encrypted at rest with KMS, S3
  versioning + public-access-block, CloudTrail multi-region audit logging.
- **WAF**: rate limiting, SQLi/known-bad-input rule sets, IP reputation
  lists, and admin-path protection in front of the ALB.

## Known Limitations (intentionally out of scope for a portfolio project)
- No formal penetration test has been performed.
- Terraform state uses a remote backend you must configure yourself
  (`terraform/backend.tf`) — no state is committed to this repo.
- Rate limiting on individual API endpoints (beyond the WAF layer) is not
  yet implemented — see open issues.
