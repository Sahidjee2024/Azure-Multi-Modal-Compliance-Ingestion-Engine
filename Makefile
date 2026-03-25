# =============================================================================
# Makefile for Azure Multi-Modal Compliance Ingestion Engine
# =============================================================================
# Usage: make <target>
#
# Common targets:
#   make install       - Install all dependencies
#   make verify        - Run full verification checklist
#   make test          - Run all tests
#   make lint          - Run linters
#   make docker-up     - Start Docker Compose stack
#   make dev           - Start all dev services
# =============================================================================

.PHONY: help install install-dev verify test test-unit test-integration lint typecheck format docker-up docker-down docker-logs dev api worker streamlit clean check-env

# =============================================================================
# Variables
# =============================================================================

PYTHON := python3
UV := uv
DOCKER_COMPOSE := docker-compose
PYTEST := pytest
RUFF := ruff
MYPY := mypy

# =============================================================================
# Default Target
# =============================================================================

help: ## Display this help message
	@echo "Azure Multi-Modal Compliance Ingestion Engine"
	@echo "=============================================="
	@echo ""
	@echo "Usage: make <target>"
	@echo ""
	@echo "Targets:"
	@awk 'BEGIN {FS = ":.*?## "} /^[a-zA-Z_-]+:.*?## / {printf "  %-15s %s\n", $$1, $$2}' $(MAKEFILE_LIST)
	@echo ""

# =============================================================================
# Installation
# =============================================================================

install: ## Install production dependencies with uv
	@echo "Installing production dependencies..."
	$(UV) sync
	@echo "✓ Installation complete"

install-dev: ## Install development dependencies with uv
	@echo "Installing development dependencies..."
	$(UV) sync --dev
	@echo "✓ Development installation complete"

# =============================================================================
# Verification
# =============================================================================

verify: check-env ## Run full verification checklist (Section 4.9)
	@echo ""
	@echo "Running Final Verification Checklist..."
	@echo "========================================"
	@echo ""
	$(UV) run scripts/verify_installation.py

verify-no-docker: check-env ## Run verification without Docker checks
	$(UV) run scripts/verify_installation.py --skip-docker

verify-no-azure: check-env ## Run verification without Azure service checks
	$(UV) run scripts/verify_installation.py --skip-azure

check-env: ## Check if .env file exists
	@if [ ! -f .env ]; then \
		echo "⚠ Warning: .env file not found!"; \
		echo "  Copy .env.example to .env and configure your credentials."; \
		echo "  Run: cp .env.example .env"; \
	fi

# =============================================================================
# Testing
# =============================================================================

test: ## Run all tests (unit + integration)
	@echo "Running all tests..."
	$(UV) run $(PYTEST) tests/ -v --tb=short

test-unit: ## Run unit tests only
	@echo "Running unit tests..."
	$(UV) run $(PYTEST) tests/unit/ -v --tb=short

test-integration: ## Run integration tests only
	@echo "Running integration tests..."
	$(UV) run $(PYTEST) tests/integration/ -v --tb=short

test-coverage: ## Run tests with coverage report
	@echo "Running tests with coverage..."
	$(UV) run $(PYTEST) tests/ --cov=compliance_engine --cov-report=html --cov-report=term-missing
	@echo ""
	@echo "Coverage report generated at: htmlcov/index.html"

test-langsmith: ## Run LangSmith evaluations
	@echo "Running LangSmith evaluations..."
	$(UV) run python tests/langsmith_evals/run_evals.py

# =============================================================================
# Code Quality
# =============================================================================

lint: ## Run all linters (ruff + mypy)
	@echo "Running linters..."
	@echo ""
	@echo "1. Ruff (linting)..."
	$(UV) run $(RUFF) check . --no-fix
	@echo ""
	@echo "2. Mypy (type checking)..."
	$(UV) run $(MYPY) . --ignore-missing-imports
	@echo ""
	@echo "✓ Linting complete"

lint-fix: ## Run linters and auto-fix issues
	@echo "Running linters with auto-fix..."
	$(UV) run $(RUFF) check . --fix
	$(UV) run $(RUFF) format .
	@echo "✓ Linting complete"

typecheck: ## Run type checking only
	@echo "Running type checking..."
	$(UV) run $(MYPY) . --ignore-missing-imports

format: ## Format code with ruff
	@echo "Formatting code..."
	$(UV) run $(RUFF) format .
	$(UV) run $(RUFF) check . --fix
	@echo "✓ Formatting complete"

# =============================================================================
# Docker
# =============================================================================

