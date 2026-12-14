.PHONY: env up up-dev up-prod clean-up eval gate down

env:
	@test -f .env || cp .env.example .env

up: env
	docker compose up -d --build --wait

up-dev: env
	APP_ENV=development docker compose up -d --build --wait app

up-prod: env
	APP_ENV=production docker compose up -d --build --wait app

clean-up: env
	docker compose down -v
	docker compose up -d --build --wait

eval:
	python3 evals/run_suite.py

gate:
	python3 evals/gate.py

down:
	docker compose down -v
