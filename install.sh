#!/bin/sh
# Install Lightbox Photo Viewer on Debian (12 "bookworm" or newer).
#
#   ./install.sh            install for the current user (~/.local)
#   ./install.sh --system   install for everyone (/usr/local, needs sudo)
#   ./install.sh --no-deps  skip installing Debian packages
set -e

MODE=user
DEPS=1
for arg in "$@"; do
    case "$arg" in
        --system) MODE=system ;;
        --no-deps) DEPS=0 ;;
        -h|--help) sed -n '2,7p' "$0"; exit 0 ;;
        *) echo "Unknown option: $arg" >&2; exit 2 ;;
    esac
done

SRC=$(cd "$(dirname "$0")" && pwd)
PACKAGES="python3 python3-gi python3-gi-cairo gir1.2-gtk-3.0 gir1.2-gexiv2-0.10 python3-pil libraw-bin"

if [ "$(id -u)" -eq 0 ]; then SUDO=""; else SUDO="sudo"; fi

if [ "$DEPS" -eq 1 ]; then
    MISSING=""
    for p in $PACKAGES; do
        dpkg -s "$p" >/dev/null 2>&1 || MISSING="$MISSING $p"
    done
    if [ -n "$MISSING" ]; then
        echo "Installing the Debian packages Lightbox needs:$MISSING"
        $SUDO apt-get install -y $MISSING
    else
        echo "All needed Debian packages are already installed."
    fi
fi

if [ "$MODE" = system ]; then
    DATA=/usr/local/share/lightbox-photo-viewer
    BIN=/usr/local/bin
    APPS=/usr/local/share/applications
    RUN="$SUDO"
else
    DATA="$HOME/.local/share/lightbox-photo-viewer"
    BIN="$HOME/.local/bin"
    APPS="$HOME/.local/share/applications"
    RUN=""
fi

$RUN mkdir -p "$DATA" "$BIN" "$APPS"
$RUN rm -rf "$DATA/lightbox"
$RUN cp -r "$SRC/lightbox" "$DATA/"
$RUN find "$DATA/lightbox" -name __pycache__ -type d -prune -exec rm -rf {} +
$RUN install -m 755 "$SRC/bin/lightbox-photo-viewer" "$BIN/lightbox-photo-viewer"
sed "s|^Exec=.*|Exec=$BIN/lightbox-photo-viewer %f|" "$SRC/data/lightbox-photo-viewer.desktop" \
    | $RUN tee "$APPS/lightbox-photo-viewer.desktop" >/dev/null
command -v update-desktop-database >/dev/null 2>&1 && $RUN update-desktop-database "$APPS" || true

echo
echo "Lightbox Photo Viewer is installed."
echo "Start it from the Applications menu (Graphics > Lightbox Photo Viewer),"
echo "or run: $BIN/lightbox-photo-viewer"
