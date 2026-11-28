#!/bin/sh
set -eu
cd "$(dirname "$0")"
set -- -O3 -std=c99 -mcpu=cortex-a9 -mfpu=neon -mfloat-abi=hard
gcc "$@" exact/life_exact.c -o exact/life-exact
gcc "$@" -shared -fPIC cpu/life_cpu.c -o cpu/liblife_cpu.so
gcc "$@" -shared -fPIC fpga/capture.c -o fpga/libcapture.so
sh general/build.sh
sh fpga_optimized/build_arm.sh
gcc "$@" -shared -fPIC long_symmetric/mmio.c -o long_symmetric/liborbit.so
