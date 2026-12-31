#!/bin/bash
# PGVectorRAGIndexer One-Click Installer (macOS/Linux)
# Fully automatic installation with progress UI
#
# Usage:
#   curl -fsSL https://raw.githubusercontent.com/valginer0/PGVectorRAGIndexer/main/installer.sh | bash
#
# Or download and run:
#   chmod +x installer.sh && ./installer.sh

set -e

# ============================================================================
# CONFIGURATION
# ============================================================================

GITHUB_REPO="valginer0/PGVectorRAGIndexer"
BRANCH="main"
RELEASE_TAG=""
RELEASE_VERSION=""
INSTALL_DIR="$HOME/PGVectorRAGIndexer"
CHANNEL="prod"
DRY_RUN=false
NO_RUN=false
SUDO_KEEPER=""

# Parse arguments
while [[ $# -gt 0 ]]; do
    case $1 in
        --channel) CHANNEL="$2"; shift 2 ;;
        --install-dir) INSTALL_DIR="$2"; shift 2 ;;
        --branch) BRANCH="$2"; shift 2 ;;
        --release-tag) RELEASE_TAG="${2:?--release-tag requires a version tag}"; shift 2 ;;
        --dry-run) DRY_RUN=true; shift ;;
        --no-run) NO_RUN=true; shift ;;
        --help) echo "Usage: installer.sh [--dry-run] [--no-run] [--channel prod|dev] [--install-dir DIR] [--branch REF | --release-tag vX.Y.Z]"; exit 0 ;;
        *) echo "Unknown option: $1"; exit 1 ;;
    esac
done

if [[ -n "$RELEASE_TAG" ]]; then
    if [[ ! "$RELEASE_TAG" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ || "$CHANNEL" != "prod" ]]; then
        echo "A versioned installer requires a vX.Y.Z release tag and the prod channel." >&2
        exit 1
    fi
    BRANCH="$RELEASE_TAG"
    RELEASE_VERSION="${RELEASE_TAG#v}"
    export APP_IMAGE="ghcr.io/valginer0/pgvectorragindexer:$RELEASE_VERSION"
fi

# ============================================================================
# UI HELPER FUNCTIONS
# ============================================================================

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
GRAY='\033[0;90m'
NC='\033[0m'

CURRENT_STEP=0
TOTAL_STEPS=6

show_banner() {
    clear 2>/dev/null || true
    echo ""
    echo -e "${CYAN}  =============================================================${NC}"
    echo -e "${CYAN}  |                                                           |${NC}"
    echo -e "${CYAN}  |         PGVectorRAGIndexer - One-Click Installer          |${NC}"
    echo -e "${CYAN}  |                                                           |${NC}"
    echo -e "${CYAN}  =============================================================${NC}"
    echo ""
}

show_step() {
    CURRENT_STEP=$1
    local message="$2"
    local time_est="$3"
    
    local percent=$((CURRENT_STEP * 100 / TOTAL_STEPS))
    local filled=$((CURRENT_STEP * 40 / TOTAL_STEPS))
    local empty=$((40 - filled))
    local bar=$(printf '%*s' "$filled" '' | tr ' ' '#')$(printf '%*s' "$empty" '' | tr ' ' '-')
    
    echo ""
    echo -e "${YELLOW}  Step $CURRENT_STEP of $TOTAL_STEPS: $message${NC}"
    if [ -n "$time_est" ]; then
        echo -e "${GRAY}  Estimated time: $time_est${NC}"
    fi
    echo -e "${CYAN}  [$bar] $percent%${NC}"
    echo ""
}

spinner() {
    local pid=$1
    local message="$2"
    local spin_chars='|/-\'
    local i=0
    
    while kill -0 $pid 2>/dev/null; do
        i=$(( (i+1) % 4 ))
        printf "\r  ${GRAY}${spin_chars:$i:1} $message...${NC}   "
        sleep 0.1
    done
    printf "\r                                                              \r"
}

run_with_spinner() {
    local message="$1"
    shift
    
    # Run command in background
    "$@" >/dev/null 2>&1 &
    local pid=$!
    
    # Show spinner while running
    spinner $pid "$message"
    
    # Wait for completion and get exit code
    wait $pid
    return $?
}

show_success() {
    echo -e "  ${GREEN}[OK]${NC} $1"
}

