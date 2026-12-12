cmake_minimum_required(VERSION 3.21)

# acemusic-core: ACE Music V1 Flash in one process, for iOS and iPadOS.
#
# The library holds the desktop C++ backend's models (src/cpp: the looped language model on
# a patched llama.cpp, the DiT and the audio decoder on ggml) and a C++ port of the Python
# executor's song path, behind the C interface of include/acemusic.h.
#
# Builds for iOS (Metal) through ios/scripts/build-xcframework.sh, and for macOS or Linux to
# run the tests and acemusic-ios-cli:
#
#   cmake -S ios/core -B build-core -DLLAMA_DIR=/path/to/patched/llama.cpp   # or let it download
#   cmake --build build-core -j && ctest --test-dir build-core
project(acemusic-core LANGUAGES C CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
if(NOT CMAKE_BUILD_TYPE)
    set(CMAKE_BUILD_TYPE Release)
endif()
set(CMAKE_POSITION_INDEPENDENT_CODE ON)

set(ACEMUSIC_ROOT ${CMAKE_CURRENT_SOURCE_DIR}/../..)
option(ACEMUSIC_CORE_TOOLS "build the tests and acemusic-ios-cli" ON)
if(IOS OR CMAKE_SYSTEM_NAME STREQUAL "iOS")
    set(ACEMUSIC_CORE_TOOLS OFF CACHE BOOL "" FORCE)
endif()

# The same llama.cpp revision and patch as the desktop C++ backend (src/cpp/CMakeLists.txt).
set(LLAMA_DIR "" CACHE PATH "llama.cpp source tree with src/cpp/llama.patch applied (default: download)")
set(LLAMA_REVISION ed2153e708de813c35559102aed43b3085179c27)
set(BUILD_SHARED_LIBS OFF CACHE BOOL "" FORCE)
set(LLAMA_BUILD_TESTS OFF CACHE BOOL "" FORCE)
set(LLAMA_BUILD_EXAMPLES OFF CACHE BOOL "" FORCE)
set(LLAMA_BUILD_SERVER OFF CACHE BOOL "" FORCE)
set(LLAMA_BUILD_TOOLS OFF CACHE BOOL "" FORCE)
set(LLAMA_BUILD_APP OFF CACHE BOOL "" FORCE)
set(LLAMA_BUILD_MTMD OFF CACHE BOOL "" FORCE)
set(LLAMA_CURL OFF CACHE BOOL "" FORCE)
set(LLAMA_OPENSSL OFF CACHE BOOL "" FORCE)
set(LLAMA_BUILD_COMMON ON CACHE BOOL "" FORCE)  # DSpark speculation lives in common
set(GGML_OPENMP OFF CACHE BOOL "" FORCE)
set(GGML_NATIVE OFF CACHE BOOL "" FORCE)
if(APPLE)
    set(GGML_METAL ON CACHE BOOL "" FORCE)
    # The Metal kernels compiled into the library: no .metallib to bundle in the app.
    set(GGML_METAL_EMBED_LIBRARY ON CACHE BOOL "" FORCE)
endif()
if(LLAMA_DIR)
    add_subdirectory(${LLAMA_DIR} llama.cpp)
    set(llama_SOURCE_DIR ${LLAMA_DIR})
else()
    include(FetchContent)
    FetchContent_Declare(llama
        URL https://github.com/ggml-org/llama.cpp/archive/${LLAMA_REVISION}.tar.gz
        URL_HASH SHA256=6f8b8d144bbbfca47c5c0e9b3b636d6b320f84b2978ba507dc275d155479ae06
        PATCH_COMMAND ${CMAKE_COMMAND} -E env GIT_CEILING_DIRECTORIES=<SOURCE_DIR>/..
                      git apply ${ACEMUSIC_ROOT}/src/cpp/llama.patch)
    FetchContent_MakeAvailable(llama)
endif()

find_package(Threads REQUIRED)

add_library(acemusic-core STATIC
    src/text.cpp
    src/timeline.cpp
    src/lm_engine.cpp
    src/audio_engine.cpp
    src/generator.cpp
    src/capi.cpp)
target_include_directories(acemusic-core PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/include
                                         PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/src ${ACEMUSIC_ROOT}/src/cpp/src)
target_include_directories(acemusic-core SYSTEM PRIVATE ${llama_SOURCE_DIR}/ggml/include ${llama_SOURCE_DIR}/ggml/src)
target_link_libraries(acemusic-core PUBLIC llama-common llama ggml Threads::Threads)
if(NOT MSVC)
    target_compile_options(acemusic-core PRIVATE -Wall -Wextra -Wno-unused-parameter -Wno-unused-function -Wno-deprecated-declarations)
endif()

if(ACEMUSIC_CORE_TOOLS)
    enable_testing()
    # The text and timeline port against the Python executor's answers (no models needed).
    add_executable(acemusic-core-test tests/test_core.cpp src/text.cpp src/timeline.cpp)
    target_include_directories(acemusic-core-test PRIVATE src ${llama_SOURCE_DIR}/vendor)
    add_test(NAME golden COMMAND acemusic-core-test ${CMAKE_CURRENT_SOURCE_DIR}/tests/golden.json)

    # The C interface without models: argument checks and error reporting.
    add_executable(acemusic-capi-test tests/test_capi.c)
    target_link_libraries(acemusic-capi-test PRIVATE acemusic-core)
    set_target_properties(acemusic-capi-test PROPERTIES LINKER_LANGUAGE CXX)
    add_test(NAME capi COMMAND acemusic-capi-test ${CMAKE_CURRENT_SOURCE_DIR}/tests)

    # The stage protocol and streaming pipeline with scripted stand-in models.
    add_executable(acemusic-pipeline-test tests/test_pipeline.cpp)
    target_include_directories(acemusic-pipeline-test PRIVATE src)
    target_link_libraries(acemusic-pipeline-test PRIVATE acemusic-core)
    add_test(NAME pipeline COMMAND acemusic-pipeline-test)

    add_executable(acemusic-ios-cli tools/acemusic-ios-cli.c)
    target_link_libraries(acemusic-ios-cli PRIVATE acemusic-core)
    set_target_properties(acemusic-ios-cli PROPERTIES LINKER_LANGUAGE CXX)
endif()
