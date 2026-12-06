.PHONY: help install install-ml install-dev test lint format verify site ci gateway server status sync clean

ifeq ($(OS),Windows_NT)
	PYTHON ?= python
	SYNC_RUNNER = cmd /c sync.bat
else
	PYTHON ?= python3
	SYNC_RUNNER = pwsh -NoProfile -File ./sync.ps1
endif

help:
	@echo "SPARK — Engineering & Build Automation"
	@echo ""
	@echo "Usage:"
	@echo "  make install      Install core gateway/report environment via uv"
	@echo "  make install-ml   Install core + TensorFlow, XGBoost, and SHAP extras"
	@echo "  make install-dev  Install core + pytest, ruff, and dev tooling"
	@echo "  make test         Run pytest test suite"
	@echo "  make lint         Run ruff linter check"
	@echo "  make format       Run ruff code formatter"
	@echo "  make verify       Run deterministic repository verification (scripts/verify.py)"
	@echo "  make site         Build static GitHub Pages bundle into dist/site"
	@echo "  make ci           Run full local CI pipeline (format, lint, verify, site, pytest)"
	@echo "  make gateway      Run gateway pipeline in replay mode"
	@echo "  make server       Start local gateway REST API & dashboard server"
	@echo "  make status       Print installed SPARK runtime and tier status"
	@echo "  make sync         Synchronize across remotes via sync.bat / sync.ps1"
	@echo "  make clean        Remove Python bytecode, test/lint caches, and dist/site"

install:
	uv sync

install-ml:
	uv sync --extra ml

install-dev:
	uv sync --extra dev

test:
	uv run --extra dev pytest

lint:
	uv run --extra dev ruff check gateway training tests tools scripts

format:
	uv run --extra dev ruff format gateway training tests tools scripts

verify:
	uv run --extra dev python scripts/verify.py

site:
	uv run --extra dev python scripts/build_site.py --output dist/site

ci:
	uv run --extra dev ruff format --check --diff gateway training tests tools scripts
	uv run --extra dev ruff check gateway training tests tools scripts
	uv run --extra dev python scripts/verify.py
	uv run --extra dev python scripts/build_site.py --output dist/site
	uv run --extra dev pytest -v --tb=short

gateway:
	uv run --no-sync spark gateway --mode replay

server:
	uv run --no-sync spark server

status:
	uv run --no-sync spark status

sync:
	$(SYNC_RUNNER) $(ARGS)

clean:
	$(PYTHON) -c "import shutil, pathlib; [shutil.rmtree(p, ignore_errors=True) for p in pathlib.Path('.').rglob('__pycache__')]; [shutil.rmtree(p, ignore_errors=True) for p in pathlib.Path('.').glob('.*_cache')]; shutil.rmtree(pathlib.Path('dist/site'), ignore_errors=True)"
