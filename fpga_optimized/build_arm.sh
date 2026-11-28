#!/bin/sh
set -eu
cd "$(dirname "$0")"
tmp=$(mktemp -d .p4-build.XXXXXX)
ext="_p4$(python3-config --extension-suffix)"
trap 'rm -f "$tmp/libp4.so" "$tmp/p4-worker" "$tmp/$ext"; rmdir "$tmp"' EXIT
cc -std=c99 -O3 -fPIC -shared p4_native.c -o "$tmp/libp4.so"
cc -std=c99 -O3 -Wall -Wextra -Werror worker.c p4_native.c -o "$tmp/p4-worker"
cc -std=c99 -O3 -fPIC -shared $(python3-config --includes) p4_python.c p4_native.c \
    -o "$tmp/$ext"
mv -f "$tmp/libp4.so" libp4.so
mv -f "$tmp/p4-worker" p4-worker
mv -f "$tmp/$ext" "$ext"
