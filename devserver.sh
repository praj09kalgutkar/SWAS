#!/bin/sh
# Use a default port if $PORT is not set
PORT=${PORT:-8080}
# Directly use the python from the virtual environment
./.venv/bin/python -u -m flask --app main run --debug -p $PORT