show_warning() {
    echo -e "  ${YELLOW}[!]${NC} $1"
}

show_error() {
    echo -e "  ${RED}[X]${NC} $1"
}

show_info() {
    echo -e "  ${CYAN}[i]${NC} $1"
}

# ============================================================================
# PREREQUISITE DETECTION AND INSTALLATION
# ============================================================================

detect_os() {
    if [[ "$OSTYPE" == "darwin"* ]]; then
        OS_TYPE="macos"
        MACOS_VERSION=$(sw_vers -productVersion 2>/dev/null || echo "unknown")
        show_info "Detected: macOS $MACOS_VERSION"
    elif [[ "$OSTYPE" == "linux-gnu"* ]]; then
        OS_TYPE="linux"
        if [ -f /etc/os-release ]; then
            . /etc/os-release
            show_info "Detected: $NAME $VERSION_ID"
        else
            show_info "Detected: Linux"
        fi
    else
        OS_TYPE="unknown"
        show_warning "Unknown OS: $OSTYPE"
    fi
}

check_homebrew() {
    if command -v brew &>/dev/null; then
        return 0
    fi
    return 1
}

# Ask for the password here, where the question can be seen, and keep the
# answer valid: Homebrew runs without a terminal and can't ask by itself.
ask_for_password() {
    if ! sudo -n true 2>/dev/null; then
        show_info "Type the password you use to log in to this computer, then press Enter."
        show_info "Nothing appears on the screen while you type."
        if ! sudo -v; then
            show_error "The password was not accepted, or this user is not an administrator"
            return 1
        fi
    fi
    if [[ -z "$SUDO_KEEPER" ]]; then
        while kill -0 $$ 2>/dev/null && sudo -n -v; do sleep 30; done >/dev/null 2>&1 &
        SUDO_KEEPER=$!
    fi
}

install_homebrew() {
    show_info "Installing Homebrew (package manager)..."
    ask_for_password || return 1
    local log
    log=$(mktemp "${TMPDIR:-/tmp}/ragvault-homebrew.XXXXXX")
    NONINTERACTIVE=1 /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)" </dev/null >"$log" 2>&1 &
    local pid=$!
    spinner $pid "Installing Homebrew and Apple's command line tools (5 to 15 minutes)"
    wait $pid || true
    
    # Add Homebrew to PATH for this session
    if [[ "$OS_TYPE" == "macos" ]]; then
        eval "$(/opt/homebrew/bin/brew shellenv 2>/dev/null || /usr/local/bin/brew shellenv 2>/dev/null)"
    else
        eval "$(/home/linuxbrew/.linuxbrew/bin/brew shellenv 2>/dev/null)"
    fi
    
    if check_homebrew; then
        show_success "Homebrew installed"
        rm -f "$log"
        return 0
    else
        show_error "Homebrew installation failed. It reported:"
        tail -n 5 "$log" | sed 's/^/      /'
        show_info "Full report: $log"
        return 1
    fi
}

check_python() {
    if command -v python3 &>/dev/null; then
        PYTHON_CMD="python3"
        return 0
    elif command -v python &>/dev/null; then
        PYTHON_CMD="python"
        return 0
    fi
    return 1
}

install_python() {
    if check_python; then
        local version=$($PYTHON_CMD --version 2>&1)
        show_success "Python already installed: $version"
        return 0
    fi
    
    if [[ "$OS_TYPE" == "macos" ]]; then
        if check_homebrew; then
            run_with_spinner "Installing Python" brew install python3
            if check_python; then
                show_success "Python installed via Homebrew"
                return 0
            fi
        fi
    elif [[ "$OS_TYPE" == "linux" ]]; then
        if command -v apt-get &>/dev/null; then
            run_with_spinner "Installing Python" sudo apt-get install -y python3 python3-venv python3-pip
        elif command -v dnf &>/dev/null; then
            run_with_spinner "Installing Python" sudo dnf install -y python3 python3-pip
        elif check_homebrew; then
            run_with_spinner "Installing Python" brew install python3
        fi
        
        if check_python; then
            show_success "Python installed"
            return 0
        fi
    fi
    
    show_error "Python installation failed"
    show_info "Please install Python 3.10+ manually"
    return 1
}

check_git() {
    command -v git &>/dev/null
}

