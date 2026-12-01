#!/bin/sh
# Build a Debian package: sh packaging/build-deb.sh  ->  dist/lightbox-photo-viewer_<version>_all.deb
set -e
SRC=$(cd "$(dirname "$0")/.." && pwd)
VERSION=$(sed -n 's/^VERSION = "\(.*\)"/\1/p' "$SRC/lightbox/__init__.py")
NAME=lightbox-photo-viewer
STAGE=$(mktemp -d)
ROOT="$STAGE/${NAME}_${VERSION}_all"
trap 'rm -rf "$STAGE"' EXIT

mkdir -p "$ROOT/DEBIAN" "$ROOT/usr/bin" "$ROOT/usr/share/$NAME" \
    "$ROOT/usr/share/applications" "$ROOT/usr/share/doc/$NAME"
cp -r "$SRC/lightbox" "$ROOT/usr/share/$NAME/"
find "$ROOT/usr/share/$NAME" -name __pycache__ -type d -prune -exec rm -rf {} +
install -m 755 "$SRC/bin/$NAME" "$ROOT/usr/bin/$NAME"
sed "s|^Exec=.*|Exec=/usr/bin/$NAME %f|" "$SRC/data/$NAME.desktop" \
    > "$ROOT/usr/share/applications/$NAME.desktop"
gzip -9n -c "$SRC/README.md" > "$ROOT/usr/share/doc/$NAME/README.md.gz"
find "$ROOT/usr" -type d -exec chmod 755 {} +
find "$ROOT/usr/share" -type f -exec chmod 644 {} +

SIZE=$(du -sk "$ROOT/usr" | cut -f1)
cat > "$ROOT/DEBIAN/control" <<EOF
Package: $NAME
Version: $VERSION
Section: graphics
Priority: optional
Architecture: all
Installed-Size: $SIZE
Depends: python3 (>= 3.11), python3-gi, python3-gi-cairo, gir1.2-gtk-3.0, gir1.2-gexiv2-0.10, python3-pil (>= 9.1)
Recommends: libraw-bin
Maintainer: Lightbox Photo Viewer <lightbox-photo-viewer@localhost>
Description: photo viewer with Adobe-compatible ratings, labels and keywords
 Browse folders of JPG, DNG and camera RAW photos (NEF, CR2, CR3, ARW, RAF,
 ORF, RW2 and more) as thumbnails, rate them with stars, give them color
 labels and keywords, filter by that information and export resized copies
 as JPEG, PNG, TIFF or WebP.
 .
 Ratings, labels and keywords are stored as XMP data where Adobe Bridge and
 Lightroom Classic read them: inside JPG files, inside DNG files or their
 .xmp files, and in .xmp sidecar files next to RAW files. The interface
 follows the XFCE (GTK 3) theme.
EOF

mkdir -p "$SRC/dist"
dpkg-deb --build --root-owner-group "$ROOT" "$SRC/dist/${NAME}_${VERSION}_all.deb"
