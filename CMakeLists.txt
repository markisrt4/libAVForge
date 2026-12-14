cmake_minimum_required(VERSION 3.16)
project(AVForge VERSION 0.1.0 LANGUAGES C)

include(GNUInstallDirs)
include(CTest)
option(AVFORGE_V4L2 "Build the Linux V4L2 backend" ON)

if(AVFORGE_V4L2 AND CMAKE_SYSTEM_NAME STREQUAL "Linux")
    add_library(avforge SHARED native/v4l2.c)
    target_compile_features(avforge PRIVATE c_std_11)
    target_compile_options(avforge PRIVATE -Wall -Wextra -Wpedantic)
    target_include_directories(avforge PUBLIC
        $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>
        $<INSTALL_INTERFACE:${CMAKE_INSTALL_INCLUDEDIR}>)
    set_target_properties(avforge PROPERTIES VERSION ${PROJECT_VERSION} SOVERSION 0)
    install(TARGETS avforge LIBRARY DESTINATION ${CMAKE_INSTALL_LIBDIR})
    install(DIRECTORY include/ DESTINATION ${CMAKE_INSTALL_INCLUDEDIR})
    install(FILES LICENSE DESTINATION ${CMAKE_INSTALL_DOCDIR})

    if(BUILD_TESTING)
        add_executable(avforge_native_test tests/test_native.c)
        target_link_libraries(avforge_native_test PRIVATE avforge)
        add_test(NAME capture-contract COMMAND avforge_native_test)

        add_executable(avforge_simulated_test tests/test_v4l2_simulated.c native/v4l2.c)
        target_include_directories(avforge_simulated_test PRIVATE include)
        target_compile_features(avforge_simulated_test PRIVATE c_std_11)
        target_link_options(avforge_simulated_test PRIVATE
            -Wl,--wrap=ioctl -Wl,--wrap=mmap -Wl,--wrap=munmap
            -Wl,--wrap=poll -Wl,--wrap=__poll_chk)
        add_test(NAME simulated-v4l2 COMMAND avforge_simulated_test)
    endif()
endif()
