.PHONY: help up down test test-all lint fmt tf-validate k8s-dev k8s-prod

help:
	@echo "make up          - docker-compose up all services locally"
	@echo "make down        - docker-compose down"
	@echo "make test-all    - run all 4 services' pytest suites"
	@echo "make lint        - ruff+black+bandit across all services"
	@echo "make fmt         - terraform fmt -recursive"
	@echo "make tf-validate - terraform init -backend=false && validate"
	@echo "make k8s-dev     - render dev kustomize overlay to stdout"
	@echo "make k8s-prod    - render prod kustomize overlay to stdout"

up:
	docker-compose up -d --build

down:
	docker-compose down -v

test-all:
	@for s in auth-service grades-service payments-service audit-service; do \
		echo "=== $$s ==="; \
		cd services/$$s && python -m pytest tests/ -v --cov=app --cov-report=term-missing; cd -; \
	done

lint:
	@for s in auth-service grades-service payments-service audit-service; do \
		echo "=== $$s ==="; \
		ruff check services/$$s/app; \
		black --check services/$$s/app; \
		bandit -r services/$$s/app -ll; \
	done

fmt:
	terraform fmt -recursive terraform/

tf-validate:
	cd terraform/environments/dev && terraform init -backend=false && terraform validate

k8s-dev:
	kubectl kustomize kubernetes/overlays/dev

k8s-prod:
	kubectl kustomize kubernetes/overlays/prod
