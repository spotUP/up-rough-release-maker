# Cross toolchain: bebbo amiga-gcc, 68020 baseline, libnix (Kickstart 2.0+).
# Usage: cmake -S . -B build/amiga -G Ninja -DCMAKE_TOOLCHAIN_FILE=cmake/amiga-68020.cmake
# Root search order: $AMIGA_GCC_ROOT, ~/opt/amiga, /opt/amiga.

set(CMAKE_SYSTEM_NAME Generic)
set(CMAKE_SYSTEM_PROCESSOR m68k)
set(SEL_AMIGA 1)

set(AMIGA_GCC_ROOT "$ENV{AMIGA_GCC_ROOT}" CACHE PATH "bebbo amiga-gcc install root")
if(NOT AMIGA_GCC_ROOT)
  foreach(cand "$ENV{HOME}/opt/amiga" "/opt/amiga")
    if(EXISTS "${cand}/bin/m68k-amigaos-gcc")
      set(AMIGA_GCC_ROOT "${cand}" CACHE PATH "bebbo amiga-gcc install root" FORCE)
      break()
    endif()
  endforeach()
endif()
if(NOT EXISTS "${AMIGA_GCC_ROOT}/bin/m68k-amigaos-gcc")
  message(FATAL_ERROR "m68k-amigaos-gcc not found under $AMIGA_GCC_ROOT, ~/opt/amiga or /opt/amiga; set AMIGA_GCC_ROOT")
endif()

# I1347: the MUI UI plugin needs the MUI 3.8 SDK headers and libmui.a, which bebbo's amiga-gcc installs only when it was built
# with the MUI SDK (bebbo/amiga-gcc: `make all SDK=mui`, or `make sdk=mui` after the first install). The SDK is Stefan Stuntz's
# and carries no redistribution grant in the headers, so it is not vendored. Fail here with the fix instead of deep in a compile.
# Header location differs per toolchain: bebbo puts them in ndk-include, AmigaPorts GCC 16 in include. Accept either per header.
foreach(h "libraries/mui.h" "proto/muimaster.h" "clib/muimaster_protos.h")
  if(NOT EXISTS "${AMIGA_GCC_ROOT}/m68k-amigaos/ndk-include/${h}" AND NOT EXISTS "${AMIGA_GCC_ROOT}/m68k-amigaos/include/${h}")
    message(FATAL_ERROR "MUI SDK missing: ${h} not found under ${AMIGA_GCC_ROOT}/m68k-amigaos/ndk-include or /include. The Amiga build compiles the MUI UI and needs the MUI 3.8 "
      "SDK installed into the amiga-gcc toolchain (rebuild bebbo/amiga-gcc with SDK=mui, or copy the MUI includes into "
      "${AMIGA_GCC_ROOT}/m68k-amigaos/ndk-include and libmui.a into ${AMIGA_GCC_ROOT}/m68k-amigaos/lib). See README.md, section Building for the Amiga.")
  endif()
endforeach()
if(NOT EXISTS "${AMIGA_GCC_ROOT}/m68k-amigaos/lib/libmui.a")
  message(FATAL_ERROR "MUI SDK missing: ${AMIGA_GCC_ROOT}/m68k-amigaos/lib/libmui.a not found. See README.md, section Building for the Amiga.")
endif()

set(CMAKE_C_COMPILER "${AMIGA_GCC_ROOT}/bin/m68k-amigaos-gcc")
set(CMAKE_CXX_COMPILER "${AMIGA_GCC_ROOT}/bin/m68k-amigaos-c++")
set(CMAKE_CXX_FLAGS_INIT "-m68020 -mcrt=nix20 -fomit-frame-pointer -fno-exceptions -fno-rtti")
set(CMAKE_C_FLAGS_INIT "-m68020 -mcrt=nix20 -fomit-frame-pointer")
# build/amiga is an optimised Release build (-O2, no -g); build/amiga-dbg passes -DCMAKE_BUILD_TYPE=Debug.
# Set the cache entries, not *_FLAGS_RELEASE_INIT: CMake's GNU module appends its own " -O3 -DNDEBUG" to the _INIT
# value, so a fresh configure got "-O2 -DNDEBUG -O3 -DNDEBUG" and gcc honours the last -O. That -O3 binary is ~45%
# larger (3.02 MB vs 2.08 MB code) and crashes in LIBRARY_SCAN under vamos (I1319). Not FORCE: -D still overrides.
set(CMAKE_C_FLAGS_RELEASE "-O2 -DNDEBUG" CACHE STRING "Amiga Release C flags (-O2, see I1319)")
set(CMAKE_CXX_FLAGS_RELEASE "-O2 -DNDEBUG" CACHE STRING "Amiga Release C++ flags (-O2, see I1319)")
# A build dir configured before this fix cached the broken pair, and a non-FORCE set leaves it alone (C++ stayed at -O3
# in build/amiga). Repair exactly that legacy value; any other value is a deliberate -D and is kept.
foreach(lang C CXX)
  if(CMAKE_${lang}_FLAGS_RELEASE STREQUAL "-O2 -DNDEBUG -O3 -DNDEBUG")
    set(CMAKE_${lang}_FLAGS_RELEASE "-O2 -DNDEBUG" CACHE STRING "Amiga Release ${lang} flags (-O2, see I1319)" FORCE)
  endif()
endforeach()
if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release CACHE STRING "Build type (Release default, Debug for build/amiga-dbg)" FORCE)
endif()
set(CMAKE_EXE_LINKER_FLAGS_INIT "-m68020 -mcrt=nix20")
# libnix keeps the soft-float primitives (__adddf3, __ltdf2, ...) in libm, and the -mcrt=nix20 driver does not add
# -lm, so even libgcc's own _fixdfdi/_floatdidf need it. Every link gets it last, like libgcc itself. Before I427e4
# (organya) the executables only linked because one statically linked replayer happened to pull libm in PUBLIC.
set(CMAKE_C_STANDARD_LIBRARIES "-lm")
set(CMAKE_CXX_STANDARD_LIBRARIES "-lm")
set(CMAKE_TRY_COMPILE_TARGET_TYPE STATIC_LIBRARY)

set(CMAKE_FIND_ROOT_PATH "${AMIGA_GCC_ROOT}/m68k-amigaos")
set(CMAKE_FIND_ROOT_PATH_MODE_PROGRAM NEVER)
set(CMAKE_FIND_ROOT_PATH_MODE_LIBRARY ONLY)
set(CMAKE_FIND_ROOT_PATH_MODE_INCLUDE ONLY)
set(CMAKE_FIND_ROOT_PATH_MODE_PACKAGE ONLY)
set(CMAKE_EXECUTABLE_SUFFIX "")
