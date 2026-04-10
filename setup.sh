#!/bin/bash

set -e
echo "  Discord Voice Assistant - Setup"

echo ""
echo "Installing system packages..."
apt-get update -qq
apt-get install -y \
    ffmpeg \
    libopus-dev \
    libopus0 \
    espeak-ng \
    python3-pip \
    python3-venv \
    git

echo ""
echo "Setting up venv...."
VENV_DIR="$(dirname "$0")/venv"

if [ ! -d "$VENV_DIR" ]; then
    python3 -m venv "$VENV_DIR"
fi

source "$VENV_DIR/bin/activate"
pip install --upgrade pip -q

echo ""
echo "Installing python packages (takes a bit)..."

SCRIPT_DIR="$(dirname "$0")"

pip install PyNaCl -q # needed for discord voice
pip install -r "$SCRIPT_DIR/requirements.txt"

echo ""
echo "Config..."

ENV_FILE="$SCRIPT_DIR/.env"
EXAMPLE_FILE="$SCRIPT_DIR/.env.example"

if [ ! -f "$ENV_FILE" ]; then
    cp "$EXAMPLE_FILE" "$ENV_FILE"
    echo ""
    echo "  .env created from .env.example"
    echo "  EDIT IT before starting the bot!!!"
    echo ""
    echo "      nano $ENV_FILE"
    echo ""
    echo "  don't forget N8N_WEBHOOK_URL"
else
    echo "  .env already exists, skipping."
fi

echo ""
echo "================================"
echo "  DONE"
echo ""
echo "  Quick Guide:"
echo ""
echo "  1. Fill in .env (especially N8N_WEBHOOK_URL):"
echo "     nano $ENV_FILE"
echo ""
echo "  2. Set up the n8n webhook"
echo ""
echo "  3. Start the bot:"
echo "     source $VENV_DIR/bin/activate"
echo "     python $SCRIPT_DIR/bot.py"
echo ""
echo "  or use the start script:"
echo "     bash $SCRIPT_DIR/start.sh"
echo ""
