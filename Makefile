# Helpers for running screen2events on sample recordings.
# Test videos are freely licensed screencasts from Wikimedia Commons, converted to MP4 with ffmpeg.


PYTHON   ?= python3
VENV     := .venv
BIN      := $(VENV)/bin
DATA     := data
OUT      := out
ARGS     ?=
# Set to an AWS region (e.g. us-east-1) to call Claude through Amazon Bedrock instead of the Claude API
BEDROCK_REGION ?=
MODEL ?=

# Credentials and settings from .env (see .env.example); command-line values still win.
-include .env
CRED_VARS := ANTHROPIC_API_KEY AWS_BEARER_TOKEN_BEDROCK AWS_PROFILE AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_SESSION_TOKEN
# Export only the ones that are set: an empty credential would shadow other auth sources.
$(foreach v,$(CRED_VARS),$(if $(value $(v)),$(eval export $(v))))

# Desktop: VisualEditor screencast (44 s, 1286x832, CC BY-SA 4.0)
DESKTOP_URL := https://upload.wikimedia.org/wikipedia/commons/a/ae/VisualEditor_screencast_-_2013-06-06_-_editing_categories_and_viewing_languages.webm
# Phone: Android screencast recorded with Mobizen (56 s, 704x1280, Apache 2.0)
PHONE_URL   := https://upload.wikimedia.org/wikipedia/commons/7/7d/InFocus_M330_screencast_Mobizen_20150727.webm

VIDEOS := $(DATA)/desktop.mp4 $(DATA)/phone.mp4

.PHONY: help install test data dry-run frames run run-desktop run-phone clean clean-all

help: ## Show this help
	@grep -hE '^[a-zA-Z_-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  \033[36m%-12s\033[0m %s\n", $$1, $$2}'
	@printf "\n  Pass extra CLI flags with ARGS, e.g. make run-phone ARGS='--effort low -v'\n"

$(BIN)/screen2events: pyproject.toml Makefile
	$(PYTHON) -m venv $(VENV)
	$(BIN)/pip install -q -e '.[dev,bedrock]'
	@touch $@

install: $(BIN)/screen2events ## Create .venv and install the package with dev extras
	@echo "Installed in $(VENV) (reinstalls automatically when pyproject.toml or the Makefile changes)"

test: install ## Run the test suite (no API key needed)
	$(BIN)/pytest

data: $(VIDEOS) ## Download the sample recordings into data/

$(DATA)/desktop.webm:
	@mkdir -p $(DATA)
	curl -fsSL --retry 3 -A 'screen2events-dev' -o $@ '$(DESKTOP_URL)'

$(DATA)/phone.webm:
	@mkdir -p $(DATA)
	curl -fsSL --retry 3 -A 'screen2events-dev' -o $@ '$(PHONE_URL)'

$(DATA)/%.mp4: $(DATA)/%.webm
	ffmpeg -loglevel error -y -i $< -an -c:v libx264 -pix_fmt yuv420p -vf 'scale=trunc(iw/2)*2:trunc(ih/2)*2' $@

dry-run: install data ## Count kept frames and model calls for each sample (no API calls)
	@for v in $(VIDEOS); do echo "== $$v"; $(BIN)/screen2events $$v --dry-run $(ARGS) | $(BIN)/python -c \
		'import json,sys; d=json.load(sys.stdin); d["w"],d["h"]=d["resolution"]; print("   %(duration_s).1fs, %(w)dx%(h)d, %(frames_kept)d frames kept, %(model_calls)d model calls" % d)'; done

frames: install data ## Save the kept frames of each sample to out/frames/<name>/
	@for v in $(VIDEOS); do n=$$(basename $$v .mp4); \
		$(BIN)/screen2events $$v --dry-run --save-frames $(OUT)/frames/$$n $(ARGS) > /dev/null; \
		echo "$$v -> $(OUT)/frames/$$n ($$(ls $(OUT)/frames/$$n | wc -l | tr -d ' ') frames)"; done

run: run-desktop run-phone ## Run the full pipeline on both samples (uses the Claude API, or Bedrock with BEDROCK_REGION=...)

run-desktop run-phone: run-%: install $(DATA)/%.mp4
	@mkdir -p $(OUT)
	$(BIN)/screen2events $(DATA)/$*.mp4 -o $(OUT)/$*.json -v $(if $(BEDROCK_REGION),--bedrock-region $(BEDROCK_REGION)) $(if $(MODEL),--model $(MODEL)) $(ARGS)
	@echo "Wrote $(OUT)/$*.json"

clean: ## Remove outputs
	rm -rf $(OUT)

clean-all: clean ## Remove outputs, downloaded data and the virtualenv
	rm -rf $(DATA) $(VENV)
