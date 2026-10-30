cmake_minimum_required(VERSION 3.10)
project(ColliScope CXX)

set(CMAKE_CXX_STANDARD 14)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release)
endif()

add_executable(colliscope_bench benchmarks/bench_main.cpp)
add_executable(colliscope_tests tests/cpp/test_main.cpp)

enable_testing()
add_test(NAME colliscope_tests COMMAND colliscope_tests)
