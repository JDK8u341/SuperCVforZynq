#!/bin/sh
# Install the Ubuntu MiniSat executable and its shared library inside this project.
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
if [ "$#" -gt 0 ]; then
    dpkg-deb -x "$1" "$tmp"
else
    (cd "$tmp" && apt-get download minisat && dpkg-deb -x ./*.deb .)
fi
install -d "$here/vendor"
install -m 755 "$tmp/usr/bin/minisat" "$here/vendor/minisat.bin"
install -m 644 "$tmp/usr/lib/libminisat.so.2" "$here/vendor/libminisat.so.2"
install -m 644 "$tmp/usr/share/doc/minisat/copyright" "$here/vendor/COPYRIGHT"
chmod +x "$here/vendor/minisat"
