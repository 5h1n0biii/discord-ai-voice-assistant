#!/bin/bash

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
VENV_DIR="$SCRIPT_DIR/venv"

if [ ! -d "$VENV_DIR" ]; then
    echo "venv not found. Run setup.sh first"
    echo "  bash $SCRIPT_DIR/setup.sh"
    exit 1
fi

source "$VENV_DIR/bin/activate"

echo "Starting bot..."
exec python "$SCRIPT_DIR/bot.py"
