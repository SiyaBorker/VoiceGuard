IMAGE := voiceguard:latest
PY    := .venv/bin/python
RUN   := PYTHONPATH=src $(PY) -m voiceguard

.PHONY: run run-local test gate guard-demo clean

## Build the image, run tests and the pipeline; report lands in ./out.
run:
	docker build -t $(IMAGE) .
	mkdir -p out
	docker run --rm --user "$$(id -u):$$(id -g)" \
		-v "$(CURDIR)/out:/app/out" $(IMAGE)

## Same thing without Docker.
run-local: .venv
	PATH=$(CURDIR)/.venv/bin:$$PATH PYTHONPATH=src sh scripts/run.sh

test: .venv
	$(PY) -m pytest

## Pre-deploy gate: a healthy candidate passes, a regressed one fails.
gate: .venv
	$(RUN) gate-demo

## In-call guard on a short scripted call.
guard-demo: .venv
	$(RUN) guard-demo

.venv: requirements.txt requirements-dev.txt
	python3 -m venv .venv
	.venv/bin/pip install -q -r requirements-dev.txt
	touch .venv

clean:
	rm -rf out .pytest_cache .hypothesis
