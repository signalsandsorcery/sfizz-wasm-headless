# SPDX-License-Identifier: BSD-2-Clause
# Headless sfizz WebAssembly target implementing WEB_INSTRUMENT_ABI_V1 (0x46574901).

project(sfizz-wasm LANGUAGES CXX)

add_executable(sfizz_headless
  sfizz_wasm_abi.cpp
)

target_link_libraries(sfizz_headless PRIVATE
  sfizz::sfizz
)

set(SFIZZ_WASM_SOURCE_COMMIT "unknown" CACHE STRING "Source commit hash embedded in wasm_synth_source_info()")
set(SFIZZ_WASM_SOURCE_URL "https://github.com/signalsandsorcery/sfizz-wasm-headless" CACHE STRING "Source repository URL")

target_compile_definitions(sfizz_headless PRIVATE
  SFIZZ_WASM_SOURCE_COMMIT="${SFIZZ_WASM_SOURCE_COMMIT}"
  SFIZZ_WASM_SOURCE_URL="${SFIZZ_WASM_SOURCE_URL}"
)

target_compile_options(sfizz_headless PRIVATE -O3)

if(EMSCRIPTEN)
  set_target_properties(sfizz_headless PROPERTIES
    RUNTIME_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}"
    OUTPUT_NAME "sfizz_headless"
    SUFFIX ".mjs"
  )

  target_link_options(sfizz_headless PRIVATE
    -O3
    -msimd128
    -fwasm-exceptions
    -sINITIAL_MEMORY=134217728
    -sALLOW_MEMORY_GROWTH=0
    -sSTACK_SIZE=2097152
    -sMODULARIZE=1
    -sEXPORT_ES6=1
    -sEXPORT_NAME=createSfizzHeadless
    -sENVIRONMENT=web,webview,worker,worklet,node
    -sNO_EXIT_RUNTIME=1
    -sFILESYSTEM=1
    -sEXPORTED_FUNCTIONS=['_malloc','_free','_wasm_synth_get_block_size','_wasm_synth_create','_wasm_synth_destroy','_wasm_synth_stage_asset','_wasm_synth_refresh_assets','_wasm_synth_set_polyphony','_wasm_synth_load_preset','_wasm_synth_midi_event','_wasm_synth_process_32','_wasm_synth_source_info','_wasm_synth_last_error']
    -sEXPORTED_RUNTIME_METHODS=['HEAPF32','HEAPU8','stringToUTF8','lengthBytesUTF8','UTF8ToString']
  )

  configure_file(
    ${CMAKE_CURRENT_SOURCE_DIR}/sfizz_headless.worklet.mjs
    ${CMAKE_BINARY_DIR}/sfizz_headless.worklet.mjs
    COPYONLY
  )
endif()
