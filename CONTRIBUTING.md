# Contributing

Thanks for considering a contribution to the AWS Secure Campus Platform.

## Workflow
1. Fork/branch from `main`.
2. Make changes; every service has its own `requirements.txt` and `tests/`.
3. Run the relevant service's tests locally before opening a PR:
   ```bash
   cd services/<service-name>
   pip install -r requirements.txt
   pip install pytest pytest-cov httpx
   python -m pytest tests/ -v --cov=app
   ```
4. Lint/format/security-check (same tools CI runs):
   ```bash
   pip install ruff black bandit
   ruff check app
   black --check app
   bandit -r app -ll
   ```
5. For infra changes: `terraform fmt -recursive` and `terraform validate`
   inside `terraform/environments/dev` before opening a PR.
6. Open a PR against `main`. CI (lint → test → build → deploy-gate →
   terraform-plan) must pass.

## Commit style
Conventional commits preferred: `feat(scope): ...`, `fix(scope): ...`,
`docs: ...`, `chore: ...`.

## Code of Conduct
Be respectful and constructive. This is a small reference project — issues
and PRs are welcome, response times may vary.
