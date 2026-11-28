#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
mkdir -p desktop/bin
case "${1:-}" in
  ryzen)
    cc=${CC:-cc}
    cxx=${CXX:-c++}
    "$cc" -O3 -march=native -std=c99 exact/life_exact.c -o desktop/bin/life-exact
    "$cxx" -O3 -march=native -std=c++17 -x c++ bench/accelerators/exact_matched.cu -o desktop/bin/exact-ryzen
    "$cc" -O3 -march=native -std=c99 -shared -fPIC cpu/life_cpu.c -o desktop/bin/liblife-cpu.so
    sh general/build.sh
    "${PYTHON:-python3}" long_symmetric/d4/generate.py desktop/bin/orbit
    "$cc" -O3 -march=native -std=c99 -fopenmp -Idesktop/bin/orbit long_symmetric/d4/model.c -o desktop/bin/precursor-ryzen
    ;;
  cuda)
    nvcc=${NVCC:-nvcc}
    arch=${LIFE_CUDA_ARCH:-sm_89}
    "$nvcc" -O3 -std=c++17 -arch="$arch" bench/accelerators/exact_matched.cu -o desktop/bin/exact-cuda
    "$nvcc" -O3 -std=c++17 -arch="$arch" -shared -Xcompiler=-fPIC general/bench_cuda.cu -o desktop/bin/libgeneral-cuda.so
    "$nvcc" -O3 -std=c++17 -arch="$arch" -shared -Xcompiler=-fPIC fpga_optimized/cuda_binding.cu -o desktop/bin/libseed-cuda.so
    ;;
  *) echo "Usage: sh desktop/build_linux.sh ryzen|cuda" >&2; exit 2 ;;
esac
