#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Run in a separate build directory. No sudo, shell profile changes or system install.
set -euo pipefail
prefix=${1:?Pass a new build directory}
mkdir -p "$(dirname "$prefix")"
mkdir "$prefix"
cd "$prefix"
jobs=${JOBS:-2}

fetch_checked() {
  local url="$1" name="$2" sha="$3"
  curl --fail --location --retry 3 --proto '=https' --proto-redir '=https' -o "$name.tgz" "$url"
  echo "$sha  $name.tgz" | sha256sum -c -
  mkdir "$name"
  tar xzf "$name.tgz" -C "$name" --strip-components=1
}

fetch_checked 'https://codeload.github.com/ivmai/cudd/tar.gz/refs/tags/cudd-3.0.0' cudd 5fe145041c594689e6e7cf4cd623d5f2b7c36261708be8c9a72aed72cf67acce
fetch_checked 'https://codeload.github.com/The-OpenROAD-Project/OpenSTA/tar.gz/80ffd6de1bec95ecd3b2db9fecfd841543eb8b07' opensta 7fc6465ef5a25fa8f7c4f9964dc8a35b4d5da80ba745e7188e8aabf62d8341db
(
  cd cudd
  CFLAGS="-O2 -std=gnu11" ./configure
  make -j"$jobs" cudd/libcudd.la
)
mkdir -p vendor/{lib,include}
cp cudd/cudd/.libs/libcudd.a vendor/lib/
cp cudd/cudd/cudd.h vendor/include/
tcl=()
if [[ -f /usr/include/tcl8.6/tcl.h ]]; then
  tcl=(-DTCL_HEADER=/usr/include/tcl8.6/tcl.h -DTCL_LIBRARY="$(g++ -print-file-name=libtcl8.6.so)")
fi
cmake "${tcl[@]}" -S opensta -B build -DCMAKE_BUILD_TYPE=Release -DCMAKE_CXX_FLAGS_RELEASE="-O1 -DNDEBUG" \
  -DBUILD_TESTS=OFF -DUSE_TCL_READLINE=OFF -DCUDD_DIR="$PWD/vendor"
cmake --build build --target sta -j"$jobs"
build/sta -version
printf 'OpenSTA executable  %s/build/sta\n' "$PWD"
