#!/bin/sh
set -eu
cd "$(dirname "$0")"
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
[ -f config.yaml ] || cp config.example.yaml config.yaml
python -m src.main --config config.yaml "$@"
