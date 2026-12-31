#!/bin/bash
# Bootstrap script for PGVectorRAGIndexer Desktop App (macOS/Linux)
# Downloads and sets up the desktop app from GitHub
#
# Usage:
#   curl -fsSL https://raw.githubusercontent.com/valginer0/PGVectorRAGIndexer/main/bootstrap_desktop_app.sh | bash
#
# Or with options:
#   curl -fsSL ... | bash -s -- --channel dev --install-dir ~/MyApps/PGVectorRAGIndexer
#
# For remote-only clients (no Docker needed):
#   curl -fsSL ... | bash -s -- --remote-backend http://your-server:8000

set -e

# Default values
GITHUB_REPO="valginer0/PGVectorRAGIndexer"
BRANCH="main"
INSTALL_DIR="$HOME/PGVectorRAGIndexer"
CHANNEL="prod"
REMOTE_BACKEND=""

# Parse arguments
while [[ $# -gt 0 ]]; do
    case $1 in
        --channel)
            CHANNEL="$2"
            shift 2
            ;;
        --install-dir)
            INSTALL_DIR="$2"
            shift 2
            ;;
        --branch)
            BRANCH="$2"
            shift 2
            ;;
        --remote-backend)
            REMOTE_BACKEND="$2"
            shift 2
            ;;
        *)
            echo "Unknown option: $1"
            exit 1
            ;;
    esac
done

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
NC='\033[0m' # No Color

echo -e "${CYAN}==========================================${NC}"
echo -e "${CYAN}PGVectorRAGIndexer Desktop App Installer${NC}"
echo -e "${CYAN}==========================================${NC}"
echo ""

# Detect OS
OS_TYPE="unknown"
if [[ "$OSTYPE" == "darwin"* ]]; then
    OS_TYPE="macos"
    # Detect macOS version for Catalina compatibility
    MACOS_VERSION=$(sw_vers -productVersion 2>/dev/null || echo "unknown")
    MACOS_MAJOR=$(echo "$MACOS_VERSION" | cut -d. -f1)
    echo -e "Detected: ${GREEN}macOS $MACOS_VERSION${NC}"
    
    # Check if Catalina (10.15) or earlier
    if [[ "$MACOS_MAJOR" == "10" ]]; then
        MACOS_MINOR=$(echo "$MACOS_VERSION" | cut -d. -f2)
        if [[ "$MACOS_MINOR" -le "15" ]]; then
            echo -e "${YELLOW}Note: Catalina detected - will use compatible PySide6 version${NC}"
            USE_CATALINA_REQUIREMENTS=true
        fi
    fi
elif [[ "$OSTYPE" == "linux-gnu"* ]]; then
    OS_TYPE="linux"
    echo -e "Detected: ${GREEN}Linux${NC}"
else
    echo -e "${YELLOW}Warning: Unknown OS type: $OSTYPE${NC}"
fi

echo ""

# Check Python
if command -v python3 &> /dev/null; then
    PYTHON_CMD="python3"
    PYTHON_VERSION=$($PYTHON_CMD --version 2>&1)
    echo -e "✓ Found: ${GREEN}$PYTHON_VERSION${NC}"
elif command -v python &> /dev/null; then
    PYTHON_CMD="python"
    PYTHON_VERSION=$($PYTHON_CMD --version 2>&1)
    echo -e "✓ Found: ${GREEN}$PYTHON_VERSION${NC}"
else
    echo -e "${RED}✗ ERROR: Python is not installed${NC}"
    echo -e "${YELLOW}  Please install Python 3.10+ from https://www.python.org/downloads/${NC}"
    exit 1
fi

# Apple's command line tools bring 3.9, which the app can't run on
if ! $PYTHON_CMD -c 'import sys; sys.exit(sys.version_info < (3, 10))'; then
    echo -e "${RED}✗ ERROR: The app needs Python 3.10 or newer${NC}"
    echo -e "${YELLOW}  Please install it from https://www.python.org/downloads/ and run this command again${NC}"
    exit 1
fi

# Check Git
if command -v git &> /dev/null; then
    GIT_VERSION=$(git --version 2>&1)
    echo -e "✓ Found: ${GREEN}$GIT_VERSION${NC}"
else
    echo -e "${RED}✗ ERROR: Git is not installed${NC}"
    echo -e "${YELLOW}  Please install Git:${NC}"
    echo -e "${YELLOW}    macOS: xcode-select --install${NC}"
    echo -e "${YELLOW}    Linux: sudo apt install git${NC}"
    exit 1
fi

# Check Docker (optional — not needed for remote-only clients)
if [ -n "$REMOTE_BACKEND" ]; then
    echo -e "${GREEN}✓ Remote backend mode — Docker not required${NC}"
    echo -e "  Server URL: ${CYAN}$REMOTE_BACKEND${NC}"
elif command -v docker &> /dev/null; then
    DOCKER_VERSION=$(docker --version 2>&1)
    echo -e "✓ Found: ${GREEN}$DOCKER_VERSION${NC}"
else
    echo -e "${YELLOW}⚠ Docker not found (optional - needed for local database backend)${NC}"
    echo -e "${YELLOW}  Install from: https://docs.docker.com/get-docker/${NC}"
    echo -e "${YELLOW}  Or use --remote-backend URL to connect to a remote server${NC}"
