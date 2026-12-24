cmake_minimum_required(VERSION 3.20)
project(edge_repro LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

add_library(edge_hle STATIC
    cpu_backend.cpp
    ${CMAKE_CURRENT_SOURCE_DIR}/../../src/spu/edge_hle.cpp
    ${CMAKE_CURRENT_SOURCE_DIR}/../../src/spu/edge_hle.h
)
target_include_directories(edge_hle PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/../../ps3recomp/libs/video" PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}/../../src/spu
)

if(MSVC OR CMAKE_CXX_SIMULATE_ID STREQUAL "MSVC")
    # /arch:AVX2 enables AVX2+FMA on clang-cl and MSVC; add /clang:-mfma explicitly if clang-cl needs it.
    target_compile_options(edge_hle PRIVATE /O2 /arch:AVX2 /W4)
    if(CMAKE_CXX_COMPILER_ID MATCHES "Clang")
        target_compile_options(edge_hle PRIVATE /clang:-mfma /clang:-mavx2)
    endif()
else()
    target_compile_options(edge_hle PRIVATE -O3 -mavx2 -mfma -Wall -Wextra)
endif()

add_executable(edge_repro
    edgebin_loader.cpp
    edgebin_loader.h
    main.cpp
)
target_link_libraries(edge_repro PRIVATE edge_hle)

if(MSVC OR CMAKE_CXX_SIMULATE_ID STREQUAL "MSVC")
    target_compile_options(edge_repro PRIVATE /O2 /arch:AVX2 /W4)
else()
    target_compile_options(edge_repro PRIVATE -O3 -mavx2 -mfma -Wall -Wextra)
endif()