install_git() {
    if check_git; then
        local version=$(git --version 2>&1)
        show_success "Git already installed: $version"
        return 0
    fi
    
    if [[ "$OS_TYPE" == "macos" ]]; then
        # Try xcode-select first
        run_with_spinner "Installing Git (Xcode tools)" xcode-select --install 2>/dev/null || true
        sleep 2
        if check_git; then
            show_success "Git installed via Xcode tools"
            return 0
        fi
        
        if check_homebrew; then
            run_with_spinner "Installing Git" brew install git
        fi
    elif [[ "$OS_TYPE" == "linux" ]]; then
        if command -v apt-get &>/dev/null; then
            run_with_spinner "Installing Git" sudo apt-get install -y git
        elif command -v dnf &>/dev/null; then
            run_with_spinner "Installing Git" sudo dnf install -y git
        elif check_homebrew; then
            run_with_spinner "Installing Git" brew install git
        fi
    fi
    
    if check_git; then
        show_success "Git installed"
        return 0
    fi
    
    show_error "Git installation failed"
    return 1
}

check_docker() {
    command -v docker &>/dev/null && docker ps >/dev/null 2>&1
}

install_docker() {
    if check_docker; then
        local version=$(docker --version 2>&1)
        show_success "Docker already running: $version"
        return 0
    fi
    
    if command -v docker &>/dev/null; then
        if [[ "$OS_TYPE" == "linux" ]]; then
            show_warning "Docker is installed, but this user can't reach it"
            show_info "Start it:             sudo systemctl start docker"
            show_info "Allow your user:      sudo usermod -aG docker $USER  (then log out and in)"
            show_info "Then run the installer again"
            return 1
        fi
        show_warning "Docker installed but not running"
        show_info "Please start Docker Desktop and run the installer again"
        return 1
    fi
    
    if [[ "$OS_TYPE" == "macos" ]]; then
        if check_homebrew; then
            show_info "Installing Docker Desktop via Homebrew..."
            # Shown as it runs, without a spinner: Homebrew drops the saved
            # password and asks for it again near the end of this step.
            show_info "This takes a few minutes. When it asks for a password, type the one you"
            show_info "use to log in to this computer. Nothing appears while you type."
            if ! brew install --cask docker-desktop; then
                show_error "Docker Desktop could not be installed"
                show_info "Install it from https://docs.docker.com/get-docker/ and run this installer again"
                return 1
            fi
            show_warning "Docker Desktop installed - please start it from Applications"
            show_info "After Docker starts, run this installer again"
            return 1
        fi
    elif [[ "$OS_TYPE" == "linux" ]]; then
        show_info "For Linux, please install Docker manually:"
        show_info "  https://docs.docker.com/engine/install/"
        return 1
    fi
    
    show_error "Docker installation requires manual setup"
    show_info "Install from: https://docs.docker.com/get-docker/"
    return 1
}

# Qt can't open a window on X11 without this library, and a standard Ubuntu
# desktop (24.04 and 26.04) doesn't include it.
has_qt_library() {
    PATH="$PATH:/sbin:/usr/sbin" ldconfig -p 2>/dev/null | grep -q 'libxcb-cursor\.so\.0'
}

install_qt_library() {
    if [[ "$OS_TYPE" != "linux" ]] || has_qt_library; then
        return 0
    fi

    show_info "Installing a system library the desktop app needs (asks for your password)"
    if command -v apt-get &>/dev/null; then
        sudo apt-get install -y libxcb-cursor0 >/dev/null || true
    elif command -v dnf &>/dev/null; then
        sudo dnf install -y xcb-util-cursor >/dev/null || true
    fi

    if has_qt_library; then
        show_success "System library installed"
    else
        show_warning "Could not install the library. If the app doesn't open, run:"
        show_info "  Ubuntu/Debian: sudo apt install libxcb-cursor0"
        show_info "  Fedora:        sudo dnf install xcb-util-cursor"
    fi
}

# ============================================================================
# APPLICATION SETUP
# ============================================================================