fi

echo ""

# Clone or update repository
if [ -d "$INSTALL_DIR" ]; then
    if [ -d "$INSTALL_DIR/.git" ]; then
        echo -e "${YELLOW}Updating existing installation at: $INSTALL_DIR${NC}"
        cd "$INSTALL_DIR"
        
        # Reset any local changes and pull
        git reset --hard HEAD 2>/dev/null || true
        # If the branch history was rewritten, take the published state. Re-cloning
        # is the last resort, because it deletes the user's files in this folder.
        if ! git pull --ff-only origin "$BRANCH" &&
           ! { git fetch origin "$BRANCH" && git reset --hard FETCH_HEAD; }; then
            echo -e "${YELLOW}Pull failed, removing and re-cloning...${NC}"
            cd ..
            rm -rf "$INSTALL_DIR"
            git clone "https://github.com/$GITHUB_REPO.git" "$INSTALL_DIR"
            cd "$INSTALL_DIR"
        fi
    else
        echo -e "${YELLOW}Removing incomplete installation at: $INSTALL_DIR${NC}"
        rm -rf "$INSTALL_DIR"
        echo -e "${YELLOW}Installing to: $INSTALL_DIR${NC}"
        git clone "https://github.com/$GITHUB_REPO.git" "$INSTALL_DIR"
        cd "$INSTALL_DIR"
    fi
else
    echo -e "${YELLOW}Installing to: $INSTALL_DIR${NC}"
    git clone "https://github.com/$GITHUB_REPO.git" "$INSTALL_DIR"
    cd "$INSTALL_DIR"
fi

echo ""

# Create virtual environment if needed
VENV_DIR="venv"
if [ ! -d "$VENV_DIR" ]; then
    echo -e "${YELLOW}Creating virtual environment...${NC}"
    
    # Use --without-pip to avoid ensurepip dependency (works on all systems)
    $PYTHON_CMD -m venv --without-pip "$VENV_DIR"
    
    # Activate and install pip manually via get-pip.py
    source "$VENV_DIR/bin/activate"
    echo -e "${YELLOW}Installing pip...${NC}"
    curl -fsSL https://bootstrap.pypa.io/get-pip.py -o /tmp/get-pip.py
    $PYTHON_CMD /tmp/get-pip.py --quiet
    rm -f /tmp/get-pip.py
else
    # Just activate existing venv
    source "$VENV_DIR/bin/activate"
fi

# Determine which requirements file to use
if [ "$USE_CATALINA_REQUIREMENTS" = true ] && [ -f "requirements-desktop-catalina.txt" ]; then
    REQUIREMENTS_FILE="requirements-desktop-catalina.txt"
    echo -e "${YELLOW}Installing Catalina-compatible dependencies...${NC}"
else
    REQUIREMENTS_FILE="requirements-desktop.txt"
    echo -e "${YELLOW}Installing dependencies...${NC}"
fi

pip install -q --upgrade pip
pip install -q -r "$REQUIREMENTS_FILE"

echo ""

# Update Docker containers if manage.sh exists and docker is available (skip in remote mode)
if [ -z "$REMOTE_BACKEND" ] && [ -f "./manage.sh" ] && command -v docker &> /dev/null; then
    echo -e "${YELLOW}Updating Docker containers (channel: $CHANNEL)...${NC}"
    chmod +x ./manage.sh
    ./manage.sh update "$CHANNEL" || echo -e "${YELLOW}Docker update skipped (containers may need manual setup)${NC}"
    echo ""
fi

# Pre-seed remote backend configuration if --remote-backend was provided
if [ -n "$REMOTE_BACKEND" ]; then
    echo -e "${YELLOW}Configuring remote backend: $REMOTE_BACKEND${NC}"
    $PYTHON_CMD -c "
import sys, os
sys.path.insert(0, '.')
from desktop_app.utils import app_config
app_config.set_backend_mode(app_config.BACKEND_MODE_REMOTE)
app_config.set_backend_url('$REMOTE_BACKEND')
print('  ✓ Remote backend configured')
print('  Note: You will need to enter your API key in the Settings tab')
" 2>/dev/null || echo -e "${YELLOW}  ⚠ Could not pre-seed config. Set remote backend in Settings tab.${NC}"
    echo ""
fi

echo -e "${GREEN}==========================================${NC}"
echo -e "${GREEN}Installation Complete!${NC}"
echo -e "${GREEN}==========================================${NC}"
echo ""
if [ -n "$REMOTE_BACKEND" ]; then
    echo -e "${CYAN}Remote backend: $REMOTE_BACKEND${NC}"
    echo -e "${CYAN}Open Settings tab to enter your API key.${NC}"
    echo ""
fi
echo -e "${CYAN}To run the desktop app:${NC}"
echo -e "  cd $INSTALL_DIR"
echo -e "  source venv/bin/activate"
echo -e "  python -m desktop_app.main"
echo ""
echo -e "${CYAN}Or use the shortcut:${NC}"
echo -e "  cd $INSTALL_DIR"
echo -e "  ./run_desktop_app.sh"
echo ""

# Auto-start the desktop app
echo -e "${GREEN}Starting desktop app...${NC}"
$PYTHON_CMD -m desktop_app.main
