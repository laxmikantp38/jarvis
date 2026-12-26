#!/bin/bash
# Starts the assistant in this terminal (Ctrl-C stops it). `start.sh app` opens its window.
cd "$(dirname "$0")/../.." || exit 1
exec .venv/bin/python run.py "$@"