setup_application() {
    local repo_url="https://github.com/$GITHUB_REPO.git"
    local pid
    if [ -d "$INSTALL_DIR/.git" ]; then
        if [[ -n "$RELEASE_TAG" ]]; then
            if ! git -C "$INSTALL_DIR" diff --quiet HEAD --; then
                show_error "The existing checkout has tracked changes. Use a clean checkout or a new install directory."
                return 1
            fi
            (cd "$INSTALL_DIR" &&
                git fetch --no-tags "$repo_url" "refs/tags/$RELEASE_TAG" &&
                git checkout --detach FETCH_HEAD) >/dev/null &
        else
            # If the branch history was rewritten, take the published state.
            (cd "$INSTALL_DIR" && git reset --hard HEAD &&
                { git pull --ff-only origin "$BRANCH" ||
                    { git fetch origin "$BRANCH" && git reset --hard FETCH_HEAD; }; }) >/dev/null 2>&1 &
        fi
        pid=$!
        spinner "$pid" "Updating repository"
        wait "$pid" || return 1
    else
        if [[ -z "$RELEASE_TAG" && -d "$INSTALL_DIR" ]]; then
            rm -rf "$INSTALL_DIR"
        fi
        git clone --branch "$BRANCH" "$repo_url" "$INSTALL_DIR" >/dev/null &
        pid=$!
        spinner "$pid" "Cloning repository"
        wait "$pid" || return 1

        if [[ -n "$RELEASE_TAG" ]]; then
            # A branch can share the tag's name. Require the actual tag checkout.
            local tag_commit
            if ! tag_commit=$(git -C "$INSTALL_DIR" rev-parse --verify "refs/tags/$RELEASE_TAG^{commit}") ||
                [[ "$(git -C "$INSTALL_DIR" rev-parse HEAD)" != "$tag_commit" ]]; then
                show_error "The cloned checkout does not match release tag $RELEASE_TAG."
                return 1
            fi
        fi
    fi
    
    if [ ! -d "$INSTALL_DIR" ]; then
        show_error "Failed to clone repository"
        return 1
    fi
    if [[ -n "$RELEASE_TAG" && "$(cat "$INSTALL_DIR/VERSION")" != "$RELEASE_VERSION" ]]; then
        show_error "The checkout's VERSION does not match $RELEASE_TAG."
        return 1
    fi
    show_success "Repository ready"
    
    cd "$INSTALL_DIR"
    
    # Download uv for dependency management (no sudo required)
    if ! command -v uv &>/dev/null; then
        export UV_INSTALL_DIR="$INSTALL_DIR/bin"
        mkdir -p "$UV_INSTALL_DIR"
        curl -LsSf https://astral.sh/uv/install.sh | sh >/dev/null 2>&1
        export PATH="$UV_INSTALL_DIR:$HOME/.local/bin:$PATH"
    fi

    # Create virtual environment using uv
    if [ ! -d "venv" ]; then
        # uv venv creates a venv compliant with standard python
        # The app needs Python 3.10. The one in Apple's command line tools is
        # 3.9, so say so: uv then downloads a newer one if there is none.
        uv venv --python '>=3.10' venv >/dev/null 2>&1 &
        local pid=$!
        spinner $pid "Creating virtual environment via uv"
        wait $pid
    fi
    
    source venv/bin/activate
    show_success "Virtual environment ready"
    
    # Install dependencies using uv (much faster)
    # Target venv explicitly to ensure correct environment
    uv pip install -p venv/bin/python -q -r requirements-desktop.txt >/dev/null 2>&1 &
    pid=$!
    spinner $pid "Installing Python dependencies with uv"
    wait $pid
    if [ $? -ne 0 ]; then
        show_error "Failed to install dependencies with uv"
        show_info "Trying with standard pip (slower but reliable)..."
        $PYTHON_CMD -m pip install -r requirements-desktop.txt >/dev/null 2>&1 &
        pid=$!
        spinner $pid "Installing dependencies (fallback)"
        wait $pid
        if [ $? -ne 0 ]; then
            show_error "Dependency installation failed"
            return 1
        fi
    fi
    show_success "Dependencies installed"
    
    # Pull Docker images if Docker is available
    if check_docker && [ -f "./manage.sh" ]; then
        chmod +x ./manage.sh
        local update_args=(update "$CHANNEL")
        if [[ -n "$RELEASE_VERSION" ]]; then
            update_args+=(--version "$RELEASE_VERSION")
        fi
        ./manage.sh "${update_args[@]}" >/dev/null 2>&1 &
        pid=$!
        spinner "$pid" "Pulling Docker images"
        wait "$pid" || return 1
        show_success "Docker containers ready"
    fi
    
    return 0
}


