#!/usr/bin/env bash
set -eu
here=$(cd "$(dirname "$0")" && pwd)
commit=4ab7a8a154a81c6eeaee586a543aef8c8eefb20a
src=${LIFEALG_SRC:-/tmp/lifealg-upstream}
out=${1:-/tmp/lifealg-avx23-bench}
if [ ! -d "$src/.git" ]; then
    git clone https://github.com/rokicki/lifealg.git "$src"
    git -C "$src" checkout --detach "$commit"
fi
test "$(git -C "$src" rev-parse HEAD)" = "$commit"
git -C "$src" diff --quiet HEAD -- avx23.cpp lifealgo.h util.h
"${CXX:-g++}" -std=c++17 -O3 -march=native -fno-strict-aliasing -I"$src" "$here/scan.cpp" -o "$out"
