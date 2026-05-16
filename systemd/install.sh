#!/bin/bash
# Install RoboCop systemd services on the Jetson.
# Run as root or with sudo.

set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

echo "Installing RoboCop services..."

# Copy service files
cp "$SCRIPT_DIR/robocop.service" /etc/systemd/system/
cp "$SCRIPT_DIR/robocop-vision.service" /etc/systemd/system/

# Enable lingering for user z so PipeWire starts at boot without login
loginctl enable-linger z

# Reload and enable
systemctl daemon-reload
systemctl enable robocop.service
systemctl enable robocop-vision.service

echo ""
echo "Installed. Start now with:"
echo "  sudo systemctl start robocop robocop-vision"
echo ""
echo "Or reboot — they'll start automatically."
