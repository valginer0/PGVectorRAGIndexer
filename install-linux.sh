#!/bin/bash
# PGVectorRAGIndexer Installer for Linux
# Download and run this file to install!
#
# Usage:
#   chmod +x install-linux.sh && ./install-linux.sh
#
# For the latest installer from main:
#   curl -fsSL https://raw.githubusercontent.com/valginer0/PGVectorRAGIndexer/main/installer.sh | bash

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
CYAN='\033[0;36m'
NC='\033[0m'

echo ""
echo -e "${CYAN}============================================${NC}"
echo -e "${CYAN}   PGVectorRAGIndexer - Linux Installer    ${NC}"
echo -e "${CYAN}============================================${NC}"
echo ""

# Check for curl
if ! command -v curl &>/dev/null; then
    echo -e "${RED}Error: curl is required but not installed.${NC}"
    echo "Please install curl:"
    echo "  Ubuntu/Debian: sudo apt install curl"
    echo "  Fedora/RHEL:   sudo dnf install curl"
    exit 1
fi

# Download and run installer
DEFAULT_REPO_REF="main"
INSTALLER_URL="https://raw.githubusercontent.com/valginer0/PGVectorRAGIndexer/$DEFAULT_REPO_REF/installer.sh"
INSTALLER_ARGS=()
if [[ "$DEFAULT_REPO_REF" != "main" ]]; then
    INSTALLER_ARGS=(--release-tag "$DEFAULT_REPO_REF")
fi

INSTALLER_PATH=$(mktemp "${TMPDIR:-/tmp}/pgvector-installer.XXXXXX")
trap 'rm -f -- "$INSTALLER_PATH"' EXIT

echo -e "${CYAN}Downloading installer...${NC}"
if curl -fsSL "$INSTALLER_URL" -o "$INSTALLER_PATH"; then
    echo -e "${GREEN}Download complete. Starting installation...${NC}"
    echo ""
    bash "$INSTALLER_PATH" "$@" "${INSTALLER_ARGS[@]}"
else
    echo ""
    echo -e "${RED}Error: Failed to download the installer.${NC}"
    echo "Please check your internet connection and try again."
    echo ""
    echo "You can also try running this command:"
    echo "  curl -fsSL $INSTALLER_URL | bash -s -- ${INSTALLER_ARGS[*]}"
    exit 1
fi
