#!/bin/sh
set -eu
cd "$(dirname "$0")"
case "$(uname -m)" in
  armv7l) set -- -mcpu=cortex-a9 -mfpu=neon -mfloat-abi=hard ;;
  x86_64|aarch64) set -- -march=native ;;
  *) set -- ;;
esac
tmp=$(mktemp ./libbitboard.so.XXXXXXXX)
trap 'rm -f "$tmp"' EXIT
"${CC:-cc}" -O3 -std=c99 -fPIC -shared "$@" bitboard.c -o "$tmp"
chmod 755 "$tmp"
mv -f "$tmp" libbitboard.so
service=$(mktemp ./life-local.XXXXXXXX)
trap 'rm -f "$tmp" "$service"' EXIT
"${CXX:-c++}" -O3 -std=c++11 "$@" local_service.cpp -o "$service"
chmod 755 "$service"
mv -f "$service" life-local
if command -v python3-config >/dev/null 2>&1; then
    # The Python binding is optional. Other entry points use the native C ABI.
    extension=$(mktemp ./_local_native.so.XXXXXXXX)
    trap 'rm -f "$tmp" "$service" "$extension"' EXIT
    "${CXX:-c++}" -O3 -std=c++11 -shared -fPIC "$@" $(python3-config --includes) local_python.cpp -o "$extension"
    chmod 755 "$extension"
    mv -f "$extension" _local_native.so
fi
