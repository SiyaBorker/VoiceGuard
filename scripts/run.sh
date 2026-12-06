#!/bin/sh
# Tests first (they prove the invariants), then the full pipeline.
set -eu
python -m pytest -q -p no:cacheprovider
python -m voiceguard golden --out data/golden
python -m voiceguard run --out out
python -m voiceguard gate-demo
python -m voiceguard guard-demo
