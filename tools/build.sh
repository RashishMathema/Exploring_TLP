#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
gem5_root="${1:-$HOME/gem5}"
mkdir -p bin evidence
test -f "$gem5_root/include/gem5/m5ops.h"
test -f "$gem5_root/util/m5/src/abi/arm64/m5op.S"
{
  aarch64-linux-gnu-gcc --version
  aarch64-linux-gnu-gcc -O3 -static -pthread -march=armv8-a \
    -mno-outline-atomics -fno-tree-vectorize -fno-tree-slp-vectorize \
    -ffp-contract=off -fno-unroll-loops -Wall -Wextra -DWITH_GEM5 \
    -I "$gem5_root/include" workloads/daxpy.c \
    "$gem5_root/util/m5/src/abi/arm64/m5op.S" -lm -o bin/daxpy_arm
  aarch64-linux-gnu-gcc -O2 -static -march=armv8-a workloads/hello.c -o bin/hello_arm
  file bin/daxpy_arm bin/hello_arm
  aarch64-linux-gnu-objdump -d bin/daxpy_arm > evidence/daxpy_disassembly.txt
  git -C "$gem5_root" rev-parse HEAD || true
  "$gem5_root/build/ARM/gem5.opt" --build-info
} 2>&1 | tee evidence/build.log
