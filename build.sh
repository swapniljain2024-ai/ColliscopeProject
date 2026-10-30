#!/bin/bash
# Build the native benchmark and the C++ tests without CMake.
#   ./build.sh            -> build/colliscope_bench, build/colliscope_tests
# Works with g++ on Linux/WSL and with MinGW g++ on Windows (C++14).
set -e
cd "$(dirname "$0")"
mkdir -p build
CXX=${CXX:-g++}
FLAGS="-std=c++14 -O2 -Wall -Wextra"
$CXX $FLAGS -o build/colliscope_bench benchmarks/bench_main.cpp
$CXX $FLAGS -o build/colliscope_tests tests/cpp/test_main.cpp
echo "built with: $($CXX --version | head -1)"
