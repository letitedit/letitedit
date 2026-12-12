find_package(Qt6 6.4 REQUIRED COMPONENTS Core Test)

add_executable(test_gpuinfo
  test_gpuinfo.cpp
  ${CMAKE_SOURCE_DIR}/src/gpuinfo.cpp
)
target_include_directories(test_gpuinfo PRIVATE ${CMAKE_SOURCE_DIR}/src)
target_link_libraries(test_gpuinfo PRIVATE Qt6::Core Qt6::Test)
if(WIN32)
  target_link_libraries(test_gpuinfo PRIVATE dxgi dxguid)
endif()
add_test(NAME gpuinfo COMMAND test_gpuinfo)

add_executable(test_mix_transition_order
  test_mix_transition_order.cpp
  ${CMAKE_SOURCE_DIR}/src/models/mixtransitionorder.cpp
)
target_include_directories(test_mix_transition_order PRIVATE ${CMAKE_SOURCE_DIR}/src)
target_link_libraries(test_mix_transition_order PRIVATE Qt6::Core Qt6::Test PkgConfig::mlt++)
add_test(NAME mix_transition_order COMMAND test_mix_transition_order)

add_executable(test_stage_sessions_line
  test_stage_sessions_line.cpp
)
target_include_directories(test_stage_sessions_line PRIVATE ${CMAKE_SOURCE_DIR}/src)
target_link_libraries(test_stage_sessions_line PRIVATE Qt6::Core Qt6::Test)
add_test(NAME stage_sessions_line COMMAND test_stage_sessions_line)

add_executable(test_new_video_tools
  test_new_video_tools.cpp
)
target_include_directories(test_new_video_tools PRIVATE ${CMAKE_SOURCE_DIR}/src)
target_link_libraries(test_new_video_tools PRIVATE Qt6::Core Qt6::Test)
add_test(NAME new_video_tools COMMAND test_new_video_tools)

add_executable(test_codex_start_folder
  test_codex_start_folder.cpp
)
target_include_directories(test_codex_start_folder PRIVATE ${CMAKE_SOURCE_DIR}/src)
target_link_libraries(test_codex_start_folder PRIVATE Qt6::Core Qt6::Test)
add_test(NAME codex_start_folder COMMAND test_codex_start_folder)

add_executable(test_mac_words
  test_mac_words.cpp
)
target_include_directories(test_mac_words PRIVATE ${CMAKE_SOURCE_DIR}/src)
target_link_libraries(test_mac_words PRIVATE Qt6::Core Qt6::Test)
add_test(NAME mac_words COMMAND test_mac_words)
