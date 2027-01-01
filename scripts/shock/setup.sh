#!/bin/bash
# Setup script for the BTC Shock Trader on Ubuntu 24.04.
#
# Creates a dedicated user, installs dependencies, builds the project,
# and installs the systemd service. Idempotent; safe to re-run.
#
# Does NOT touch the existing polytrader-recorder service.
#
# Usage:
#   sudo ./scripts/shock/setup.sh [--live]
#
# Options:
#   --live    Enable LIVE mode (requires PM_PRIVATE_KEY and PM_FUNDER in .env)

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
SERVICE_USER="polytrader"
INSTALL_DIR="/opt/polytrader/shock"
DATA_DIR="/opt/polytrader/data/shock"
ENV_FILE="/opt/polytrader/.env"

LIVE_MODE=false
if [[ "${1:-}" == "--live" ]]; then
    LIVE_MODE=true
fi

echo "=== BTC Shock Trader Setup ==="
echo "Repo: $REPO_DIR"
echo "Install: $INSTALL_DIR"
echo "Mode: $([ "$LIVE_MODE" = true ] && echo 'LIVE' || echo 'PAPER')"
echo ""

# Check if running as root
if [[ $EUID -ne 0 ]]; then
    echo "Error: This script must be run as root (sudo)"
    exit 1
fi

# Create service user if needed
if ! id -u "$SERVICE_USER" &>/dev/null; then
    echo "Creating user: $SERVICE_USER"
    useradd -r -m -d /opt/polytrader -s /bin/bash "$SERVICE_USER"
fi

# Create directories
echo "Creating directories..."
mkdir -p "$INSTALL_DIR"
mkdir -p "$DATA_DIR"
mkdir -p /opt/polytrader/logs

# Install system dependencies
echo "Installing system dependencies..."
apt-get update -qq
apt-get install -y -qq nodejs npm python3 python3-pip python3-venv

# Check Node.js version
NODE_VERSION=$(node --version | cut -d'v' -f2 | cut -d'.' -f1)
if [[ "$NODE_VERSION" -lt 20 ]]; then
    echo "Node.js 20+ required. Installing from NodeSource..."
    curl -fsSL https://deb.nodesource.com/setup_20.x | bash -
    apt-get install -y nodejs
fi

# Copy application files
echo "Copying application files..."
cp -r "$REPO_DIR/src/shock" "$INSTALL_DIR/src/"
cp -r "$REPO_DIR/scripts/shock" "$INSTALL_DIR/scripts/"
cp "$REPO_DIR/package.json" "$INSTALL_DIR/"
cp "$REPO_DIR/package-lock.json" "$INSTALL_DIR/" 2>/dev/null || true
cp "$REPO_DIR/tsconfig.json" "$INSTALL_DIR/"

# Install Node.js dependencies and build
echo "Installing Node.js dependencies..."
cd "$INSTALL_DIR"
npm ci --omit=dev 2>/dev/null || npm install --omit=dev

echo "Building TypeScript..."
npm run build

# Create Python virtual environment
echo "Setting up Python environment..."
VENV_DIR="$INSTALL_DIR/.venv"
if [[ ! -d "$VENV_DIR" ]]; then
    python3 -m venv "$VENV_DIR"
fi
"$VENV_DIR/bin/pip" install -q --upgrade pip
"$VENV_DIR/bin/pip" install -q polymarket-client

# Create .env file if it doesn't exist
if [[ ! -f "$ENV_FILE" ]]; then
    echo "Creating $ENV_FILE (edit with your credentials)"
    cat > "$ENV_FILE" << 'EOF'
# BTC Shock Trader configuration

# Mode: PAPER (default) or LIVE
MODE=PAPER

# For LIVE mode only:
# PM_PRIVATE_KEY=0x...
# PM_FUNDER=0x...
# LIVE_CONFIRM=I_UNDERSTAND_REAL_MONEY

# Strategy parameters (defaults shown)
# SHOCK_THRESHOLD=0.0008
# SHOCK_WINDOW_MS=500
# COOLDOWN_MS=15000
# STAKE_USD=5

# Risk limits
# MAX_DAILY_LOSS_USD=50
# MAX_TRADES_PER_HOUR=20
# MAX_CONCURRENT_POSITIONS=5

# Markets
ENABLE_BTC_5M=true
ENABLE_XRP_5M=false

# Telegram alerts (optional)
# TELEGRAM_BOT_TOKEN=
# TELEGRAM_CHAT_ID=
EOF
fi

# Update mode in .env if --live was passed
if [[ "$LIVE_MODE" = true ]]; then
    if grep -q "^MODE=" "$ENV_FILE"; then
        sed -i 's/^MODE=.*/MODE=LIVE/' "$ENV_FILE"
    else
        echo "MODE=LIVE" >> "$ENV_FILE"
    fi
fi

# Set ownership
chown -R "$SERVICE_USER:$SERVICE_USER" /opt/polytrader

# Install systemd service
echo "Installing systemd service..."
cat > /etc/systemd/system/polytrader-shock.service << EOF
[Unit]
Description=BTC Shock Trader
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=$SERVICE_USER
Group=$SERVICE_USER
WorkingDirectory=$INSTALL_DIR
ExecStart=/usr/bin/node $INSTALL_DIR/dist/shock/index.js
Restart=always
RestartSec=10
Environment=NODE_ENV=production
Environment=LOG_DIR=$DATA_DIR
EnvironmentFile=$ENV_FILE

# Resource limits
LimitNOFILE=65535
MemoryMax=1G

# Security
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=read-only
ReadWritePaths=$DATA_DIR /opt/polytrader/logs

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload

echo ""
echo "=== Setup complete ==="
echo ""
echo "Next steps:"
echo "  1. Edit $ENV_FILE with your configuration"
echo "  2. Start the service:"
echo "       sudo systemctl enable --now polytrader-shock"
echo "  3. Check status:"
echo "       sudo systemctl status polytrader-shock"
echo "       sudo journalctl -u polytrader-shock -f"
echo ""
echo "To run manually:"
echo "  cd $INSTALL_DIR && node dist/shock/index.js"
echo ""
echo "Log files: $DATA_DIR/"
echo ""
