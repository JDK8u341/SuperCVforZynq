#!/usr/bin/env bash
set -eu
here=$(cd "$(dirname "$0")" && pwd)
out=${1:-"$HOME/.cache/supercv-desktop/native-t256"}
mkdir -p "$(dirname "$out")"
"${CC:-cc}" -std=c99 -O3 -march=native -Wall -Wextra "$here/t256.c" -o "$out"
