SHELL := /bin/bash
COMPOSE := docker compose
PY := python3

.PHONY: help up down logs test check metrics validate load-normal load-peak load-failure dashboards assets kind-down

help:
	@echo "make up            - build and start the full lab stand (stack + kind cluster)"
	@echo "make down          - stop the stack"
	@echo "make test          - run pytest suite"
	@echo "make check         - run automatic requirement checks + fixed metrics"
	@echo "make metrics       - print the fixed 
	@echo "make validate      - static YAML/GPU/compose validation"
	@echo "make load-normal   - 1x load test (1000 rps, 5 min)"
	@echo "make load-peak     - 2x peak load test"
	@echo "make load-failure  - load test while a worker is killed"
	@echo "make dashboards    - regenerate Grafana dashboards from code"
	@echo "make assets        - regenerate cost/load charts and metrics JSON"

up:
	$(COMPOSE) up -d --build
	@echo "Grafana:    http://localhost:3000 (admin/lab6admin)"
	@echo "Prometheus: http://localhost:9090"
	@echo "Spark UI:   http://localhost:8080"
	@echo "ML API:     http://localhost:8000/docs"
	@echo "K8s proxy:  http://localhost:8001"

down:
	$(COMPOSE) down --remove-orphans

logs:
	$(COMPOSE) logs -f --tail=200

test:
	$(PY) -m pytest tests/ -v

check:
	$(PY) tests/check_requirements.py

metrics:
	$(PY) tests/metrics.py

validate:
	bash scripts/validate.sh

load-normal:
	MODE=normal RATE=1000 DURATION=300 bash scripts/load_test.sh

load-peak:
	MODE=peak RATE=1000 DURATION=300 bash scripts/load_test.sh

load-failure:
	MODE=failure RATE=1000 DURATION=300 bash scripts/load_test.sh

dashboards:
	$(PY) monitoring/grafana/generate_dashboards.py

assets:
	$(PY) reports/generate_report_assets.py

kind-down:
	bash scripts/kind-down.sh
