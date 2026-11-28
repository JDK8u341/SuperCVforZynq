#!/bin/sh
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
src=${LIFELIB_SOURCE:-/var/tmp/supercv-desktop-lifelib-src}
out=${1:-/var/tmp/supercv-desktop-lifelib}
revision=05632e382096925c0b1724fd59d2f0784f0213d6
if [ ! -d "$src/.git" ]; then
    git init --quiet "$src"
    git -C "$src" fetch --depth=1 https://gitlab.com/apgoucher/lifelib.git "$revision"
    git -C "$src" checkout --quiet --detach FETCH_HEAD
fi
test "$(git -C "$src" rev-parse HEAD)" = "$revision"
git -C "$src" diff --quiet HEAD -- avxlife
"${CXX:-g++}" -O3 -std=c++17 -march=native -DNDEBUG -I"$src" "$here/search.cpp" -o "$out"
