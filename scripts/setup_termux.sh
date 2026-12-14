#!/usr/bin/env bash
# Termux setup script for Samsung Galaxy Tab A (T Smart Hub)
set -euo pipefail

echo "[1/6] Updating Termux packages..."
pkg update -y && pkg upgrade -y
pkg install -y python git openssh termux-api tmux
# Prebuilt Termux binary packages to avoid slow Rust/C compilation on ARM
pkg install -y python-cryptography python-pydantic-core python-yaml || true

echo "[2/6] Ensuring project virtual environment..."
if [ ! -d ".venv" ]; then
  python -m venv --system-site-packages .venv
fi
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements-termux.txt

echo "[3/6] Creating config.yaml from config.example.yaml if missing..."
if [ ! -f "config.yaml" ]; then
  cp config.example.yaml config.yaml
  echo "Created config.yaml — edit it with your API keys and Tailscale IPs."
fi

echo "[4/6] Generating SSH key for passwordless laptop control (if missing)..."
mkdir -p "$HOME/.ssh"
chmod 700 "$HOME/.ssh"
if [ ! -f "$HOME/.ssh/id_ed25519" ]; then
  ssh-keygen -t ed25519 -N "" -f "$HOME/.ssh/id_ed25519"
fi

echo ""
echo "Copy this public key onto your laptop's authorized_keys:"
cat "$HOME/.ssh/id_ed25519.pub"
echo ""

echo "[5/6] Setting up Termux:Boot auto-start script..."
mkdir -p "$HOME/.termux/boot"
cat > "$HOME/.termux/boot/start-t-hub.sh" << 'EOF'
#!/data/data/com.termux/files/usr/bin/bash
termux-wake-lock
cd "$HOME/T" || exit 1
tmux kill-session -t t-hub 2>/dev/null || true
tmux new-session -d -s t-hub ".venv/bin/uvicorn main:app --host 0.0.0.0 --port 8000"
EOF
chmod +x "$HOME/.termux/boot/start-t-hub.sh"

echo "[6/6] Acquiring wake lock..."
termux-wake-lock || true

echo "Setup complete! Start manually with:"
echo "  tmux new -s t-hub"
echo "  .venv/bin/uvicorn main:app --host 0.0.0.0 --port 8000"
