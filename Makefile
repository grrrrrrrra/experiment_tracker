.PHONY: install hooks lint fmt typecheck test slow cov check up down

install:
	uv sync --all-extras

hooks:
	uv run --all-extras pre-commit install

lint:
	uv run --all-extras ruff check .
	uv run --all-extras ruff format --check .

fmt:
	uv run --all-extras ruff check --fix .
	uv run --all-extras ruff format .

typecheck:
	uv run --all-extras mypy src

test:
	uv run --all-extras pytest

slow:
	uv run --all-extras pytest -m slow

cov:
	uv run --all-extras pytest --cov --cov-report=term-missing

# всё, что проверяет CI
check: lint typecheck cov

up:
	docker compose up --build

down:
	docker compose down
