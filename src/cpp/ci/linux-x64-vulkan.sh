#!/usr/bin/env bash
set -euo pipefail
VULKAN_VERSION=1.4.357.0

sudo apt-get update
# CMake links against libvulkan.so; the runtime package only ships libvulkan.so.1.
sudo apt-get install -y libvulkan-dev spirv-headers
cd "$RUNNER_TEMP"
url="https://sdk.lunarg.com/sdk/download/$VULKAN_VERSION/linux/vulkansdk-linux-x86_64-$VULKAN_VERSION.tar.xz"
curl --fail --location --retry 3 "$url" -o vulkan.tar.xz
echo '0f09bf6a0625e346bf004be70b92907e934a4c76606b323441b2baf3a5a0e66d  vulkan.tar.xz' | sha256sum -c -
mkdir sdk
tar -xf vulkan.tar.xz --strip-components=1 -C sdk
echo "VULKAN_SDK=$RUNNER_TEMP/sdk/x86_64" >> "$GITHUB_ENV"
echo "$RUNNER_TEMP/sdk/x86_64/bin" >> "$GITHUB_PATH"
