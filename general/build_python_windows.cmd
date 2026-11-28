@echo off
setlocal
if "%~2"=="" (
    echo Usage: build_python_windows.cmd PYTHON_ROOT PYTHON_IMPORT_LIB [CUDA_IMPORT_LIB OUTPUT_PYD]
    exit /b 2
)
set "pythonroot=%~f1"
set "pythonlib=%~f2"
if not "%~3"=="" goto gpu
clang++ -std=c++17 -O3 -march=native -shared -I"%pythonroot%\include" "%~dp0local_python.cpp" "%pythonlib%" -o "%~dp0_local_native.pyd"
exit /b %errorlevel%
:gpu
if "%~4"=="" exit /b 2
clang++ -std=c++17 -O3 -march=native -shared -DSERVICE_CUDA -I"%pythonroot%\include" "%~dp0local_python.cpp" "%pythonlib%" "%~f3" -o "%~f4"
exit /b %errorlevel%
