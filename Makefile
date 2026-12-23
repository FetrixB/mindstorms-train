.DEFAULT_GOAL := help

UV ?= uv
SLOT ?= 1
PROGRAM ?= programs/main.py
HUB_ARGS ?=
RUN_ARGS ?=
MONITOR_SECONDS ?= 10
MONITOR_INTERVAL ?= 1

.PHONY: help setup info list run stop check

help: ## Show available commands
	@awk 'BEGIN {FS = ":.*## "; print "Usage: make <target> [SLOT=1] [PROGRAM=...] [HUB_ARGS=...] [RUN_ARGS=...] [MONITOR_SECONDS=10] [MONITOR_INTERVAL=1]\n"} /^[a-zA-Z_-]+:.*## / {printf "  %-10s %s\n", $$1, $$2}' $(MAKEFILE_LIST)

setup: ## Install project dependencies
	$(UV) sync

info: ## Show hub firmware information
	$(UV) run train-hub $(HUB_ARGS) info

list: ## List programs stored on the hub
	$(UV) run train-hub $(HUB_ARGS) list

run: ## Upload and start PROGRAM in SLOT, replacing any existing program there
	$(UV) run train-hub $(HUB_ARGS) run $(PROGRAM) --slot $(SLOT) --force --monitor-seconds $(MONITOR_SECONDS) --monitor-interval $(MONITOR_INTERVAL) $(RUN_ARGS)

stop: ## Stop the running hub program
	$(UV) run train-hub $(HUB_ARGS) stop

check: ## Check the lockfile and compile Python sources
	$(UV) lock --check
	$(UV) run python -m compileall -q src programs
