# The checks CI runs, for local use before a push. CI calls these targets too, so the two cannot drift apart.
# The dev tools and their versions are the `dev` group in pyproject.toml, locked in uv.lock; the targets here only
# choose what to run.
#
#   make check                       everything CI checks, on the system's python3
#   make test PYTHONS="3.11 3.14"    the tests on the Python versions named (install them with `uv python install`)

RUFF := uv run --frozen ruff
# Every test in parallel, one worker per core; the tests of one system test module share a worker, so that the
# realms the module builds are built once (tests/system/conftest.py).
PYTEST := pytest -n auto --dist loadgroup -q
CLAUDE := npx --yes @anthropic-ai/claude-code@2.1.352
# Set on the command line only: an environment variable of the same name does not override this.
PYTHONS :=

.PHONY: check lint fmt plugin test smoke

check: lint plugin test smoke ## everything CI checks

lint: ## lint and check the formatting
	$(RUFF) check .
	$(RUFF) format --check .

fmt: ## fix lint findings and formatting in place
	$(RUFF) check --fix .
	$(RUFF) format .

plugin: ## validate the plugin manifest, skill and hooks
	$(CLAUDE) plugin validate --strict .

test: ## the unit tests on the system's python3, or on each Python in PYTHONS
ifeq ($(strip $(PYTHONS)),)
	uv run --frozen --quiet --python python3 $(PYTEST)
else
	@for version in $(PYTHONS); do \
		echo "== tests (Python $$version)"; \
		uv run --frozen --quiet --isolated --python $$version $(PYTEST) || exit 1; \
	done
endif

smoke: ## drive the CLI built from this checkout through a temporary realm, on the first Python in PYTHONS if set
	MUSPEL="uv run --quiet --isolated --no-project $(if $(PYTHONS),--python $(word 1,$(PYTHONS))) --with . muspel" \
		scripts/smoke.sh
