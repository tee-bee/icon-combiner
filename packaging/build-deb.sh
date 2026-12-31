#!/bin/sh
# Builds dist/icon-combiner_VERSION_all.deb (Linux Mint, Ubuntu, Debian).
set -e
cd "$(dirname "$0")/.."
V=$(cat VERSION)
R=$(mktemp -d); chmod 755 "$R"
S="$R/usr/share/icon-combiner"
for f in app engine gui_gtk updater; do install -Dm644 "src/$f.py" "$S/$f.py"; done
install -Dm644 VERSION "$S/VERSION"
install -Dm755 packaging/install-update "$S/install-update"
install -Dm644 packaging/icon-combiner.policy "$R/usr/share/polkit-1/actions/io.github.tee-bee.icon-combiner.policy"
install -Dm644 packaging/icon.svg "$R/usr/share/icons/hicolor/scalable/apps/icon-combiner.svg"
mkdir -p "$R/usr/bin" "$R/usr/share/applications" "$R/DEBIAN" dist
printf '#!/bin/sh\nexec /usr/bin/python3 /usr/share/icon-combiner/app.py "$@"\n' > "$R/usr/bin/icon-combiner"
chmod 755 "$R/usr/bin/icon-combiner"
cat > "$R/usr/share/applications/icon-combiner.desktop" <<D
[Desktop Entry]
Type=Application
Name=Icon Combiner
Comment=Join icon screenshots into one image per set
Exec=icon-combiner
Icon=icon-combiner
Categories=Graphics;
Terminal=false
D
cat > "$R/DEBIAN/control" <<D
Package: icon-combiner
Version: $V
Architecture: all
Maintainer: tee-bee <tee-bee@users.noreply.github.com>
Depends: python3 (>= 3.10), python3-gi, gir1.2-gtk-3.0, python3-pil, python3-numpy, tesseract-ocr
Recommends: pkexec, ca-certificates
Section: graphics
Priority: optional
Homepage: https://github.com/tee-bee/icon-combiner
Description: Join icon screenshots into one image per set
 Matches overlapping rewards-page screenshots and stitches each set into
 one image. Loose images become one sheet per folder.
D
dpkg-deb --root-owner-group --build "$R" "dist/icon-combiner_${V}_all.deb"
rm -r "$R"