docker-up: ## Start Docker Compose stack (detached mode)
	@echo "Starting Docker Compose stack..."
	$(DOCKER_COMPOSE) up -d
	@echo ""
	@echo "✓ Services started:"
	@$(DOCKER_COMPOSE) ps

docker-down: ## Stop Docker Compose stack
	@echo "Stopping Docker Compose stack..."
	$(DOCKER_COMPOSE) down
	@echo "✓ Services stopped"

docker-logs: ## View Docker Compose logs (follow mode)
	$(DOCKER_COMPOSE) logs -f

docker-rebuild: ## Rebuild and restart Docker Compose stack
	@echo "Rebuilding Docker containers..."
	$(DOCKER_COMPOSE) up -d --build
	@echo "✓ Containers rebuilt and restarted"

docker-clean: ## Clean up Docker resources
	@echo "Cleaning up Docker resources..."
	$(DOCKER_COMPOSE) down -v
	docker system prune -f
	@echo "✓ Cleanup complete"

# =============================================================================
# Development Servers
# =============================================================================

dev: ## Start all development services (API + Worker + Streamlit)
	@echo "Starting development services..."
	@echo ""
	@echo "Starting Redis (background)..."
	@$(DOCKER_COMPOSE) up -d redis
	@echo ""
	@echo "Starting API server on http://localhost:8000"
	@echo "Starting Celery worker"
	@echo "Starting Streamlit on http://localhost:8501"
	@echo ""
	@echo "Press Ctrl+C to stop all services"
	$(DOCKER_COMPOSE) up app worker streamlit

api: ## Start FastAPI server only
	@echo "Starting FastAPI server on http://localhost:8000"
	$(UV) run uvicorn api.server:app --reload --port 8000

worker: ## Start Celery worker only
	@echo "Starting Celery worker..."
	$(UV) run celery -A workers.celery_app worker --loglevel=info --pool=solo

beat: ## Start Celery beat scheduler
	@echo "Starting Celery beat scheduler..."
	$(UV) run celery -A workers.celery_app beat --loglevel=info

streamlit: ## Start Streamlit dashboard
	@echo "Starting Streamlit dashboard on http://localhost:8501"
	$(UV) run streamlit run streamlit_app/app.py --server.port 8501

redis: ## Start Redis only
	@echo "Starting Redis..."
	$(DOCKER_COMPOSE) up -d redis

# =============================================================================
# Compliance Rules
# =============================================================================

index-rules: ## Index compliance rules (one-time setup)
	@echo "Indexing compliance rules..."
	$(UV) run scripts/index_compliance_rules.py

reindex-rules: ## Force reindex compliance rules
	@echo "Force reindexing compliance rules..."
	$(UV) run scripts/index_compliance_rules.py --force-reindex

# =============================================================================
# Utilities
# =============================================================================

clean: ## Clean up temporary files and build artifacts
	@echo "Cleaning up..."
	find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name "*.pyc" -delete 2>/dev/null || true
	find . -type f -name "*.pyo" -delete 2>/dev/null || true
	find . -type d -name "*.egg-info" -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name ".pytest_cache" -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name ".mypy_cache" -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name ".ruff_cache" -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name "htmlcov" -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name ".coverage" -exec rm -rf {} + 2>/dev/null || true
	rm -rf dist/ build/ .venv/ 2>/dev/null || true
	@echo "✓ Cleanup complete"

env-example: ## Copy .env.example to .env
	@echo "Copying .env.example to .env..."
	cp -n .env.example .env || (echo ".env already exists!" && exit 1)
	@echo "✓ .env file created"
	@echo "  Please edit .env and configure your credentials"

health: ## Check health of all services
	@echo "Checking service health..."
	@echo ""
	@echo "1. FastAPI Health:"
	@curl -s http://localhost:8000/health | jq . || echo "  API not responding"
	@echo ""
	@echo "2. FastAPI Readiness:"
	@curl -s http://localhost:8000/ready | jq . || echo "  API not responding"
	@echo ""
	@echo "3. Redis:"
	@docker-compose exec -T redis redis-cli ping 2>/dev/null || echo "  Redis not responding"
	@echo ""

# =============================================================================
# CI/CD Simulation
# =============================================================================

ci: lint test verify ## Simulate CI pipeline locally (lint + test + verify)
	@echo ""
	@echo "✓ CI simulation complete"

ci-full: lint test test-coverage verify docker-up health ## Full CI pipeline simulation
	@echo ""
	@echo "✓ Full CI simulation complete"

# =============================================================================
# End
# =============================================================================
