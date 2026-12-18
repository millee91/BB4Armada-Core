#!/usr/bin/env bash
set -euo pipefail
here=$(cd -- "$(dirname -- "$0")" && pwd)
source "$here/../git-retry.sh"
fetch_only=0
if [[ ${1:-} == --fetch-only ]]; then
    fetch_only=1
    shift
fi
root=$1
dist=$2
src="$root/src/bloodframe"
pin=f4ac713aef58d9403a136e179b3b0d163d85eb66
if [[ ! -d "$src/.git" ]]; then
    git_clone_retry --quiet https://github.com/ducvd89/bloodframe.git "$src"
    git -C "$src" checkout --quiet --detach "$pin"
    git_retry -C "$src" submodule update --init --recursive
fi
test "$(git -C "$src" rev-parse HEAD)" = "$pin"
if [[ "$fetch_only" == 1 ]]; then exit 0; fi
# Build the portable MAKO core, not the Android AHardwareBuffer adapter.
cp "$here/bb_mako_native.cpp" "$here/bb_mako_native.h" "$src/mako/"
cat >> "$src/mako/CMakeLists.txt" <<'EOF'
add_library(bbmako SHARED bb_mako_native.cpp)
target_compile_features(bbmako PRIVATE cxx_std_20)
target_link_libraries(bbmako PRIVATE bloodframe-mako)
set_target_properties(bbmako PROPERTIES CXX_VISIBILITY_PRESET hidden VISIBILITY_INLINES_HIDDEN YES)
target_link_options(bbmako PRIVATE -Wl,--exclude-libs,ALL -Wl,-Bsymbolic)
EOF
cmake -S "$src/mako" -B "$root/mako-native" -G Ninja -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_POSITION_INDEPENDENT_CODE=ON -DCMAKE_C_COMPILER=clang -DCMAKE_CXX_COMPILER=clang++ \
  -DCMAKE_POLICY_VERSION_MINIMUM=3.5
cmake --build "$root/mako-native" --target bbmako mako-model-test mako-gpu-test -j 2
install -m755 "$root/mako-native/libbbmako.so" "$dist/lib/"
for sym in bb_mako_create bb_mako_frame bb_mako_destroy; do
  readelf --dyn-syms --wide "$dist/lib/libbbmako.so" | grep -E "GLOBAL.*$sym$" >/dev/null
done
mkdir -p "$dist/fg-tools/"{scripts,mako}
cp "$src/scripts/fetch_mako_model.py" "$dist/fg-tools/scripts/"
cp "$src/mako/release.json" "$dist/fg-tools/mako/"
cp "$src/LICENSE.md" "$dist/fg-tools/LICENSE-bloodframe.md"
install -m755 "$root/mako-native/mako-model-test" "$root/mako-native/mako-gpu-test" "$dist/fg-tools/"
# Same upstream's Linux Vulkan layer: no AHB, uses native external-memory FD.
# The vendored dxbc in this pin removes the old missing-submodule failure.
cmake -S "$src" -B "$root/lsfg-native" -G Ninja -DCMAKE_BUILD_TYPE=Release \
  -DBLOODFRAME=OFF -DLSFGVK_ANDROID_WINE=OFF -DBUILD_TESTING=OFF \
  -DCMAKE_C_COMPILER=clang -DCMAKE_CXX_COMPILER=clang++ -DCMAKE_POLICY_VERSION_MINIMUM=3.5
cmake --build "$root/lsfg-native" --target lsfg-vk -j 2
mkdir -p "$dist/lsfg-linux"
install -m755 "$root/lsfg-native/liblsfg-vk.so" "$dist/lsfg-linux/"
python3 - "$src/VkLayer_LS_frame_generation.json" "$dist/lsfg-linux/VkLayer_LS_frame_generation.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
data['layer']['library_path']='./liblsfg-vk.so'
with open(sys.argv[2],'w') as f: json.dump(data,f,indent=2)
PY
# Confirm both native modules and the test executables have the correct ELF architecture.
for file in "$dist/lib/libbbmako.so" "$dist/lsfg-linux/liblsfg-vk.so" "$dist/fg-tools/mako-gpu-test"; do
  readelf -h "$file" | grep AArch64 >/dev/null
  if ldd "$file" | grep -q 'not found'; then ldd "$file"; exit 1; fi
done
