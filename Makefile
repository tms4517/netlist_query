SOURCE := $(CURDIR)/.deps/slang-netlist
BUILD := $(CURDIR)/.deps/build
PYTHON ?= python3
CMAKE ?= cmake
JOBS ?= 4
CMAKE_ARGS ?=

.PHONY: setup native test
setup: native
	$(PYTHON) -m venv .venv
	.venv/bin/python -m pip install -r requirements.txt

native:
	@if [ ! -d "$(SOURCE)/.git" ]; then git clone https://github.com/jameshanlon/slang-netlist.git "$(SOURCE)"; fi
	@tag="$$($(PYTHON) -c 'import json, urllib.request; print(json.load(urllib.request.urlopen("https://api.github.com/repos/jameshanlon/slang-netlist/releases/latest", timeout=30))["tag_name"])')" && \
		test -n "$$tag" && \
		git -C "$(SOURCE)" fetch origin "refs/tags/$$tag:refs/tags/$$tag" && \
		git -C "$(SOURCE)" checkout --detach "refs/tags/$$tag"
	$(CMAKE) -S "$(SOURCE)" -B "$(BUILD)" -DCMAKE_BUILD_TYPE=Release -DCMAKE_RUNTIME_OUTPUT_DIRECTORY="$(BUILD)/bin" -DBUILD_DOCS=OFF -DENABLE_PY_BINDINGS=OFF -DPython_EXECUTABLE="$(shell command -v $(PYTHON))" $(CMAKE_ARGS)
	$(CMAKE) --build "$(BUILD)" --parallel $(JOBS) --target slang-netlist slang-report

test:
	.venv/bin/python -m unittest discover -s tests -v
