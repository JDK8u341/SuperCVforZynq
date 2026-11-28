#!/usr/bin/env bash
# Usage: bash build_desktop_adapters.sh GOLLY_TREE LIFELIB_TREE LIFEALG_TREE OUTPUT_DIR
set -eu
if [[ $# != 4 ]]; then echo "Expected Golly, lifelib, lifealg and output directories" >&2; exit 2; fi
here=$(cd "$(dirname "$0")" && pwd)
golly=$1/gollybase
lib=$2
alg=$3
out=$4
mkdir -p "$out"
units=()
for unit in qlifealgo qlifedraw hlifealgo hlifedraw liferules lifealgo bigint lifepoll liferender viewport util readpattern; do
    units+=("$golly/$unit.cpp")
done
for kind in quotient evolution; do
    src="$here/${kind}_desktop.cpp"
    flags=(-O3 -march=native -std=c++17)
    "${CXX:-g++}" "${flags[@]}" -DUSE_LIFELIB -I"$lib" "$src" -o "$out/$kind-lifelib"
    "${CXX:-g++}" "${flags[@]}" -DUSE_LIFEALG -fno-strict-aliasing -I"$alg" "$src" -o "$out/$kind-lifealg"
    "${CXX:-g++}" "${flags[@]}" -DNDEBUG -I"$golly" "$src" "${units[@]}" -o "$out/$kind-golly"
done
