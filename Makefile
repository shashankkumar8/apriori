.PHONY: up down demo unit-test smoke-seed harvest purge-expired test lint

up:
	docker compose -f infra/docker-compose.yml up -d postgres pgbouncer redis

down:
	docker compose -f infra/docker-compose.yml down

demo:
	docker compose -f infra/docker-compose.demo.yml up -d --build
	@echo "Checking http://localhost:8080/ready ..."
	curl -fsS http://localhost:8080/ready
	@echo "\nDemo live: http://localhost:8080/healthz | http://localhost:8080/ready | UI: cd frontend && npm run dev"

unit-test:
	pytest -v tests/test_unit_day1.py

smoke-seed:
	python -m ml.harvest_youtube --smoke-seed

harvest:
	python -m ml.harvest_youtube --harvest-youtube --channels-file config/seed_channels.txt

purge-expired:
	python -m ml.harvest_youtube --purge-expired

test:
	pytest -vv tests/

lint:
	ruff check ml/ backend/ tests/ scripts/
