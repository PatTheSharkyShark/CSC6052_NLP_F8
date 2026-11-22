#!/usr/bin/env bash
set -euo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
source_dir="$root/third_party/llama.cpp"
default_build=build-release
if [[ "${F8_LLAMA_VULKAN:-0}" == 1 ]]; then
    default_build=build-feedback
fi
build_dir="${F8_LLAMA_BUILD_DIR:-$source_dir/$default_build}"
revision=b1b770d90d94cad9e9ea5b993bdbc383a522fb28

if [[ "$(git -C "$source_dir" rev-parse HEAD)" != "$revision" ]] ||
   [[ -n "$(git -C "$source_dir" status --porcelain --untracked-files=no)" ]]; then
    printf '%s\n' "Expected clean llama.cpp revision $revision in $source_dir" >&2
    exit 1
fi

options=(
    -G Ninja -DCMAKE_BUILD_TYPE=Release -DGGML_HIP=ON
    # A split ROCm SDK can leave CMake's compiler ID and Release flags unset.
    '-DCMAKE_HIP_FLAGS_RELEASE=-O3 -DNDEBUG'
    "-DAMDGPU_TARGETS=${F8_AMDGPU_TARGETS:-gfx1151}"
    -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF
    -DLLAMA_BUILD_UI=OFF -DLLAMA_USE_PREBUILT_UI=OFF
)
targets=(llama-server)
if [[ "${F8_LLAMA_VULKAN:-0}" == 1 ]]; then
    options+=(-DGGML_VULKAN=ON)
    targets+=(llama-bench llama-imatrix llama-quantize)
    if [[ -n "${F8_VULKAN_PREFIX:-}" ]]; then
        options+=("-DCMAKE_PREFIX_PATH=$F8_VULKAN_PREFIX")
    fi
    for setting in Vulkan_INCLUDE_DIR Vulkan_LIBRARY Vulkan_GLSLC_EXECUTABLE; do
        if [[ -n "${!setting:-}" ]]; then
            options+=("-D$setting=${!setting}")
        fi
    done
fi
if [[ -n "${F8_HIP_COMPILER:-}" ]]; then
    rocm_path="${F8_ROCM_PATH:-/usr}"
    hip_flags="--rocm-path=$rocm_path"
    if [[ -n "${F8_HIP_DEVICE_LIBS:-}" ]]; then
        hip_flags+=" --rocm-device-lib-path=$F8_HIP_DEVICE_LIBS"
    fi
    options+=(
        "-DCMAKE_HIP_COMPILER=$F8_HIP_COMPILER"
        "-DCMAKE_HIP_COMPILER_ROCM_ROOT=$rocm_path"
        "-DCMAKE_HIP_FLAGS=$hip_flags"
        '-DCMAKE_HIP_COMPILE_OBJECT=<CMAKE_HIP_COMPILER> <DEFINES> <INCLUDES> <FLAGS> -x hip -o <OBJECT> -c <SOURCE>'
    )
fi
cmake -S "$source_dir" -B "$build_dir" "${options[@]}"
cmake --build "$build_dir" --target "${targets[@]}" --parallel "${F8_BUILD_JOBS:-8}"
