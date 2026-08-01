UV ?= uv

.PHONY: help sync test lint check golden golden-status build clean extract

help:  ## show this help
	@grep -hE '^[a-z-]+:.*?## ' $(MAKEFILE_LIST) | awk -F':.*?## ' '{printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'

sync:  ## install the dev environment
	$(UV) sync --all-extras

test:  ## run the whole suite (golden corpus + legibility + invariants)
	$(UV) run pytest

lint:  ## ruff over the code this repo authors
	$(UV) run ruff check tooling tests

check: lint test  ## every local gate

golden-status:  ## what the golden corpus covers, and what it does not yet
	$(UV) run python tooling/bless_golden.py --status

golden:  ## re-record EVERY golden — only after an INTENDED pixel change
	$(UV) run python tooling/bless_golden.py --rebless-all

# Add one fixture to the golden corpus:
#   make golden-add FIXTURE=../frameforge/tests/fixtures/table-rows.fg.yaml
golden-add:  ## add a fixture to the golden corpus (FIXTURE=path/to/x.fg.yaml)
	$(UV) run python tooling/bless_golden.py --add $(FIXTURE)

extract:  ## HISTORICAL: re-import from a monorepo checkout (see docs/migration-source-of-truth.md)
	$(UV) run python tooling/extract_render.py

build:  ## build the wheel + sdist
	$(UV) build

clean:
	rm -rf dist build .pytest_cache .ruff_cache
