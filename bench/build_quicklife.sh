#!/bin/sh
set -eu
# First argument is a Golly checkout, second the executable to create.
base="$1/gollybase"
src="$(dirname "$0")/quicklife.cpp"
out="$2"
set -- "$src"
for file in qlifealgo qlifedraw liferules lifealgo bigint lifepoll liferender viewport util; do
    set -- "$@" "$base/$file.cpp"
done
exec g++ -O3 -std=c++11 -mcpu=cortex-a9 -mfpu=neon -mfloat-abi=hard -I"$base" "$@" -o "$out"
