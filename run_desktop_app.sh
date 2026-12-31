#!/bin/bash
# Launch script for PGVectorRAGIndexer Desktop Application

echo "=========================================="
echo "PGVectorRAGIndexer Desktop App"
echo "=========================================="
echo ""

# Check if virtual environment exists
if [ ! -d "venv" ]; then
    echo "Virtual environment not found. Creating..."
    python3 -m venv venv
fi

# Activate virtual environment
source venv/bin/activate

# Check if PySide6 is installed
# (find_spec, not import: an import also fails when a system library is
# missing, and reinstalling the Python packages doesn't fix that)
if ! python -c "import sys; from importlib.util import find_spec as f; sys.exit(not (f('PySide6') and f('qtawesome')))"; then
    echo "Installing desktop app dependencies..."
    # The installer's environment is made with uv and has no pip of its own.
    # A bare "pip" would then install into the system Python instead.
    if python -m pip --version >/dev/null 2>&1; then
        python -m pip install -r requirements-desktop.txt
    else
        PATH="$PWD/bin:$HOME/.local/bin:$PATH" uv pip install -p venv/bin/python -r requirements-desktop.txt
    fi
fi

if [ "$(uname -s)" = "Linux" ] && ! PATH="$PATH:/sbin:/usr/sbin" ldconfig -p 2>/dev/null | grep -q 'libxcb-cursor\.so\.0'; then
    echo "If no window opens, a system library is missing. Install it with:"
    echo "  Ubuntu/Debian: sudo apt install libxcb-cursor0"
    echo "  Fedora:        sudo dnf install xcb-util-cursor"
fi

echo "Starting desktop application..."
python -m desktop_app.main
