#!/usr/bin/env bash
# Install system dependencies for builds and camera acceptance on Debian and Ubuntu.
set -euo pipefail

packages=(
    build-essential
    cmake
    linux-libc-dev
    python3
    python3-dev
    python3-venv
    usbutils
    v4l-utils
    ffmpeg
)

case "${1:-}" in
    --help|-h)
        printf 'Usage: bash scripts/setup_host.sh [--list]\n'
        printf 'Install Debian/Ubuntu build and hardware acceptance packages.\n'
        printf 'Pass --list to print the package names without installing.\n'
        exit 0
        ;;
    --list)
        printf '%s\n' "${packages[@]}"
        exit 0
        ;;
    "")
        ;;
    *)
        printf 'Unknown option: %s\n' "$1" >&2
        exit 2
        ;;
esac

if [[ ! -r /etc/os-release ]]; then
    printf 'Cannot identify the operating system. Use --list for the package names.\n' >&2
    exit 1
fi

source /etc/os-release
case "${ID:-}" in
    debian|ubuntu)
        ;;
    *)
        printf 'Unsupported host: %s. Use --list for the package names.\n' "${ID:-unknown}" >&2
        exit 1
        ;;
esac

privilege=()
if (( EUID != 0 )); then
    if ! command -v sudo >/dev/null; then
        printf 'System package installation requires root or sudo.\n' >&2
        exit 1
    fi
    privilege=(sudo)
fi

"${privilege[@]}" apt-get update
"${privilege[@]}" apt-get install --no-install-recommends "${packages[@]}"

if ! python3 -c 'import sys; raise SystemExit(sys.version_info < (3, 11))'; then
    printf 'libAVForge requires Python 3.11 or newer. Use a supported Python for the virtual environment.\n' >&2
    exit 1
fi
