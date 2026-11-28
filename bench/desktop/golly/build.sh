#!/bin/sh
# Usage: sh build.sh GOLLY_CHECKOUT OUTPUT_BINARY
set -eu
test "$#" = 2
commit=53bdb74e48cd0792f87a2e3e6a5bb0c5d7d5af0e
if [ "$(git -C "$1" rev-parse HEAD)" != "$commit" ]; then
    echo "Expected Golly commit $commit" >&2
    exit 2
fi
base="$1/gollybase"
out="$2"
set -- "$(dirname "$0")/search.cpp"
for unit in qlifealgo qlifedraw hlifealgo hlifedraw liferules lifealgo bigint lifepoll liferender viewport util readpattern; do
    set -- "$@" "$base/$unit.cpp"
done
exec "${CXX:-g++}" -O3 -march=native -DNDEBUG -std=c++17 -I"$base" "$@" -o "$out"
