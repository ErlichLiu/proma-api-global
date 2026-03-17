#!/bin/bash

# Proma API Deployment Script
# This script pulls the latest code from GitHub, installs dependencies, and restarts the service

set -e  # Exit on any error

# Configuration
REPO_URL="https://github.com/ErlichLiu/proma-api.git"
APP_DIR="/root/proma-api"  # Deployment directory in root home
SERVICE_NAME="proma-api"
BRANCH="main"

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Logging functions
log_info() {
    echo -e "${GREEN}[INFO]${NC} $1"
}

log_warn() {
    echo -e "${YELLOW}[WARN]${NC} $1"
}

log_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# Check if GITHUB_PAT is set
if [ -z "$GITHUB_PAT" ]; then
    log_error "GITHUB_PAT environment variable is not set"
    log_error "Please set it with: export GITHUB_PAT=your_personal_access_token"
    exit 1
fi

# Check if uv is installed
if ! command -v uv &> /dev/null; then
    log_warn "uv is not installed, installing..."
    curl -LsSf https://astral.sh/uv/install.sh | sh
    source "$HOME/.local/bin/env" 2>/dev/null || true
fi

# Check if the app directory exists
if [ ! -d "$APP_DIR" ]; then
    log_info "App directory does not exist, cloning repository..."
    mkdir -p "$APP_DIR"
    git clone "https://${GITHUB_PAT}@github.com/ErlichLiu/proma-api.git" "$APP_DIR"
    cd "$APP_DIR"
else
    log_info "Navigating to app directory: $APP_DIR"
    cd "$APP_DIR"

    # Configure git to use PAT for this repository
    git remote set-url origin "https://${GITHUB_PAT}@github.com/ErlichLiu/proma-api.git"

    # Fetch and pull latest changes
    log_info "Fetching latest changes from $BRANCH branch..."
    git fetch origin "$BRANCH"

    # Check if there are local changes
    if ! git diff-index --quiet HEAD --; then
        log_warn "Local changes detected, stashing..."
        git stash
    fi

    log_info "Pulling latest code from $BRANCH branch..."
    git checkout "$BRANCH"
    git pull origin "$BRANCH"
fi

# Install/update dependencies
log_info "Installing dependencies with uv..."
uv sync

# Restart the service
log_info "Restarting $SERVICE_NAME service..."
systemctl restart "$SERVICE_NAME"

# Check service status
sleep 2
if systemctl is-active --quiet "$SERVICE_NAME"; then
    log_info "Service $SERVICE_NAME restarted successfully!"
    systemctl status "$SERVICE_NAME" --no-pager
else
    log_error "Service $SERVICE_NAME failed to start!"
    systemctl status "$SERVICE_NAME" --no-pager
    exit 1
fi

log_info "Deployment completed successfully!"
