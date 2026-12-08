# Blackjack Vision Lab - developer commands (Docker by default; `make local-*` uses the host toolchain).
COMPOSE ?= docker compose
.DEFAULT_GOAL := help
.PHONY: help setup build start stop test benchmark train extension simulate logs clean local-test local-extension local-backend

help:            ## list commands
	@grep -E '^[a-zA-Z_-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  make %-16s %s\n", $$1, $$2}'

setup:           ## check prerequisites, create .env, pull/build images
	@./scripts/install.sh

build:           ## build all images (native arch)
	$(COMPOSE) build

start:           ## start backend (127.0.0.1:8000) and build extension/dist
	$(COMPOSE) up --build -d
	@echo "extension: load the folder $$(pwd)/extension/dist via chrome://extensions (Developer mode > Load unpacked)"

stop:            ## stop services
	$(COMPOSE) down

test:            ## pytest + vitest + typecheck inside Docker
	$(COMPOSE) --profile test run --rm --build test

benchmark:       ## latency benchmarks (python + typescript) -> docs/benchmarks.json
	$(COMPOSE) --profile bench run --rm --build benchmark

train:           ## regenerate synthetic dataset, retrain + export ONNX models, re-evaluate
	$(COMPOSE) --profile train run --rm --build train

extension:       ## (re)build extension/dist on the host
	$(COMPOSE) run --rm --build extension

simulate:        ## Monte-Carlo studies -> docs/backtest_results.json
	$(COMPOSE) --profile sim run --rm --build simulate

logs:            ## follow backend logs
	$(COMPOSE) logs -f backend

clean:           ## remove containers, volumes and built images
	$(COMPOSE) down -v --rmi local

# ---- host toolchain variants (no Docker) --------------------------------------------------------
local-test:
	python3 -m pytest tests -q && cd extension && npx tsc --noEmit && npx vitest run
local-extension:
	cd extension && npm ci && npm run build
local-backend:
	uvicorn backend.app:app --host 127.0.0.1 --port 8000