# ============================================================================
# MAIN INSTALLATION FLOW
# ============================================================================

main() {
    show_banner
    
    # Handle dry-run mode
    if [[ "$DRY_RUN" == "true" ]]; then
        echo -e "  ${YELLOW}=== DRY RUN MODE ===${NC}"
        echo -e "  ${GRAY}Showing what would happen without actually installing.${NC}"
        echo ""
        detect_os
        echo ""
        echo -e "  ${CYAN}Would check/install:${NC}"
        echo -e "    - Python 3.10+"
        echo -e "    - Git"
        echo -e "    - Docker"
        echo ""
        echo -e "  ${CYAN}Would install to:${NC} $INSTALL_DIR"
        if [[ -n "$RELEASE_TAG" ]]; then
            echo "    Release source: $RELEASE_TAG"
            echo "    Backend image: $APP_IMAGE"
        fi
        echo ""
        echo -e "  ${CYAN}Prerequisites status:${NC}"
        echo -e "    Python: $(command -v python3 >/dev/null && python3 --version 2>&1 || echo 'NOT FOUND - will install')"
        echo -e "    Git:    $(command -v git >/dev/null && git --version 2>&1 | head -1 || echo 'NOT FOUND - will install')"
        echo -e "    Docker: $(docker ps >/dev/null 2>&1 && docker --version 2>&1 | head -1 || echo 'NOT RUNNING - will prompt')"
        echo ""
        echo -e "  ${GREEN}Run without --dry-run to proceed with installation.${NC}"
        exit 0
    fi
    
    # Step 1: Detect OS
    show_step 1 "Detecting system" "~10 seconds"
    detect_os
    
    # Step 2: Check/Install Homebrew (macOS only)
    show_step 2 "Checking package manager" "~1 minute, up to 15 if Homebrew is missing"
    if [[ "$OS_TYPE" == "macos" ]]; then
        if ! check_homebrew; then
            show_info "Homebrew not found - will install"
            if ! install_homebrew; then
                show_error "Cannot proceed without Homebrew on macOS"
                exit 1
            fi
        else
            show_success "Homebrew available"
        fi
    else
        show_success "Using system package manager"
    fi
    
    # Step 3: Install Python
    show_step 3 "Installing Python" "~2 minutes"
    if ! install_python; then
        exit 1
    fi
    
    # Step 4: Install Git
    show_step 4 "Installing Git" "~1 minute"
    if ! install_git; then
        exit 1
    fi
    
    # Step 5: Check Docker
    show_step 5 "Checking Docker" "~1 minute"
    if ! install_docker; then
        show_warning "Continuing without Docker. On this computer, search needs Docker."
        show_warning "Without it, the app can only connect to a RagVault server elsewhere."
    fi
    
    # Step 6: Setup application
    show_step 6 "Setting up application" "~3 minutes"
    if ! setup_application; then
        show_error "Application setup failed"
        exit 1
    fi
    install_qt_library
    
    # Complete!
    echo ""
    echo -e "${GREEN}  =============================================================${NC}"
    echo -e "${GREEN}  |                  INSTALLATION COMPLETE!                   |${NC}"
    echo -e "${GREEN}  =============================================================${NC}"
    echo ""
    echo -e "  ${CYAN}Starting PGVectorRAGIndexer...${NC}"
    echo ""
    echo -e "  ${GRAY}To run again later:${NC}"
    echo -e "    cd $INSTALL_DIR && ./run_desktop_app.sh"
    echo ""
    echo -e "  ${GRAY}To uninstall:${NC}"
    echo -e "    cd $INSTALL_DIR && docker compose down && cd ~ && rm -rf $INSTALL_DIR"
    echo -e "    (your indexed data stays in Docker; add -v after \"down\" to delete it too)"
    echo ""
    
    if [[ -n "$SUDO_KEEPER" ]]; then
        kill "$SUDO_KEEPER" 2>/dev/null || true
    fi

    # Launch the app
    if [[ "$NO_RUN" != "true" ]]; then
        cd "$INSTALL_DIR"
        source venv/bin/activate
        $PYTHON_CMD -m desktop_app.main
    fi
}

# Handle Ctrl+C
trap 'echo ""; echo -e "  ${YELLOW}[!] Installation interrupted${NC}"; exit 1' INT

# Run main
main
