UV ?= uv

.PHONY: help sync test lint check golden golden-status golden-add golden-verify \
        bulk bulk-status bulk-classify build clean extract

help:  ## show this help
	@grep -hE '^[a-z-]+:.*?## ' $(MAKEFILE_LIST) | awk -F':.*?## ' '{printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'

sync:  ## install the dev environment
	$(UV) sync --all-extras

test:  ## run the whole suite (golden corpus + legibility + invariants)
	$(UV) run pytest

lint:  ## ruff over the code this repo authors
	$(UV) run ruff check tooling tests

check: lint test  ## every local gate (tier 1 + tier 2 both run under pytest)

golden-status:  ## what the golden corpus covers, and what it does not yet
	$(UV) run python tooling/bless_golden.py --status

# A golden is SVG + HTML + a manifest entry. `--rebless-all` rebuilds the
# manifest from scratch, which is what prunes a departed fixture's entry.
golden:  ## re-record EVERY golden (SVG + HTML) — INTENDED pixel changes only
	$(UV) run python tooling/bless_golden.py --rebless-all

# Add one fixture to the golden corpus:
#   make golden-add FIXTURE=../frameforge/tests/fixtures/table-rows.fg.yaml
golden-add:  ## add a fixture to the golden corpus (FIXTURE=path/to/x.fg.yaml)
	$(UV) run python tooling/bless_golden.py --add $(FIXTURE)

# The anti-drift half of the corpus, on its own: is the answer key itself
# intact? Runs under `make test` too — this target is for reaching it fast
# after a re-bless, without the rest of the suite.
golden-verify:  ## check the goldens against the manifest, and SVG against HTML
	$(UV) run pytest -q tests/test_golden_manifest.py tests/test_html_backend_parity.py

# ---- tier 2: the bulk regression oracle (tests/bulk/) --------------------- #
# Tier 1 (tests/fixtures/) is 9 hand-authored specimens graded against
# STANDARD.md. Tier 2 is 9 real documents / 88 pages that nobody grades — it
# exists purely so a pixel moving anywhere fails loudly. `make test` runs both.

bulk-status:  ## what tier 2 locks
	$(UV) run python tooling/bulk_oracle.py --status

bulk:  ## re-lock tier 2 — only after an INTENDED pixel change
	$(UV) run python tooling/bulk_oracle.py --relock

bulk-classify:  ## a tier-2 miss: rounding drift, or a real change?
	$(UV) run python tooling/bulk_oracle.py --classify

extract:  ## HISTORICAL: re-import from a monorepo checkout (see docs/migration-source-of-truth.md)
	$(UV) run python tooling/extract_render.py

build:  ## build the wheel + sdist
	$(UV) build

clean:
	rm -rf dist build .pytest_cache .ruff_cache
