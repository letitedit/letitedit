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

# letitedit #78: an AI edit made in place (the playlist diff, the op list as one undoable edit)
add_executable(test_playlist_diff
  test_playlist_diff.cpp
  ${CMAKE_SOURCE_DIR}/src/letitedit/bridge/playlistdiff.cpp
  ${CMAKE_SOURCE_DIR}/src/letitedit/bridge/nativetrackedit.cpp
)
target_include_directories(test_playlist_diff PRIVATE ${CMAKE_SOURCE_DIR}/src)
target_link_libraries(test_playlist_diff PRIVATE Qt6::Core Qt6::Test)
add_test(NAME playlist_diff COMMAND test_playlist_diff)

add_executable(test_native_track_edit
  test_native_track_edit.cpp
  ${CMAKE_SOURCE_DIR}/src/letitedit/bridge/playlistdiff.cpp
  ${CMAKE_SOURCE_DIR}/src/letitedit/bridge/nativetrackedit.cpp
  ${CMAKE_SOURCE_DIR}/src/letitedit/bridge/mlttrackedit.cpp
)
target_include_directories(test_native_track_edit PRIVATE ${CMAKE_SOURCE_DIR}/src)
target_link_libraries(test_native_track_edit PRIVATE Qt6::Core Qt6::Gui Qt6::Test PkgConfig::mlt++)
add_test(NAME native_track_edit COMMAND test_native_track_edit)

# the timing harness (run by hand: bench_native_ai_edit <video file> [out.jsonl])
add_executable(bench_native_ai_edit
  bench_native_ai_edit.cpp
  ${CMAKE_SOURCE_DIR}/src/letitedit/bridge/playlistdiff.cpp
  ${CMAKE_SOURCE_DIR}/src/letitedit/bridge/nativetrackedit.cpp
  ${CMAKE_SOURCE_DIR}/src/letitedit/bridge/mlttrackedit.cpp
)
target_include_directories(bench_native_ai_edit PRIVATE ${CMAKE_SOURCE_DIR}/src)
target_link_libraries(bench_native_ai_edit PRIVATE Qt6::Core PkgConfig::mlt++)

# letitedit #231: the bridge's request queue and the person's open step
add_executable(test_bridge_request_queue
  test_bridge_request_queue.cpp
)
target_include_directories(test_bridge_request_queue PRIVATE ${CMAKE_SOURCE_DIR}/src)
target_link_libraries(test_bridge_request_queue PRIVATE Qt6::Core Qt6::Gui Qt6::GuiPrivate Qt6::Widgets Qt6::Concurrent Qt6::Test)
add_test(NAME bridge_request_queue COMMAND test_bridge_request_queue)

# letitedit #78 review: a long task's wait keeps the person's keys and clicks for after it
add_executable(test_long_ui_task
  test_long_ui_task.cpp
)
target_include_directories(test_long_ui_task PRIVATE ${CMAKE_SOURCE_DIR}/src)
target_link_libraries(test_long_ui_task PRIVATE Qt6::Core Qt6::Gui Qt6::GuiPrivate Qt6::Widgets Qt6::Concurrent Qt6::Test)
add_test(NAME long_ui_task COMMAND test_long_ui_task)

add_executable(test_setup_projects_folder
  test_setup_projects_folder.cpp
)
target_include_directories(test_setup_projects_folder PRIVATE ${CMAKE_SOURCE_DIR}/src)
target_link_libraries(test_setup_projects_folder PRIVATE Qt6::Core Qt6::Test)
add_test(NAME setup_projects_folder COMMAND test_setup_projects_folder)

add_executable(test_media_scan
  test_media_scan.cpp
)
target_include_directories(test_media_scan PRIVATE ${CMAKE_SOURCE_DIR}/src)
target_link_libraries(test_media_scan PRIVATE Qt6::Core Qt6::Test)
add_test(NAME media_scan COMMAND test_media_scan)

add_executable(test_kept_files
  test_kept_files.cpp
)
target_include_directories(test_kept_files PRIVATE ${CMAKE_SOURCE_DIR}/src)
target_link_libraries(test_kept_files PRIVATE Qt6::Core Qt6::Test)
add_test(NAME kept_files COMMAND test_kept_files)

add_executable(test_connect_test
  test_connect_test.cpp
)
target_include_directories(test_connect_test PRIVATE ${CMAKE_SOURCE_DIR}/src)
target_link_libraries(test_connect_test PRIVATE Qt6::Core Qt6::Test)
add_test(NAME connect_test COMMAND test_connect_test)

add_executable(test_ai_places
  test_ai_places.cpp
)
target_include_directories(test_ai_places PRIVATE ${CMAKE_SOURCE_DIR}/src)
target_link_libraries(test_ai_places PRIVATE Qt6::Core Qt6::Test)
add_test(NAME ai_places COMMAND test_ai_places)

add_executable(test_runner_start
  test_runner_start.cpp
)
target_include_directories(test_runner_start PRIVATE ${CMAKE_SOURCE_DIR}/src)
target_link_libraries(test_runner_start PRIVATE Qt6::Core Qt6::Test)
add_test(NAME runner_start COMMAND test_runner_start)
