#!/bin/sh
# Remove Lightbox Photo Viewer. Your photos and .xmp files are never touched.
#
#   ./uninstall.sh            remove the per-user install
#   ./uninstall.sh --system   remove the /usr/local install (needs sudo)
#   ./uninstall.sh --purge    also remove your Lightbox settings
set -e

MODE=user
PURGE=0
for arg in "$@"; do
    case "$arg" in
        --system) MODE=system ;;
        --purge) PURGE=1 ;;
        -h|--help) sed -n '2,6p' "$0"; exit 0 ;;
        *) echo "Unknown option: $arg" >&2; exit 2 ;;
    esac
done

if [ "$(id -u)" -eq 0 ]; then SUDO=""; else SUDO="sudo"; fi

if [ "$MODE" = system ]; then
    $SUDO rm -rf /usr/local/share/lightbox-photo-viewer
    $SUDO rm -f /usr/local/bin/lightbox-photo-viewer \
        /usr/local/share/applications/lightbox-photo-viewer.desktop
else
    rm -rf "$HOME/.local/share/lightbox-photo-viewer"
    rm -f "$HOME/.local/bin/lightbox-photo-viewer" \
        "$HOME/.local/share/applications/lightbox-photo-viewer.desktop"
fi
if [ "$PURGE" -eq 1 ]; then
    rm -rf "${XDG_CONFIG_HOME:-$HOME/.config}/lightbox-photo-viewer"
    rm -rf "${XDG_CACHE_HOME:-$HOME/.cache}/lightbox-photo-viewer"
fi
echo "Lightbox Photo Viewer has been removed."
