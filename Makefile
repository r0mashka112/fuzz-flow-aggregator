.PHONY: install run lint format

install:
	poetry install

run:
	poetry run python -m app.main

lint:
	poetry run ruff check .

format:
	poetry run ruff format .