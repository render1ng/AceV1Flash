#!/usr/bin/env bash
# Builds ios/build/AceMusicCore.xcframework: the C++ core (ios/core) with the patched
# llama.cpp and ggml (Metal, shaders embedded) for iPad devices and the simulator.
#
#   ios/scripts/build-xcframework.sh            # Release
#   CONFIG=Debug ios/scripts/build-xcframework.sh
#   LLAMA_DIR=/path/to/patched/llama.cpp ios/scripts/build-xcframework.sh
#
# Needs macOS with Xcode 15 or newer, CMake 3.21 or newer and git.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
IOS="$(dirname "$HERE")"
ROOT="$(dirname "$IOS")"
BUILD="$IOS/build"
CONFIG="${CONFIG:-Release}"
DEPLOYMENT_TARGET="${DEPLOYMENT_TARGET:-17.0}"
REVISION=ed2153e708de813c35559102aed43b3085179c27
SHA256=6f8b8d144bbbfca47c5c0e9b3b636d6b320f84b2978ba507dc275d155479ae06

mkdir -p "$BUILD"

# One patched llama.cpp tree shared by both platform builds.
if [ -z "${LLAMA_DIR:-}" ]; then
    LLAMA_DIR="$BUILD/llama.cpp"
    if [ ! -f "$LLAMA_DIR/.acemusic-patched" ]; then
        rm -rf "$LLAMA_DIR" "$BUILD/llama.tar.gz"
        curl -fL "https://github.com/ggml-org/llama.cpp/archive/$REVISION.tar.gz" -o "$BUILD/llama.tar.gz"
        echo "$SHA256  $BUILD/llama.tar.gz" | shasum -a 256 -c -
        mkdir -p "$LLAMA_DIR"
        tar -xzf "$BUILD/llama.tar.gz" -C "$LLAMA_DIR" --strip-components 1
        (cd "$LLAMA_DIR" && GIT_CEILING_DIRECTORIES="$BUILD" git apply "$ROOT/src/cpp/llama.patch")
        touch "$LLAMA_DIR/.acemusic-patched"
        rm -f "$BUILD/llama.tar.gz"
    fi
fi

GENERATOR=()
if command -v ninja >/dev/null 2>&1; then GENERATOR=(-G Ninja); fi

# build_one <name> <sdk> <architectures>
build_one() {
    local name="$1" sdk="$2" archs="$3"
    local dir="$BUILD/$name"
    cmake -S "$IOS/core" -B "$dir" "${GENERATOR[@]}" \
        -DCMAKE_BUILD_TYPE="$CONFIG" \
        -DCMAKE_SYSTEM_NAME=iOS \
        -DCMAKE_OSX_SYSROOT="$sdk" \
        -DCMAKE_OSX_ARCHITECTURES="$archs" \
        -DCMAKE_OSX_DEPLOYMENT_TARGET="$DEPLOYMENT_TARGET" \
        -DCMAKE_XCODE_ATTRIBUTE_ONLY_ACTIVE_ARCH=NO \
        -DLLAMA_DIR="$LLAMA_DIR" \
        -DGGML_METAL=ON -DGGML_METAL_EMBED_LIBRARY=ON \
        -DGGML_BLAS=OFF -DGGML_OPENMP=OFF -DGGML_NATIVE=OFF
    cmake --build "$dir" --config "$CONFIG" --target acemusic-core -j "$(sysctl -n hw.ncpu)"
    # Merge acemusic-core and every static library it depends on into one archive.
    local libs
    libs=$(find "$dir" -name '*.a' -not -path '*/CMakeFiles/*' | sort)
    mkdir -p "$dir/merged"
    # shellcheck disable=SC2086
    libtool -static -o "$dir/merged/libAceMusicCore.a" $libs
}

build_one ios iphoneos arm64
build_one ios-simulator iphonesimulator "arm64;x86_64"

HEADERS="$BUILD/headers"
rm -rf "$HEADERS"
mkdir -p "$HEADERS"
cp "$IOS/core/include/acemusic.h" "$HEADERS/"
cat > "$HEADERS/module.modulemap" <<'MAP'
module AceMusicCore {
    header "acemusic.h"
    export *
    link "c++"
    link framework "Metal"
    link framework "MetalKit"
    link framework "Foundation"
    link framework "Accelerate"
}
MAP

rm -rf "$BUILD/AceMusicCore.xcframework"
xcodebuild -create-xcframework \
    -library "$BUILD/ios/merged/libAceMusicCore.a" -headers "$HEADERS" \
    -library "$BUILD/ios-simulator/merged/libAceMusicCore.a" -headers "$HEADERS" \
    -output "$BUILD/AceMusicCore.xcframework"
echo "Built $BUILD/AceMusicCore.xcframework"
