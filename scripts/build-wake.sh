#!/usr/bin/env bash
# Build the official HoloCubic wake.so from upstream source (toolchain proof),
# as the base for the custom "Hey Asurada" MultiNet module.
# Does not contain upstream code; fetches it at build time.
# Usage: scripts/build-wake.sh [workdir] [multinet]
#   default: official WakeNet wake.so (toolchain proof)
#   multinet: "Hey Asurada" MultiNet7 pinyin wake.so + deploy package
set -euo pipefail

WORK="${1:-$PWD/wakeword}"
MODE="${2:-official}"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$WORK"
cd "$WORK"
export IDF_TOOLS_PATH="$WORK/idf-tools"
# The constraints file download truncates in some networks and breaks pip;
# skipping constraint checks is the documented workaround.
export IDF_PYTHON_CHECK_CONSTRAINTS=no

# 1. ESP-IDF v5.5.4 (version the official wake.so was built with)
if [ ! -d esp-idf ]; then
  git clone --depth 1 --branch v5.5.4 --recursive \
    https://github.com/espressif/esp-idf.git esp-idf
fi
./esp-idf/install.sh esp32s3
# shellcheck disable=SC1091
. ./esp-idf/export.sh >/dev/null
export PATH="$IDF_TOOLS_PATH/python_env/idf5.5_py3.12_env/bin:$PATH"
pip install -q ninja   # IDF tools bundle no ninja on Linux

# 2. Upstream app sources (sparse: xiaozhi only)
if [ ! -d upstream ]; then
  git clone --depth 1 --filter=blob:none --sparse \
    https://github.com/clocteck/holocubic-apps.git upstream
  git -C upstream sparse-checkout set xiaozhi
fi
WAKE=upstream/xiaozhi/src/wake

# 3. Local patches (upstream as-is does not link with stock components)
# 3a. GCC 14 -Werror=nonnull-compare on wake_module.c's libc shims
grep -q nonnull-compare "$WAKE/main/CMakeLists.txt" || \
  sed -i 's/    -fno-builtin-free/    -fno-builtin-free\n    -Wno-error=nonnull-compare/' \
    "$WAKE/main/CMakeLists.txt"

if [ "$MODE" = "multinet" ]; then
  # Prepare our MultiNet variant from upstream sources + patch script
  rm -rf multinet
  mkdir -p multinet/xiaozhi/src
  cp -r upstream/xiaozhi/src/wake multinet/xiaozhi/src/
  cp upstream/xiaozhi/src/module_abi.h multinet/xiaozhi/src/
  rm -f multinet/xiaozhi/src/wake/sdkconfig
  python3 "$SCRIPT_DIR/multinet_patch.py" "$PWD/multinet/xiaozhi/src/wake"
  WAKE=multinet/xiaozhi/src/wake
  BUILD=build-multinet
else
  BUILD=build
fi

# 4. Configure (downloads esp-sr 2.4.6 / elf_loader 1.3.1 components)
cmake -S "$WAKE" -B "$BUILD" -G Ninja -DIDF_TARGET=esp32s3

# 5. elf_loader 1.3.1 ignores ELF_SO_LINK_FLAGS, so wake_so.ld/exports.map
#    never reach the linker and ESP-SR .iram1 literals fail with
#    "dangerous relocation: l32r: literal placed after use".
ELF_CMAKE="$WAKE/managed_components/espressif__elf_loader/elf_loader.cmake"
grep -q ELF_SO_LINK_FLAGS "$ELF_CMAKE" || python3 - "$ELF_CMAKE" <<'PY'
import sys
p = sys.argv[1]
s = open(p).read()
s = s.replace(
    "        list(APPEND so_link_flags -Wl,--strip-all",
    "        if(ELF_SO_LINK_FLAGS)\n"
    "            list(APPEND so_link_flags ${ELF_SO_LINK_FLAGS})\n"
    "        endif()\n"
    "        list(APPEND so_link_flags -Wl,--strip-all", 1)
open(p, "w").write(s)
PY
cmake -S "$WAKE" -B "$BUILD" -G Ninja -DIDF_TARGET=esp32s3 >/dev/null

# 6. Build the shared object only
cmake --build "$BUILD" --target so --config Release
ls -la "$BUILD/wake.so"
echo "Official reference: upstream/xiaozhi/package/wake.so"
ls -la upstream/xiaozhi/package/wake.so
if [ "$MODE" = "multinet" ]; then
  SR="$WAKE/managed_components/espressif__esp-sr/model/multinet_model/mn7_cn"
  mkdir -p deploy-multinet/wake/mn7_cn deploy-multinet/wake/fst
  cp "$BUILD/wake.so" deploy-multinet/wake.so
  cp "$SR/_MODEL_INFO_" "$SR/mn7_index" "$SR/mn7_data" "$SR/vocab" deploy-multinet/wake/mn7_cn/
  # MultiNet7 create() builds its initial FST from <root>/fst/commands_cn.txt
  # (esp-sr layout multinet_model/{mn7_cn,fst/}) and crashes without it.
  # Format: "<id>,<pinyin phrase>" per line. Keep in sync with WAKE_PHRASE/
  # WAKE_PHRASE_ALT1/ALT2
  # in scripts/multinet_patch.py; runtime alloc/add/update re-asserts it.
  printf '1,hei a si la\n2,hai a si la\n3,a si la\n' > deploy-multinet/wake/fst/commands_cn.txt
  # Optional sensitivity override read by the module at init (percent 1-99);
  # user can edit this file on SD and restart the app, no wake.so swap.
  printf '10\n' > deploy-multinet/wake/threshold.txt
  echo "Deploy package: $PWD/deploy-multinet (see docs/wakeword-multinet.md)"
fi
