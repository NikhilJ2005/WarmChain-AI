# WarmChain AI: common tasks. Run `make help`.
SHELL := /bin/bash
VENV  := .venv
PY    := $(VENV)/bin/python
-include .env
export

.PHONY: help setup test lint api web local-db local-tables build deploy outputs

help:
	@grep -E '^[a-z-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*?## "}{printf "  %-13s %s\n",$$1,$$2}'

setup: ## Create the Python venv and install backend + frontend dependencies
	python3.13 -m venv $(VENV)
	$(PY) -m pip install -q -r backend/requirements-dev.txt
	cd frontend && npm ci

test: ## Backend tests (moto; never touches AWS) and template lint
	$(VENV)/bin/cfn-lint template.yaml
	cd backend && ../$(PY) -m pytest

lint: ## Frontend lint + typecheck
	cd frontend && npm run lint && npm run typecheck

api: ## Run the API locally on :8000 (uses AWS_PROFILE from .env)
	cd backend && ../$(VENV)/bin/uvicorn app.main:app --reload --port 8000

web: ## Run the frontend locally on :3000
	cd frontend && npm run dev

local-db: ## Offline only: in-memory DynamoDB on :8001 (then `make local-tables`)
	$(VENV)/bin/moto_server -p 8001

local-tables: ## Offline only: create the tables on DYNAMODB_ENDPOINT_URL
	$(PY) scripts/create_local_tables.py

build: ## sam build (needs Python 3.13 locally, or add --use-container)
	sam build

deploy: build ## Deploy the stack to AWS (ap-southeast-2)
	sam deploy

outputs: ## Show the deployed API URLs
	aws cloudformation describe-stacks --stack-name warmchain-dev \
	  --query "Stacks[0].Outputs" --output table
