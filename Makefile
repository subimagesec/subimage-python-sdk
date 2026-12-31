.PHONY: build check compare-sdks format generate lint secrets test update-spec

GITLEAKS_VERSION ?= v8.30.1

build:
	uv build --clear

check: lint test build

# Lists the public names that the Go SDK in the folder GO_SDK doesn't share.
compare-sdks:
	uv run python tools/compare_sdks.py $(GO_SDK)

format:
	uv run ruff check --fix
	uv run ruff format

generate:
	uv run python tools/generate.py

lint:
	uv run ruff check
	uv run ruff format --check
	uv run mypy

secrets:
	go run github.com/zricethezav/gitleaks/v8@$(GITLEAKS_VERSION) git --redact --no-banner

test:
	uv run pytest

update-spec:
	uv run python tools/update_spec.py
	$(MAKE) generate
