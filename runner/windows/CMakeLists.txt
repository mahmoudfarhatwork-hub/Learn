cmake_minimum_required(VERSION 3.24)
project(nyxlearn_windows_sandbox_probe LANGUAGES CXX)

add_executable(nyxlearn_sandbox_probe native_sandbox_probe.cpp)
set_target_properties(nyxlearn_sandbox_probe PROPERTIES OUTPUT_NAME "nyxlearn-native-runner")
target_compile_features(nyxlearn_sandbox_probe PRIVATE cxx_std_17)
target_compile_definitions(nyxlearn_sandbox_probe PRIVATE UNICODE _UNICODE _WIN32_WINNT=0x0A00 WINVER=0x0A00)
target_link_libraries(nyxlearn_sandbox_probe PRIVATE userenv advapi32 ws2_32)

if(MSVC)
  set_property(TARGET nyxlearn_sandbox_probe PROPERTY MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>")
  target_compile_options(nyxlearn_sandbox_probe PRIVATE /W4 /WX /permissive- /sdl)
endif()

enable_testing()
add_test(NAME appcontainer_job_sandbox_smoke
  COMMAND nyxlearn_sandbox_probe --self-test)
set_tests_properties(appcontainer_job_sandbox_smoke PROPERTIES TIMEOUT 30)
